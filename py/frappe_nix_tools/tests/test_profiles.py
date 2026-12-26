import tomllib
import unittest

from frappe_nix_tools.common import config, data_path, schema

# Modules newer than every built-in profile: a frozen snapshot is never edited (S42), so it has
# no table for them, and the schema's default (off) is what each built-in resolves them to.
NEWER_THAN_THE_SNAPSHOTS = ("claude-code", "ports")


def load(stem):
	return tomllib.loads(data_path(f"profiles/{stem}.toml").read_text())


class TestBuiltinProfiles(unittest.TestCase):
	def test_names(self):
		self.assertEqual(config.builtin_names()[0], "minimal")
		self.assertIn("recommended@1.0", config.builtin_names())
		self.assertEqual(config.builtin_name("recommended"), config.builtin_names()[-1])

	def test_recommended_2_10_changes_only_the_cooldown(self):
		# recommended@2.10 is recommended@1.0 with one value raised: the Dependabot cooldown, 3 days to 7.
		old, new = load("recommended@1.0"), load("recommended@2.10")
		self.assertEqual(old["dependabot"]["cooldown-days"], 3)
		self.assertEqual(new["dependabot"]["cooldown-days"], 7)
		new["dependabot"]["cooldown-days"] = 3
		self.assertEqual(old, new)

	def test_validate_against_the_profile_schema(self):
		for stem in config.builtin_names():
			with self.subTest(stem=stem):
				doc = load(stem)
				self.assertEqual(
					schema.Validator("profile.schema.json", stem, app_only_allowed=False).errors(doc), []
				)
				config.validate_profile(doc, stem, org=False)

	def test_every_module_has_a_table(self):
		defaults = schema.defaults("profile.schema.json")
		for stem in config.builtin_names():
			doc = load(stem)
			with self.subTest(stem=stem):
				missing = [m for m in config.MODULES if m not in doc]
				self.assertEqual(missing, list(NEWER_THAN_THE_SNAPSHOTS))
				self.assertTrue(all("enable" in doc[m] for m in config.MODULES if m in doc))
				self.assertTrue(all(defaults[m]["enable"] is False for m in missing))

	def test_the_schema_defines_exactly_the_modules(self):
		modules = schema.load("profile.schema.json")["$defs"]["modules"]
		self.assertEqual(list(modules), list(config.MODULES))
		self.assertEqual(len(config.MODULES), 31)

	def test_minimal_enables_only_the_dev_shell(self):
		doc = load("minimal")
		self.assertEqual([m for m in config.MODULES if doc.get(m, {}).get("enable")], ["dev-shell"])
		self.assertEqual({k for m in config.MODULES if m in doc for k in doc[m]}, {"enable"})

	def test_recommended_sets_no_organisation_value(self):
		org = load("recommended@1.0")["org"]
		self.assertEqual(
			{k for k, v in org.items() if v and not isinstance(v, dict)}, {"dev-docs-url", "repo-url"}
		)
		self.assertEqual(org["brand"]["tile-color"], "")

	def test_schema_defaults_are_the_recommended_values(self):
		# minimal sets no parameters: a module turned on over it gets the schema defaults,
		# which must be the values of the newest snapshot, recommended@2.10.
		defaults = schema.defaults("profile.schema.json")
		recommended = load("recommended@2.10")

		def subset(default, value):
			if isinstance(value, dict) and value:
				return {k: subset(default[k], v) for k, v in value.items()}
			return default

		for m in config.MODULES:
			if m in NEWER_THAN_THE_SNAPSHOTS:
				continue
			params = {k: v for k, v in recommended[m].items() if k != "enable"}
			with self.subTest(module=m):
				self.assertEqual({k: subset(defaults[m][k], v) for k, v in params.items()}, params)
		self.assertEqual(subset(defaults["org"], recommended["org"]), recommended["org"])


if __name__ == "__main__":
	unittest.main()
