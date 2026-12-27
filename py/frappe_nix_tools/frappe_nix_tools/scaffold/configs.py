"""The JSON tool configs sync renders (spec §2.9, §2.10, §2.16), built as data.

Their templates are one line each (``{{ gen.oxlintrc() | json }}``); the shape lives here
because most of it is computed from the discovered file sets, and the JSON text comes
from ``jsonfmt``, which prints oxfmt's own form. The profile values they read
(``js.*``, ``typescript.*``, ``releases.*``) are the entries' ``uses`` in
``manifest.d/core.json``.
"""

import json
from functools import cache
from typing import Any

from frappe_nix_tools.common import data_path
from frappe_nix_tools.common.report import ConfigError

# The rules an app's [tool.frappe-nix.js.oxlint].overrides may not touch while
# js.locked-rules is on (§2.1).
LOCKED_RULES = (
	"typescript/no-explicit-any",
	"typescript/ban-ts-comment",
	"typescript/consistent-type-imports",
)

# The desk-JS and web-JS globals come from the installed frappe-types'
# lint/{desk,web}-globals.json (context.lint_globals), which leaves out moment: Frappe's
# desk loads it, frappe-types declares no global for it. Without that JSON (a clone
# without node_modules) the committed override's globals are kept, so such a clone reports
# no drift, and the first sync of an app without either renders these.
DESK_EXTRA = ("moment",)
DESK_GLOBALS = ("frappe", "__", "cur_frm", "cur_list", "locals", "$", "jQuery")
WEB_GLOBALS = ("frappe", "__", "$", "jQuery")


def _bare_rule(name: str) -> str:
	"""A rule key without its plugin: oxlint takes ``typescript/x``, ``@typescript-eslint/x``,
	``typescript-eslint/x`` and plain ``x`` as the same rule, so a locked rule is locked in
	every spelling."""
	return str(name).rsplit("/", 1)[-1].strip().lower()


def _unique(items: list[str]) -> list[str]:
	out: list[str] = []
	for item in items:
		if item not in out:
			out.append(item)
	return out


def _js(ctx: Any) -> dict:
	return ctx.cfg.get("js") or {}


def _oxlint(ctx: Any) -> dict:
	return _js(ctx).get("oxlint") or {}


def _base_globals(ctx: Any, kind: str, files: list[str], fallback: tuple[str, ...]) -> dict:
	"""The globals frappe-types declares for ``kind`` JS; without its lint JSON, those of the
	committed override for any of ``files``, else ``fallback``."""
	installed = (ctx.get("lint_globals") or {}).get(kind)
	if installed is not None:
		return dict(installed)
	for override in (ctx.get("committed_oxlintrc") or {}).get("overrides") or []:
		if isinstance(override, dict) and set(override.get("files") or []) & set(files):
			found = override.get("globals")
			if isinstance(found, dict):
				return dict(found)
	return {g: "readonly" for g in fallback}


def oxlintrc(ctx: Any) -> dict:
	app, cfg, d = ctx.app, ctx.cfg, ctx.discover
	ox = _oxlint(ctx)
	locked = bool(_js(ctx).get("locked-rules", True))
	for i, override in enumerate(ox.get("overrides", [])):
		if not locked:
			break
		if "categories" in override:
			raise ConfigError(
				f"[tool.frappe-nix.js.oxlint].overrides[{i}] may not change categories while js.locked-rules is on"
			)
		rules = override.get("rules", {})
		keys = {_bare_rule(k) for k in rules} if isinstance(rules, dict) else set()
		named = [r for r in LOCKED_RULES if _bare_rule(r) in keys]
		if named:
			raise ConfigError(
				f"[tool.frappe-nix.js.oxlint].overrides[{i}] may not change {', '.join(named)} while js.locked-rules is on"
			)
	desk_globals = _base_globals(ctx, "desk", d.desk_js, DESK_GLOBALS)
	desk_globals.update({g: "readonly" for g in DESK_EXTRA})
	for s in ctx.siblings:
		if s.desk_global:
			desk_globals[s.desk_global] = "readonly"
	desk_globals.update(ox.get("globals", {}))
	web_globals = _base_globals(ctx, "web", d.web_js, WEB_GLOBALS)
	web_globals.update(ox.get("globals", {}))
	overrides: list[dict] = [
		{
			"files": ["scripts/**", "marketplace/**", "ci/**", "test/**"],
			"env": {"node": True},
			"rules": {"no-console": "off", "no-await-in-loop": "off", "import/no-unassigned-import": "off"},
		},
		{
			"files": [f"{app}/public/js/*.bundle.ts", f"{app}/public/js/*.bundle.js"],
			"rules": {"import/no-unassigned-import": "off"},
		},
	]
	if ctx.get("vue_typescript5") and d.vite_configs:
		# A Vite config imports scripts/vue-sfc-typescript.mjs for what it does on load.
		overrides.append({"files": list(d.vite_configs), "rules": {"import/no-unassigned-import": "off"}})
	if d.desk_js:
		overrides.append({"files": sorted(d.desk_js), "globals": desk_globals})
	if d.web_js:
		overrides.append({"files": sorted(d.web_js), "globals": web_globals})
	overrides += [dict(o) for o in ox.get("overrides", [])]
	return {
		"$schema": "./node_modules/oxlint/configuration_schema.json",
		"plugins": ["typescript", "unicorn", "oxc", "import"],
		"categories": dict(ox.get("categories") or {}),
		"env": {"builtin": True, "es2024": True, "browser": True},
		"rules": {
			"typescript/no-explicit-any": "error",
			"typescript/ban-ts-comment": "error",
			"typescript/consistent-type-imports": "error",
			"no-console": ["warn", {"allow": ["error", "warn"]}],
			"import/no-cycle": "off",
			"no-underscore-dangle": "off",
			"unicorn/consistent-function-scoping": "off",
			"unicorn/no-array-sort": "off",
		},
		"ignorePatterns": _unique(
			[
				f"{app}/public/dist/**",
				".frappe-nix/**",
				".dev-dist/**",
				# ide.enable links ./.venv to the dev virtualenv, a symlink into the store. oxlint walks
				# it and ignores .gitignore and .git/info/exclude, so only this list keeps it out.
				".venv/**",
				"nix/**",
				"docs-site/**",
				"types/doctypes.d.ts",
				*cfg.get("generated", []),
				*ox.get("ignore", []),
			]
		),
		"overrides": overrides,
	}


def oxfmt_ignores(ctx: Any) -> list[str]:
	"""The ignorePatterns ``.oxfmtrc.jsonc`` adds after its fixed, commented ones."""
	return _unique([*ctx.cfg.get("generated", []), *(_js(ctx).get("oxfmt") or {}).get("ignore", [])])


def _unchecked(ctx: Any) -> list[str]:
	return [u["path"] for u in ctx.cfg.get("unchecked-js", [])]


def tsconfig_solution(ctx: Any) -> dict:
	return {"files": [], "references": [{"path": f"./tsconfig.{p}.json"} for p in ctx.discover.ts_projects]}


def _ts(ctx: Any) -> dict:
	return ctx.cfg.get("typescript") or {}


def preset(ctx: Any) -> str:
	"""``typescript.preset``: ``frappe-types`` (the npm package's presets) or ``inline`` (§2.9)."""
	return _ts(ctx).get("preset", "frappe-types")


@cache
def inline_base() -> dict:
	"""The compiler options ``typescript.preset = "inline"`` renders (a copy of frappe-types')."""
	return json.loads(data_path("tsconfig/base.json").read_text())["compilerOptions"]


def _types(ctx: Any, names: list[str]) -> list[str]:
	"""``types`` without the ``frappe-types/*`` entries when there is no frappe-types preset."""
	if preset(ctx) == "frappe-types":
		return names
	return [n for n in names if not n.startswith("frappe-types/")]


def tsconfig_base(ctx: Any) -> dict:
	ts = _ts(ctx)
	options: dict[str, Any] = {}
	if preset(ctx) == "inline":
		options.update(inline_base())
	if ts.get("strict-extras", True):
		options.update({"noUnusedLocals": True, "noUnusedParameters": True, "noImplicitReturns": True})
	paths = ts.get("paths") or {}
	if paths:
		options["paths"] = dict(paths)
	if preset(ctx) == "inline":
		return {"compilerOptions": options}
	return {"extends": "frappe-types/tsconfig/base.json", "compilerOptions": options}


def tsconfig_browser(ctx: Any) -> dict:
	app, ts = ctx.app, _ts(ctx)
	include = list(ts.get("browser-include", [])) or [
		f"{app}/public/js/**/*.ts",
		f"{app}/public/js/**/*.d.ts",
		"types/**/*.d.ts",
	]
	return {
		"extends": "./tsconfig.base.json",
		"compilerOptions": {
			"composite": True,
			"types": _types(ctx, ["frappe-types/global"]),
			"allowImportingTsExtensions": True,
		},
		"include": include,
		"exclude": _unique(
			[
				"node_modules",
				f"{app}/public/dist",
				*ctx.discover.spa_globs,
				# Not cfg.generated: a generated .ts module the bundles import has to be in this
				# composite project, or tsc --build fails with TS6307. Generated files stay out of
				# the formatters, linters and validate_copyright, not out of the type check.
				*ts.get("exclude", []),
			]
		),
	}


def tsconfig_scripts(ctx: Any) -> dict:
	return {
		"extends": "./tsconfig.base.json",
		"compilerOptions": {"composite": True, "types": ["node"], "allowImportingTsExtensions": True},
		"include": ["scripts/**/*.ts", "marketplace/**/*.ts", "ci/**/*.ts"],
		"exclude": _unique(["node_modules", *_ts(ctx).get("exclude", [])]),
	}


def tsconfig_test(ctx: Any) -> dict:
	app = ctx.app
	return {
		"extends": "./tsconfig.base.json",
		"compilerOptions": {
			"composite": True,
			"types": _types(ctx, ["node", "frappe-types/global"]),
			"allowImportingTsExtensions": True,
		},
		"include": ["test/**/*.ts", f"{app}/public/js/**/*.ts", "scripts/lib/**/*.ts"],
		"exclude": _unique(["node_modules", f"{app}/public/dist", *_ts(ctx).get("exclude", [])]),
	}


def tsconfig_desk(ctx: Any) -> dict:
	app, ts, d = ctx.app, _ts(ctx), ctx.discover
	return {
		"extends": "frappe-types/tsconfig/desk-js.json",
		"compilerOptions": {"composite": True},
		"include": [f"{app}/**/*.js", "types/doctypes.d.ts", f"types/{app}.augment.d.ts"],
		"exclude": _unique(
			[
				"node_modules",
				"**/*.bundle.js",
				"**/public/dist/**",
				f"{app}/www/**",
				"**/web_form/**",
				f"{app}/templates/**",
				*[f"{n}/**" for n in d.nested_frontends],
				*d.spa_globs,
				*ts.get("web-include", []),
				*ctx.cfg.get("generated", []),
				*_unchecked(ctx),
				*ts.get("exclude", []),
			]
		),
	}


def tsconfig_web(ctx: Any) -> dict:
	app, ts, d = ctx.app, _ts(ctx), ctx.discover
	return {
		"extends": "frappe-types/tsconfig/desk-js.json",
		"compilerOptions": {"composite": True, "types": ["frappe-types/web"]},
		"include": _unique(
			[
				f"{app}/www/**/*.js",
				f"{app}/**/web_form/**/*.js",
				f"{app}/templates/**/*.js",
				*ts.get("web-include", []),
				"types/doctypes.d.ts",
				f"types/{app}.augment.d.ts",
			]
		),
		"exclude": _unique(
			[
				"node_modules",
				"**/public/dist/**",
				*d.spa_globs,
				*ctx.cfg.get("generated", []),
				*_unchecked(ctx),
				*ts.get("exclude", []),
			]
		),
	}


TSCONFIGS = {
	"browser": tsconfig_browser,
	"scripts": tsconfig_scripts,
	"test": tsconfig_test,
	"desk": tsconfig_desk,
	"web": tsconfig_web,
}


def release_please_config(ctx: Any) -> dict:
	out: dict[str, Any] = {
		"$schema": "https://raw.githubusercontent.com/googleapis/release-please/main/schemas/config.json",
		"include-v-in-tag": True,
		"include-component-in-tag": False,
		"separate-pull-requests": True,
	}
	releases = ctx.cfg.get("releases") or {}
	out["include-v-in-tag"] = releases.get("tag-prefix", "v") == "v"
	sha = releases.get("bootstrap-sha")
	if sha:
		out["bootstrap-sha"] = sha
	extra: list[dict[str, str]] = [{"type": "generic", "path": f"{ctx.app}/__init__.py"}]
	if ctx.kind == "bench":
		# One version for the bench: its in-tree app's, in the two files that hold it.
		extra = [
			{"type": "generic", "path": f"{ctx.app_root}/{ctx.app}/__init__.py"},
			{"type": "json", "path": f"{ctx.app_root}/package.json", "jsonpath": "$.version"},
		]
	if ctx.modules.get("readme") and releases.get("branching") == "main+tags":
		# The README installation line names the released tag (§2.19).
		extra.append({"type": "generic", "path": "README.md"})
	out["packages"] = {
		".": {
			"release-type": "simple" if ctx.kind == "bench" else "node",
			"package-name": ctx.app_hyphen,
			"changelog-path": "CHANGELOG.md",
			"extra-files": extra,
		}
	}
	return out


class Gen:
	"""The ``gen`` object templates call: ``{{ gen.tsconfig('desk') | jsonc }}``."""

	def __init__(self, ctx: Any) -> None:
		self.ctx = ctx

	def oxlintrc(self) -> dict:
		return oxlintrc(self.ctx)

	def oxfmt_ignores(self) -> list[str]:
		return oxfmt_ignores(self.ctx)

	def tsconfig(self, name: str) -> dict:
		if name == "solution":
			return tsconfig_solution(self.ctx)
		if name == "base":
			return tsconfig_base(self.ctx)
		return TSCONFIGS[name](self.ctx)

	def release_please_config(self) -> dict:
		return release_please_config(self.ctx)
