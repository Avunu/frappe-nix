"""frappe_nix_tools.product (stage F1): the product builds under standards-core's contract,
and each value it gives the core is the one frappe-nix-tools' own engine uses today.

While both exist, the engine (``common/``, ``scaffold/``, ``commands/``) is what runs, so
a value that differs here would change an app's bytes on the switch. Each later stage that
deletes an engine copy takes its comparisons out of this file.
"""

import unittest
from fnmatch import fnmatchcase

from frappe_nix_tools import __version__, cli
from frappe_nix_tools.commands.repo import rollout
from frappe_nix_tools.common import config, flakelock, pins, pyproject
from frappe_nix_tools.product import PRODUCT
from frappe_nix_tools.scaffold import context, defaults, engine, regions, render
from standards_core.common import config as core_config


class TestProduct(unittest.TestCase):
	def test_builds(self):
		self.assertEqual(PRODUCT._problems(), [])

	def test_identity(self):
		ident = PRODUCT.identity
		self.assertEqual(ident.version, __version__)
		self.assertEqual(ident.docs_url, cli.DOCS)
		self.assertEqual(ident.description, cli.build_parser().description)
		self.assertEqual(ident.opt_in_hint, pyproject.OPT_IN_HINT)
		self.assertEqual(ident.requires_key, "requires-frappe-nix")
		self.assertIn(ident.requires_key, config.PROFILE_ONLY)

	def test_markers(self):
		marks = PRODUCT.markers
		self.assertEqual(marks.managed, render.MARKER)
		self.assertEqual(marks.header, render.BASE)
		self.assertEqual(render.header("toml", True), f"# {marks.header} {marks.header_local}\n")
		self.assertEqual(render.header("jsonc", False), f"// {marks.header} {marks.header_whole}\n")
		for kind in ("begin", "end"):
			self.assertTrue(regions._MARKER.match(f"# {marks.local}-{kind} inputs"))

	def test_engine(self):
		eng = PRODUCT.engine
		self.assertEqual(eng.repo, context.FRAPPE_NIX_REPO)
		self.assertEqual(eng.release_branch, context.RELEASE_BRANCH)
		section, key = eng.url_key.split(".")
		self.assertEqual(context.frappe_nix_url({section: {key: "path:/x"}}), "path:/x")
		self.assertEqual(eng.rollout_workflow, rollout.ROLLOUT_WORKFLOW)
		self.assertEqual(
			eng.install_spec.format(owner="Avunu", repo="frappe-nix", rev="0" * 40),
			"frappe-nix-tools @ git+https://github.com/Avunu/frappe-nix@"
			+ "0" * 40
			+ "#subdirectory=py/frappe_nix_tools",
		)
		caller = "Avunu/frappe-nix/.github/workflows/app-lint.yml@" + "0" * 40 + " # v2.11.1"
		self.assertTrue(defaults._CALLER.search(caller))
		self.assertTrue(fnmatchcase("app-lint", eng.caller_stem))

	def test_pins(self):
		p = PRODUCT.pins
		self.assertEqual(p.dir, pins.PINS_DIR)
		self.assertEqual(dict(p.engine_pinned), flakelock.FRAPPE_NIX_PINS)
		self.assertEqual(p.lock_paths, tuple(x for x in engine.LOCK_PATHS if x != "flake.lock"))
		self.assertEqual(p.managed_inputs(None), engine.MANAGED_INPUTS)

	def test_modules(self):
		mods = PRODUCT.modules
		self.assertEqual(mods.names, config.MODULES)
		self.assertEqual(dict(mods.needs), config.NEEDS)
		self.assertEqual(mods.github_only, config.GITHUB_ONLY)
		self.assertEqual(set(core_config.profile_only(PRODUCT)), set(config.PROFILE_ONLY))
		self.assertEqual(set(core_config.app_only(PRODUCT)), set(config.APP_ONLY))
		self.assertEqual(set(core_config.resolved_from_profile(PRODUCT)), set(config.RESOLVED_FROM_PROFILE))

	def test_hooks_not_moved_yet(self):
		with self.assertRaises(NotImplementedError):
			PRODUCT.hooks.discover(None, {}, {})


if __name__ == "__main__":
	unittest.main()
