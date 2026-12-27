"""The template context (spec §2.3) and the app it describes.

Every template, every manifest ``when`` and every entry ``path`` sees the same names:
``app``, ``app_hyphen``, ``dist``, ``repo``, ``title``, ``tagline``, ``frappe``,
``siblings``, ``site``, ``cfg``, ``modules``, ``org``, ``profile``, ``branches``,
``gates``, ``discover``, ``frappe_nix``, ``floors``, ``app_type``, plus ``version`` (the
app's ``__version__``), ``required_apps``, ``first_commit_year``, ``lint_globals`` and
``committed_oxlintrc`` (where the oxlintrc's globals come from), ``options`` (the sync flags
a ``when`` may read, such as ``init_listing``) and the facts the shared files are gated on (``precommit_live``, ``tools_deps``, ``package_json_live``, ``profile_input``).

Nothing here reads the clock: the only date is the year of the first commit (§3.4).
"""

import importlib.util
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from standards_core.scaffold import context as core_context

import frappe_nix_tools
from frappe_nix_tools.common import appgates, known_apps, repo
from frappe_nix_tools.common.config import ORG_PROFILE_PREFIXES, Resolved
from frappe_nix_tools.common.report import ConfigError, EnvError
from frappe_nix_tools.scaffold import discover, hooks, manifest

# A string literal on the __version__ line, in any of the three forms sync reads (§2.13).
VERSION_LINE = re.compile(r"^__version__\s*=\s*(['\"])(?P<v>[^'\"]*)\1", re.M)

# Python per Frappe major: the frappe-nix preset's requiresPython (lib/frappe-presets.json).
PYTHON = {15: "3.12", 16: "3.14", 17: "3.14"}

# The default frappe-nix source when the locked node names none (§2.2 `frappe_nix`).
FRAPPE_NIX_REPO = "Avunu/frappe-nix"
FRAPPE_NIX_OWNER, FRAPPE_NIX_NAME = FRAPPE_NIX_REPO.split("/")
# The branch every frappe-nix release fast-forwards, whatever its major: the default flake URL.
RELEASE_BRANCH = "release"

# The gates of §4, in the order the context lists them (§2.3).
GATES = ("pr-policy", "lint", "typecheck", "test", "marketplace")

# Modules the compat hook runs rules for (§2.14): any of them puts it in the pre-commit config.
COMPAT_MODULES = ("metadata", "releases", "vite-register", "tests", "typescript", "hygiene")

# Directories in an app's checkout that are never its source (the managed .gitignore lists
# them): uv's environments, node packages, the materialized dev bench, the pinned trees, and
# devenv's and direnv's state, which hold a whole virtualenv. A hook that walks the checkout
# itself, rather than taking prek's file list, must not descend into them.
UNMANAGED_DIRS = (".venv", "node_modules", ".frappe-nix", ".dev-dist", ".devenv", ".direnv")


# The core's: one namespace type for frappe-nix-tools' code and the core engine's contexts.
NS = core_context.NS
ns = core_context.ns


def default_frappe_nix_url() -> str:
	return f"github:{FRAPPE_NIX_REPO}/{RELEASE_BRANCH}"


def frappe_nix_url(cfg: dict) -> str:
	"""The URL ``flake.nix`` gives the frappe-nix input: ``dev-shell.frappe-nix-url`` or the release branch."""
	return cfg.get("dev-shell", {}).get("frappe-nix-url") or default_frappe_nix_url()


def python_for(major: int) -> str:
	if major not in PYTHON:
		raise ConfigError(f"frappe-major {major} is not one this frappe-nix knows (one of {sorted(PYTHON)})")
	return PYTHON[major]


def app_version(root: Path, app: str) -> str | None:
	"""``__version__`` from ``<app>/__init__.py``, whatever form it is written in."""
	try:
		text = (root / app / "__init__.py").read_text()
	except FileNotFoundError:
		return None
	m = VERSION_LINE.search(text)
	return m["v"] if m else None


def lint_globals(root: Path) -> dict[str, dict | None]:
	"""The globals frappe-types declares for desk and web JS, from the installed package's
	``lint/{desk,web}-globals.json`` (frappe-types 16.7.1 and later); ``None`` for a file that
	is not installed or does not parse, and the oxlintrc keeps the globals it has."""
	out: dict[str, dict | None] = {}
	for kind in ("desk", "web"):
		path = root / "node_modules" / "frappe-types" / "lint" / f"{kind}-globals.json"
		try:
			found = json.loads(path.read_text()).get("globals")
		except (OSError, ValueError, AttributeError):
			found = None
		out[kind] = dict(found) if isinstance(found, dict) else None
	return out


def committed_oxlintrc(root: Path) -> dict:
	"""The committed ``.oxlintrc.json``, or ``{}``: the globals sync keeps when frappe-types'
	lint JSON is not installed (a clone without ``node_modules``)."""
	try:
		doc = json.loads((root / ".oxlintrc.json").read_text())
	except (OSError, ValueError):
		return {}
	return doc if isinstance(doc, dict) else {}


class ShallowHistory:
	"""``first_commit_year`` in a shallow clone, whose oldest commit is the shallow boundary
	rather than the first one: any use fails (exit 3) instead of rendering a wrong year that
	a full clone would then report as drift. Nothing reads it until a template does."""

	MESSAGE = (
		"first_commit_year needs the full git history, and this clone is shallow:"
		" fetch it with `git fetch --unshallow` (actions/checkout: fetch-depth: 0)"
	)

	def _fail(self, *_args: object) -> Any:
		raise EnvError(self.MESSAGE)

	__eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = _fail
	__hash__ = object.__hash__

	__str__ = __int__ = __index__ = __bool__ = __format__ = _fail

	def __repr__(self) -> str:
		return "ShallowHistory()"


class History(list):
	"""The configurations the app has committed since it opted in, newest first
	(``engine.history``): each ``[tool.frappe-nix]`` table resolved against the org profile
	committed beside it. ``truncated`` when the walk ended at a shallow clone's boundary
	rather than at the commit before the opt-in: older tables are unknown there. ``unknown``
	says why a committed state could not be read (its locked profile could not be fetched):
	what it held is unknown too."""

	truncated = False
	unknown = ""

	MESSAGE = (
		"retracting what a module that is off now left behind needs the history of pyproject.toml"
		" since the app opted in, and this clone is shallow: fetch it with `git fetch --unshallow`"
		" (actions/checkout: fetch-depth: 0)"
	)


def ever(history: Any, on: Any) -> bool:
	"""Whether ``on(table)`` holds for a table of ``history`` (a ``History``).

	Found in the commits a shallow clone has, it holds in a full clone too. Not found there,
	the answer is in commits the clone lacks, so it fails (exit 3) rather than give a verdict
	a full clone of the same commit contradicts; the same for a state whose locked profile
	could not be fetched."""
	if any(on(h) for h in history or []):
		return True
	if getattr(history, "truncated", False):
		raise EnvError(History.MESSAGE)
	if getattr(history, "unknown", ""):
		raise EnvError(history.unknown)
	return False


def first_commit_year(root: Path) -> int | ShallowHistory | None:
	"""The year of the first commit, which never changes (§2.19); ``None`` before one exists."""
	try:
		if repo.git(root, "rev-parse", "--is-shallow-repository").strip() == "true":
			return ShallowHistory()
		out = repo.git(root, "log", "--reverse", "--format=%cs")
	except Exception:
		return None
	first = out.split("\n", 1)[0].strip()
	return int(first[:4]) if first[:4].isdigit() else None


@dataclass
class App:
	"""An app checkout: its root, package name, parsed files and tracked paths."""

	root: Path
	name: str
	pyproject: dict
	hooks: dict
	tracked: list[str]

	@property
	def hyphen(self) -> str:
		return self.name.replace("_", "-")


def siblings(cfg: dict, major: int, required_bare: set[str] | None = None) -> list[dict]:
	"""``cfg["siblings"]`` resolved against the merged known apps (§2.1)."""
	apps = known_apps.merged(cfg.get("known-apps"))
	line = known_apps.frappe_branch(cfg)
	out = []
	for spelling in cfg.get("siblings", []):
		s = known_apps.resolve(spelling, major, apps, line)
		out.append(
			{
				"name": s.name,
				"spelling": s.spelling,
				"input": s.input,
				"flake_url": s.flake_url,
				"repo": s.repo,
				"branch": s.branch,
				"range": s.range,
				"desk_global": s.desk_global,
				"required": s.name in (required_bare or set()),
			}
		)
	return out


def gates(modules: dict, cfg: dict, facts: dict) -> list[str]:
	"""The gates of §4 the app has: the caller jobs and the required check contexts."""
	ci = modules.get("ci", False)
	ts = modules.get("typescript", False) and bool(
		facts["ts_projects"] or cfg.get("typescript", {}).get("spa")
	)
	unit = modules.get("tests", False) and cfg.get("tests", {}).get("js-unit") and facts["unit_tests"]
	on = {
		"pr-policy": ci and modules.get("commits", False),
		"lint": ci,
		"typecheck": ci and bool(ts or unit),
		"test": ci
		and (
			modules.get("tests", False)
			or modules.get("python-types", False)
			or modules.get("nix-lint", False)
			or bool(cfg.get("shell-checks"))
		),
		"marketplace": ci and modules.get("listing", False),
	}
	return [g for g in GATES if on[g]]


def tools_deps(modules: dict, precommit_live: bool) -> list[str]:
	"""``tools/pyproject.toml``'s dependencies: the tools of the enabled modules (§2.15)."""
	deps = {
		"prek": precommit_live,
		"ruff": modules.get("python-lint", False),
		"ty": modules.get("python-types", False),
		"semgrep": modules.get("semgrep", False),
		"zizmor": modules.get("workflow-lint", False),
		"actionlint-py": modules.get("workflow-lint", False),
		"shellcheck-py": modules.get("shell-lint", False),
		"committed": modules.get("commits", False),
	}
	return sorted(name for name, on in deps.items() if on)


def app_globals(app: App, resolved: Any, facts: dict, listing: dict) -> dict[str, Any]:
	"""The context keys only a Frappe app has: standards-core's context (the shared keys) gets
	them through ``hooks.template_globals``, and ``build`` adds them to its own. ``resolved``
	is either resolution's (``common.config.Resolved`` or the core's): both have ``cfg``,
	``modules``, ``profile`` and ``source``."""
	cfg = resolved.cfg
	modules = resolved.modules
	major = int(cfg["frappe-major"])
	required = hooks.required_apps(app.hooks)
	required_bare = {hooks.bare(r) for r in required}
	line = known_apps.frappe_branch(cfg)
	frappe_sib = known_apps.resolve("frappe", major, known_apps.merged(cfg.get("known-apps")), line)
	title = listing.get("title") or app.hooks.get("app_title") or app.name
	tagline = listing.get("tagline") or app.hooks.get("app_description") or ""
	precommit_live = any(
		modules.get(m, False)
		for m in (
			"python-lint",
			"ssort",
			"js",
			"workflow-lint",
			"shell-lint",
			"hygiene",
			"commits",
			"test-utils",
			*COMPAT_MODULES,
		)
	) or (modules.get("stylelint", False) and bool(facts["scss"]))
	return {
		# "app", "bench" (a bench's root) or "bench-app" (its in-tree app), and the tools project
		# from here: the bench has the one, at its root (spec §11).
		"kind": cfg.get("kind", "app"),
		"tools_dir": "../../tools" if cfg.get("kind") == "bench-app" else "tools",
		"app_root": "",
		"app": app.name,
		"app_hyphen": app.hyphen,
		"dist": app.pyproject.get("project", {}).get("name", app.name),
		"title": str(title),
		"tagline": str(tagline),
		"frappe": {
			"major": major,
			"next": major + 1,
			"branch": frappe_sib.branch,
			"preset": line,
			"range": frappe_sib.range,
			"python": python_for(major),
		},
		"siblings": siblings(cfg, major, required_bare),
		"required_apps": required,
		"site": cfg.get("site") or f"{app.hyphen}.localhost",
		# The lock names the manager that installs the app (lib/bench.nix): a pnpm-lock.yaml
		# makes pnpm the one the hooks and scripts.check run through.
		"package_manager": "pnpm" if "pnpm-lock.yaml" in app.tracked else "yarn",
		"listing": listing,
		"app_type": facts["app_type"],
		"version": app_version(app.root, app.name),
		"lint_globals": lint_globals(app.root),
		"committed_oxlintrc": committed_oxlintrc(app.root),
		"precommit_live": precommit_live,
		# Whether this package renders scripts/vite-register.mjs (N2): C8, the build append
		# and retiring a Vite app's update-assets.mjs wait for it.
		"vite_register_shipped": manifest.ships(manifest.VITE_REGISTER),
		# Whether this package has `frappe-nix policy` (N4): the commit-msg hook that runs
		# it is rendered only then, or every commit of a frappe-major app would fail.
		"policy_shipped": importlib.util.find_spec("standards_core.commands.policy") is not None,
		# Whether this package renders the CI callers (N4's release.yml and deps.yml): an
		# app's own release-please and auto-merge workflows are retired only for them.
		"release_workflow_shipped": manifest.ships(".github/workflows/release.yml"),
		"deps_workflow_shipped": manifest.ships(".github/workflows/deps.yml"),
		"tools_deps": tools_deps(modules, precommit_live),
		# Vue single-file components beside the typescript floor (native TypeScript 7, which
		# has no JS API): the typescript5 alias and the scripts that point Vue's compiler
		# and vue-tsc at it (manifest.d/core.json, package_json.dev_floors).
		"vue_typescript5": bool(modules.get("typescript"))
		and facts["vue_sfc"]
		and (bool(facts["ts_projects"]) or bool(cfg.get("typescript", {}).get("spa"))),
		"package_json_live": any(
			modules.get(m, False)
			for m in (
				"metadata",
				"js",
				"stylelint",
				"typescript",
				"tests",
				"python-lint",
				"python-types",
				"vite-register",
			)
		),
	}


def build(
	app: App,
	resolved: Resolved,
	*,
	lock: dict | None = None,
	floors: dict,
	options: dict | None = None,
) -> NS:
	"""The context for ``app`` with its resolved configuration and the frappe-nix ``lock`` node."""
	cfg = resolved.cfg
	modules = resolved.modules
	major = int(cfg["frappe-major"])
	python_for(major)
	facts = discover.facts(app.root, app.name, cfg, app.tracked, modules)
	listing = facts.pop("listing")
	ver = frappe_nix_tools.__version__
	lock = lock or {}
	release = appgates.release_branch(cfg, modules) or None
	source = cfg.get("profile", "minimal")
	return ns(
		{
			"repo": cfg.get("repo") or "",
			"repo_host": resolved.repo_host or "",
			"cfg": cfg,
			"modules": dict(modules),
			"org": dict(cfg.get("org", {})),
			"profile": dict(resolved.profile),
			# The org profile's flake URL when it is one (§8.3): the standards-profile input.
			"profile_input": source if source.startswith(ORG_PROFILE_PREFIXES) else "",
			"branches": {"integration": cfg["integration-branch"], "release": release},
			"gates": gates(modules, cfg, facts),
			"discover": facts,
			"frappe_nix": {
				"rev": lock.get("rev") or "",
				"version": ver,
				"owner": lock.get("owner") or FRAPPE_NIX_OWNER,
				"name": lock.get("repo") or FRAPPE_NIX_NAME,
				"url": frappe_nix_url(cfg),
			},
			"floors": floors,
			"first_commit_year": first_commit_year(app.root),
			"options": options or {},
			"unmanaged_dirs": list(UNMANAGED_DIRS),
			**app_globals(app, resolved, facts, listing),
		}
	)
