"""``frappe-nix inline-app <app>``: turn a bench's submodule into source of its own (spec §11).

Run at the bench's root. The app's whole history comes along, its paths moved under
``apps/<app>/`` and its ``#12`` issue and pull request numbers made ``<owner>/<repo>#12``, which
still link once they are in another repository. One merge commit does it all: it drops the
submodule, adds the app, takes out what only an app repository has (its workflows, flake, locks,
``tools/`` and release-please files), moves its changelog and blame list to the root, and gives
the bench its ``[tool.frappe-nix]`` table. Merge it as it is: a squash loses the history.

Nothing outside git is deleted. The app's ignored files (``node_modules``, a dev database) stay
where they are, and so does the submodule's repository in ``.git/modules``, with any branch that
was never pushed. Tags are not brought over: a bench's version numbers go on from the app's.

It refuses to run over work it could lose: staged changes in the bench, unstaged ones in the files
it writes, uncommitted changes in the app, or a shallow submodule. It needs ``git filter-repo``
(``nix shell nixpkgs#git-filter-repo``).
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import tomlkit

from frappe_nix_tools.common import benches, pyproject, repo
from frappe_nix_tools.common.report import CLEAN, ConfigError, EnvError
from frappe_nix_tools.plugin.bench import misplaced

BLAME = ".git-blame-ignore-revs"
CHANGELOG = "CHANGELOG.md"
#: The app's tables that are about its repository: the bench's from here on.
REPO_TABLES = (*benches.REPO_MODULES, "ci")


def _dirty(root: Path, *args: str) -> bool:
	return bool(repo.git(root, "status", "--porcelain", *args).strip())


def check(bench: Path, app: str) -> benches.Submodule:
	"""Refuse what would lose work; the submodule otherwise."""
	if Path(repo.toplevel(bench)).resolve() != bench:
		raise ConfigError("run it at the bench's root")
	sub = benches.pinned(bench, app)
	path = bench / sub.path
	if not (path / ".git").exists():
		raise ConfigError(f"{sub.path} is not checked out: git submodule update --init {sub.path}")
	if repo.git(bench, "diff", "--cached", "--name-only", "--ignore-submodules=none").strip():
		raise ConfigError("the bench has staged changes: commit or unstage them first")
	written = ["pyproject.toml", ".gitmodules", BLAME, CHANGELOG]
	if _dirty(bench, "--", *written):
		raise ConfigError(f"commit or stash your changes to {', '.join(written)} first")
	if _dirty(path):
		raise ConfigError(f"{sub.path} has uncommitted changes: commit or stash them there first")
	if repo.git(path, "rev-parse", "--is-shallow-repository").strip() == "true":
		raise ConfigError(f"{sub.path} is a shallow clone: git -C {sub.path} fetch --unshallow")
	if shutil.which("git-filter-repo") is None:
		raise EnvError("git filter-repo is not on PATH: nix shell nixpkgs#git-filter-repo")
	return sub


def complete(source: Path, sha: str) -> None:
	"""Fetch what a partial clone left out of ``sha``'s history. A bench's submodules are blobless
	clones (nix-devops's lib.sources), and git does not serve an object it has yet to fetch."""
	listed = repo.git(source, "rev-list", "--objects", "--missing=print", sha)
	missing = [line[1:] for line in listed.splitlines() if line.startswith("?")]
	if not missing:
		return
	print(f"fetching {len(missing)} objects of {source.name}'s history", file=sys.stderr)
	fetch = ["fetch", "-q", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "--stdin", "origin"]
	proc = subprocess.run(
		["git", "-c", "fetch.negotiationAlgorithm=noop", *fetch],
		cwd=source,
		input="\n".join(missing) + "\n",
		capture_output=True,
		text=True,
		check=False,
	)
	if proc.returncode:
		raise EnvError(f"could not fetch the rest of {source.name}'s history: {proc.stderr.strip()}")


def rewrite(source: Path, sha: str, app: str, slug: str, work: Path) -> dict[str, str]:
	"""``sha``'s history, in the new repository ``work``, as if it had always been in
	``apps/<app>/``; the new SHA of each old one."""
	repo.git(work, "init", "-q")
	repo.git(work, "fetch", "-q", "--no-tags", str(source), f"{sha}:refs/heads/fold")
	callback = f'return re.sub(rb"(?<![\\w/&#])#([0-9]+)\\b", rb"{slug}#\\1", message)'
	args = ["--force", "--refs", "refs/heads/fold", "--to-subdirectory-filter", f"apps/{app}"]
	if slug:
		args += ["--message-callback", callback]
	proc = subprocess.run(
		["git", "filter-repo", *args], cwd=work, capture_output=True, text=True, check=False
	)
	if proc.returncode:
		raise EnvError(f"git filter-repo: {proc.stderr.strip()}")
	lines = (work / ".git/filter-repo/commit-map").read_text().splitlines()[1:]
	return dict(line.split() for line in lines if line.strip())


def bench_table(app_table: dict) -> dict:
	"""The bench's table: the app's keys that a bench holds for it, and what it set for the
	repository (``benches.REPO_MODULES``, ``ci``)."""
	table = {"schema": 1, "kind": benches.BENCH}
	table |= {k: app_table[k] for k in ("profile", "frappe-major", "frappe-branch") if k in app_table}
	table |= {k: app_table[k] for k in REPO_TABLES if k in app_table}
	return table


def split_tables(bench: Path, root: Path) -> None:
	"""Move the bench's keys out of the app's table, and into the bench's when it has none."""
	app_doc = tomlkit.parse((root / "pyproject.toml").read_text())
	app_table = app_doc.get("tool", {}).get("frappe-nix")
	if app_table is None:
		raise ConfigError(f"{root.name} is not on the app standards: opt it in first, then bring it in")
	bench_text = (bench / "pyproject.toml").read_text()
	bench_doc = tomlkit.parse(bench_text)
	theirs = bench_doc.get("tool", {}).get("frappe-nix")
	if theirs is None:
		theirs = bench_table(app_table.unwrap())
		new = tomlkit.document()
		new["tool"] = tomlkit.table(is_super_table=True)
		new["tool"]["frappe-nix"] = theirs
		head = "\n# The app standards, for the bench and the app in its tree (frappe-nix sync).\n"
		(bench / "pyproject.toml").write_text(bench_text.rstrip("\n") + "\n" + head + tomlkit.dumps(new))
	for key in (*benches.FIXED, *REPO_TABLES):
		if key in app_table and key != "schema":
			del app_table[key]
	# The dev site was the app repository's bench's; here it would be the tests'.
	app_table.pop("site", None)
	(root / "pyproject.toml").write_text(tomlkit.dumps(app_doc))


def move_root_files(bench: Path, root: Path, shas: dict[str, str]) -> None:
	"""The blame list, with the app's new SHAs, and the changelog go to the bench's root."""
	if (root / BLAME).is_file():
		text = re.sub(r"\b[0-9a-f]{40}\b", lambda m: shas.get(m[0], m[0]), (root / BLAME).read_text())
		old = (bench / BLAME).read_text().rstrip("\n") + "\n" if (bench / BLAME).is_file() else ""
		(bench / BLAME).write_text(old + text)
	if (root / CHANGELOG).is_file() and not (bench / CHANGELOG).exists():
		(root / CHANGELOG).rename(bench / CHANGELOG)


def _drop_submodule(bench: Path, sub: benches.Submodule) -> None:
	"""Out of the index, ``.gitmodules`` and git's configuration; its files and repository stay."""
	name = ""
	for line in repo.git(bench, "config", "--file", ".gitmodules", "--get-regexp", r"\.path$").splitlines():
		key, _, path = line.partition(" ")
		if path == sub.path:
			name = key.removeprefix("submodule.").removesuffix(".path")
	repo.git(bench, "rm", "-q", "--cached", sub.path)
	repo.git(bench, "config", "--file", ".gitmodules", "--remove-section", f"submodule.{name}")
	try:
		repo.git(bench, "config", "--remove-section", f"submodule.{name}")
	except EnvError:
		pass  # never initialised in this clone's configuration
	git_link = bench / sub.path / ".git"
	if git_link.is_dir():
		# A clone whose repository is inside: kept, where a submodule's would be.
		kept = Path(repo.git(bench, "rev-parse", "--absolute-git-dir").strip()) / "modules" / name
		if kept.exists():
			raise ConfigError(f"{git_link} is a repository of its own, and {kept} exists too: move one away")
		kept.parent.mkdir(parents=True, exist_ok=True)
		git_link.rename(kept)
	else:
		git_link.unlink()


def inline(bench: Path, app: str, ref: str | None) -> str:
	"""Do it, on the current branch; the merge commit."""
	sub = check(bench, app)
	root = bench / sub.path
	sha = repo.git(root, "rev-parse", "--verify", f"{ref or sub.rev}^{{commit}}").strip()
	if (
		pyproject.tool_frappe_nix(pyproject.parse(repo.git(root, "show", f"{sha}:pyproject.toml"), root))
		is None
	):
		raise ConfigError(f"{app} is not on the app standards at {sha[:12]}: opt it in first")
	origin = repo.origin_repo(root) or repo.parse_remote(sub.url)
	slug = origin[1] if origin else ""
	with tempfile.TemporaryDirectory(prefix="frappe-nix-inline-") as tmp:
		work = Path(tmp)
		complete(root, sha)
		shas = rewrite(root, sha, app, slug, work)
		repo.git(bench, "fetch", "-q", "--no-tags", str(work), "refs/heads/fold")
	folded = repo.git(bench, "rev-parse", "FETCH_HEAD").strip()
	repo.git(root, "checkout", "-q", "--detach", sha)
	repo.git(bench, "merge", "-q", "-s", "ours", "--no-commit", "--allow-unrelated-histories", folded)
	_drop_submodule(bench, sub)
	repo.git(bench, "checkout", folded, "--", sub.path)
	split_tables(bench, root)
	move_root_files(bench, root, shas)
	gone = misplaced(repo.ls_files(root))
	if gone:
		repo.git(root, "rm", "-q", "-f", "--ignore-unmatch", "--", *gone)
	files = [f for f in ("pyproject.toml", ".gitmodules", BLAME, CHANGELOG) if (bench / f).exists()]
	repo.git(bench, "add", "--", *files)
	repo.git(bench, "add", "-u", "--", sub.path)
	message = f"feat: bring {app} into the bench\n\nIts history, from {slug or sub.url} at {sha}."
	repo.git(bench, "commit", "-q", "-m", message)
	return repo.git(bench, "rev-parse", "HEAD").strip()


def record_bootstrap(bench: Path, merge: str) -> None:
	"""Releases count from the merge: without it, the first one lists every commit of both."""
	path = bench / "pyproject.toml"
	doc = tomlkit.parse(path.read_text())
	table = doc["tool"]["frappe-nix"]
	releases = table.setdefault("releases", tomlkit.table())
	releases["bootstrap-sha"] = merge
	path.write_text(tomlkit.dumps(doc))


def run(args: argparse.Namespace) -> int:
	bench = Path.cwd().resolve()
	if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", args.app):
		raise ConfigError(f"{args.app!r} is not an app's name")
	merge = inline(bench, args.app, args.ref)
	record_bootstrap(bench, merge)
	print(
		f"apps/{args.app} is the bench's own source now, in merge commit {merge[:12]}.\n"
		"Next, on this branch:\n"
		"  1. add the inputs `frappe-nix sync --check` names to flake.nix, then `nix flake lock`\n"
		"  2. frappe-nix sync --write, and `git add` pyproject.toml, which now has releases.bootstrap-sha\n"
		"  3. commit, open the pull request, and merge it with a merge commit, not a squash",
		file=sys.stderr,
	)
	return CLEAN


def register(subparsers: argparse._SubParsersAction) -> None:
	p = subparsers.add_parser(
		"inline-app",
		help="turn a bench's submodule into source in the bench, with its history",
		description=__doc__,
		formatter_class=argparse.RawDescriptionHelpFormatter,
	)
	p.add_argument("app", help="the app: apps/<app>, a submodule of this bench")
	p.add_argument("--ref", help="the app's commit to bring in (default: the one the bench pins)")
	p.set_defaults(func=run)
