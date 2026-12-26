"""A bench on the standards (spec §11): one table, one in-tree app, synced and checked as one."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import yaml
from frappe_nix_tools.app_tools import frappe_test
from frappe_nix_tools.commands import compat, inline_app, minibench
from frappe_nix_tools.common import appgates, benches, config
from frappe_nix_tools.common.report import ConfigError
from frappe_nix_tools.product import PRODUCT
from frappe_nix_tools.scaffold import manifest
from helpers import run_cli
from scaffold_helpers import HOOKS, INIT, flake_lock, git, write_profile
from standards_core.common import config as core_config

BENCH = """[project]
name = "demo-bench"
version = "0.1.0"
requires-python = ">=3.14"

[tool.uv.workspace]
members = ["apps/*"]

[tool.frappe-nix]
schema = 1
kind = "bench"
profile = "{profile}"
frappe-major = 16
repo = "example/demo-bench"
"""

APP = """[project]
name = "demo_app"
authors = [{ name = "Example Org", email = "apps@example.org" }]
description = "A demo app"
requires-python = ">=3.14"
dynamic = ["version"]
dependencies = []

[build-system]
requires = ["flit_core >=3.4,<4"]
build-backend = "flit_core.buildapi"

[tool.coverage.report]
fail_under = 50

[tool.frappe-nix]
schema = 1
"""

FLAKE = """{
  inputs = {
    frappe-nix.url = "github:Avunu/frappe-nix/release";
  };
  outputs = { ... }: { };
}
"""


class BenchCase(unittest.TestCase):
	profile = "recommended"

	def setUp(self) -> None:
		self._tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self._tmp.cleanup)
		work = Path(self._tmp.name).resolve()
		env = {"FRAPPE_NIX_OFFLINE": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ALLOW_PROTOCOL": "file"}
		patch = mock.patch.dict(os.environ, env)
		patch.start()
		self.addCleanup(patch.stop)
		for key in ("FRAPPE_NIX_ALLOW_SKEW", "GITHUB_HEAD_REF", "CI"):
			os.environ.pop(key, None)
		self.frappe = work / "frappe"
		self.frappe.mkdir()
		git(self.frappe, "init", "-q", "-b", "version-16")
		(self.frappe / "frappe").mkdir()
		(self.frappe / "frappe/modules.txt").write_text("Core\n")
		(self.frappe / "frappe/hooks.py").write_text("")
		(self.frappe / ".pre-commit-config.yaml").write_text("repos: []\n")
		git(self.frappe, "add", "-A")
		git(self.frappe, "commit", "-qm", "frappe")
		self.root = work / "bench"
		self.root.mkdir()
		self.app = self.root / "apps/demo_app"
		git(self.root, "init", "-q", "-b", "main")
		self.write("pyproject.toml", BENCH.replace("{profile}", self.profile))
		self.write("flake.nix", FLAKE)
		self.write("flake.lock", json.dumps(flake_lock([])))
		self.write(".gitignore", "**/public/*\n**/logs/*\n**/private/*\n/env\n")
		self.write("apps/demo_app/pyproject.toml", APP)
		self.write("apps/demo_app/demo_app/__init__.py", INIT.replace("16.0.0", "16.2.0"))
		self.write("apps/demo_app/demo_app/hooks.py", HOOKS.format(required="[]"))
		self.write("apps/demo_app/demo_app/modules.txt", "Demo App\n")
		git(self.root, "submodule", "--quiet", "add", "-b", "version-16", str(self.frappe), "apps/frappe")
		self.commit()

	def write(self, rel: str, text: str) -> None:
		path = self.root / rel
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(text)

	def read(self, rel: str) -> str:
		return (self.root / rel).read_text()

	def commit(self) -> None:
		git(self.root, "add", "-A")
		git(self.root, "commit", "-q", "--allow-empty", "-m", "test")

	def fn(self, *argv: str, cwd: Path | None = None) -> tuple[int, str, str]:
		return run_cli(*argv, cwd=cwd or self.root)

	def synced(self) -> None:
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		floors = manifest.load().floors["uv"]
		packages = "".join(
			f'\n[[package]]\nname = "{n}"\nversion = "{v}"\n' for n, v in sorted(floors.items())
		)
		self.write("tools/uv.lock", f'version = 1\nrevision = 3\nrequires-python = ">=3.14"\n{packages}')
		pkg = json.loads(self.read("apps/demo_app/package.json"))
		lock = "# yarn lockfile v1\n"
		for field in ("dependencies", "devDependencies"):
			for name, spec in (pkg.get(field) or {}).items():
				lock += f'\n"{name}@{spec}":\n  version "0.0.0"\n'
		self.write("apps/demo_app/yarn.lock", lock)
		self.commit()
		code, out, err = self.fn("sync", "--check")
		self.assertEqual(code, 0, out + err)


class TestResolution(BenchCase):
	def test_the_app_inherits_the_bench(self):
		app = appgates.load(self.app)
		self.assertEqual(app.cfg["kind"], "bench-app")
		self.assertEqual(app.cfg["frappe-major"], 16)
		self.assertEqual((app.integration, app.release_branch), ("main", "release"))
		self.assertEqual(app.cfg["site"], "demo-bench-test.localhost")
		self.assertEqual([m for m in ("listing", "readme", "dependabot") if app.modules[m]], [])
		self.assertTrue(app.modules["python-lint"])

	def test_both_resolvers_agree(self):
		for root in (self.root, self.app):
			with self.subTest(root=root.name):
				checkout = PRODUCT.hooks.load_checkout(root)
				core = core_config.resolve_doc(PRODUCT, checkout.config, root=root, checkout=checkout)
				own = config.resolve(root / "pyproject.toml")
				self.assertEqual(core.modules, own.modules)
				drop = ("site",)
				self.assertEqual(
					{k: v for k, v in core.cfg.items() if k not in drop},
					{k: v for k, v in own.cfg.items() if k not in drop},
				)

	def test_the_app_may_not_contradict_the_bench(self):
		self.write("apps/demo_app/pyproject.toml", APP + "frappe-major = 15\n")
		with self.assertRaisesRegex(ConfigError, "frappe-major is the bench's"):
			appgates.load(self.app)
		self.write("apps/demo_app/pyproject.toml", APP + "frappe-major = 16\n")
		self.assertEqual(appgates.load(self.app).cfg["frappe-major"], 16)

	def test_the_app_may_turn_on_what_a_bench_turns_off(self):
		self.write("apps/demo_app/pyproject.toml", APP + "\n[tool.frappe-nix.listing]\nenable = true\n")
		self.assertTrue(appgates.load(self.app).modules["listing"])

	def test_config_in_the_app(self):
		for cwd in (self.app, self.app / "demo_app"):
			self.assertEqual(self.fn("config", "frappe-major", cwd=cwd)[:2], (0, "16\n"))
		self.assertEqual(self.fn("config", "modules.tests", cwd=self.app)[1], "true\n")
		self.assertEqual(self.fn("config", "modules.tests")[1], "false\n")
		self.assertEqual(self.fn("config", "releases.branching")[1], "main+release\n")
		code, out, _ = self.fn("config", "--pyproject", "apps/demo_app/pyproject.toml", "kind")
		self.assertEqual((code, out), (0, "bench-app\n"))

	def test_pin_path_is_the_submodule(self):
		code, out, err = self.fn("pin-path", "frappe", cwd=self.app)
		self.assertEqual((code, out.strip()), (0, str(self.root / "apps/frappe")), err)

	def test_one_in_tree_app(self):
		self.assertEqual(benches.in_tree(self.root), ["demo_app"])
		self.write("apps/other/pyproject.toml", APP.replace("demo_app", "other"))
		self.commit()
		with self.assertRaisesRegex(ConfigError, "has 2"):
			benches.app_root(self.root)

	def test_a_submodule_is_never_the_app(self):
		self.assertIsNone(benches.owner(self.root / "apps/frappe"))
		self.assertEqual(benches.at(self.app / "demo_app"), self.root)
		self.assertIsNone(benches.at(self.root / "apps/frappe"))


class TestSync(BenchCase):
	def test_what_each_side_gets(self):
		self.synced()
		files = set(git(self.root, "ls-files").split())
		for path in (
			".github/workflows/ci.yml",
			".github/dependabot.yml",
			"tools/pyproject.toml",
			"committed.toml",
			"release-please-config.json",
			".pre-commit-config.yaml",
			"apps/demo_app/.pre-commit-config.yaml",
			"apps/demo_app/.oxlintrc.json",
			"apps/demo_app/package.json",
		):
			self.assertIn(path, files)
		for path in files:
			self.assertFalse(path.startswith(("apps/demo_app/.github/", "apps/demo_app/tools/")), path)
		for path in (
			"package.json",
			".oxlintrc.json",
			".github/workflows/release.yml",
			"apps/demo_app/flake.nix",
			"apps/demo_app/release-please-config.json",
		):
			self.assertNotIn(path, files)
		self.assertEqual(self.read("flake.nix"), FLAKE)
		self.assertNotIn("dev-dependencies", self.read("pyproject.toml"))

	def test_sync_from_the_app_covers_the_bench(self):
		self.synced()
		self.write("committed.toml", "changed = true\n")
		code, out, _ = self.fn("sync", "--check", cwd=self.app)
		self.assertEqual(code, 1)
		self.assertIn("committed.toml", out)
		self.write("apps/demo_app/.oxlintrc.json", "{}\n")
		_, out, _ = self.fn("sync", "--check")
		self.assertIn("apps/demo_app/.oxlintrc.json", out)

	def test_only_is_relative_to_the_bench(self):
		code, _, err = self.fn("sync", "--write", "--only", "apps/demo_app/.oxlintrc.json", cwd=self.app)
		self.assertEqual(code, 0, err)
		self.assertTrue((self.app / ".oxlintrc.json").is_file())
		self.assertFalse((self.root / "committed.toml").exists())

	def test_ci(self):
		self.synced()
		doc = yaml.safe_load(self.read(".github/workflows/ci.yml"))
		jobs = doc["jobs"]
		self.assertEqual(jobs["lint"]["with"]["app-root"], "apps/demo_app")
		release = jobs["release"]
		self.assertEqual(sorted(release["needs"]), sorted(set(jobs) - {"release"}))
		self.assertIn("lint", release["needs"])
		self.assertIn("test", release["needs"])
		self.assertEqual(release["with"]["release-branch"], "release")
		self.assertIn("refs/heads/main", release["if"])
		updates = yaml.safe_load(self.read(".github/dependabot.yml"))["updates"]
		seen = {(u["package-ecosystem"], u["directory"]) for u in updates}
		self.assertIn(("npm", "/apps/demo_app"), seen)
		self.assertIn(("pre-commit", "/apps/demo_app"), seen)
		self.assertFalse({"nix", "gitsubmodule"} & {e for e, _ in seen})
		names = [g for u in updates for g in u.get("groups", {})]
		self.assertFalse([n for n in names if "/" in n])

	def test_one_version(self):
		self.synced()
		self.assertEqual(json.loads(self.read(".release-please-manifest.json")), {".": "16.2.0"})
		package = json.loads(self.read("release-please-config.json"))["packages"]["."]
		self.assertEqual(package["release-type"], "simple")
		self.assertEqual(
			[e["path"] for e in package["extra-files"]],
			["apps/demo_app/demo_app/__init__.py", "apps/demo_app/package.json"],
		)
		self.assertEqual(compat.violations(self.app), [])
		self.write(".release-please-manifest.json", '{".": "16.3.0"}\n')
		self.assertTrue(any("C5" in v for v in compat.violations(self.app)))

	def test_compat_reads_the_submodules(self):
		self.synced()
		self.write(".gitmodules", self.read(".gitmodules").replace("version-16", "version-15"))
		self.assertTrue(any("C3 .gitmodules" in v for v in compat.violations(self.app)))

	def test_the_app_tools_are_the_benchs(self):
		self.synced()
		self.assertIn("--project ../../tools ruff", self.read("apps/demo_app/.pre-commit-config.yaml"))
		self.assertNotIn("commit-msg", self.read("apps/demo_app/.pre-commit-config.yaml"))
		self.assertIn("commit-msg", self.read(".pre-commit-config.yaml"))
		deps = tomllib.loads(self.read("tools/pyproject.toml"))["project"]["dependencies"]
		self.assertLessEqual({"ruff", "zizmor", "committed", "prek"}, set(deps))

	def test_the_benchs_ignores_do_not_hide_the_apps_source(self):
		self.synced()
		self.write("apps/demo_app/demo_app/public/js/new.js", "")
		self.write("apps/demo_app/demo_app/logs/new.py", "")
		status = git(self.root, "status", "--porcelain", "-uall")
		self.assertIn("public/js/new.js", status)
		self.assertIn("demo_app/logs/new.py", status)
		self.write("apps/demo_app/demo_app/public/dist/x.js", "")
		self.assertNotIn("public/dist", git(self.root, "status", "--porcelain", "-uall"))

	def test_misplaced_files(self):
		self.synced()
		self.write("apps/demo_app/.github/workflows/own.yml", "name: own\n")
		self.commit()
		code, out, _ = self.fn("sync", "--check")
		self.assertEqual(code, 1)
		self.assertIn("apps/demo_app/.github/workflows/own.yml", out)

	def test_a_sibling_must_be_a_submodule(self):
		self.synced()
		self.write(
			"apps/demo_app/pyproject.toml",
			self.read("apps/demo_app/pyproject.toml").replace(
				"[tool.frappe-nix]\n", '[tool.frappe-nix]\nsiblings = ["erpnext"]\n'
			),
		)
		self.assertIn("sibling erpnext is no submodule", self.fn("sync", "--check")[1])

	def test_nothing_is_written_when_one_side_is_invalid(self):
		self.write("apps/demo_app/package.json", "[]\n")
		code, _, _ = self.fn("sync", "--write")
		self.assertEqual(code, 2)
		self.assertFalse((self.root / "committed.toml").exists())

	def test_an_error_is_a_document_in_ci(self):
		self.write("apps/demo_app/pyproject.toml", APP + "frappe-major = 15\n")
		code, out, _ = self.fn("sync", "--check", "--format", "json")
		self.assertEqual(code, 2)
		self.assertTrue(json.loads(out))

	def test_a_module_turned_off_in_the_app_is_retracted(self):
		self.synced()
		self.assertIn("lint", json.loads(self.read("apps/demo_app/package.json"))["scripts"])
		text = self.read("apps/demo_app/pyproject.toml")
		self.write("apps/demo_app/pyproject.toml", text + "\n[tool.frappe-nix.js]\nenable = false\n")
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		self.assertFalse((self.app / ".oxlintrc.json").exists())
		self.assertNotIn("lint", json.loads(self.read("apps/demo_app/package.json"))["scripts"])


class TestOrgProfile(BenchCase):
	profile = "./.standards-profile"

	def test_the_bench_overlay(self):
		text = (
			'schema = 1\nname = "example-org"\nextends = "recommended@1.0"\n'
			'[org]\npublisher = "Example Org"\nemail = "apps@example.org"\nlicense = "MIT"\n'
			"[listing]\nenable = true\n[commits]\nsubject-length = 80\n"
			'[bench.commits]\nsubject-length = 90\n[bench.releases]\nversion-scheme = "frappe-major"\n'
		)
		write_profile(self.root, text=text)
		(self.root / ".standards-profile/templates/SECURITY.md.j2").unlink()
		self.commit()
		self.assertEqual(self.fn("config", "commits.subject-length")[1], "90\n")
		self.assertEqual(self.fn("config", "commits.subject-length", cwd=self.app)[1], "90\n")
		self.assertEqual(self.fn("config", "releases.version-scheme")[1], "frappe-major\n")
		self.assertEqual(self.fn("config", "modules.listing", cwd=self.app)[1], "false\n")
		self.synced()


class TestMinibench(BenchCase):
	def test_customizations_is_a_worktree_of_the_bench(self):
		dest = self.app / ".dev-dist/minibench"
		for _ in range(2):
			self.assertEqual(minibench.build(self.app, "customizations", dest), [])
		self.assertTrue((dest / "apps/demo_app/demo_app/hooks.py").is_file())
		self.assertEqual((dest / "sites/apps.txt").read_text(), "frappe\ndemo_app\n")
		self.assertEqual(minibench.build(self.app, "doctypes", dest), [])
		self.assertTrue((dest / "apps/demo_app/demo_app/hooks.py").is_file())
		self.assertEqual(git(self.root, "worktree", "list").count("\n"), 1)

	def test_a_directory_that_is_no_minibench_is_kept(self):
		dest = self.root / "mine"
		(dest / "work").mkdir(parents=True)
		with self.assertRaisesRegex(ConfigError, "no mini-bench"):
			minibench.build(self.app, "customizations", dest)
		self.assertTrue((dest / "work").is_dir())


class TestInlineApp(BenchCase):
	"""``frappe-nix inline-app``, on the fixture bench with its app still a submodule."""

	def setUp(self) -> None:
		super().setUp()
		if shutil.which("git-filter-repo") is None:
			self.skipTest("git filter-repo is not on PATH")
		source = self.root.parent / "demo_app"
		(self.app).rename(source)
		git(self.root, "add", "-A")
		text = (source / "pyproject.toml").read_text()
		own = 'profile = "recommended"\nfrappe-major = 16\nsite = "demo.localhost"\nrepo-policy.enable = false\n'
		(source / "pyproject.toml").write_text(text + own)
		(source / "demo_app/public").mkdir()
		(source / "demo_app/public/a.js").write_text("")
		(source / ".github/workflows").mkdir(parents=True)
		(source / ".github/workflows/ci.yml").write_text("name: ci\n")
		(source / "flake.nix").write_text("{ }\n")
		(source / "CHANGELOG.md").write_text("# Changelog\n")
		(source / ".gitignore").write_text("node_modules\n")
		git(source, "init", "-q", "-b", "develop")
		git(source, "add", "-A")
		git(source, "commit", "-qm", "style: format (#14)")
		first = git(source, "rev-parse", "HEAD").strip()
		(source / ".git-blame-ignore-revs").write_text(f"{first}  # style\n")
		git(source, "add", "-A")
		git(source, "commit", "-qm", "feat: a thing\n\nCloses #3, not other/repo#4")
		self.write("pyproject.toml", BENCH.split("[tool.frappe-nix]")[0])
		git(self.root, "submodule", "--quiet", "add", str(source), "apps/demo_app")
		git(self.app, "remote", "set-url", "origin", "https://github.com/example/demo_app.git")
		self.commit()
		for key, value in (("user.name", "t"), ("user.email", "t@example.com")):
			git(self.root, "config", key, value)
		(self.app / "node_modules").mkdir()
		(self.app / "node_modules/kept").write_text("")

	def test_inline(self):
		code, _, err = self.fn("inline-app", "demo_app")
		self.assertEqual(code, 0, err)
		self.assertEqual(benches.in_tree(self.root), ["demo_app"])
		self.assertEqual(list(benches.submodules(self.root)), ["frappe"])
		files = git(self.root, "ls-files").split()
		self.assertIn("apps/demo_app/demo_app/public/a.js", files)
		self.assertNotIn("apps/demo_app/flake.nix", files)
		self.assertNotIn("apps/demo_app/.github/workflows/ci.yml", files)
		self.assertIn("CHANGELOG.md", files)
		self.assertTrue((self.app / "node_modules/kept").is_file())
		self.assertTrue((self.root / ".git/modules/apps/demo_app").is_dir())
		log = git(self.root, "log", "--format=%B", "--", "apps/demo_app/demo_app/hooks.py")
		self.assertIn("style: format (example/demo_app#14)", log)
		message = git(self.root, "log", "--format=%B")
		self.assertIn("Closes example/demo_app#3, not other/repo#4", message)
		self.assertEqual(len(git(self.root, "log", "-1", "--format=%P").split()), 2)
		blame = self.read(".git-blame-ignore-revs").split()[0]
		self.assertIn("style: format", git(self.root, "log", "-1", "--format=%s", blame))
		table = tomllib.loads(self.read("pyproject.toml"))["tool"]["frappe-nix"]
		self.assertEqual((table["kind"], table["frappe-major"]), ("bench", 16))
		self.assertEqual(table["repo-policy"], {"enable": False})
		self.assertEqual(table["releases"]["bootstrap-sha"], git(self.root, "rev-parse", "HEAD").strip())
		self.assertEqual(
			tomllib.loads(self.read("apps/demo_app/pyproject.toml"))["tool"]["frappe-nix"], {"schema": 1}
		)
		self.synced()

	def test_a_partial_clone_is_completed(self):
		source = self.root.parent / "demo_app"
		(source / "demo_app/public/a.js").write_text("export {};\n")
		git(source, "commit", "-qam", "feat: more")
		for key in ("uploadpack.allowFilter", "uploadpack.allowAnySHA1InWant"):
			git(source, "config", key, "true")
		clone = self.root.parent / "partial"
		git(self.root.parent, "clone", "-q", "--filter=blob:none", source.as_uri(), str(clone))
		head = git(clone, "rev-parse", "HEAD").strip()
		self.assertIn("\n?", git(clone, "rev-list", "--objects", "--missing=print", head))
		inline_app.complete(clone, head)
		self.assertNotIn("\n?", git(clone, "rev-list", "--objects", "--missing=print", head))

	def test_work_is_never_lost(self):
		(self.app / "demo_app/hooks.py").write_text("changed = 1\n")
		code, _, err = self.fn("inline-app", "demo_app")
		self.assertEqual(code, 2)
		self.assertIn("uncommitted changes", err)
		git(self.app, "checkout", "-q", "--", ".")
		self.write("new", "")
		git(self.root, "add", "new")
		self.assertIn("staged changes", self.fn("inline-app", "demo_app")[2])
		self.assertIn("demo_app", benches.submodules(self.root))


class TestFrappeTest(BenchCase):
	def run_main(self, *argv: str) -> tuple[int, str]:
		env = {
			"FRAPPE_BENCH_ROOT": str(self.root),
			"DEVENV_ROOT": str(self.root),
			"FRAPPE_SITE": "erp.example.org",
		}
		err = io.StringIO()
		with (
			mock.patch.dict(os.environ, env),
			mock.patch.object(frappe_test.Run, "run", lambda run: self.runs.append(run) or 0),
			contextlib.redirect_stderr(err),
		):
			return frappe_test.main(list(argv)), err.getvalue()

	def test_the_tests_never_get_the_benchs_site(self):
		self.runs: list = []
		self.assertEqual(self.run_main("--ci")[0], 0)
		run = self.runs[0]
		self.assertEqual((run.app, run.site), ("demo_app", "demo-bench-test.localhost"))
		self.assertEqual((run.repo, run.top), (self.app, self.root))
		self.assertEqual(run.out, self.app / ".dev-dist/test")
		code, err = self.run_main("--ci", "--site", "erp.example.org")
		self.assertEqual(code, frappe_test.EX_USAGE)
		self.assertIn("the bench's own site", err)
		self.assertEqual(len(self.runs), 1)


if __name__ == "__main__":
	unittest.main()
