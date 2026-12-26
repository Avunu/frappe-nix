"""frappe_nix_tools.product (stages F1, F2): the product builds under standards-core's contract,
and each value it gives the core is the one frappe-nix-tools' own engine uses today.

While both exist, the engine (``common/``, ``scaffold/``, ``commands/``) is what runs, so
a value that differs here would change an app's bytes on the switch. Each later stage that
deletes an engine copy takes its comparisons out of this file.
"""

import json
import re
import unittest
from fnmatch import fnmatchcase

from frappe_nix_tools import __version__, cli
from frappe_nix_tools.common import config, data_path, flakelock, pins, pyproject
from frappe_nix_tools.common.report import ConfigError
from frappe_nix_tools.product import PRODUCT
from frappe_nix_tools.scaffold import context, fixtures, render
from standards_core.common import config as core_config
from standards_core.common import schema as core_schema


class TestProduct(unittest.TestCase):
	def test_builds(self):
		self.assertEqual(PRODUCT._problems(), [])

	def test_identity(self):
		ident = PRODUCT.identity
		self.assertEqual(ident.version, __version__)
		self.assertEqual(ident.docs_url, "https://github.com/Avunu/frappe-nix/tree/main/docs/app-standards")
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
		# The local-region marker the deleted scaffold/regions.py matched.
		marker = re.compile(r"^[ \t]*# frappe-nix:local-(?P<kind>begin|end) (?P<name>[A-Za-z0-9_-]+)[ \t]*$")
		for kind in ("begin", "end"):
			self.assertTrue(marker.match(f"# {marks.local}-{kind} inputs"))

	def test_engine(self):
		eng = PRODUCT.engine
		self.assertEqual(eng.repo, context.FRAPPE_NIX_REPO)
		self.assertEqual(eng.release_branch, context.RELEASE_BRANCH)
		section, key = eng.url_key.split(".")
		self.assertEqual(context.frappe_nix_url({section: {key: "path:/x"}}), "path:/x")
		self.assertEqual(eng.rollout_workflow, ".github/workflows/rollout.yml")
		self.assertEqual(
			eng.install_spec.format(owner="Avunu", repo="frappe-nix", rev="0" * 40),
			"frappe-nix-tools @ git+https://github.com/Avunu/frappe-nix@"
			+ "0" * 40
			+ "#subdirectory=py/frappe_nix_tools",
		)
		caller = "Avunu/frappe-nix/.github/workflows/app-lint.yml@" + "0" * 40 + " # v2.11.1"
		# The caller line the deleted scaffold/defaults.py read a version from.
		called = re.compile(
			r"/\.github/workflows/app-[A-Za-z0-9_-]+\.ya?ml@[0-9a-f]{40}[ \t]+#[ \t]*v(?P<ver>\S+)"
		)
		self.assertTrue(called.search(caller))
		self.assertTrue(fnmatchcase("app-lint", eng.caller_stem))

	def test_pins(self):
		p = PRODUCT.pins
		self.assertEqual(p.dir, pins.PINS_DIR)
		self.assertEqual(dict(p.engine_pinned), flakelock.FRAPPE_NIX_PINS)
		# The deleted engine's LOCK_PATHS (without flake.lock) and MANAGED_INPUTS.
		self.assertEqual(p.lock_paths, ("tools/uv.lock", "yarn.lock", "nix/uv.lock", "nix/node-locks"))
		self.assertEqual(p.managed_inputs(None), ("frappe-nix", "nixpkgs", "frappe", flakelock.PROFILE_INPUT))

	def test_modules(self):
		mods = PRODUCT.modules
		self.assertEqual(mods.names, config.MODULES)
		self.assertEqual(dict(mods.needs), config.NEEDS)
		self.assertEqual(mods.github_only, config.GITHUB_ONLY)
		self.assertEqual(set(core_config.profile_only(PRODUCT)), set(config.PROFILE_ONLY))
		self.assertEqual(set(core_config.app_only(PRODUCT)), set(config.APP_ONLY))
		self.assertEqual(set(core_config.resolved_from_profile(PRODUCT)), set(config.RESOLVED_FROM_PROFILE))

	def test_schemas_under_the_core_names(self):
		# The core reads app, modules and fleet-entry; frappe-nix ships them by reference.
		app, _ = core_schema.deref(PRODUCT, core_schema.load(PRODUCT, core_schema.APP), core_schema.APP)
		self.assertEqual(
			list(app["properties"]), list(core_schema.load(PRODUCT, config.APP_SCHEMA)["properties"])
		)
		entry = PRODUCT.schemas.fleet_entry
		node, _ = core_schema.deref(PRODUCT, core_schema.load(PRODUCT, entry), entry)
		self.assertEqual(node["required"], ["repo", "app"])
		mods = core_schema.load(PRODUCT, PRODUCT.schemas.modules)["$defs"]
		self.assertEqual(tuple(mods["module-name"]["enum"]), config.MODULES)
		self.assertEqual(tuple(mods["modules"]), config.MODULES)
		self.assertEqual(
			core_schema.defaults(PRODUCT, core_schema.PROFILE),
			core_schema.defaults(PRODUCT, config.PROFILE_SCHEMA),
		)

	def test_builtin_profiles(self):
		self.assertEqual(core_config.builtin_names(PRODUCT), config.builtin_names())
		self.assertEqual(core_config.builtin_name(PRODUCT, "recommended"), config.builtin_name("recommended"))

	def test_fixtures(self):
		self.assertEqual(list(PRODUCT.fixtures), list(fixtures.CONTEXTS))
		for name, (extra, required, files) in fixtures.CONTEXTS.items():
			fixture = PRODUCT.fixtures[name]
			self.assertEqual(fixture.table, extra)
			self.assertEqual({k: v for k, v in fixture.files.items() if k != "ctx_app/hooks.py"}, files)
			self.assertIn(
				f"required_apps = {required!r}".replace("'", '"'), fixture.files["ctx_app/hooks.py"]
			)
		self.assertEqual(PRODUCT.fixtures["pilot-assets"].requires, config.NEEDS["pilot-assets"])

	def test_pin_path_help_is_frappe_nixs(self):
		from standards_core import cli as core_cli

		def pin_help(parser):
			return parser._subparsers._group_actions[0].choices["pin-path"].format_help()

		self.assertEqual(pin_help(core_cli.build_parser(PRODUCT)), pin_help(cli.build_parser()))

	def test_every_entry_has_a_handler(self):
		from standards_core.scaffold import engine as core_engine

		core_engine.check_handlers(PRODUCT)

	def test_gates(self):
		self.assertEqual(PRODUCT.ci.gates, context.GATES)

	def test_labels_are_the_settings_files(self):
		"""``ci.labels`` and repo-settings.json name the same labels, with the same colours."""
		settings = json.loads(data_path("repo-policy/repo-settings.json").read_text())
		self.assertEqual(
			{label["name"]: (label["color"], label["description"]) for label in settings["labels"]},
			{name: (color, text) for name, (color, text, _module) in PRODUCT.ci.labels.items()},
		)

	def test_frappe_major(self):
		scheme = PRODUCT.version_schemes["frappe-major"]
		cfg = {"frappe-major": 16, "releases": {"tag-prefix": "v"}}
		self.assertIsNone(scheme.valid("16.2.3", cfg, {}))
		self.assertEqual(scheme.valid("15.2.3", cfg, {}), "15.2.3 is not on Frappe major 16")
		self.assertEqual(scheme.bump("16.2.3", "minor", cfg, {}), "16.3.0")
		self.assertEqual(scheme.bump("16.2.3", "patch", cfg, {}), "16.2.4")
		with self.assertRaises(ConfigError):
			scheme.bump("16.2.3", "major", cfg, {})
		self.assertIsNone(scheme.tag_problem("v16.1.0", cfg, {}))
		self.assertEqual(scheme.tag_problem("v1.3.0", cfg, {}), "it does not start with v16.")
		self.assertEqual(
			scheme.message_problems("feat!: x", cfg, {}),
			["'feat!: x': `!` marks a major bump, and the major is the Frappe major (16)"],
		)

	def test_branching(self):
		cfg = {"frappe-major": 16}
		version, tags = PRODUCT.branching["develop+version"], PRODUCT.branching["main+tags"]
		self.assertEqual(
			(version.integration(cfg), version.release_branch(cfg, {})), ("develop", "version-16")
		)
		self.assertEqual((tags.integration(cfg), tags.release_branch(cfg, {})), ("main", ""))
		self.assertEqual(list(PRODUCT.branching), ["develop+version", "main+tags", "main+release"])
		bench = PRODUCT.branching["main+release"]
		self.assertEqual((bench.integration(cfg), bench.release_branch(cfg, {})), ("main", "release"))


if __name__ == "__main__":
	unittest.main()
