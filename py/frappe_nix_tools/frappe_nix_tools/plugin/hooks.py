"""The checkout, context and plan hooks (``Product.hooks``): a Frappe app as the core sees it."""

import dataclasses
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from standards_core.common.config import Resolved
from standards_core.common.report import ConfigError
from standards_core.scaffold.context import NS, Checkout
from standards_core.scaffold.engine import Item, Plan

from frappe_nix_tools.common import appgates, benches, pyproject, repo
from frappe_nix_tools.scaffold import configs, context, discover, engine, hooks


def load_bench(root: Path) -> Checkout:
	"""The bench at ``root``: its name, and its tracked files less its in-tree app's, which are
	that app's own checkout. ``extra["app"]`` is that app's directory."""
	doc = pyproject.load(root / "pyproject.toml")
	name = (pyproject.project_name(doc) or root.name).replace("-", "_").lower()
	inside = benches.app_root(root)
	prefix = f"apps/{inside.name}/"
	tracked = [p for p in repo.ls_files(root) if not p.startswith(prefix)]
	return Checkout(root=root, name=name, config=doc, tracked=tracked, extra={"app": inside})


def load_checkout(root: Path) -> Checkout:
	"""The app at ``root``: its work tree's root, named by ``[project].name`` (which must name a
	package with ``hooks.py``), with the literal values of that ``hooks.py`` as ``extra``.

	A bench's in-tree app comes with the bench's table under its own; a bench is
	``load_bench``'s (spec §11)."""
	root = Path(root).resolve()
	if benches.is_bench(root):
		return load_bench(root)
	name = repo.app_name(root)
	doc = benches.effective(pyproject.load(root / "pyproject.toml"), root)
	values = hooks.read(root / name / "hooks.py")
	return Checkout(root=root, name=name, config=doc, tracked=repo.ls_files(root), extra={"hooks": values})


def app(checkout: Checkout) -> context.App:
	"""frappe-nix-tools' ``App`` for a core checkout: a bench's is its in-tree app, less
	``required_apps``, as the siblings that resolve them are in that app's own table."""
	if "app" in checkout.extra:
		inside = engine.load_app(checkout.extra["app"])
		return dataclasses.replace(
			inside, hooks={k: v for k, v in inside.hooks.items() if k != "required_apps"}
		)
	values = dict(checkout.extra.get("hooks", {}))
	return context.App(checkout.root, checkout.name, checkout.config, values, list(checkout.tracked))


# The facts the core discovers itself, the same way.
CORE_FACTS = ("gitmodules", "github_workflows")


def facts(checkout: Checkout, cfg: Mapping[str, Any], modules: Mapping[str, bool]) -> dict[str, Any]:
	"""``discover.facts`` without the listing, which the context has as ``listing``.

	A bench's are its in-tree app's, with the app's directory as the frontend Dependabot
	watches, and the app's gates and tools (``bench``), which its CI and ``tools/`` hold."""
	if "app" in checkout.extra:
		inside = checkout.extra["app"]
		found = appgates.load(inside)
		path = f"apps/{inside.name}"
		out = facts(load_checkout(inside), found.cfg, found.modules)
		frontends = [f"{path}/{d}" for d in out["nested_frontends"]]
		inner = context.app_globals(engine.load_app(inside), found.resolved, out, {})
		if inner["package_json_live"]:
			frontends.insert(0, path)
		out |= {"nested_frontends": frontends, "docs_site": False}
		test_utils = found.modules["test-utils"] and found.cfg["test-utils"]["hooks"]
		out["bench"] = {
			"app_root": path,
			"gates": found.gates,
			"tools": context.tools_deps(found.modules, True),
			"test_utils": bool(test_utils),
			"remote_hooks": bool(found.modules["hygiene"] or found.modules["ssort"] or test_utils),
		}
		return out
	out = discover.facts(checkout.root, checkout.name, dict(cfg), list(checkout.tracked), dict(modules))
	for key in ("listing", *CORE_FACTS):
		out.pop(key, None)
	return out


def gates(modules: Mapping[str, bool], cfg: Mapping[str, Any], found: Mapping[str, Any]) -> list[str]:
	if "bench" in found:
		# The app's, less its pull request rules: those are the repository's.
		own = [g for g in context.gates(dict(modules), dict(cfg), dict(found)) if g == "pr-policy"]
		return own + [g for g in found["bench"]["gates"] if g != "pr-policy"] if modules.get("ci") else []
	return context.gates(dict(modules), dict(cfg), dict(found))


def release_branch(cfg: Mapping[str, Any], modules: Mapping[str, bool], found: Mapping[str, Any]) -> str:
	"""``version-<major>`` under develop+version, ``release`` under main+release, else none."""
	return appgates.release_branch(cfg, modules)


def check_frappe_version(checkout: Checkout, version: str | None) -> None:
	"""A ``--frappe-version`` the table's ``frappe-major`` contradicts (exit 2): it would be
	shown to the user (frappe-init's plan) and then silently ignored. Not when there is no
	table yet: ``--standards`` creates it with that major."""
	table = pyproject.tool_frappe_nix(checkout.config)
	if table is None or not version:
		return
	major, branch = table.get("frappe-major"), table.get("frappe-branch")
	if version != (branch or f"version-{major}"):
		has = f"frappe-major = {major}" + (f' and frappe-branch = "{branch}"' if branch else "")
		raise ConfigError(
			f"[tool.frappe-nix] has {has}: edit frappe-major there"
			f" instead of passing --frappe-version {version}"
		)


def template_globals(checkout: Checkout, resolved: Resolved, base: NS) -> dict[str, Any]:
	# Every build, phase A's (and so the preflight's) included, reaches this hook with the
	# flags: a --frappe-version the table contradicts is refused here.
	check_frappe_version(checkout, base["options"].get("frappe_version"))
	context.python_for(int(resolved.cfg["frappe-major"]))
	if "app" in checkout.extra:
		out = context.app_globals(app(checkout), resolved, dict(base["discover"]), {})
		live = any(resolved.modules.get(m) for m in ("hygiene", "workflow-lint", "shell-lint", "commits"))
		tools = {*base["discover"]["bench"]["tools"], *context.tools_deps(resolved.modules, live)}
		return out | {
			"app_hyphen": checkout.hyphen,
			"app_root": base["discover"]["bench"]["app_root"],
			"precommit_live": live,
			"tools_deps": sorted(tools),
			# The app's package.json is not at the bench's root.
			"package_json_live": False,
		}
	listing = discover._listing(checkout.root, set(checkout.tracked))
	return context.app_globals(app(checkout), resolved, dict(base["discover"]), listing)


def render_helpers(ctx: NS, current: str | None) -> dict[str, Any]:
	return {"gen": configs.Gen(ctx)}


def url_placeholders(ctx: NS) -> tuple[tuple[str, str], ...]:
	"""An org URL template's ``{app_hyphen}``, ``{app}`` and ``{repo}``, in that order."""
	return (("app_hyphen", ctx["app_hyphen"]), ("app", ctx["app"]), ("repo", ctx.get("repo") or ""))


def preflight(checkout: Checkout, resolved: Resolved) -> None:
	"""The configuration errors no schema catches (exit 2): a ``typescript.exclude`` over
	source, and the inline preset with what needs frappe-types."""
	if "app" in checkout.extra:
		return  # the in-tree app's own checks, when its plan is built
	a = app(checkout)
	engine.check_excludes(a, resolved.cfg)
	engine.check_preset(a, resolved.cfg, resolved.modules)


def notices(plan: Plan) -> list[str]:
	if plan.ctx.kind != "app":
		# The core reads a checkout's past from its own root; a bench's table and lock are its
		# in-tree app's past too. This hook runs before any file is planned.
		from frappe_nix_tools.plugin import bench

		bench.set_history(plan)
	if "app" in plan.checkout.extra:
		return []
	return engine.dependabot_ignore_notices(app(plan.checkout), plan.ctx)


def semantic_compare(ctx: NS) -> bool:
	"""YAML, JSON and TOML compare as data unless oxc formats the app's JS (§2.10, §3.2)."""
	return not (bool(ctx.modules.get("js")) and ctx.cfg.get("js", {}).get("tool", "oxc") == "oxc")


def new_target_table(root: Path, checkout: Checkout, args: Any, profile: str) -> dict[str, Any]:
	"""``[tool.frappe-nix]`` as ``--standards`` creates it: the Frappe major (``--frappe-version``,
	else the existing flake's), the siblings ``required_apps`` and the flake name, the dev site
	(``--site``, else the flake's) and ``build`` for a build script sync cannot see."""
	return engine.new_config(
		root,
		checkout.name,
		dict(checkout.extra.get("hooks", {})),
		getattr(args, "frappe_version", None),
		engine.load_package(root),
		list(checkout.tracked),
		profile=profile,
		site=getattr(args, "site", None),
	)


def checks(plan: Plan) -> list[Item]:
	return []


_SITE = re.compile(r'\b(?:defaultSite|siteName)\s*=\s*"([^"]*)"')


def legacy(path: str):
	"""``first_opt_in``'s ``legacy``: what ``frappe-init --app`` wrote for ``path``."""

	def files(current: str, checkout: Checkout) -> list[str]:
		return engine.legacy_app_files(path, current, checkout.name)

	return files
