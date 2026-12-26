"""N5's acceptance cases for ``frappe-listing`` (docs/app-standards/spec.md §7 "N5: product tools"):
the rules L1 to L12 on a throwaway app, the multiset semgrep baseline, the registry dry run,
and the README blocks.

The registry semgrep scan (L7) and pilot's get-app validator (L9) need the network and the
pinned trees; here the scan is replaced by recorded findings and L9 is skipped. Both run for
real in .github/workflows/selftest-product.yml.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from frappe_nix_tools.common.report import EnvError
from frappe_nix_tools.listing import baseline, check, getapp, readme, rules, target
from frappe_nix_tools.listing.baseline import Hit
from scaffold_helpers import AppCase, git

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
publish = true
registry-fork = "Example-Org/marketplace"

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


# The registry's check (marketplace validation/semgrep_check.py), reduced to how it runs semgrep.
REGISTRY_CHECK = """import json, subprocess
class SemgrepValidator:
    def __init__(self, path, app):
        self.path, self.findings, self.notes = path, [], []
    def validate(self):
        r = subprocess.run(["semgrep", "scan", "--json", "--quiet", str(self.path)], capture_output=True, text=True)
        if r.returncode not in (0, 1):
            raise RuntimeError(f"Semgrep failed: {r.stderr.strip()}")
        json.loads(r.stdout)
"""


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

	def target(self) -> target.Target:
		return target.load(self.root)

	def run_check(self, hits: list[Hit] | None = None, **options) -> check.Outcome:
		"""``check.run`` with L7's scan replaced by ``hits`` and L9 off."""
		with (
			mock.patch.object(check, "marketplace_tree", return_value=(self.root, "c" * 40)),
			mock.patch.object(baseline, "scan", return_value=(hits or [], [], "")),
			# L10 and L11 (with --release) ask the network; here every URL answers.
			mock.patch.object(rules, "fetch_status", side_effect=lambda url, **_: (200, url)),
			mock.patch.object(rules, "upstream_apps", return_value=[]),
		):
			return check.run(self.target(), check.Options(getapp=False, **options))

	def errors(self, outcome: check.Outcome, rule: str) -> list[str]:
		return [r.message for r in outcome.results if r.rule == rule and r.level == "error"]


class TestCheck(ListingCase):
	def test_the_listed_app_passes(self):
		outcome = self.run_check()
		self.assertEqual(outcome.code, 0, outcome.results)
		self.assertFalse([r for r in outcome.results if r.level == "warning"])

	def test_l1_tagline_too_long(self):
		self.write(
			"marketplace/listing.toml",
			LISTING.replace("with a long enough tagline", "x" * 40 + " and more words"),
		)
		self.commit()
		self.assertTrue(
			any("tagline is" in m and "40 to 80" in m for m in self.errors(self.run_check(), "L1"))
		)

	def test_l1_trailing_period_and_marks(self):
		self.write(
			"marketplace/listing.toml",
			LISTING.replace('title = "Demo App"', 'title = "Frappe Demo"').replace(
				"long enough tagline", "long enough tagline."
			),
		)
		self.commit()
		found = self.errors(self.run_check(), "L1")
		self.assertTrue(any("must not end with a period" in m for m in found), found)
		self.assertTrue(any("'Frappe'" in m for m in found), found)

	def test_l2_expects_the_profile_publisher(self):
		self.write(
			"demo_app/hooks.py", HOOKS.replace('app_publisher = "Example Org"', 'app_publisher = "Someone"')
		)
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any("app_publisher is 'Someone', expected 'Example Org'" in m for m in found), found)

	def test_l2_without_org_publisher_needs_any_publisher(self):
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace('publisher = "Example Org"', 'publisher = ""'),
		)
		self.write(
			"demo_app/hooks.py", HOOKS.replace('app_publisher = "Example Org"', 'app_publisher = "Someone"')
		)
		self.commit()
		self.assertFalse(self.errors(self.run_check(), "L2"))
		self.write("demo_app/hooks.py", HOOKS.replace('app_publisher = "Example Org"', 'app_publisher = ""'))
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any("app_publisher must be set" in m for m in found), found)

	def test_l2_a_hidden_app_passes(self):
		self.assertFalse(self.errors(self.run_check(), "L2"))

	def test_l2_every_app_needs_an_entry_for_the_about_dialog(self):
		start = HOOKS.index("add_to_apps_screen")
		self.write("demo_app/hooks.py", HOOKS[:start])
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any("About dialog" in r for r in found), found)

	def test_l2_a_hidden_app_is_really_hidden(self):
		self.write(
			"demo_app/hooks.py", HOOKS.replace("demo_app.apps_screen.not_listed", "demo_app.api.allowed")
		)
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any("has_permission" in r for r in found), found)

	def test_l2_a_hidden_app_defines_the_function(self):
		self.write("demo_app/apps_screen.py", "def something_else():\n\treturn False\n")
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any("must define not_listed" in r for r in found), found)

	def test_l2_a_hidden_app_needs_a_route(self):
		self.write("demo_app/hooks.py", HOOKS.replace('\t\t"route": "/desk",\n', ""))
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any("needs a route" in r for r in found), found)

	def test_l2_the_entry_carries_the_logo(self):
		self.write("demo_app/hooks.py", HOOKS.replace("demo_app-logo.svg", "other.svg"))
		self.commit()
		found = self.errors(self.run_check(), "L2")
		self.assertTrue(any(".logo is" in r for r in found), found)

	def test_l2_an_app_on_the_apps_screen_takes_its_entry_from_the_listing(self):
		self.write(
			"marketplace/listing.toml",
			LISTING.replace("apps_screen = false", "apps_screen = true")
			+ '\n[apps_screen_entry]\nroute = "/app/demo"\nhas_permission = "demo_app.api.allowed"\n',
		)
		self.write(
			"demo_app/hooks.py",
			HOOKS.replace('"/desk"', '"/app/demo"').replace(
				"demo_app.apps_screen.not_listed", "demo_app.api.allowed"
			),
		)
		self.commit()
		self.assertFalse(self.errors(self.run_check(), "L2"))

	def test_l2_conditional_assignment_warns(self):
		self.write("demo_app/hooks.py", HOOKS + 'if True:\n\tapp_color = "blue"\n')
		self.commit()
		warnings = [r.message for r in self.run_check().results if r.level == "warning"]
		self.assertTrue(any("app_color is assigned conditionally" in m for m in warnings), warnings)

	def test_l3_dev_range(self):
		self.write(
			"pyproject.toml",
			self.read("pyproject.toml").replace('">=16.0.0,<17.0.0"', '">=16.0.0-dev <17.0.0"'),
		)
		self.commit()
		self.assertTrue(self.errors(self.run_check(), "L3"))

	def test_l3_frappe_in_required_apps(self):
		self.write("demo_app/hooks.py", HOOKS.replace("required_apps = []", 'required_apps = ["frappe"]'))
		self.commit()
		found = self.errors(self.run_check(), "L3")
		self.assertTrue(any("must not name frappe" in m for m in found), found)

	def test_l4_trailing_comment_version(self):
		self.write("demo_app/__init__.py", '__version__ = "16.0.0"  # x-release-please-version\n')
		self.commit()
		found = self.errors(self.run_check(), "L4")
		self.assertTrue(any("block form" in m for m in found), found)

	def test_l4_no_markers_without_releases(self):
		"""Sync takes the markers out where releases are off (an app's develop, on the next Frappe)."""
		self.write("demo_app/__init__.py", '__version__ = "16.0.0"\n')
		self.commit()
		found = self.errors(self.run_check(), "L4")
		self.assertTrue(any("block form" in m for m in found), found)
		self.write(
			"pyproject.toml", self.read("pyproject.toml") + "\n[tool.frappe-nix.releases]\nenable = false\n"
		)
		self.commit()
		found = self.errors(self.run_check(), "L4")
		self.assertFalse(any("block form" in m for m in found), found)

	def test_l5_print_in_init(self):
		self.write("demo_app/__init__.py", self.read("demo_app/__init__.py") + 'print("hello")\n')
		self.commit()
		found = self.errors(self.run_check(), "L5")
		self.assertTrue(any('print("hello")' in m for m in found), found)

	def test_l5_link_outside(self):
		os.symlink("/etc/hostname", self.root / "outside")
		self.commit()
		found = self.errors(self.run_check(), "L5")
		self.assertTrue(any("outside the repository" in m for m in found), found)

	def test_l6_override_without_allow_list(self):
		self.write("demo_app/hooks.py", HOOKS + 'override_doctype_class = {"ToDo": "demo_app.todo.ToDo"}\n')
		self.commit()
		found = self.errors(self.run_check(), "L6")
		self.assertTrue(any("override_doctype_class['ToDo']" in m for m in found), found)
		self.write(
			"pyproject.toml",
			self.read("pyproject.toml")
			+ '\n[[tool.frappe-nix.override-doctype-class]]\ndoctype = "ToDo"\nreason = "Must replace ToDo: the fixture says so"\n',
		)
		self.commit()
		self.assertFalse(self.errors(self.run_check(), "L6"))

	def test_l8_logo_structure(self):
		self.write("demo_app/public/images/demo_app-logo.svg", LOGO.replace("#336699", "#000000"))
		self.commit()
		found = self.errors(self.run_check(), "L8")
		self.assertTrue(any("not org.brand.tile-color" in m for m in found), found)

	def test_l12_warns_and_is_skipped_without_templates(self):
		self.write(
			"marketplace/listing.toml",
			LISTING.replace("https://demo-app.docs.example.org/", "https://docs.example.org/demo/"),
		)
		self.commit()
		warnings = [r for r in self.run_check().results if r.rule == "L12"]
		self.assertEqual(len(warnings), 1)
		self.assertEqual(warnings[0].level, "warning")
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace('docs-url = "https://{app_hyphen}.docs.example.org/"\n', ""),
		)
		self.commit()
		self.assertFalse([r for r in self.run_check().results if r.rule == "L12"])

	def test_release_needs_the_tag(self):
		outcome = self.run_check(release=True, tag="v16.0.1")
		self.assertTrue(any("but the tag is 'v16.0.1'" in m for m in self.errors(outcome, "L4")))


class TestBaseline(ListingCase):
	def hits(self, n: int, text: str = "frappe.db.commit()") -> list[Hit]:
		return [Hit("frappe-manual-commit", "demo_app/api.py", 10 + i, f"\t{text}") for i in range(n)]

	def write_baseline(self, count: int, text: str = "frappe.db.commit()") -> None:
		doc = {
			"schema": 1,
			"findings": [
				{
					"rule": "frappe-manual-commit",
					"path": "demo_app/api.py",
					"line_sha1": baseline.line_sha1(text),
					"count": count,
					"reason": "Background job commits per batch on purpose",
				}
			],
		}
		self.write(baseline.PATH, json.dumps(doc))
		self.commit()

	def test_seeded_by_sync(self):
		self.assertEqual(json.loads(self.read(baseline.PATH)), {"schema": 1, "findings": []})

	def test_new_findings_over_the_count(self):
		self.write_baseline(2)
		found = self.errors(self.run_check(self.hits(3)), "L7")
		self.assertEqual(len(found), 1)
		self.assertIn("3 found, the baseline allows 2", found[0])

	def test_fewer_findings_than_the_count(self):
		self.write_baseline(2)
		found = self.errors(self.run_check(self.hits(1)), "L7")
		self.assertEqual(len(found), 1)
		self.assertIn("lower its count to 1", found[0])

	def test_stale_entry(self):
		self.write_baseline(1, text="frappe.db.commit()  # gone")
		found = self.errors(self.run_check([]), "L7")
		self.assertTrue(any("remove the entry" in m for m in found), found)

	def test_exact_count_passes_and_release_wants_empty(self):
		self.write_baseline(2)
		self.assertFalse(self.errors(self.run_check(self.hits(2)), "L7"))
		self.assertTrue(
			any(
				"needs an empty baseline" in m
				for m in self.errors(self.run_check(self.hits(2), release=True, tag="v16.0.0"), "L7")
			)
		)

	def test_the_line_is_keyed_stripped(self):
		self.write_baseline(2)
		hits = [*self.hits(1, "frappe.db.commit()"), *self.hits(1, "    frappe.db.commit()   ")]
		self.assertFalse(self.errors(self.run_check(hits), "L7"))

	def test_the_semgrep_shim_quotes_the_checkout_path(self):
		odd = self.root.parent / f'{self.root.name}-a "b" $(touch pwned) `c`'
		(odd / "tools").mkdir(parents=True)
		(odd / "tools" / "pyproject.toml").write_text('[project]\ndependencies = ["semgrep"]\n')
		bin_dir = odd / "bin"
		bin_dir.mkdir()
		fake_uv = bin_dir / "uv"
		fake_uv.write_text(f"#!{sys.executable}\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
		fake_uv.chmod(0o755)
		which = {"semgrep": None, "uv": str(fake_uv)}
		with mock.patch.object(baseline.shutil, "which", side_effect=lambda name: which.get(name)):
			env = baseline._semgrep_on_path(odd, odd / "shim", "1.0.0", "3.14")
		env["PATH"] = f"{odd / 'shim'}{os.pathsep}{bin_dir}{os.pathsep}{env['PATH']}"
		out = subprocess.run(
			["semgrep", "--version"], env=env, capture_output=True, text=True, check=True, cwd=odd
		)
		self.assertEqual(
			json.loads(out.stdout),
			["run", "--frozen", "--python", "3.14", "--project", str(odd / "tools"), "semgrep", "--version"],
		)
		self.assertFalse((odd / "pwned").exists())

	def scan_with_stub_semgrep(self, body: str) -> list[Hit]:
		"""``baseline.scan`` with a stub ``semgrep`` (``body`` is its shell; it logs each call to
		``self.calls``) and the registry's check as the pinned marketplace has it: a
		``RuntimeError`` for an exit status other than 0 or 1, else ``json.loads`` of stdout."""
		aux = Path(tempfile.mkdtemp())
		self.addCleanup(shutil.rmtree, aux, True)
		(aux / "marketplace" / "validation").mkdir(parents=True)
		(aux / "marketplace" / "validation" / "semgrep_check.py").write_text(REGISTRY_CHECK)
		(aux / "bin").mkdir()
		self.calls = aux / "calls"
		self.calls.write_text("")
		stub = aux / "bin" / "semgrep"
		stub.write_text(f'#!/bin/sh\necho "$*" >> {self.calls}\nonce={aux / "once"}\n{body}\n')
		stub.chmod(0o755)
		with mock.patch.dict(os.environ, {"PATH": f"{aux / 'bin'}{os.pathsep}{os.environ['PATH']}"}):
			return baseline.scan(self.root, "demo_app", aux / "marketplace")[0]

	def test_semgrep_with_no_output_is_an_environment_error(self):
		"""Avunu/jwt_bearer_auth#19: semgrep exited 1 and printed nothing, and L7 crashed with
		``internal error: JSONDecodeError``. Now: exit 3, the status, stderr, one retry."""
		with self.assertRaises(EnvError) as ctx:
			self.scan_with_stub_semgrep('echo "registry download timed out" >&2\nexit 1')
		self.assertEqual(ctx.exception.code, 3)
		self.assertIn("semgrep exited 1 with no output (after one retry)", str(ctx.exception))
		self.assertIn("registry download timed out", str(ctx.exception))
		self.assertEqual(len(self.calls.read_text().splitlines()), 2)

	def test_semgrep_succeeding_on_the_retry_passes(self):
		body = 'if [ -e "$once" ]; then echo \'{"results": []}\'; else touch "$once"; fi'
		self.assertEqual(self.scan_with_stub_semgrep(body), [])
		self.assertEqual(len(self.calls.read_text().splitlines()), 2)

	def test_semgrep_failing_reports_its_status_and_stderr(self):
		with self.assertRaises(EnvError) as ctx:
			self.scan_with_stub_semgrep('echo "Killed" >&2\nexit 137')
		self.assertEqual(ctx.exception.code, 3)
		self.assertIn("semgrep exited 137 (after one retry)", str(ctx.exception))
		self.assertIn("Killed", str(ctx.exception))

	def test_malformed_baseline_is_invalid(self):
		self.write(baseline.PATH, '{"schema": 1, "findings": [{"rule": "x", "count": 0}]}')
		self.commit()
		code, out = self.check()
		self.assertEqual(code, 2, out)
		self.assertIn("count must be an integer of at least 1", out)
		self.assertTrue(baseline.problems('{"schema": 1, "findings": [{"rule": "x", "count": 0}]}'))


# The local bare remotes take pushes. receive-pack reads only the remote's own configuration
# (not the pusher's -c), so the remote itself turns off the detached auto maintenance that
# could still be writing in it when the test's directory is removed.
NO_RECEIVE_GC = ("--config", "receive.autoGc=false")


def make_registry(root: Path) -> Path:
	"""A bare registry repository with main: apps.json (2-space) listing one other app."""
	work = root / "registry-work"
	work.mkdir()
	git(work, "init", "-q", "-b", "main")
	(work / "apps").mkdir()
	(work / "apps.json").write_text(
		json.dumps([{"name": "other", "releases": "apps/other.json"}], indent=2) + "\n"
	)
	(work / "apps" / "other.json").write_text(json.dumps({"name": "other", "releases": []}, indent=2) + "\n")
	git(work, "add", "-A")
	git(work, "commit", "-q", "-m", "registry")
	bare = root / "example" / "marketplace"
	bare.parent.mkdir(parents=True)
	subprocess.run(["git", "clone", "-q", "--bare", *NO_RECEIVE_GC, str(work), str(bare)], check=True)
	return bare


ADD_RELEASE = """import json, os, sys
from pathlib import Path
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
path = Path(args["--registry"]) / "apps" / (os.environ["APP"] + ".json")
doc = json.loads(path.read_text())
doc["releases"].append({"version": "16.0.0", "branch": os.environ["BRANCH"], "commit": os.environ["COMMIT"],
	"frappe_core": ">=16.0.0,<17.0.0", "dependencies": {}, "channel": os.environ["CHANNEL"]})
path.write_text(json.dumps(doc, indent=2) + "\\n")
"""


class TestRegistry(ListingCase):
	def setUp(self) -> None:
		super().setUp()
		self.remotes = self.root.parent / f"{self.root.name}-remotes"
		self.remotes.mkdir()
		make_registry(self.remotes)
		origin = self.remotes / "origin.git"
		subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
		git(origin, "config", "receive.autoGc", "false")
		git(self.root, "remote", "add", "origin", str(origin))
		git(self.root, "push", "-q", "origin", "HEAD:refs/heads/develop", "HEAD:refs/heads/version-16")
		git(self.root, "fetch", "-q", "origin")
		git(self.root, "tag", "v16.0.0")
		self.fake_marketplace = self.remotes / "marketplace-pin"
		(self.fake_marketplace / "tools").mkdir(parents=True)
		(self.fake_marketplace / "tools" / "add_release.py").write_text(ADD_RELEASE)
		env = mock.patch.dict(os.environ, {"FRAPPE_NIX_REGISTRY_URL": f"file://{self.remotes}/{{repo}}"})
		env.start()
		self.addCleanup(env.stop)

	def registry(self, *argv: str) -> tuple[int, str]:
		with mock.patch.object(check, "marketplace_tree", return_value=(self.fake_marketplace, "c" * 40)):
			code, out, err = self.fn("listing", "registry", *argv)
		return code, out + err

	def test_dry_run_uses_the_fork_and_its_branch(self):
		code, out = self.registry("--dry-run", "--onboard", "--no-check", "--upstream", "example/marketplace")
		self.assertEqual(code, 0, out)
		self.assertIn("example/marketplace main ← Example-Org/marketplace:example-org/demo_app", out)
		self.assertIn("title: demo_app: onboard and 16.0.0", out)
		self.assertIn('"name": "demo_app"', out)
		self.assertIn("nothing was pushed", out)

	def test_without_yes_nothing_is_pushed(self):
		with mock.patch("frappe_nix_tools.listing.registry.publish") as publish:
			code, out = self.registry("--onboard", "--no-check", "--upstream", "example/marketplace")
		self.assertEqual(code, 0, out)
		publish.assert_not_called()

	def test_no_check_is_refused_for_a_real_run(self):
		code, out = self.registry("--yes", "--no-check", "--upstream", "example/marketplace")
		self.assertEqual(code, 2, out)

	def test_empty_fork_is_exit_2(self):
		self.write(
			".standards-profile/profile.toml",
			PRODUCT_PROFILE.replace('registry-fork = "Example-Org/marketplace"\n', ""),
		)
		self.commit()
		code, out = self.registry("--dry-run", "--no-check")
		self.assertEqual(code, 2, out)
		self.assertIn("listing.registry-fork is empty", out)

	def test_publish_off_is_exit_2(self):
		self.write(".standards-profile/profile.toml", PRODUCT_PROFILE.replace("publish = true\n", ""))
		self.commit()
		code, out = self.registry("--dry-run", "--no-check")
		self.assertEqual(code, 2, out)
		self.assertIn("needs listing.publish", out)


GH_STUB = """import json, os, sys
with open(os.environ["GH_LOG"], "a") as log:
	log.write(json.dumps({"argv": sys.argv[1:], "token": os.environ.get("GH_TOKEN", "")}) + "\\n")
if sys.argv[1:3] == ["pr", "list"]:
	if os.environ.get("GH_LIST_FAILS"):
		sys.exit("gh: HTTP 502")
	print(os.environ.get("GH_LIST", "[]"))
elif sys.argv[1:3] == ["pr", "create"]:
	print("https://github.com/example/marketplace/pull/7")
"""

TOKEN = "ghp_not-a-real-token-0123456789"


class TestRegistryPublish(TestRegistry):
	"""The live path: the release gate, the push to the fork, ``gh pr create``/``edit``, and
	``--refresh``, against local bare repositories and a stub ``gh`` on PATH."""

	def setUp(self) -> None:
		super().setUp()
		# The fork: a copy of upstream (its branch example-org/demo_app does not exist yet).
		self.fork = self.remotes / "Example-Org" / "marketplace"
		self.fork.parent.mkdir(parents=True)
		subprocess.run(
			[
				"git",
				"clone",
				"-q",
				"--bare",
				*NO_RECEIVE_GC,
				str(self.remotes / "example" / "marketplace"),
				str(self.fork),
			],
			check=True,
		)
		bin_dir = self.remotes / "bin"
		bin_dir.mkdir()
		stub = bin_dir / "gh"
		stub.write_text(f"#!{sys.executable}\n{GH_STUB}")
		stub.chmod(0o755)
		self.gh_log = self.remotes / "gh.log"
		env = mock.patch.dict(
			os.environ,
			{
				"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
				"GH_LOG": str(self.gh_log),
				"GH_TOKEN": TOKEN,
			},
		)
		env.start()
		self.addCleanup(env.stop)

	def passing(self, warnings: int = 0) -> check.Outcome:
		results = [rules.Result("L12", "warning", "marketplace/listing.toml", "w") for _ in range(warnings)]
		return check.Outcome(results=results, marketplace_rev="d" * 40, advisory=[])

	def gh_calls(self) -> list[dict]:
		if not self.gh_log.exists():
			return []
		return [json.loads(line) for line in self.gh_log.read_text().splitlines()]

	def live(self, *argv: str, outcome: check.Outcome | None = None) -> tuple[int, str, list[list[str]]]:
		"""``registry --yes`` with the gate's ``check.run`` answering ``outcome``; every argv run."""
		real = subprocess.run
		argvs: list[list[str]] = []
		envs: list[dict] = []

		def spy(argv, *args, **kwargs):
			argvs.append([str(a) for a in argv])
			envs.append(kwargs.get("env") or {})
			return real(argv, *args, **kwargs)

		self.envs = envs
		with (
			mock.patch.object(check, "run", return_value=outcome or self.passing()),
			mock.patch("frappe_nix_tools.listing.registry.subprocess.run", side_effect=spy),
		):
			code, out = self.registry("--yes", "--onboard", "--upstream", "example/marketplace", *argv)
		return code, out, argvs

	def test_publish_pushes_the_fork_branch_and_creates_the_pr(self):
		code, out, argvs = self.live(outcome=self.passing(warnings=2))
		self.assertEqual(code, 0, out)
		self.assertIn("https://github.com/example/marketplace/pull/7", out)
		# The fork branch holds one commit on upstream main, with the release.
		log = git(self.fork, "log", "--format=%s", "example-org/demo_app")
		self.assertEqual(log.splitlines(), ["demo_app: onboard and 16.0.0", "registry"])
		listed = json.loads(git(self.fork, "show", "example-org/demo_app:apps/demo_app.json"))
		self.assertEqual([r["version"] for r in listed["releases"]], ["16.0.0"])
		calls = self.gh_calls()
		self.assertEqual([c["argv"][:2] for c in calls], [["pr", "list"], ["pr", "create"]])
		create = calls[1]["argv"]
		self.assertEqual(create[create.index("--head") + 1], "Example-Org:example-org/demo_app")
		self.assertEqual(create[create.index("--title") + 1], "demo_app: onboard and 16.0.0")
		body = create[create.index("--body") + 1]
		sha = git(self.root, "rev-parse", "v16.0.0").strip()
		self.assertIn(f"- 16.0.0 at `{sha[:12]}` on `version-16`", body)
		self.assertIn(
			f"`frappe-listing check --release --tag v16.0.0` passed on `{sha[:12]}` (0 errors, 2 warnings)",
			body,
		)
		self.assertIn("Semgrep baseline: 0 entries", body)
		self.assertIn("frappe/marketplace@`dddddddddddd`", body)
		# The token reaches git as a header in the environment and gh as GH_TOKEN, never an argument.
		self.assertFalse([a for a in argvs if any(TOKEN in part for part in a)])
		push = next(i for i, a in enumerate(argvs) if "push" in a)
		self.assertEqual(self.envs[push]["GIT_CONFIG_KEY_0"], "http.https://github.com/.extraheader")
		self.assertIn("AUTHORIZATION: basic ", self.envs[push]["GIT_CONFIG_VALUE_0"])
		self.assertNotIn(TOKEN, self.envs[push]["GIT_CONFIG_VALUE_0"])  # base64, x-access-token:<token>
		self.assertTrue(all(c["token"] == TOKEN for c in calls))

	def test_an_open_pr_is_edited_not_created(self):
		with mock.patch.dict(
			os.environ, {"GH_LIST": '[{"url": "https://github.com/example/marketplace/pull/3"}]'}
		):
			code, out, _ = self.live()
		self.assertEqual(code, 0, out)
		self.assertIn("https://github.com/example/marketplace/pull/3", out)
		calls = self.gh_calls()
		self.assertEqual(
			[c["argv"][:3] for c in calls],
			[["pr", "list", "--repo"], ["pr", "edit", "https://github.com/example/marketplace/pull/3"]],
		)

	def test_gh_pr_list_failing_opens_nothing(self):
		with mock.patch.dict(os.environ, {"GH_LIST_FAILS": "1"}):
			code, out, _ = self.live()
		self.assertEqual(code, 3, out)
		self.assertIn("gh pr list", out)
		self.assertEqual([c["argv"][:2] for c in self.gh_calls()], [["pr", "list"]])

	def test_a_failing_gate_pushes_nothing(self):
		failing = check.Outcome(
			results=[rules.Result("L4", "error", "demo_app/__init__.py", "version mismatch")]
		)
		code, out, argvs = self.live(outcome=failing)
		self.assertEqual(code, 1, out)
		self.assertIn("check --release --tag v16.0.0 fails", out)
		self.assertFalse([a for a in argvs if "push" in a])
		self.assertEqual(self.gh_calls(), [])
		self.assertEqual(git(self.fork, "branch", "--list", "example-org/demo_app"), "")

	def test_gate_runs_check_release_on_a_worktree_of_the_commit(self):
		from frappe_nix_tools.listing import registry

		sha = git(self.root, "rev-parse", "v16.0.0").strip()
		seen = {}

		def fake_run(t, options):
			seen["root"], seen["options"] = t.root, options
			self.assertTrue((t.root / ".git").is_file())  # a worktree, not the checkout
			return self.passing()

		with mock.patch.object(check, "run", side_effect=fake_run):
			gate = registry.gate(target.load(self.root), sha, "v16.0.0")
		self.assertEqual((gate.tag, gate.sha), ("v16.0.0", sha))
		self.assertNotEqual(seen["root"], self.root)
		self.assertEqual((seen["options"].release, seen["options"].tag), (True, "v16.0.0"))
		self.assertFalse(seen["root"].exists())
		self.assertEqual(len(git(self.root, "worktree", "list").splitlines()), 1)

	def push_fork_branch(self, *, behind: bool) -> str:
		"""The fork branch with the release of v16.0.0 on it, on an older upstream main when ``behind``."""
		code, out, _ = self.live()
		self.assertEqual(code, 0, out)
		if behind:
			work = self.remotes / "upstream-work"
			subprocess.run(
				["git", "clone", "-q", str(self.remotes / "example" / "marketplace"), str(work)], check=True
			)
			(work / "apps" / "other.json").write_text('{"name": "other", "releases": [], "moved": true}\n')
			git(work, "commit", "-q", "-am", "upstream moves on")
			git(work, "push", "-q", "origin", "HEAD:main")
		self.gh_log.unlink()
		return out

	def test_refresh_does_nothing_when_the_fork_branch_is_current(self):
		self.push_fork_branch(behind=False)
		code, out = self.registry("--refresh", "--dry-run", "--upstream", "example/marketplace")
		self.assertEqual(code, 0, out)
		self.assertIn("is up to date with example/marketplace main; nothing to do", out)

	def test_refresh_rebuilds_a_behind_branch_and_says_no_gate_ran(self):
		self.push_fork_branch(behind=True)
		with mock.patch.object(check, "run") as gate_run:
			code, out = self.registry("--refresh", "--dry-run", "--upstream", "example/marketplace")
		self.assertEqual(code, 0, out)
		gate_run.assert_not_called()
		sha = git(self.root, "rev-parse", "v16.0.0").strip()
		# Upstream still does not list the app, so the rebuilt branch onboards it again.
		self.assertIn("title: demo_app: onboard and 16.0.0", out)
		self.assertIn(f"- 16.0.0 at `{sha[:12]}` on `version-16`", out)
		self.assertIn("Release gate: none ran in this update (--refresh rebuilds the branch", out)
		self.assertIn("Semgrep baseline: not checked in this update.", out)
		self.assertNotIn("passed", out)

	def test_behind(self):
		from frappe_nix_tools.listing import registry

		clone = self.remotes / "clone"
		registry.fresh_clone(clone, "example/marketplace", "example-org/demo_app")
		self.assertFalse(
			registry.behind(clone, "Example-Org/marketplace", "example-org/demo_app")
		)  # no branch
		self.push_fork_branch(behind=True)
		self.assertFalse(
			registry.behind(clone, "Example-Org/marketplace", "example-org/demo_app")
		)  # clone predates
		fresh = self.remotes / "clone-2"
		registry.fresh_clone(fresh, "example/marketplace", "example-org/demo_app")
		self.assertTrue(registry.behind(fresh, "Example-Org/marketplace", "example-org/demo_app"))

	def test_dry_run_body_says_the_gate_was_skipped(self):
		code, out = self.registry("--dry-run", "--onboard", "--no-check", "--upstream", "example/marketplace")
		self.assertEqual(code, 0, out)
		self.assertIn("Release gate: none ran in this update (--no-check).", out)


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
			PRODUCT_PROFILE.replace("publish = true\n", "publish = true\napproved = true\n"),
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
		for argv in (("listing", "check"), ("listing", "readme", "--check"), ("icon", "check")):
			code, _, err = self.fn(*argv)
			self.assertEqual(code, 0, err)
			self.assertIn("module is off", err)

	def test_rules_module_shape(self):
		self.assertEqual(rules.LISTING, "marketplace/listing.toml")


class TestGetappStoreTrees(unittest.TestCase):
	"""L9 builds frappe's wheel from a copy of its pinned tree; on a NixOS runner that is the
	store path, read-only with every mtime 1970, and flit_core's wheel failed with ``ZIP does
	not support timestamps before 1980`` (Avunu/jwt_bearer_auth#19)."""

	def setUp(self) -> None:
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.tmp = Path(tmp.name)
		self.store = self.tmp / "store" / "hash-source"
		(self.store / "frappe").mkdir(parents=True)
		(self.store / "frappe" / "__init__.py").write_text('__version__ = "16.0.0"\n')
		(self.store / "pyproject.toml").write_text('[project]\nname = "frappe"\n')
		(self.store / "frappe" / "link.py").symlink_to("__init__.py")
		for path in (*self.store.rglob("*"), self.store):
			if not path.is_symlink():
				os.utime(path, (1, 1))
				path.chmod(0o555 if path.is_dir() else 0o444)

	def test_checkout_is_writable_with_zip_safe_mtimes(self) -> None:
		dest = self.tmp / "bench" / "apps" / "frappe"
		getapp._checkout(self.store, dest, "https://github.com/frappe/frappe")
		self.assertTrue((dest / ".git").is_dir())
		self.assertTrue((dest / "frappe" / "link.py").is_symlink())
		with zipfile.ZipFile(self.tmp / "frappe.whl", "w") as whl:
			for path in sorted(dest.rglob("*")):
				if path.is_file() and not path.is_symlink() and ".git" not in path.parts:
					whl.write(path, path.relative_to(dest))  # ValueError for a 1970 mtime
					self.assertTrue(path.stat().st_mode & 0o200, path)
		(dest / "frappe" / "new.py").write_text("")

	def test_export_gives_the_app_fresh_mtimes(self) -> None:
		with mock.patch.object(
			baseline.repo, "ls_files", return_value=["pyproject.toml", "frappe/__init__.py"]
		):
			baseline.export(self.store, self.tmp / "app")
		for rel in ("pyproject.toml", "frappe/__init__.py"):
			zipfile.ZipInfo.from_file(self.tmp / "app" / rel)

	def test_runner_sets_source_date_epoch(self) -> None:
		with mock.patch.dict(os.environ, {}, clear=False):
			os.environ.pop("SOURCE_DATE_EPOCH", None)
			env = getapp.runner_env(self.tmp / "pilot")
			self.assertEqual(env["SOURCE_DATE_EPOCH"], getapp.ZIP_EPOCH)
			self.assertEqual(env["PYTHONPATH"], str(self.tmp / "pilot"))
			os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
			self.assertEqual(getapp.runner_env(self.tmp / "pilot")["SOURCE_DATE_EPOCH"], "1700000000")
