"""The handlers frappe-nix registers (``Product.handlers``): its manifest entries that the core's
own handlers do not serve, each over frappe-nix-tools' Frappe-only code.

- ``tsconfig``: a whole tsconfig, refused (exit 2) over a Vite app's own config (§2.9);
- ``gitignore``, ``init-py``, ``readme``: the legacy ``# >>> frappe-nix >>>`` blocks;
- ``pyproject``, ``package-json``, ``stylelint``: the merged files' key groups;
- ``uv-lock``, ``yarn-lock``: the locks and their floors;
- ``release-please-manifest``, ``semgrep-baseline``: the seeds sync checks.
"""

import contextlib
import json
import os
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from standards_core.common.report import DRIFT, INVALID, ConfigError
from standards_core.scaffold import engine as core_engine
from standards_core.scaffold.engine import Item, Plan
from standards_core.scaffold.handlers import (
	BaseHandler,
	BlocksHandler,
	SeedHandler,
	UvLockHandler,
	WholeHandler,
	item,
)
from standards_core.scaffold.manifest import Entry

from frappe_nix_tools.common import data_path
from frappe_nix_tools.listing import baseline, readme
from frappe_nix_tools.scaffold import blocks, engine, jsonfmt, package_json, tomlmerge


def _invalid(entry: Entry, path: str, current: str | None, problem: str, code: int = INVALID) -> Item:
	return Item(path, entry.strategy, current, current, problem, code, phase=entry.phase, entry=entry)


def _json(text: str | None, path: str) -> Any:
	if text is None:
		return None
	try:
		return json.loads(text)
	except json.JSONDecodeError as e:
		raise ConfigError(f"{path}: {e}") from e


def _package(plan: Plan) -> dict | None:
	try:
		return engine.load_package(plan.root)
	except ConfigError:
		return None  # reported by the package.json entry


def version(plan: Plan) -> str:
	"""The version sync writes wherever it writes one (``engine.effective_version``)."""
	inside = plan.checkout.extra.get("app")
	if inside is not None:  # a bench's version is its in-tree app's
		return engine.effective_version(inside, inside.name, engine.load_package(inside))
	return engine.effective_version(plan.root, plan.checkout.name, _package(plan))


class TsconfigHandler(WholeHandler):
	name = "tsconfig"

	def whole_precheck(self, plan: Plan, entry: Entry, path: str, current: str | None) -> Item | None:
		if engine._spa_config(plan.ctx, path, current):
			return _invalid(entry, path, current, engine._spa_problem(path))
		return None


#: At a bench's root, beside its own list: what the standards' tools leave there.
BENCH_IGNORES = """# The app standards: pinned trees and reports, and tool caches.
/.dev-dist/
.ruff_cache/
"""
#: In a bench's in-tree app: a bench ignores these names in every app, and here they are source.
UNIGNORES = """# The bench ignores these in every app; in this one they are source.
!/{app}/public/*
!/{app}/**/logs/*
!/{app}/**/private/*
!/{app}/**/patches.txt

"""


class GitignoreHandler(BlocksHandler):
	name = "gitignore"

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		body = data_path("templates/gitignore.block").read_text()
		if plan.ctx.kind == "bench":
			body = BENCH_IGNORES
		elif plan.ctx.kind == "bench-app":
			body = UNIGNORES.format(app=plan.ctx.app) + body
		extra = plan.ctx.get("claude_code", {}).get("gitignore", "")
		if extra:
			# The core's claude-code lines, after a blank line, at the end of the block.
			body = body.rstrip("\n") + "\n\n" + extra
		return [item(entry, path, current, blocks.gitignore(current, body, path))]


class InitPyHandler(BlocksHandler):
	name = "init-py"

	def retract(self, plan: Plan, entry: Entry, path: str, current: str) -> Item | None:
		wanted = blocks.init_py_unblocked(current)
		if wanted == current or not core_engine.was_on(plan, entry):
			return None
		return Item(
			path, entry.strategy, current, wanted, "the version block's markers go with releases", DRIFT
		)

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		wanted, offending = blocks.init_py(current, version(plan))
		out = [item(entry, path, current, wanted)]
		if offending:
			out.append(
				_invalid(
					entry,
					path,
					current,
					"only comments may sit outside the version block (marketplace rule); move this code to"
					f" {plan.checkout.name}/api.py: {offending[0].strip()}",
					DRIFT,
				)
			)
		return out


class ReadmeHandler(BlocksHandler):
	name = "readme"

	def retract(self, plan: Plan, entry: Entry, path: str, current: str) -> Item | None:
		if not readme.has_markers(current) or not core_engine.was_on(plan, entry):
			return None
		return Item(
			path, entry.strategy, current, readme.strip(current), "the README blocks go with readme", DRIFT
		)

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		# N5's README blocks (§2.19): a wrong or missing marker is the app's to fix (exit 2).
		try:
			return [item(entry, path, current, readme.render(plan.root, plan.ctx, current, templates, path))]
		except ConfigError as e:
			return [_invalid(entry, path, current, str(e))]


class PyprojectHandler(BaseHandler):
	name = "pyproject"
	strategies = ("toml-merge",)
	merged = True

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		ctx = plan.ctx
		text = current or ""
		doc = tomllib.loads(text)
		if plan.created_config is not None:
			text = tomlmerge.add_tool_frappe_nix(text, plan.created_config)
		merged = tomlmerge.merge(text, ctx)
		plan.notices += merged.warnings
		wanted = merged.text
		same = tomlmerge.managed_view(doc, ctx) == tomlmerge.managed_view(tomllib.loads(wanted), ctx)
		if plan.created_config is not None:
			same = False
		out = [
			item(
				entry,
				path,
				current,
				wanted if not same else current,
				"managed keys differ" if not same else "",
			)
		]
		for code, problem in tomlmerge.problems(doc, ctx):
			out.append(_invalid(entry, path, current, problem, code))
		return out


class PackageJsonHandler(BaseHandler):
	name = "package-json"
	strategies = ("json-merge",)
	merged = True

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		ctx = plan.ctx
		doc = _json(current, path)
		if doc is not None and not isinstance(doc, dict):
			raise ConfigError(f"{path} is not a JSON object")
		if doc is None and not ctx.package_json_live:
			return []
		released = plan.root.parent.parent if ctx.kind == "bench-app" else plan.root
		seed_manifest = engine.read(released, ".release-please-manifest.json") is None
		merged = package_json.merge(doc, ctx, version=version(plan) if seed_manifest else None)
		plan.notices += merged.warnings
		if merged.doc == doc:
			out = [item(entry, path, current, current)]
		else:
			problem = "managed keys differ" if doc is not None else ""
			out = [item(entry, path, current, jsonfmt.stringify(merged.doc), problem)]
		for code, problem in package_json.problems(merged.doc, ctx):
			out.append(_invalid(entry, path, current, problem, code))
		return out


class StylelintHandler(BaseHandler):
	name = "stylelint"
	strategies = ("json-merge",)

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		doc = _json(current, path)
		merged = package_json.stylelint_merge(doc, plan.ctx)
		return [item(entry, path, current, current if merged == doc else jsonfmt.dumps(merged))]

	def absent(self, plan: Plan, entry: Entry, path: str, current: str) -> Item | None:
		"""The last SCSS file gone: delete the config when it is still the one sync created."""
		if _json(current, path) == package_json.stylelint_created(plan.ctx):
			return Item(
				path,
				entry.strategy,
				current,
				None,
				"should not exist (sync wrote it; its condition no longer holds)",
				DRIFT,
				phase=entry.phase,
			)
		return Item(
			path,
			entry.strategy,
			current,
			current,
			"file should not exist, and it is not what sync wrote (no managed header, or edited), so"
			f" sync leaves it: delete {path} if the app no longer needs it",
			DRIFT,
			phase=entry.phase,
		)


def tools_floors(plan: Plan) -> dict[str, str]:
	"""The ``uv`` floors of the tools ``tools/pyproject.toml`` lists (§2.15)."""
	return {pkg: v for pkg, v in plan.ctx.floors.get("uv", {}).items() if pkg in plan.ctx.tools_deps}


class ToolsUvLockHandler(UvLockHandler):
	"""``tools/uv.lock``: the ``uv`` floors of the tools ``tools/pyproject.toml`` lists."""

	name = "tools-uv-lock"

	def __init__(self) -> None:
		super().__init__(packages=lambda ctx: ctx.tools_deps)

	def floors(self, plan: Plan, entry: Entry) -> dict[str, str]:
		return tools_floors(plan)


def _yarn_lock_missing(plan: Plan, lock: str) -> list[str]:
	package = _package(plan)
	local: set[str] = set()
	if isinstance(package, dict) and package.get("workspaces"):
		for p in plan.checkout.tracked:
			if p != "package.json" and p.endswith("/package.json"):
				with contextlib.suppress(ConfigError, json.JSONDecodeError):
					doc = json.loads(engine.read(plan.root, p) or "{}")
					if isinstance(doc, dict) and isinstance(doc.get("name"), str):
						local.add(doc["name"])
	return package_json.yarn_lock_missing(package, lock, local)


def yarn_install() -> list[str]:
	"""Step 9's ``yarn install``. Under ``FRAPPE_NIX_YARN_IGNORE_SCRIPTS=1`` it runs no package's
	lifecycle scripts, as ``deps/node_locks.py`` resolves: the rollout's plan job sets it, since
	the lock is all it keeps and the packages are the app's, not frappe-nix's (spec §5.8)."""
	argv = ["yarn", "install", "--non-interactive"]
	if os.environ.get("FRAPPE_NIX_YARN_IGNORE_SCRIPTS") == "1":
		argv.append("--ignore-scripts")
	return argv


class YarnLockHandler(SeedHandler):
	"""``yarn.lock``, made by ``yarn install``: not due beside a pnpm lock, and drift while it
	does not lock every dependency ``package.json`` names."""

	name = "yarn-lock"

	def render(
		self, plan: Plan, entry: Entry, path: str, current: str | None, templates: Path | None
	) -> list[Item]:
		if "pnpm-lock.yaml" in plan.checkout.tracked:
			# A pnpm app installs with pnpm: a derived yarn.lock is pnpm-to-yarn's.
			return [item(entry, path, current, current if current is not None else None)]
		return super().render(plan, entry, path, current, templates)

	def lock_problem(self, plan: Plan, entry: Entry, path: str) -> str:
		if plan.ctx.options.get("throwaway"):
			# A throwaway's lock is a stand-in no yarn install wrote (profile validate,
			# conformance): only a real install settles what it locks.
			return ""
		current = engine.read(plan.root, path) or ""
		absent = _yarn_lock_missing(plan, current)
		if not absent:
			return ""
		more = f" and {len(absent) - 5} more" if len(absent) > 5 else ""
		return f"does not lock package.json's {', '.join(absent[:5])}{more}"

	def lock_argv(self, plan: Plan, item: Item, touched: Sequence[str]) -> list[str] | None:
		"""Not in a root with a pnpm lock: the shell installs it with pnpm
		(deps/node_modules.py), and a yarn.lock beside it is pnpm-to-yarn's derivation of
		that lock, which sync does not write; a non-frozen yarn install would re-resolve it."""
		if (plan.root / "pnpm-lock.yaml").is_file():
			print(
				"frappe-nix sync: notice: pnpm-lock.yaml is the lock here, so no yarn install writes "
				"yarn.lock (pnpm-to-yarn convert writes a derived one)",
				file=sys.stderr,
			)
			return None
		return yarn_install()


class ReleasePleaseManifestHandler(SeedHandler):
	name = "release-please-manifest"

	def seed(self, plan: Plan, entry: Entry, templates: Path | None) -> str | None:
		return jsonfmt.dumps({".": version(plan)})

	def validate(self, plan: Plan, entry: Entry, path: str, current: str) -> list[Item]:
		doc = _json(current, path)
		if not isinstance(doc, dict) or not isinstance(doc.get("."), str):
			return [Item(path, "seed", current, current, 'must be {".": "<version>"}', INVALID)]
		return []


class SemgrepBaselineHandler(SeedHandler):
	name = "semgrep-baseline"

	def validate(self, plan: Plan, entry: Entry, path: str, current: str) -> list[Item]:
		# N5's marketplace/semgrep-baseline.json (§2.21): its shape here, its counts in L7.
		return [
			Item(path, "seed", current, current, problem, INVALID) for problem in baseline.problems(current)
		]


HANDLERS = MappingProxyType(
	{
		h.name: h
		for h in (
			TsconfigHandler(),
			GitignoreHandler(),
			InitPyHandler(),
			ReadmeHandler(),
			PyprojectHandler(),
			PackageJsonHandler(),
			StylelintHandler(),
			ToolsUvLockHandler(),
			YarnLockHandler(),
			ReleasePleaseManifestHandler(),
			SemgrepBaselineHandler(),
		)
	}
)
