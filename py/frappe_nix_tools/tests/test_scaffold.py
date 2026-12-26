"""The engine's parts: globs, the oxfmt-shaped JSON, the manifest, blocks, compat and unchecked-js."""

import json
import tomllib
import unittest

from frappe_nix_tools.common import data_path, schema
from frappe_nix_tools.scaffold import blocks, floors, globs, jsonfmt, manifest
from scaffold_helpers import HOOKS, AppCase, flake_lock


class TestGlobs(unittest.TestCase):
	def test_match(self):
		self.assertTrue(globs.match("**/web_form/**", "a/web_form/x.js"))
		self.assertTrue(globs.match("**/web_form/**", "web_form/x.js"))
		self.assertTrue(globs.match("a/**/*.js", "a/b.js"))
		self.assertTrue(globs.match("a/**/*.js", "a/x/y/b.js"))
		self.assertFalse(globs.match("a/*.js", "a/x/b.js"))
		self.assertFalse(globs.match("*.bundle.js", "a/x.bundle.js"))

	def test_glob_to_regex(self):
		self.assertEqual(globs.glob_to_regex("app/public/js/generated/**"), "app/public/js/generated/.*$")
		self.assertEqual(globs.glob_to_regex("components.d.ts"), r"components\.d\.ts$")
		self.assertEqual(globs.glob_to_regex("a/*.ts"), "a/[^/]*\\.ts$")


class TestJsonfmt(unittest.TestCase):
	"""Outputs taken from oxfmt 0.72.0 with useTabs and printWidth 110."""

	def test_objects_expand_and_short_arrays_stay_inline(self):
		self.assertEqual(
			jsonfmt.dumps({"a": ["x", "y"], "b": {"c": 1}, "e": []}),
			'{\n\t"a": ["x", "y"],\n\t"b": {\n\t\t"c": 1\n\t},\n\t"e": []\n}\n',
		)

	def test_width_counts_tabs_as_two_and_the_comma(self):
		def line(n: int) -> str:
			return jsonfmt.dumps({"o": {f"k{n}": ["x" * n], "z": 1}}).split("\n")[2]

		self.assertTrue(line(94).endswith("],"), "110 columns fits")
		self.assertTrue(line(95).endswith("["), "111 columns breaks")

	def test_widths_are_the_profile_defaults(self):
		# The managed .oxfmtrc.jsonc pins tabWidth and printWidth from these profile values;
		# the emitter must count columns the way that oxfmt does.
		defaults = schema.defaults("profile.schema.json")["js"]
		recommended = tomllib.loads(data_path("profiles/recommended@1.0.toml").read_text())["js"]
		for js in (defaults, recommended):
			self.assertEqual(js["format-tab-width"], jsonfmt.TAB_WIDTH)
			self.assertEqual(js["format-width"], jsonfmt.PRINT_WIDTH)

	def test_jsonc_trailing_commas(self):
		self.assertEqual(
			jsonfmt.dumps({"a": [{"b": 1}]}, jsonc=True),
			'{\n\t"a": [\n\t\t{\n\t\t\t"b": 1,\n\t\t},\n\t],\n}\n',
		)


class TestManifest(unittest.TestCase):
	def test_packaged_manifest_loads(self):
		m = manifest.load()
		paths = [e.path for e in m.entries]
		self.assertEqual(len(paths), len(set(paths)))
		self.assertIn("flake.nix", paths)

	def test_a_path_in_two_fragments_is_refused(self):
		entry = {"path": "x", "template": "t", "strategy": "whole", "module": "hygiene"}
		with self.assertRaisesRegex(
			manifest.ManifestError, "listed in manifest.d/a.json and manifest.d/b.json"
		):
			manifest.parse({"a.json": {"entries": [entry]}, "b.json": {"entries": [entry]}})

	def test_unknown_strategy_is_refused(self):
		with self.assertRaises(manifest.ManifestError):
			manifest.parse({"a.json": {"entries": [{"path": "x", "strategy": "magic", "module": "hygiene"}]}})


class TestBlocks(unittest.TestCase):
	def test_gitignore_appends_then_replaces(self):
		first = blocks.gitignore("node_modules", "a\nb\n")
		self.assertEqual(first, f"node_modules\n{blocks.GITIGNORE_BEGIN}\na\nb\n{blocks.GITIGNORE_END}\n")
		self.assertEqual(
			blocks.gitignore(first + "mine\n", "c\n"),
			f"node_modules\n{blocks.GITIGNORE_BEGIN}\nc\n{blocks.GITIGNORE_END}\nmine\n",
		)

	def test_init_py_forms(self):
		block = '# x-release-please-start-version\n__version__ = "1.2.3"\n# x-release-please-end\n'
		for text in ('__version__ = "1.2.3"\n', "__version__ = '1.2.3'  # x-release-please-version\n", block):
			self.assertEqual(blocks.init_py(text), (block, []))
		stamped = "# Copyright\n\n" + block
		self.assertEqual(blocks.init_py(stamped), (stamped, []))
		self.assertEqual(blocks.init_py('"""Doc."""\n' + block)[1], ['"""Doc."""'])


class TestCompat(AppCase):
	def test_clean_after_sync(self):
		self.synced()
		code, out, _ = self.fn("compat")
		self.assertEqual(code, 0, out)

	def test_develop_line(self):
		"""frappe-branch = "develop": the flake, the ranges and package.json follow Frappe's
		develop, and compat holds them there."""
		self.required = ["erpnext"]
		self.write("demo_app/hooks.py", HOOKS.format(required='["erpnext"]'))
		text = self.read("pyproject.toml").replace(
			"frappe-major = 16\n",
			'frappe-major = 17\nfrappe-branch = "develop"\nsiblings = ["erpnext"]\nreleases.enable = false\n',
		)
		self.write("pyproject.toml", text)
		refs = {"frappe": "develop", "erpnext": "develop"}
		self.write("flake.lock", json.dumps(flake_lock(["frappe", "erpnext"], refs)))
		self.commit()
		self.assertEqual(self.fn("sync", "--write")[0], 0)
		self.fake_locks(refs=refs)
		self.commit()
		code, out = self.check()
		self.assertEqual(code, 0, out)
		flake = self.read("flake.nix")
		self.assertIn('frappeVersion = "develop"', flake)
		for app in refs:
			self.assertIn(f"github:frappe/{app}/develop", flake)
		self.assertNotIn("version-17", flake)
		self.assertEqual(self.read("pyproject.toml").count(">=17.0.0-dev,<18.0.0"), 2)
		pkg = json.loads(self.read("package.json"))
		self.assertEqual(pkg["frappe"], {"major": "17", "branch": "develop"})
		code, out, _ = self.fn("compat")
		self.assertEqual(code, 0, out)
		self.write("flake.lock", json.dumps(flake_lock(["frappe", "erpnext"])))
		self.commit()
		code, out, _ = self.fn("compat")
		self.assertEqual(code, 1)
		self.assertIn("C3 flake.lock: erpnext follows 'version-16', not 'develop'", out)

	def test_rules(self):
		self.table('releases.version-scheme = "frappe-major"\n')
		self.commit()
		self.synced()
		pkg = json.loads(self.read("package.json"))
		pkg["version"] = "17.0.0"
		pkg["frappe"] = {"major": "15"}
		self.write("package.json", json.dumps(pkg))
		self.write("types/frappe.d.ts", "declare var frappe: any;\ndeclare namespace frappe { }\n")
		self.write(
			"types/demo_app.augment.d.ts",
			"declare global {\n\tnamespace frappe.ui {\n\t\t// app-owned: the picker\n\t\tconst ok: number;\n\t\tconst bad: number;\n\t}\n}\nexport {};\n",
		)
		self.write(".git-blame-ignore-revs", "deadbeef style\n")
		self.write("demo_app/hooks.py", 'required_apps = ["frappe", "erpnext"]\n')
		self.commit()
		code, out, _ = self.fn("compat")
		self.assertEqual(code, 1)
		for rule in (
			"C1 ",
			"C2 ",
			"C4 ",
			"C5 ",
			"C6 ",
			"C7 types/frappe.d.ts",
			"`const bad",
			".git-blame-ignore-revs",
		):
			self.assertIn(rule, out)
		self.assertNotIn("`const ok", out)

	def test_unparsable_manifest_is_exit_2(self):
		self.synced()
		self.write(".release-please-manifest.json", '["16.0.0"]\n')
		self.commit()
		code, out, err = self.fn("compat")
		self.assertEqual(code, 2, out + err)

	def test_add_blame_ignore(self):
		self.synced()
		sha = self.fn("compat", "--add-blame-ignore", "HEAD")
		self.assertEqual(sha[0], 0)
		lines = self.read(".git-blame-ignore-revs").splitlines()
		self.assertRegex(lines[-1], r"^[0-9a-f]{40}  # test$")
		self.commit()
		self.assertEqual(self.fn("compat")[0], 0)


class TestUncheckedJs(AppCase):
	extra_pyproject = 'unchecked-js = [{ path = "demo_app/public/js/a.js", reason = "typed in a later PR" }, { path = "demo_app/public/js/b.js", reason = "typed in a later PR" }]\n'

	def test_stale_entries(self):
		self.write("demo_app/public/js/a.js", "var a = 1;\n")
		self.write("demo_app/public/js/b.js", "var b = 1;\n")
		tsc = self.write(
			"fake-tsc",
			"#!/bin/sh\necho 'demo_app/public/js/a.js(1,5): error TS2304: Cannot find name x.'\nexit 2\n",
		)
		tsc.chmod(0o755)
		self.commit()
		code, out, err = self.fn("unchecked-js", "--stale", "--tsc", str(tsc))
		self.assertEqual(code, 1, err)
		self.assertIn("demo_app/public/js/b.js has no type errors left", out)
		self.assertNotIn("a.js has", out)
		project = json.loads(self.read(".dev-dist/unchecked-js/tsconfig.json"))
		self.assertEqual(project["files"], ["../../demo_app/public/js/a.js", "../../demo_app/public/js/b.js"])

	def test_no_tsc_is_exit_3(self):
		self.assertEqual(self.fn("unchecked-js", "--stale")[0], 3)


if __name__ == "__main__":
	unittest.main()


class TestNpmFloors(unittest.TestCase):
	def test_ranges(self):
		for spec, ok in (
			("^7.0.2", True),
			("7.1.0", True),
			("^7.0.1", False),
			("~7.0.2", False),
			(">=7", False),
		):
			self.assertEqual(floors.range_ok(spec, "7.0.2"), ok, spec)
		self.assertEqual(floors.caret("7.0.2"), "^7.0.2")

	def test_an_alias_floor(self):
		"""``typescript5`` (§2.8.1): an alias of the same package whose range meets the floor."""
		floor = "npm:typescript@5.9.3"
		for spec, ok in (
			("npm:typescript@^5.9.3", True),
			("npm:typescript@6.0.2", True),
			("npm:typescript@^5.4.0", False),
			("npm:typescript@~5.9.3", False),
			("^5.9.3", False),
			("npm:typescript-fork@^5.9.3", False),
		):
			self.assertEqual(floors.range_ok(spec, floor), ok, spec)
		self.assertEqual(floors.caret(floor), "npm:typescript@^5.9.3")
		self.assertTrue(floors.range_ok("npm:@scope/pkg@^1.2.0", "npm:@scope/pkg@1.0.0"))
		self.assertEqual(floors.caret("npm:@scope/pkg@1.0.0"), "npm:@scope/pkg@^1.0.0")
