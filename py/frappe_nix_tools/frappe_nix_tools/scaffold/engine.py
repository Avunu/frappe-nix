"""What frappe-nix's sync hooks, ``compat``, ``listing`` and ``unchecked-js`` read of an app.

standards-core builds sync's plan (``standards_core.scaffold.engine``); this module keeps
frappe-nix's halves of it: the app and its resolved configuration (``load_app``,
``resolve``, ``history``), its flake inputs and lock, the checks a preset or an exclude
names, the legacy app files, and the path rule every rendered path passes (``inside``:
relative, no ``..``, and no symlink on the way, since ``--check`` runs on untrusted pull
requests).
"""

import copy
import json
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any

from frappe_nix_tools.common import benches, config, data_path, flakelock, known_apps, pins, pyproject, repo
from frappe_nix_tools.common.config import NotOptedIn, Resolved
from frappe_nix_tools.common.report import ConfigError, EnvError
from frappe_nix_tools.scaffold import (
	context,
	discover,
	globs,
	hooks,
)
from frappe_nix_tools.scaffold import render as rendering

# The version of an app that names none anywhere (§2.8: "<__version__ or 0.1.0>").
DEFAULT_VERSION = "0.1.0"
BLAME_LINE = re.compile(r"^[0-9a-f]{40}  # \S.*$")
# An input's name: a Nix identifier, or a quoted one (render.nix_attr) such as "my.app".
_FLAKE_NAME = r"""(?:(?P<name>[A-Za-z_][A-Za-z0-9_'-]*)|"(?P<quoted>[^"\\$]*)")"""
_FLAKE_INPUT = re.compile(rf"^\s{{4}}{_FLAKE_NAME}\s*=\s*\{{")
_FLAKE_ATTR = re.compile(rf'^\s{{4}}{_FLAKE_NAME}\.(?P<attr>url|follows)\s*=\s*"(?P<value>[^"]*)";')
_FLAKE_INNER = re.compile(r'^\s{6}(?P<attr>url|follows)\s*=\s*"(?P<value>[^"]*)";')
# An input written on one line: `erpnext = { url = "github:…"; flake = false; };`.
_FLAKE_INLINE = re.compile(rf"^\s{{4}}{_FLAKE_NAME}\s*=\s*\{{(?P<body>.*)\}};\s*$")
_FLAKE_INLINE_ATTR = re.compile(r'(?:^|[;{\s])(?P<attr>url|follows)\s*=\s*"(?P<value>[^"]*)";')
# The files frappe-init --app's templates/app gives an app that has not opted in (S35).
APP_TEMPLATE = {"flake.nix": "app-template/flake.nix.in", ".envrc": "app-template/envrc"}
#: What ``templates/app`` gave before: ``frappe-init --app`` wrote these too, so an app
#: still carrying one opts in without ``--force``. ``flake.nix.v0.in`` is the template
#: from before the renames in nix-devops docs/conventions.md (``siteName``,
#: ``x86_64-darwin``).
APP_TEMPLATE_BEFORE = {"flake.nix": ("app-template/flake.nix.v0.in",)}


# Directories sync never manages, refused as any component of a managed path. A rendered path
# is data a pull request can set (an in-repo profile's [[extra-files]]): one into .git/ would
# print .git/config (a persisted checkout token) under --check, and under --write replace it
# with config the following ``git add`` obeys (core.fsmonitor, core.hooksPath). Compared
# case-folded and without trailing dots and spaces, as case-insensitive (macOS) and Windows
# file systems resolve them.
UNMANAGED_DIRS = frozenset({".git", ".direnv", ".frappe-nix", ".venv", "node_modules"})


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def unmanaged_dir(path: str) -> str | None:
	"""The component of ``path`` that names a directory sync never writes into, if any."""
	for part in PurePosixPath(path).parts:
		if part.rstrip(". ").casefold() in UNMANAGED_DIRS:
			return part
	return None


def inside(root: Path, path: str, *, link_ok: bool = False) -> Path:
	"""``root / path``, once ``path`` is known to stay inside the app with no link on the way.

	``path`` is a rendered managed path (an entry's, an ``[[extra-files]]`` one, a node-lock
	seed): it must be relative, with no ``..``, and no existing component of it may be a
	symlink (the last one may, with ``link_ok``, for a retired link sync deletes unread), and
	none may be one of ``UNMANAGED_DIRS`` (``.git`` above all).
	``--check`` runs on untrusted pull requests: a committed link (``tools`` pointing outside
	the checkout) would otherwise print the file it reaches in the diff, and ``--write`` would
	write through it. Exit 2."""
	parts = PurePosixPath(path).parts
	if not parts or PurePosixPath(path).is_absolute() or ".." in parts:
		raise ConfigError(
			f"{path!r} is not a path inside the app: a managed path must be relative, without .."
		)
	if _CONTROL.search(path):
		# A newline in a path would start a line of its own in every message that names it
		# (a workflow command in a CI log, a forged finding).
		raise ConfigError(f"{path!r} is not a path sync may manage: it holds a control character")
	if (part := unmanaged_dir(path)) is not None:
		raise ConfigError(
			f"{path!r} is not a path sync may manage: it is inside {part}/, which sync never reads or writes"
		)
	cur = root
	for i, part in enumerate(parts):
		cur = cur / part
		last = i == len(parts) - 1
		if cur.is_symlink() and not (last and link_ok):
			if last:
				raise ConfigError(
					f"{path} is a symlink: a managed file must be a regular file (remove the link)"
				)
			raise ConfigError(
				f"{path}: {PurePosixPath(*parts[: i + 1])} is a symlink: sync never reads or writes through"
				" a link (remove it)"
			)
	return root / path


def read(root: Path, path: str) -> str | None:
	"""The text of ``path`` under ``root``; ``None`` when it is missing or a directory.

	A symlink anywhere on the path is refused, never followed (``inside``)."""
	inside(root, path)
	try:
		return (root / path).read_text()
	except FileNotFoundError:
		return None
	except IsADirectoryError:
		return None


# --- configuration -------------------------------------------------------------


_NIX_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|#[^\n]*')


def _input_name(m: re.Match[str]) -> str:
	return m["name"] if m["name"] is not None else m["quoted"]


def strip_nix_comments(text: str) -> str:
	"""``text`` without its ``#`` comments (string literals kept): templates/app's flake.nix
	shows siblings in comments, which are not the app's."""
	return _NIX_COMMENT.sub(lambda m: m[0] if m[0].startswith('"') else "", text)


def flake_facts(text: str | None) -> tuple[int | None, list[str], str | None]:
	"""``frappeVersion``'s major, the sibling names and the default site (``defaultSite``, or
	``siteName``, its name before nix-devops docs/conventions.md, Identity options) an existing ``flake.nix`` declares."""
	if not text:
		return None, [], None
	text = strip_nix_comments(text)
	m = re.search(r'frappeVersion\s*=\s*"version-(\d+)"', text)
	block = re.search(r"siblings\s*=\s*\[(?P<body>.*?)\];", text, re.S)
	names = re.findall(r'name\s*=\s*"([^"]+)"', block["body"]) if block else []
	site = re.search(r'\b(?:defaultSite|siteName)\s*=\s*"([^"$\\]+)"', text)
	return (int(m[1]) if m else None), names, (site[1] if site else None)


def _sibling_entry(name: str, url: str | None, major: int, apps: dict) -> str | dict:
	"""How ``[tool.frappe-nix] siblings`` writes a sibling an existing flake declares: its
	known name or ``<owner>/<repo>``, or the object form when the generic rule would give it
	another flake URL than the one it has, so its branch is kept (§3.3 step 1)."""
	forge = re.fullmatch(r"github:([^/]+)/([^/?]+)(?:/([^?]+))?", url or "")
	spelling = name
	if forge and name not in apps:
		spelling = f"{forge[1]}/{forge[2]}"
	try:
		rule = known_apps.resolve(spelling, major, apps)
	except ConfigError:
		rule = None
	if url is None or (rule is not None and rule.flake_url.lower() == url.lower()):
		return spelling
	if forge:
		entry: dict[str, Any] = {"repo": f"{forge[1]}/{forge[2]}"}
		if forge[3]:
			entry["branch"] = forge[3]
		return entry
	# Off GitHub: the repo is the URL's path, the flake URL is kept as written.
	path = re.sub(r"^(gitlab:|git\+https://[^/]+/)", "", url).split("?", 1)[0].removesuffix(".git").strip("/")
	parts = path.split("/")
	if url.startswith("gitlab:") and len(parts) > 2:
		parts = parts[:-1]  # gitlab:<group>/<repo>/<ref>
	return {"repo": "/".join(parts) if len(parts) > 1 else f"{name}/{name}", "flake-url": url}


def flake_input_urls(text: str) -> dict[str, str]:
	"""Each input's ``url`` as written (no normalisation), for creating ``[tool.frappe-nix]``."""
	m = re.search(r"\n  inputs = \{\n(?P<body>.*?)\n  \};\n", text, re.S)
	out: dict[str, str] = {}
	block = None
	for line in m["body"].splitlines() if m else []:
		if (one := _FLAKE_ATTR.match(line)) and not block:
			if one["attr"] == "url":
				out[_input_name(one)] = one["value"]
		elif (inline := _FLAKE_INLINE.match(line)) and not block:
			for attr in _FLAKE_INLINE_ATTR.finditer(inline["body"]):
				if attr["attr"] == "url":
					out[_input_name(inline)] = attr["value"]
		elif (opened := _FLAKE_INPUT.match(line)) and not block:
			block = _input_name(opened)
		elif block and re.match(r"^\s{4}\};", line):
			block = None
		elif block and (inner := _FLAKE_INNER.match(line)) and inner["attr"] == "url":
			out[block] = inner["value"]
	return out


def new_config(
	root: Path,
	app: str,
	app_hooks: dict,
	frappe_version: str | None,
	package: dict | None,
	tracked: list[str],
	*,
	profile: str,
	site: str | None = None,
) -> dict:
	"""``[tool.frappe-nix]`` as ``--standards <profile>`` creates it (§3.3 step 1). ``site`` is
	``--site`` (``frappe-init --app --site``), which wins over the site an existing flake
	names. ``integration-branch`` is added by ``with_integration_branch`` once the profile's
	branching model is known."""
	major = None
	if frappe_version:
		m = re.fullmatch(r"version-(\d+)", frappe_version)
		if not m:
			raise ConfigError(f"--frappe-version must be version-<major>, not {frappe_version!r}")
		major = int(m[1])
	flake_text = strip_nix_comments(read(root, "flake.nix") or "")
	flake_major, flake_siblings, flake_site = flake_facts(flake_text)
	major = major or flake_major
	if major is None:
		raise ConfigError(
			"there is no [tool.frappe-nix] yet and nothing names the Frappe major: pass --frappe-version version-<N>"
		)
	urls = flake_input_urls(flake_text or "")
	apps = known_apps.merged()
	siblings: list[str | dict] = []
	seen: set[str] = set()
	for spelling in hooks.required_apps(app_hooks):
		bare = hooks.bare(spelling)
		if bare == "frappe" or bare in seen:
			continue
		seen.add(bare)
		entry = _sibling_entry(bare, urls.get(bare), major, apps)
		if isinstance(entry, dict):
			# Pinned elsewhere than the generic rule says: keep the flake's branch.
			if "/" in spelling:
				entry["repo"] = spelling
			siblings.append(entry)
		else:
			siblings.append(spelling)
	for name in flake_siblings:
		if name == "frappe" or name in seen:
			continue
		seen.add(name)
		siblings.append(_sibling_entry(name, urls.get(name), major, apps))
	cfg: dict[str, Any] = {"schema": 1, "profile": profile, "frappe-major": major}
	if siblings:
		cfg["siblings"] = siblings
	if site is not None and not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", site):
		raise ConfigError(f"--site {site!r} is not a site name (lower-case letters, digits, '.' and '-')")
	flake_site = site or flake_site
	# The dev site an existing frappe-nix flake already uses: a new name would orphan every
	# developer's site state (an app's own flake may name it after the app's short name).
	if (
		flake_site
		and re.fullmatch(r"[a-z0-9][a-z0-9.-]*", flake_site)
		and flake_site != f"{app.replace('_', '-')}.localhost"
	):
		cfg["site"] = flake_site
	# An app whose build script is a real step with nothing sync can see building:
	# say so, rather than create a configuration that fails its own first check. The
	# same discovery as the rendered package.json and compat's C8 (no SPA is declared yet).
	scripts = (package or {}).get("scripts") or {}
	facts = discover.facts(root, app, {}, tracked)
	if isinstance(scripts, dict) and "build" in scripts and not (facts["vite"] or facts["nested_frontends"]):
		cfg["build"] = True
	return cfg


def load_app(root: Path) -> context.App:
	name = repo.app_name(root)
	doc = benches.effective(pyproject.load(root / "pyproject.toml"), root)
	tracked = repo.ls_files(root)
	return context.App(root, name, doc, hooks.read(root / name / "hooks.py"), tracked)


def load_package(root: Path) -> dict | None:
	text = read(root, "package.json")
	if text is None:
		return None
	try:
		doc = json.loads(text)
	except json.JSONDecodeError as e:
		raise ConfigError(f"package.json: {e}") from e
	if not isinstance(doc, dict):
		raise ConfigError("package.json is not an object")
	return doc


def with_table(doc: dict, table: dict) -> dict:
	"""``doc`` (a parsed ``pyproject.toml``) with ``[tool.frappe-nix]`` set to ``table``."""
	out = copy.deepcopy(doc)
	out.setdefault("tool", {})["frappe-nix"] = copy.deepcopy(table)
	return out


def input_spec(attr: str, value: str) -> str:
	"""A flake input reference in one comparable form: ``follows:<a>/<b>``, or the URL with a
	forge's owner and repository lower-cased (Nix matches them case-insensitively)."""
	if attr == "follows":
		return f"follows:{value}"
	forge = re.fullmatch(r"(github|gitlab|sourcehut):([^/?]+)/([^/?]+)(?:/([^?]+))?", value)
	if not forge:
		return value
	kind, owner, repo_name, ref = forge.groups()
	return f"{kind}:{owner.lower()}/{repo_name.lower()}" + (f"/{ref}" if ref else "")


def locked_spec(lock: dict, ref: object) -> str | None:
	"""What a root input of ``flake.lock`` was locked from, in ``input_spec``'s form; ``None``
	when the lock records it in a form this can't compare."""
	if isinstance(ref, list):
		return "follows:" + "/".join(str(step) for step in ref)
	node = lock["nodes"].get(ref) if isinstance(ref, str) else None
	original = node.get("original") if isinstance(node, dict) else None
	if not isinstance(original, dict):
		return None
	kind = original.get("type")
	if kind == "git" and isinstance(original.get("url"), str):
		url = original["url"]
		if original.get("ref"):
			url += ("&" if "?" in url else "?") + f"ref={original['ref']}"
		return "git+" + url if not url.startswith("git+") else url
	if kind not in ("github", "gitlab", "sourcehut"):
		return None
	tail = original.get("ref") or original.get("rev")
	return input_spec(
		"url",
		f"{kind}:{original.get('owner')}/{original.get('repo')}" + (f"/{tail}" if tail else ""),
	)


def profile_locked(root: Path, table: dict) -> bool:
	"""Whether an org profile's ``standards-profile`` input is locked from the URL ``profile``
	names. Built-in and in-repo profiles need no lock."""
	profile = table.get("profile", "minimal")
	if not profile.startswith(config.ORG_PROFILE_PREFIXES):
		return True
	try:
		lock = flakelock.load(root / "flake.lock")
	except EnvError:
		return False
	ref = lock["nodes"].get(lock["root"], {}).get("inputs", {}).get(flakelock.PROFILE_INPUT)
	if ref is None:
		return False
	have = locked_spec(lock, ref)
	return have is None or have == input_spec("url", profile)


def resolve(
	app: context.App,
	*,
	created: dict | None = None,
	profile_dir: Path | None = None,
	bootstrap: bool = False,
) -> Resolved:
	"""The app's resolved configuration (§8.4); ``created`` is the table ``--standards`` makes.

	``bootstrap`` is phase A's: an org profile whose input is not locked yet (or is locked
	from another URL) cannot be read, so the flake is rendered from the app's own table on
	top of ``minimal``, locked, and then rendered again from the real resolution. A module the
	app turns on whose need only the profile turns on (``docs-site`` on ``dependabot``) is
	checked then, not over ``minimal`` (``config._modules``).
	"""
	table = created if created is not None else pyproject.tool_frappe_nix(app.pyproject)
	if table is None:
		raise NotOptedIn()
	doc = with_table(app.pyproject, table)
	if bootstrap and profile_dir is None and not profile_locked(app.root, table):
		doc = with_table(app.pyproject, {**table, "profile": "minimal"})
		resolved = config.resolve_doc(doc, root=app.root, provisional=True)
		resolved.cfg["profile"] = table.get("profile", "minimal")
		resolved.profile["source"] = table.get("profile", "minimal")
		return resolved
	return config.resolve_doc(doc, root=app.root, profile_dir=profile_dir)


def _in_repo_dir(name: str) -> str | None:
	"""The directory an in-repo profile ``./<dir>`` names, relative to the app; ``None`` for
	any other profile (or one that would leave the app, which resolving refuses)."""
	if not name.startswith("./"):
		return None
	rel = PurePosixPath(name)
	return None if not rel.parts or ".." in rel.parts or rel.is_absolute() else rel.as_posix()


def _committed_profile(
	root: Path, sha: str, name: str, cache: dict[str, dict] | None = None
) -> tuple[dict | None, str]:
	"""``(profile.toml, key)`` of the org profile ``name`` as commit ``sha`` had it: an in-repo
	profile's committed file, a flake URL's tree as that commit's ``flake.lock`` locks it;
	``(None, "")`` for a built-in. ``key`` tells two of them apart, and ``cache`` holds what
	each key read, so a tree is fetched and hashed once however many commits lock it.

	A profile the commit doesn't hold (no such file, a link, no locked input) is a
	``ConfigError``: that state tells nothing. A locked tree that can't be fetched is an
	``EnvError``: what it held is unknown."""
	if config.is_builtin(name):
		return None, ""
	directory = _in_repo_dir(name)
	if directory is not None:
		path = f"{directory}/profile.toml"
		try:
			listing = repo.git(root, "ls-tree", sha, "--", path)
			fields = listing.split("\t", 1)[0].split()
			# A committed link is never followed, as resolving the working tree refuses one.
			if len(fields) != 3 or fields[1] != "blob" or fields[0] == "120000":
				raise ConfigError(f"{sha}: {path} is not a committed regular file")
			return tomllib.loads(repo.git(root, "cat-file", "blob", fields[2])), "blob:" + fields[2]
		except (EnvError, tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
			raise ConfigError(f"{sha}: {path}: {e}") from e
	if not name.startswith(config.ORG_PROFILE_PREFIXES):
		raise ConfigError(f"profile {name!r} is not a built-in, a flake URL or ./<dir>")
	try:
		lock = flakelock.parse(repo.git(root, "show", f"{sha}:./flake.lock"), f"{sha}:flake.lock")
		pin = flakelock.locked_pin(lock, flakelock.PROFILE_INPUT)
	except EnvError as e:
		raise ConfigError(f"{sha}: {e}") from e
	key = "nar:" + pin.nar_hash
	if cache is not None and key in cache:
		return cache[key], key
	tree = pins.pin_path(flakelock.PROFILE_INPUT, root / "flake.lock", lock=lock)
	try:
		doc = config.read_profile_dir(tree, name)
	except ConfigError as e:
		raise ConfigError(f"{sha}: {e}") from e
	if cache is not None:
		cache[key] = doc
	return doc, key


def _profile_at(
	root: Path, sha: str, doc: dict, profile_dir: Path | None, cache: dict[str, dict] | None = None
) -> tuple[dict | None, str]:
	"""The org profile commit ``sha``'s table (in ``doc``) names, as that commit had it
	(``_committed_profile``), not today's: a profile edit or bump that turns a module off
	changes nothing in ``pyproject.toml``, and the module was on all the same.

	With ``--profile-path``, a state whose committed profile can't be read is read from that
	checkout instead, as before a profile author's first lock."""
	name = (pyproject.tool_frappe_nix(doc) or {}).get("profile", "minimal")
	name = name if isinstance(name, str) else "minimal"
	try:
		return _committed_profile(root, sha, name, cache)
	except (ConfigError, EnvError):
		if profile_dir is None:
			raise
		return config.read_profile_dir(profile_dir, name), f"path:{profile_dir}"


# What only a repository set up for GitHub holds: its .github/ directory, or a file only a
# GitHub-only module renders (releases' release-please files; dependabot's file is in .github/).
GITHUB_MARKS = (".github", "release-please-config.json", ".release-please-manifest.json")


def _has_github_dir(root: Path, sha: str) -> bool:
	"""Whether commit ``sha`` was set up for GitHub: it has a ``.github/`` directory, or a file
	only a GitHub-only module renders (``GITHUB_MARKS``), so an app on a profile that renders
	no ``.github/`` (``releases`` on, ``ci`` off) still counts."""
	try:
		return bool(repo.git(root, "ls-tree", sha, "--", *GITHUB_MARKS).strip())
	except EnvError:
		return False


def _committed_doc(root: Path, sha: str) -> dict | None:
	"""Commit ``sha``'s ``pyproject.toml``, parsed; ``None`` when it has none it can parse."""
	try:
		return tomllib.loads(repo.git(root, "show", f"{sha}:./pyproject.toml"))
	except (EnvError, tomllib.TOMLDecodeError):
		return None


# How far back ``history`` reads: commits that changed pyproject.toml, flake.lock or an
# in-repo profile, newest first.
HISTORY_DEPTH = 300


def history(root: Path, profile_dir: Path | None = None) -> context.History:
	"""The modules and configuration of every state the app has committed since it opted in,
	newest first (``HEAD``'s included, each distinct state once). A state is a
	``[tool.frappe-nix]`` table with the org profile committed beside it: an in-repo
	profile's ``profile.toml`` at that commit, a flake URL's tree as that commit's
	``flake.lock`` locks it. So the walk visits the commits that changed ``pyproject.toml``,
	``flake.lock`` or an in-repo profile one of those tables names.

	A module that is off now but on in any of them was on once, so sync may have written its
	files and keys: they are retracted (§3.3 step 6) whichever commit turned it off, in the
	app's table or in its profile. ``HEAD`` alone would miss a module turned off in a commit
	made before syncing, which is what ``--check`` sees on a pull request (and then the
	leftovers would stay for good). The walk stops at the newest commit without the table:
	the app's settings before it opted in are its own (opting in with ``minimal`` removes
	nothing).

	Where the repository is hosted is not committed: ``origin`` is today's. When it is off
	GitHub and no ``repo`` names the host, each state is also read as hosted on GitHub when
	``HEAD`` or its commit has a ``.github/`` directory (a repository set up for GitHub), so
	what a GitHub-only module left before a move is retracted.

	A shallow clone whose walk reaches its boundary with the table still there is
	``truncated``, and a state whose locked profile can't be fetched makes the history
	``unknown``: a module found on in what it has was on, and a question it can't answer
	fails (``context.ever``, exit 3), so the verdict never depends on the clone's depth or
	on what happens to be cached."""
	out = context.History()
	try:
		edits = repo.git(root, "log", f"-n{HISTORY_DEPTH}", "--format=%H", "--", "pyproject.toml").split()
	except EnvError:
		return out
	docs: dict[str, dict | None] = {}
	paths = ["pyproject.toml", "flake.lock"]
	for sha in edits:
		docs[sha] = doc = _committed_doc(root, sha)
		table = pyproject.tool_frappe_nix(doc) if doc is not None else None
		if doc is not None and table is None:
			break
		directory = _in_repo_dir(str((table or {}).get("profile", "")))
		if directory is not None and directory not in paths:
			paths.append(directory)
	try:
		shas = repo.git(root, "log", f"-n{HISTORY_DEPTH}", "--format=%H", "--", *paths).split()
	except EnvError:
		return out
	# Each distinct state once: whether origin puts it off GitHub, and those also read as on it.
	elsewhere: dict[tuple[str, str], bool] = {}
	hosted: set[tuple[str, str]] = set()
	profiles: dict[str, dict] = {}
	github_dir: bool | None = None
	stopped = len(shas) >= HISTORY_DEPTH
	for sha in shas:
		doc = docs[sha] if sha in docs else _committed_doc(root, sha)
		if doc is None:
			continue
		table = pyproject.tool_frappe_nix(doc)
		if table is None:
			stopped = True
			break
		try:
			profile_doc, key = _profile_at(root, sha, doc, profile_dir, profiles)
		except ConfigError:
			continue  # no profile there to read (an in-repo one not added yet, no lock yet)
		except EnvError as e:
			out.unknown = out.unknown or (
				"retracting what a module that is off now left behind needs the org profile"
				f" commit {sha[:12]} locked, and it could not be read: {e}"
			)
			continue
		state = (json.dumps(table, sort_keys=True, default=str), key)
		if state not in elsewhere:
			try:
				resolved = config.resolve_doc(doc, root=root, profile_doc=profile_doc)
			except Exception:
				continue  # a state that no longer resolves (an old schema) tells nothing
			out.append(context.ns({"modules": resolved.modules, "cfg": resolved.cfg}))
			elsewhere[state] = (
				resolved.repo_host not in (None, "github.com") and "repo" not in resolved.sources
			)
		if not elsewhere[state] or state in hosted:
			continue
		if github_dir is None:
			github_dir = _has_github_dir(root, "HEAD")
		if not (github_dir or _has_github_dir(root, sha)):
			continue
		hosted.add(state)
		try:
			on_github = config.resolve_doc(doc, root=root, profile_doc=profile_doc, on_github=True)
		except Exception:
			continue
		out.append(context.ns({"modules": on_github.modules, "cfg": on_github.cfg}))
	if shas and not stopped:
		try:
			out.truncated = repo.git(root, "rev-parse", "--is-shallow-repository").strip() == "true"
		except EnvError:
			out.truncated = True
	return out


def dependabot_ignore_notices(app: context.App, ctx: context.NS) -> list[str]:
	"""§2.17: an app's ``"npm:/<dir>"`` ignore key renders nothing when no managed npm entry has
	that directory. The schema pins every other directory; this catches a typo of one."""
	table = app.pyproject.get("tool", {}).get("frappe-nix", {}).get("dependabot", {})
	keys = table.get("ignore", {}) if isinstance(table, dict) else {}
	if not ctx.modules.get("dependabot") or not ctx.cfg["dependabot"]["ecosystems"].get("npm"):
		return []
	dirs = {f"/{d}" for d in ctx.discover["nested_frontends"]}
	if ctx.package_json_live:
		dirs.add("/")
	if ctx.discover["docs_site"] and ctx.modules.get("docs-site"):
		dirs.add("/docs-site")
	return [
		f"dependabot.ignore {key!r} matches no managed npm entry, so it renders nothing"
		for key in keys
		if key.startswith("npm:") and key[len("npm:") :] not in dirs
	]


def check_preset(app: context.App, cfg: dict, modules: dict) -> None:
	"""``typescript.preset = "inline"`` has no Frappe declarations, which check-js,
	audit-consumer and the gen-registry freshness step need (§2.9)."""
	ts = cfg.get("typescript", {})
	if not modules.get("typescript") or ts.get("preset") != "inline":
		return
	for key in ("check-js", "audit-consumer"):
		if ts.get(key):
			raise ConfigError(
				f'typescript.{key} needs the Frappe declarations of the frappe-types preset: set typescript.preset = "frappe-types" or turn {key} off'
			)
	if "types/doctypes.d.ts" in app.tracked:
		raise ConfigError(
			'types/doctypes.d.ts is checked with frappe-types gen-registry, which needs typescript.preset = "frappe-types"'
		)


# --- the app's files -------------------------------------------------------------


def effective_version(root: Path, app: str, package: dict | None) -> str:
	"""The version sync writes wherever it writes one: ``__version__``, else the release-please
	manifest's, else package.json's, else 0.1.0. Each later source only fills a gap, so a
	first sync leaves the three agreeing (C5) whichever of them the app already had."""
	have = context.app_version(root, app)
	if have:
		return have
	try:
		manifest_doc = json.loads(read(root, ".release-please-manifest.json") or "null")
	except json.JSONDecodeError:
		manifest_doc = None
	if isinstance(manifest_doc, dict) and isinstance(manifest_doc.get("."), str) and manifest_doc["."]:
		return manifest_doc["."]
	version = (package or {}).get("version")
	if isinstance(version, str) and version:
		return version
	return DEFAULT_VERSION


def blame_problems(root: Path, text: str) -> list[str]:
	"""``.git-blame-ignore-revs`` rules (§2.20); reachability only when the history is all there."""
	out = []
	shas = []
	for number, line in enumerate(text.splitlines(), 1):
		if not line.strip() or line.startswith("#"):
			continue
		if not BLAME_LINE.match(line):
			out.append(f"line {number} is not `<40-hex sha>  # <subject>`: {line}")
		else:
			shas.append(line[:40])
	try:
		shallow = repo.git(root, "rev-parse", "--is-shallow-repository").strip() == "true"
	except EnvError:
		shallow = True
	if not shallow:
		for sha in shas:
			try:
				repo.git(root, "merge-base", "--is-ancestor", sha, "HEAD")
			except EnvError:
				out.append(f"{sha} is not reachable from HEAD")
	return out


def _spa_config(ctx: context.NS, path: str, current: str | None) -> bool:
	"""``path`` is a tsconfig sync manages, but what is there is a Vite app's own config."""
	if current is None or not ctx.discover.vite:
		return False
	if not re.fullmatch(r"tsconfig[^/]*\.json", path):
		return False
	return rendering.MARKER not in current.split("\n", 1)[0]


def _spa_problem(path: str) -> str:
	return (
		f"{path} is the app's own TypeScript config (it has no frappe-nix:managed header) and"
		" the app has a Vite config: declare it in [[tool.frappe-nix.typescript.spa]]"
		f' (tsconfig = "{path}"), or delete it to let sync manage {path}'
	)


def _js_oxc(ctx: context.NS) -> bool:
	return bool(ctx.modules.get("js")) and ctx.cfg.get("js", {}).get("tool", "oxc") == "oxc"


def legacy_app_files(path: str, current: str, app: str) -> list[str]:
	"""What ``templates/app`` renders for ``path`` (``flake.nix``, ``.envrc``), now and in each
	earlier version, with the site, Frappe version and branch the current file names: the files
	``frappe-init --app`` wrote."""
	template = APP_TEMPLATE.get(path)
	if template is None:
		return []
	site = re.search(r'\b(?:defaultSite|siteName)\s*=\s*"([^"]*)"', current)
	version = re.search(r'frappeVersion\s*=\s*"([^"]*)"', current)
	branch = re.search(r'"github:frappe/frappe/([^"]*)"', current)
	return [
		data_path(t)
		.read_text()
		.replace("@APP_NAME@", app)
		.replace("@SITE_NAME@", site[1] if site else "")
		.replace("@FRAPPE_VERSION@", version[1] if version else "")
		.replace("@FRAPPE_BRANCH@", branch[1] if branch else "")
		for t in (template, *APP_TEMPLATE_BEFORE.get(path, ()))
	]


# --- whole-repo checks -------------------------------------------------------------


def locked_frappe_nix(root: Path) -> dict:
	"""The ``flake.lock`` frappe-nix node's ``locked`` (``rev``, ``owner``, ``repo``), or ``{}``."""
	lock = root / "flake.lock"
	if not lock.is_file():
		return {}
	try:
		found = flakelock.node_at(flakelock.load(lock), ["frappe-nix"])
	except EnvError:
		return {}
	locked = found[1].get("locked") if found else None
	return dict(locked) if isinstance(locked, dict) else {}


def check_excludes(app: context.App, cfg: dict) -> None:
	"""``typescript.exclude`` is for non-source paths only (§2.1): sources go in unchecked-js."""
	for glob in cfg.get("typescript", {}).get("exclude", []):
		hit = [
			p
			for p in app.tracked
			if p.startswith(f"{app.name}/") and re.search(r"\.(js|ts|vue)$", p) and globs.match(glob, p)
		]
		if hit:
			raise ConfigError(
				f"[tool.frappe-nix.typescript].exclude {glob!r} matches source file {hit[0]}: list it in"
				" [[tool.frappe-nix.unchecked-js]] or declare an SPA instead"
			)


def flake_input_specs(text: str) -> dict[str, str | None]:
	"""Each input a rendered ``flake.nix`` declares (top level of ``inputs = { … };``), with
	its ``url`` or ``follows:<path>`` normalised by ``input_spec``; ``None`` when it shows neither."""
	m = re.search(r"\n  inputs = \{\n(?P<body>.*?)\n  \};\n", text, re.S)
	specs: dict[str, str | None] = {}
	block = None
	for line in m["body"].splitlines() if m else []:
		if (one := _FLAKE_ATTR.match(line)) and not block:
			specs[_input_name(one)] = input_spec(one["attr"], one["value"])
		elif (inline := _FLAKE_INLINE.match(line)) and not block:
			specs.setdefault(_input_name(inline), None)
			for attr in _FLAKE_INLINE_ATTR.finditer(inline["body"]):
				specs[_input_name(inline)] = input_spec(attr["attr"], attr["value"])
		elif (opened := _FLAKE_INPUT.match(line)) and not block:
			block = _input_name(opened)
			specs.setdefault(block, None)
		elif block and re.match(r"^\s{4}\};", line):
			block = None
		elif block and (inner := _FLAKE_INNER.match(line)):
			specs[block] = input_spec(inner["attr"], inner["value"])
	return dict(sorted(specs.items()))


def stale_inputs(lock: dict, wanted: dict[str, str | None], skip: tuple[str, ...] = ()) -> list[str]:
	"""The inputs ``flake.nix`` declares that ``flake.lock`` has no node for, or locked from
	another URL or ``follows`` (a frappe-major bump moves ``frappe`` to ``version-<N+1>``)."""
	root_inputs = lock["nodes"].get(lock["root"], {}).get("inputs", {})
	out = []
	for name, spec in wanted.items():
		if name in skip:
			continue
		if name not in root_inputs:
			out.append(f"{name} (no node)")
			continue
		have = locked_spec(lock, root_inputs[name])
		if spec is not None and have is not None and have != spec:
			out.append(
				f"{name} (locked from {have.removeprefix('follows:')}, flake.nix has {spec.removeprefix('follows:')})"
			)
	return out
