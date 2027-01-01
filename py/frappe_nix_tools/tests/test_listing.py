"""N5's acceptance cases for ``frappe-listing``: the README blocks of a listed app, and the
listing module's notices when it is off (docs/app-standards/spec.md §7 "N5: product tools").

The listing file (``marketplace/listing.toml``) supplies the title, tagline and categories the
blocks render. The registry checks, the registry pull request and the semgrep baseline were
removed with the frappe/marketplace registry.
"""

import json

from frappe_nix_tools.listing import readme
from scaffold_helpers import AppCase

PRODUCT_PROFILE = """schema = 1
name = "example-org"
description = "Example Org's app standards (a test fixture)"
extends = "recommended@1.0"

[org]
publisher = "Example Org"
email = "apps@example.org"
license = "MIT"
github-owner = "example-org"
website-url = "https://example.org/apps/{app}/"
docs-url = "https://{app_hyphen}.docs.example.org/"

[org.brand]
tile-color = "#336699"

[listing]
enable = true

[readme]
enable = true

[icons]
enable = true
"""

LISTING = """schema = 1
title = "Demo App"
tagline = "A demo app for the frappe-listing tests, with a long enough tagline"
type = "extension"
category = "Extensions"
categories = ["Testing"]
website = "https://example.org/apps/demo_app/"
documentation = "https://demo-app.docs.example.org/"
apps_screen = false
"""

HOOKS = """app_name = "demo_app"
app_title = "Demo App"
app_publisher = "Example Org"
app_description = "A demo app for the frappe-listing tests, with a long enough tagline"
app_email = "apps@example.org"
app_license = "MIT"
required_apps = []
add_to_apps_screen = [
	{
		"name": "demo_app",
		"logo": "/assets/demo_app/images/demo_app-logo.svg",
		"title": "Demo App",
		"route": "/desk",
		"has_permission": "demo_app.apps_screen.not_listed",
	}
]
"""

HIDDEN = """def not_listed() -> bool:
	return False
"""

SYMBOLIC = (
	'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><title>Demo</title>'
	'<path fill="currentColor" d="M16 4L26 8V15C26 21 21.5 25.5 16 28C10.5 25.5 6 21 6 15V8Z"/></svg>\n'
)
LOGO = (
	'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><rect width="1024" height="1024"'
	' rx="293" ry="293" fill="#336699"/><g fill="#FFFFFF" transform="translate(512 512) scale(23.875)'
	' translate(-16 -16)"><path d="M16 4L26 8V15C26 21 21.5 25.5 16 28C10.5 25.5 6 21 6 15V8Z"/></g></svg>\n'
)

README = "\n\n".join(
	[
		"<!-- frappe-nix:begin header -->\n<!-- frappe-nix:end header -->",
		"Hand-written introduction.",
		*[f"<!-- frappe-nix:begin {b} -->\n<!-- frappe-nix:end {b} -->" for b in readme.BLOCKS[1:]],
	]
)
README += "\n"

DEPS = '\n[tool.bench.frappe-dependencies]\nfrappe = ">=16.0.0,<17.0.0"\n'


class ListingCase(AppCase):
	"""A listed app on an org profile with listing, readme and icons on, synced and committed."""

	profile = "./.standards-profile"
	extra_pyproject = DEPS
	profile_text = PRODUCT_PROFILE

	def setUp(self) -> None:
		super().setUp()
		self.write(".standards-profile/profile.toml", self.profile_text)
		self.write("marketplace/listing.toml", LISTING)
		self.write("demo_app/hooks.py", HOOKS)
		self.write("demo_app/apps_screen.py", HIDDEN)
		self.write("demo_app/public/images/demo_app-symbolic.svg", SYMBOLIC)
		self.write("demo_app/public/images/demo_app-logo.svg", LOGO)
		self.write("README.md", README)
		self.commit()
		self.synced()


class TestReadme(ListingCase):
	def test_rendered_and_clean(self):
		text = self.read("README.md")
		self.assertIn("# Demo App", text)
		self.assertIn("Hand-written introduction.", text)
		self.assertIn("bench get-app https://github.com/example-org/demo_app --branch version-16", text)
		self.assertIn("MIT, Copyright (c) ", text)
		self.assertIn("\u2013present Example Org → [license.txt](license.txt)", text)
		self.assertIn("(https://github.com/Avunu/frappe-nix/tree/main/docs/app-standards)", text)
		self.assertIn('<img src="demo_app/public/images/demo_app-logo.svg" width="80" alt="">', text)
		code, out, err = self.fn("listing", "readme", "--check")
		self.assertEqual(code, 0, out + err)

	def test_the_docs_site_is_linked(self):
		# org.docs-url, filled in the way the listing seed and L12 fill it.
		text = self.read("README.md")
		self.assertIn(
			"[![Frappe v16](https://img.shields.io/badge/Frappe-v16-blue)]"
			"(https://github.com/frappe/frappe/tree/version-16)\n"
			"[![Documentation](https://img.shields.io/badge/docs-demo--app.docs.example.org-blue)]"
			"(https://demo-app.docs.example.org/)\n",
			text,
		)
		support = text[text.index("## Support") :]
		self.assertTrue(
			support.startswith(
				"## Support\n\n- Documentation: [demo-app.docs.example.org/](https://demo-app.docs.example.org/)\n"
				"- Bug reports and questions: [GitHub issues]"
			),
			support,
		)
		self.assertEqual(
			readme.url_template(
				"https://example.org/{app}/{app_hyphen}/", readme.context.NS(app="a_b", app_hyphen="a-b")
			),
			"https://example.org/a_b/a-b/",
		)

	def test_no_docs_url_links_no_docs_site(self):
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace('docs-url = "https://{app_hyphen}.docs.example.org/"\n', ""),
		)
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		text = self.read("README.md")
		self.assertNotIn("Documentation", text)
		self.assertNotIn("badge/docs-", text)
		self.assertIn("## Support\n\n- Bug reports and questions: [GitHub issues]", text)
		code, out, err = self.fn("listing", "readme", "--check")
		self.assertEqual(code, 0, out + err)

	def test_a_missing_marker_is_exit_2(self):
		self.write("README.md", self.read("README.md").replace("<!-- frappe-nix:end support -->\n", ""))
		self.commit()
		code, out, err = self.fn("listing", "readme", "--check")
		self.assertEqual(code, 2, out + err)
		code, out = self.check()
		self.assertEqual(code, 2, out)
		self.assertIn("block support", out)

	def test_an_edited_block_is_drift(self):
		self.write("README.md", self.read("README.md").replace("## Support", "## Help"))
		self.commit()
		code, out, err = self.fn("listing", "readme", "--check")
		self.assertEqual(code, 1, out + err)
		code, out, err = self.fn("listing", "readme", "--write")
		self.assertEqual(code, 0, out + err)
		self.assertIn("## Support", self.read("README.md"))

	def test_repo_url_template(self):
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace(
				'github-owner = "example-org"\n', 'repo-url = "https://git.example.org/{repo}"\n'
			),
		)
		self.write(
			"pyproject.toml",
			self.read("pyproject.toml").replace(
				"[tool.frappe-nix]\n", '[tool.frappe-nix]\nrepo = "example-org/demo_app"\n'
			),
		)
		self.commit()
		self.fn("sync", "--write")
		self.assertIn(
			"bench get-app https://git.example.org/example-org/demo_app --branch", self.read("README.md")
		)

	def test_main_tags_names_the_tag_inside_the_markers(self):
		self.write(
			".standards-profile/profile.toml", PRODUCT_PROFILE + '\n[releases]\nbranching = "main+tags"\n'
		)
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		text = self.read("README.md")
		start = text.index("<!-- x-release-please-start-version -->")
		end = text.index("<!-- x-release-please-end -->")
		self.assertIn("--branch v16.0.0", text[start:end])
		rp = json.loads(self.read("release-please-config.json"))
		self.assertIn({"type": "generic", "path": "README.md"}, rp["packages"]["."]["extra-files"])
		# release-please bumps __version__ and the README line together; the blocks still check.
		self.write("demo_app/__init__.py", self.read("demo_app/__init__.py").replace("16.0.0", "16.1.0"))
		self.write("README.md", self.read("README.md").replace("--branch v16.0.0", "--branch v16.1.0"))
		code, out, err = self.fn("listing", "readme", "--check")
		self.assertEqual(code, 0, out + err)

	def test_publish_alone_names_no_marketplace(self):
		# The fixture profile publishes, but nothing says the listing is approved.
		text = self.read("README.md")
		self.assertNotIn("marketplace", text.lower())
		self.assertNotIn("cloud.frappe.io", text)

	def test_an_approved_listing_is_linked(self):
		self.assertNotIn("[tool.frappe-nix.listing]", self.read("pyproject.toml"))
		self.write(
			"pyproject.toml", self.read("pyproject.toml") + "\n[tool.frappe-nix.listing]\napproved = true\n"
		)
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		self.assertIn(
			"On Frappe Cloud, install Demo App from the"
			" [Frappe marketplace](https://cloud.frappe.io/marketplace/apps/demo_app).",
			self.read("README.md"),
		)
		code, out, err = self.fn("listing", "readme", "--check")
		self.assertEqual(code, 0, out + err)

	def test_a_profile_cannot_claim_approval(self):
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace(
				"[listing]\nenable = true\n", "[listing]\nenable = true\napproved = true\n"
			),
		)
		self.commit()
		code, out = self.check()
		self.assertEqual(code, 2, out)
		self.assertIn("approved", out)

	def test_dev_docs_and_copyright_holder(self):
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace(
				'license = "MIT"\n',
				'license = "AGPL-3.0"\ncopyright-holder = "Example Holdings"\ndev-docs-url = "https://docs.example.org/dev/"\n',
			),
		)
		self.write("demo_app/hooks.py", HOOKS.replace('"MIT"', '"AGPL-3.0"'))
		self.commit()
		self.fn("sync", "--write")
		text = self.read("README.md")
		self.assertIn("AGPL-3.0, Copyright (c) ", text)
		self.assertIn("\u2013present Example Holdings →", text)
		self.assertIn("(https://docs.example.org/dev/)", text)
		self.assertIn("license-AGPL--3.0-blue", text)

	def test_an_empty_license_is_exit_2(self):
		self.write(".standards-profile/profile.toml", PRODUCT_PROFILE.replace('license = "MIT"\n', ""))
		self.commit()
		code, out = self.check()
		self.assertEqual(code, 2, out)
		self.assertIn("org.license", out)

	def test_the_profile_overrides_a_block(self):
		self.write(
			".standards-profile/templates/readme/support.md.j2",
			"## Support\n\nWrite to {{ org.email }} ({{ readme.issues_url }}).\n",
		)
		self.commit()
		self.fn("sync", "--write")
		self.assertIn(
			"Write to apps@example.org (https://github.com/example-org/demo_app/issues).",
			self.read("README.md"),
		)

	def test_strip_leaves_the_apps_own_blank_lines(self):
		text = (
			"# App\n\n<!-- frappe-nix:begin header -->\nx\n<!-- frappe-nix:end header -->\n\n"
			"Intro\n\n```python\na = 1\n\n\n\nb = 2\n```\n\n\n"
			"<!-- frappe-nix:begin support -->\ny\n<!-- frappe-nix:end support -->\n\nEnd.\n"
		)
		self.assertEqual(readme.strip(text), "# App\n\nIntro\n\n```python\na = 1\n\n\n\nb = 2\n```\n\nEnd.\n")

	def test_readme_off_removes_the_blocks(self):
		self.write(
			".standards-profile/profile.toml", PRODUCT_PROFILE.replace("[readme]\nenable = true\n", "")
		)
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		text = self.read("README.md")
		self.assertNotIn("frappe-nix:begin", text)
		self.assertIn("Hand-written introduction.", text)
		self.assertNotIn("## Support", text)


class TestOffByDefault(AppCase):
	"""recommended has listing, readme and icons off: the tools say so and do nothing."""

	def test_notices(self):
		for argv in (("listing", "readme", "--check"), ("icon", "check")):
			code, _, err = self.fn(*argv)
			self.assertEqual(code, 0, err)
			self.assertIn("module is off", err)
