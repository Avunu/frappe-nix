"""A bench repository on the standards: one table at its root, one app in its tree (spec §11).

A bench opts in with ``[tool.frappe-nix]`` and ``kind = "bench"`` in the ``pyproject.toml`` at its
root. Its *in-tree app* is the directory ``apps/<app>`` the bench itself tracks (no submodule)
whose ``pyproject.toml`` has a ``[tool.frappe-nix]`` table of its own; there is exactly one.

The bench's table is the app's too: ``inherit`` puts the app's table on top of it. The keys of
``FIXED`` say what the repository is, so the app may not give another value. Both resolve with an
overlay above the org profile (``overlay``): the defaults below, which turn off what only a
published app has, then the profile's own ``[bench]`` table.

``inherit`` is idempotent: a table that already holds the bench's keys resolves to itself.
"""

import copy
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from frappe_nix_tools.common import pyproject, repo, schema
from frappe_nix_tools.common.report import ConfigError, EnvError

BENCH = "bench"
#: The kind an in-tree app's table resolves with; ``inherit`` sets it, nobody writes it.
IN_TREE = "bench-app"

#: The bench's keys an in-tree app has and may not change.
FIXED = ("schema", "profile", "frappe-major", "frappe-branch", "repo", "integration-branch")
#: The bench's keys that say nothing about its app.
OWN = ("kind", "site")

#: What a bench has under any profile: no Marketplace, README, icon, screenshot, demo or docs
#: modules (it is deployed, not published), and a release branch production follows.
DEFAULTS: dict[str, Any] = {
	**{m: {"enable": False} for m in ("listing", "readme", "icons", "screenshots", "demo")},
	"docs-site": {"enable": False},
	"pilot-assets": {"enable": False},
	"releases": {"branching": "main+release"},
	# The pins are submodules and the workspace's uv.lock, which `bench update` moves together:
	# Dependabot would move one without the other.
	"dependabot": {"ecosystems": {"nix": False, "gitsubmodule": False}},
	"ci": {"nightly": False, "schedules": {"deps-relock": ""}},
}

#: The modules whose files are the repository's, so off in the in-tree app, and the ones whose
#: files are the app's, so off at the bench's root. The rest are on in both.
REPO_MODULES = ("workflow-lint", "dependabot", "repo-policy", "claude-code", "ports")
APP_MODULES = (
	*("editorconfig", "metadata", "python-lint", "ssort", "python-types", "js", "typescript", "stylelint"),
	*("tests", "semgrep", "nix-lint", "vite-register", "pilot-assets", "listing", "readme", "icons"),
	*("screenshots", "demo", "test-utils", "docs-site"),
)


def _table(root: Path) -> dict | None:
	"""``[tool.frappe-nix]`` of ``root``'s ``pyproject.toml``; ``None`` when there is none to read."""
	try:
		return pyproject.tool_frappe_nix(tomllib.loads((root / "pyproject.toml").read_text()))
	except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, ConfigError):
		return None


def is_bench(root: Path) -> bool:
	return (_table(root) or {}).get("kind") == BENCH


def owner(root: Path) -> Path | None:
	"""The bench whose in-tree app is at ``root``, or ``None``. A submodule (its own ``.git``) is
	never one: it is another repository."""
	root = Path(root).resolve()
	if root.parent.name != "apps" or (root / ".git").exists():
		return None
	bench = root.parent.parent
	return bench if is_bench(bench) else None


def at(start: Path) -> Path | None:
	"""The bench ``start`` is the root of, or in the in-tree app of (any directory below it)."""
	start = Path(start).resolve()
	if is_bench(start):
		return start
	for directory in (start, *start.parents):
		if bench := owner(directory):
			return bench
		if (directory / ".git").exists():
			break
	return None


def in_tree(bench: Path) -> list[str]:
	"""The apps ``apps/<app>`` the bench tracks as source, sorted: not its submodules."""
	out = repo.git(bench, "ls-files", "-z", "--stage", "--", "apps/")
	names = set()
	for line in out.split("\0"):
		meta, _, path = line.partition("\t")
		if path and not meta.startswith("160000 ") and path.count("/") >= 2:
			names.add(path.split("/", 2)[1])
	return sorted(names)


def app_root(bench: Path) -> Path:
	"""The bench's in-tree app on the standards. None, or more than one, is exit 2."""
	names = in_tree(bench)
	found = [n for n in names if _table(bench / "apps" / n) is not None]
	if len(found) == 1:
		return Path(bench) / "apps" / found[0]
	if not found:
		has = f" (apps/{', apps/'.join(names)} has no table)" if names else ""
		raise ConfigError(
			'kind = "bench" needs one app in the bench\'s own tree, apps/<app> (tracked source, not a'
			f" submodule), whose pyproject.toml has a [tool.frappe-nix] table{has}"
		)
	raise ConfigError(
		f"a bench has one in-tree app on the standards, and this one has {len(found)}:"
		f" apps/{', apps/'.join(found)}. Its CI checks and its version are that app's"
	)


# --- configuration ---------------------------------------------------------------------------


def _over(base: Any, over: Any) -> Any:
	"""``over`` on ``base``: tables key by key, everything else replaced whole (spec §8.4)."""
	if isinstance(base, dict) and isinstance(over, dict):
		return {**base, **{k: _over(base.get(k), v) for k, v in over.items()}}
	return copy.deepcopy(over)


def overlay(profile_bench: dict | None) -> dict:
	"""The layer between the org profile and the table: ``DEFAULTS``, then the profile's ``[bench]``."""
	if profile_bench:
		errors = schema.Validator("profile.schema.json", "profile [bench]", app_only_allowed=False).errors(
			{"schema": 1, "name": "bench", **profile_bench}
		)
		if errors:
			raise ConfigError("invalid profile:\n  " + "\n  ".join(errors))
	return _over(DEFAULTS, profile_bench or {})


def apply_overlay(cfg: dict, over: dict, table: dict) -> None:
	"""Set ``over``'s values in the merged ``cfg``, except the ones ``table`` sets itself."""
	for key, value in over.items():
		own = table.get(key)
		if isinstance(value, dict):
			apply_overlay(cfg.setdefault(key, {}), value, own if isinstance(own, dict) else {})
		elif key not in table:
			cfg[key] = copy.deepcopy(value)


def scope(cfg: dict) -> None:
	"""Turn off, in a resolved ``cfg``, the modules that are the other checkout's of a bench."""
	off = {BENCH: APP_MODULES, IN_TREE: (*REPO_MODULES, "pilot-assets", "docs-site")}
	for module in off.get(cfg.get("kind", ""), ()):
		cfg.setdefault(module, {})["enable"] = False


def tests_site(bench_doc: dict, bench: Path) -> str:
	"""The site the app's tests run on: the table's ``site``, else ``<bench>-test.localhost``.
	Never the bench's own site: frappe-test drops the database of the one it tests on."""
	table = pyproject.tool_frappe_nix(bench_doc) or {}
	name = pyproject.project_name(bench_doc) or Path(bench).name
	return table.get("site") or f"{name.replace('_', '-').lower()}-test.localhost"


def inherit(doc: dict, bench: Path, bench_doc: dict | None = None) -> dict:
	"""``doc`` (an in-tree app's ``pyproject.toml``) with the table it resolves with: the bench's,
	then its own. ``doc`` without a table is returned as it is (not opted in)."""
	table = pyproject.tool_frappe_nix(doc)
	if table is None:
		return doc
	bench_doc = bench_doc if bench_doc is not None else pyproject.load(bench / "pyproject.toml")
	theirs = pyproject.tool_frappe_nix(bench_doc) or {}
	errors = [
		f"{key} is the bench's: remove it (the bench has {theirs.get(key, 'none')!r}, this table {table[key]!r})"
		for key in FIXED
		if key in table and table[key] != theirs.get(key, table[key] if key == "schema" else None)
	]
	if table.get("kind", IN_TREE) != IN_TREE:
		errors.append(f"kind = {table['kind']!r} in an app inside a bench")
	if errors:
		raise ConfigError("[tool.frappe-nix] of the bench's in-tree app: " + "; ".join(errors))
	base = {k: v for k, v in theirs.items() if k not in OWN}
	merged = {"site": tests_site(bench_doc, bench), **_over(base, table), "kind": IN_TREE}
	out = copy.deepcopy(doc)
	out["tool"]["frappe-nix"] = merged
	return out


def effective(doc: dict, root: Path) -> dict:
	"""``doc`` as the app at ``root`` resolves it: ``inherit``'s in a bench, itself anywhere else."""
	bench = owner(root)
	return inherit(doc, bench) if bench is not None else doc


# --- pins ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Submodule:
	"""An app the bench pins as a submodule: the commit of its gitlink, and where it comes from."""

	name: str
	path: str
	url: str
	branch: str
	rev: str


def submodules(bench: Path) -> dict[str, Submodule]:
	"""The submodules under ``apps/``, by app name: a bench's pins, as ``flake.lock`` is an app's."""
	if not (Path(bench) / ".gitmodules").is_file():
		return {}
	try:
		text = repo.git(bench, "config", "-z", "--file", ".gitmodules", "--get-regexp", r"^submodule\.")
	except EnvError:
		return {}
	raw: dict[str, dict[str, str]] = {}
	for item in text.split("\0"):
		key, sep, value = item.partition("\n")
		if sep:
			name, _, field = key.removeprefix("submodule.").rpartition(".")
			raw.setdefault(name, {})[field] = value
	revs = {}
	for line in repo.git(bench, "ls-files", "-z", "--stage", "--", "apps/").split("\0"):
		meta, _, path = line.partition("\t")
		if meta.startswith("160000 "):
			revs[path] = meta.split()[1]
	out = {}
	for fields in raw.values():
		path = fields.get("path", "")
		if path in revs and path.startswith("apps/"):
			name = path.removeprefix("apps/")
			out[name] = Submodule(name, path, fields.get("url", ""), fields.get("branch", ""), revs[path])
	return out


def pinned(bench: Path, name: str) -> Submodule:
	found = submodules(bench).get(name)
	if found is None:
		raise ConfigError(f"the bench has no submodule apps/{name}")
	return found


def checkout_submodule(bench: Path, name: str) -> Path:
	"""``apps/<name>`` with its files: the submodule is checked out, shallowly, when it is empty."""
	sub = pinned(bench, name)
	path = Path(bench) / sub.path
	if not path.is_dir() or not any(path.iterdir()):
		repo.git(bench, "submodule", "update", "--init", "--depth", "1", "--", sub.path)
	return path
