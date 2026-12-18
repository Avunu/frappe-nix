"""Stage F2: standards-core's resolution, given frappe-nix's product, against frappe-nix-tools' own.

``config``, ``profile`` and ``pin-path`` still run on frappe-nix-tools' engine
(``common.config``, ``common.pins``). These hold the core's ``resolve`` with ``PRODUCT``
(its modules, schemas, built-in profiles and the ``integration_default``, ``derive`` and
``host_rules`` hooks) to the same answers on every fixture context under each profile an
app names, on and off GitHub, so moving the commands changes no resolved value. The
differences that keep them where they are (the core's wording, its order of the resolved
lists, and a named snapshot resolving to the newest) are pinned at the end: when the core
changes them, these tests say so.
"""

import contextlib
import dataclasses
import io
import tempfile
import unittest
from pathlib import Path

from frappe_nix_tools.common import config
from frappe_nix_tools.common.report import ConfigError
from frappe_nix_tools.product import PRODUCT
from frappe_nix_tools.scaffold import fixtures
from standards_core.common import config as core_config
from standards_core.scaffold import fixtures as core_fixtures

GITLAB = 'repo = "gitlab.com/example/ctx_app"\n'


class TestCoreResolution(unittest.TestCase):
	def setUp(self):
		self._tmp = tempfile.TemporaryDirectory()
		self.work = Path(self._tmp.name)

	def tearDown(self):
		self._tmp.cleanup()

	def _app(self, name: str, fixture, profile: str) -> Path:
		return core_fixtures.throwaway(PRODUCT, self.work, None, name, fixture, profile=profile)

	def _both(self, root: Path):
		path = root / "pyproject.toml"
		core = core_config.resolve(PRODUCT, path, checkout=PRODUCT.hooks.load_checkout(root))
		return core, config.resolve(path)

	def _resolvers(self, root: Path):
		path = root / "pyproject.toml"
		return (
			lambda: core_config.resolve(PRODUCT, path, checkout=PRODUCT.hooks.load_checkout(root)),
			lambda: config.resolve(path),
		)

	def _refusals(self, root: Path) -> list[str]:
		"""Each side's ``ConfigError``, or ``[]`` when both resolve."""
		out = []
		for resolve in self._resolvers(root):
			try:
				resolve()
			except ConfigError as e:
				out.append(str(e))
		self.assertIn(len(out), (0, 2), out)
		return out

	def test_fixtures_resolve_alike(self):
		for profile in ("minimal", "recommended"):
			for name, fixture in fixtures.FIXTURES.items():
				for host, extra in (("github", ""), ("gitlab", GITLAB)):
					with self.subTest(profile=profile, fixture=name, host=host):
						if host == "gitlab" and name == "pilot-assets":
							continue  # pilot-assets.enable = true is GitHub-only: refused below.
						shaped = dataclasses.replace(fixture, table=extra + fixture.table)
						root = self._app(name, shaped, profile)
						refused = self._refusals(root)
						if refused:
							# A context the profile cannot carry (pilot-assets under minimal).
							self.assertEqual(refused[0], refused[1])
							continue
						core, frappe = self._both(root)
						self.assertEqual(core.cfg, frappe.cfg)
						# Key order differs: see TestWhatKeepsConfigOnFrappeNix.test_resolved_list_order.
						self.assertEqual(core.modules, frappe.modules)
						self.assertEqual(core.sources, frappe.sources)
						self.assertEqual(core.notices, frappe.notices)
						self.assertEqual(core.profile, frappe.profile)
						self.assertEqual(core.repo_host, frappe.repo_host)
						for key in ("site", "integration-branch", "listing.publish", "profile.name"):
							self.assertEqual(core.get(key), frappe.get(key))

	def test_integration_branch_under_main_tags(self):
		fixture = dataclasses.replace(fixtures.FIXTURES["plain"], table='releases.branching = "main+tags"\n')
		core, frappe = self._both(self._app("plain", fixture, "recommended"))
		self.assertEqual(core.cfg["integration-branch"], "main")
		self.assertEqual(core.cfg["integration-branch"], frappe.cfg["integration-branch"])

	def test_listing_publish_off_github_refused_alike(self):
		fixture = dataclasses.replace(fixtures.FIXTURES["plain"], table=GITLAB + "listing.publish = true\n")
		root = self._app("plain", fixture, "recommended")
		messages = []
		for resolve in self._resolvers(root):
			with self.assertRaises(ConfigError) as caught:
				resolve()
			messages.append(str(caught.exception))
		self.assertEqual(messages[0], messages[1])

	def test_github_only_module_refused_alike(self):
		fixture = dataclasses.replace(
			fixtures.FIXTURES["pilot-assets"], table=GITLAB + "pilot-assets.enable = true\n"
		)
		root = self._app("pilot-assets", fixture, "recommended")
		messages = []
		for resolve in self._resolvers(root):
			with self.assertRaises(ConfigError) as caught:
				resolve()
			messages.append(str(caught.exception))
		self.assertEqual(messages[0], messages[1])


class TestWhatKeepsConfigOnFrappeNix(unittest.TestCase):
	"""What the core does differently today. Each is why ``config`` and ``profile`` stay on
	frappe-nix-tools' resolution in F2; a failure here means the core changed, and the
	move can be reconsidered."""

	def test_named_snapshot_is_the_newest_in_the_core(self):
		newest = config.builtin_name("recommended")
		self.assertEqual(config.builtin_name("recommended@1.0"), "recommended@1.0")
		with contextlib.redirect_stderr(io.StringIO()):
			self.assertEqual(core_config.builtin_name(PRODUCT, "recommended@1.0"), newest)

	def test_app_only_key_wording(self):
		doc = {"schema": 1, "name": "x", "extends": "recommended", "frappe-major": 16}
		with self.assertRaises(ConfigError) as frappe:
			config.validate_profile(doc, "profile x", org=True)
		with self.assertRaises(ConfigError) as core:
			core_config.validate_profile(PRODUCT, doc, "profile x", org=True)
		self.assertIn("the app's [tool.frappe-nix]", str(frappe.exception))
		self.assertIn("the checkout's [tool.frappe-nix]", str(core.exception))

	def test_resolved_list_order(self):
		# The core puts its own resolved lists (retire, extra-files) before the product's
		# (replace-apps): profile show prints the keys in another order.
		self.assertEqual(config.RESOLVED_FROM_PROFILE, ("retire", "replace-apps", "extra-files"))
		self.assertEqual(
			core_config.resolved_from_profile(PRODUCT), ("retire", "extra-files", "replace-apps")
		)

	def test_pin_path_unknown_input_wording(self):
		import json
		import tempfile

		from frappe_nix_tools.common import pins
		from standards_core.common import pins as core_pins

		with tempfile.TemporaryDirectory() as tmp:
			lock = Path(tmp) / "flake.lock"
			lock.write_text(json.dumps({"version": 7, "root": "root", "nodes": {"root": {}}}))
			with self.assertRaises(ConfigError) as frappe:
				pins.pin_path("pilot", lock)
			with self.assertRaises(ConfigError) as core:
				core_pins.pin_path(PRODUCT, "pilot", lock)
		self.assertIn("neither the app's nor frappe-nix's", str(frappe.exception))
		self.assertIn("neither the checkout's nor frappe-nix's", str(core.exception))

	def test_unknown_builtin_lists(self):
		with self.assertRaises(ConfigError) as frappe:
			config.builtin_name("nope")
		with self.assertRaises(ConfigError) as core:
			core_config.builtin_name(PRODUCT, "nope")
		self.assertNotEqual(str(core.exception), str(frappe.exception))


if __name__ == "__main__":
	unittest.main()
