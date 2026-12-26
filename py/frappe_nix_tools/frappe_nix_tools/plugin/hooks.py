"""The checkout, context and plan hooks (``Product.hooks``): a Frappe app as the core sees it."""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from standards_core.common.config import Resolved
from standards_core.common.report import ConfigError
from standards_core.scaffold.context import NS, Checkout
from standards_core.scaffold.engine import Item, Plan

from frappe_nix_tools.common import pyproject, repo
from frappe_nix_tools.scaffold import configs, context, discover, engine, hooks


def load_checkout(root: Path) -> Checkout:
	"""The app at ``root``: its work tree's root, named by ``[project].name`` (which must name a
	package with ``hooks.py``), with the literal values of that ``hooks.py`` as ``extra``."""
	root = Path(root).resolve()
	name = repo.app_name(root)
	doc = pyproject.load(root / "pyproject.toml")
	values = hooks.read(root / name / "hooks.py")
	return Checkout(root=root, name=name, config=doc, tracked=repo.ls_files(root), extra={"hooks": values})


def app(checkout: Checkout) -> context.App:
	"""frappe-nix-tools' ``App`` for a core checkout."""
	values = dict(checkout.extra.get("hooks", {}))
	return context.App(checkout.root, checkout.name, checkout.config, values, list(checkout.tracked))


# The facts the core discovers itself, the same way.
CORE_FACTS = ("gitmodules", "github_workflows")


def facts(checkout: Checkout, cfg: Mapping[str, Any], modules: Mapping[str, bool]) -> dict[str, Any]:
	"""``discover.facts`` without the listing, which the context has as ``listing``."""
	out = discover.facts(checkout.root, checkout.name, dict(cfg), list(checkout.tracked), dict(modules))
	for key in ("listing", *CORE_FACTS):
		out.pop(key, None)
	return out


def gates(modules: Mapping[str, bool], cfg: Mapping[str, Any], found: Mapping[str, Any]) -> list[str]:
	return context.gates(dict(modules), dict(cfg), dict(found))


def release_branch(cfg: Mapping[str, Any], modules: Mapping[str, bool], found: Mapping[str, Any]) -> str:
	"""``version-<major>`` under develop+version, else none."""
	if modules.get("releases") and cfg["releases"]["branching"] == "develop+version":
		return f"version-{int(cfg['frappe-major'])}"
	return ""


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
	a = app(checkout)
	engine.check_excludes(a, resolved.cfg)
	engine.check_preset(a, resolved.cfg, resolved.modules)


def notices(plan: Plan) -> list[str]:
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
