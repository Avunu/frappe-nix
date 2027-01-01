"""The dependency commands (frappe_nix_tools.deps): what the
shell tests (tests/node-modules.sh, node-locks.sh, bench-patches.sh,
setup-requirements.sh, bench-update.sh, update-deps.sh, relock.sh) reach only
indirectly — the fingerprint's bytes against the bash pipeline it replaces,
argument parsing, the unbuildable-entry rules, the stamp's format, the patch
list's reading, remote matching, and the configuration schemas.
"""

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from frappe_nix_tools import bench_cli
from frappe_nix_tools.bench_config import parse
from frappe_nix_tools.cli_config import ConfigError, load_dataclass
from frappe_nix_tools.deps import (
	bench_patches,
	node_locks,
	node_modules,
	relock,
	setup_requirements,
	update,
	update_deps,
)
from frappe_nix_tools.deps.config import RelockConfig

DEPS = {
	"appsWithNode": ["alpha"],
	"appMode": False,
	"lockDir": "nix",
	"nodeVerify": "/bin/frappe-nix-node-verify",
	"nodeModules": "/bin/frappe-nix-node-modules",
	"nodeLocks": "/bin/frappe-nix-node-locks",
	"nodeNestedFrontendExcludes": [],
	"requirementsCheck": "/lib/requirements-check.py",
}
APPS = {
	"bench": "bench",
	"python": "python3",
	"workspace": "/bin/frappe-nix-workspace",
	"sources": "/bin/frappe-nix-sources",
	"buildDepsSync": None,
	"renameTool": "/lib/frappe_rename_app.py",
	"renamedApps": [],
	"replacedApps": [],
}
RESTORE = {
	"enable": False,
	"fetch": "frappe-nix-backup-fetch",
	"secretsEnv": None,
	"prefix": "",
	"files": "none",
	"carryConfigKeys": [],
	"migrate": False,
	"neutralize": False,
	"requireDevguard": True,
	"devguard": True,
	"devData": {"command": "/bin/dev-data", "url": None, "project": "acme"},
}


@contextlib.contextmanager
def chdir(path):
	old = os.getcwd()
	os.chdir(path)
	try:
		yield
	finally:
		os.chdir(old)


def write(root: Path, rel: str, text: str) -> None:
	path = root / rel
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(text)


class TestFingerprint(unittest.TestCase):
	"""The sentinel a bench already has was written by the bash: the fingerprint
	must be the same bytes, or every app reinstalls once after the upgrade."""

	BASH = (
		'find -H "apps/$1" \\( -name node_modules -o -name .git -o -name .frappe-nix'
		" -o -name .devenv -o -name .direnv \\) -prune -o"
		" \\( -name package.json -o -name yarn.lock \\) -print0"
		" | LC_ALL=C sort -z | xargs -0 -r sha256sum | sha256sum | cut -d' ' -f1"
	)

	def bash(self, app: str) -> str:
		return subprocess.run(
			["bash", "-c", self.BASH, "fp", app], check=True, capture_output=True, text=True
		).stdout.strip()

	@unittest.skipUnless(shutil.which("bash") and shutil.which("sha256sum"), "needs bash and coreutils")
	def test_matches_the_bash_pipeline(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			write(root, "apps/alpha/package.json", '{"name":"alpha"}\n')
			write(root, "apps/alpha/yarn.lock", "# lock\n")
			write(root, "apps/alpha/desk/package.json", "{}\n")
			write(root, "apps/alpha/Desk/package.json", "{}\n")  # C order: upper case first
			write(root, "apps/alpha/node_modules/x/package.json", "{}\n")
			write(root, "apps/alpha/.frappe-nix/bench/apps/frappe/package.json", "{}\n")
			write(root, "apps/alpha/weird\\name/package.json", "{}\n")  # sha256sum escapes it
			write(root, "apps/alpha/README.md", "not a manifest\n")
			repo = root / "repo"
			write(repo, "package.json", "{}\n")
			write(repo, "ui/yarn.lock", "# ui\n")
			(root / "apps/gamma").symlink_to(repo)
			(root / "apps/empty").mkdir()
			with chdir(root):
				for app in ("alpha", "gamma", "empty"):
					with self.subTest(app=app):
						self.assertEqual(node_modules.fingerprint(app), self.bash(app))

	def test_prunes_and_follows_only_the_start(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			write(root, "apps/a/package.json", "{}\n")
			with chdir(root):
				before = node_modules.fingerprint("a")
				write(root, "apps/a/node_modules/p/package.json", "{}\n")
				write(root, "apps/a/.git/package.json", "{}\n")
				self.assertEqual(node_modules.fingerprint("a"), before)
				write(root, "apps/a/sub/yarn.lock", "x\n")
				self.assertNotEqual(node_modules.fingerprint("a"), before)

	def test_usage(self):
		err = io.StringIO()
		with contextlib.redirect_stderr(err):
			self.assertEqual(node_modules.main(["/nonexistent"]), 2)
		self.assertIn("usage: frappe-nix-node-modules", err.getvalue())
		with contextlib.redirect_stderr(io.StringIO()):
			self.assertEqual(node_modules.main(["/nonexistent/bench", "a"]), 1)


class TestNodeLocksArgs(unittest.TestCase):
	def test_flags_then_positionals(self):
		a = node_locks.parse(
			["--exclude=a/x", "--exclude", "b/y", "--command=c d", "bench", "locks", "t1", "--t2"]
		)
		self.assertEqual((a.bench, a.locks, a.targets), ("bench", "locks", ["t1", "--t2"]))
		self.assertEqual((a.excludes, a.command), (["a/x", "b/y"], "c d"))
		self.assertEqual(node_locks.parse(["--", "-bench", "locks"]).bench, "-bench")
		self.assertEqual(node_locks.parse(["b", "l"]).command, "bench-update --node-locks")

	def test_usage_errors(self):
		for argv in ([], ["b"], ["-h"], ["--help", "b", "l"], ["--exclude"], ["--bogus", "b", "l"]):
			with self.subTest(argv=argv), self.assertRaises(node_locks.Usage):
				node_locks.parse(argv)
		err = io.StringIO()
		with contextlib.redirect_stderr(err):
			self.assertEqual(node_locks.main(["--bogus", "b", "l"]), 2)
		self.assertIn("unknown flag --bogus", err.getvalue())
		self.assertIn("usage: frappe-nix-node-locks", err.getvalue())


class TestUnbuildable(unittest.TestCase):
	def test_rules(self):
		lock = "\n".join(
			[
				"# yarn lockfile v1",
				"",
				"ok@1.0.0:",
				'  version "1.0.0"',
				'  resolved "https://registry.yarnpkg.com/ok/-/ok-1.0.0.tgz"',
				"  integrity sha512-xyz",
				"",
				"sha1@1.0.0:",
				'  resolved "https://registry.yarnpkg.com/s/-/s-1.0.0.tgz#0123abcd"',
				"",
				"bare@1.0.0:",
				'  resolved "https://registry.yarnpkg.com/b/-/b-1.0.0.tgz"',
				"",
				'"g@git+https://x/g":',
				'  resolved "git+https://x/g#0123abcdef"',
				"",
				'"u@git+https://x/u":',
				'  resolved "git+https://x/u"',
				"",
				"c@1.0.0:",
				'  resolved "https://codeload.github.com/o/r/tar.gz/0123abc"',
				"",
				"cu@1.0.0:",
				'  resolved "https://codeload.github.com/o/r/tar.gz/main"',
				"",
				'"l@link:../l":',
				'  version "0.0.0"',
				"",
				"nores@1.0.0:",
				'  version "1.0.0"',
			]
		)
		self.assertEqual(
			node_locks.unbuildable(lock),
			[
				"bare@1.0.0: no integrity and no #hash on https://registry.yarnpkg.com/b/-/b-1.0.0.tgz",
				'"u@git+https://x/u": a git dependency without a commit: git+https://x/u',
				"cu@1.0.0: a git dependency without a commit: https://codeload.github.com/o/r/tar.gz/main",
				'"l@link:../l": a file:/link: dependency, which a generated lock cannot cover'
				" (a target with a link: dependency builds from the yarn.lock it ships)",
				"nores@1.0.0: no resolved URL",
			],
		)

	def test_stamp_is_jq_s(self):
		self.assertEqual(
			node_locks.stamp_text({"yarn.lock": "b", "package.json": "a", "forced": True}),
			'{\n  "forced": true,\n  "package.json": "a",\n  "yarn.lock": "b"\n}\n',
		)

	def test_discovery(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			write(root, "apps/a/package.json", "{}")
			write(root, "apps/a/desk/package.json", "{}")
			write(root, "apps/a/sub/package.json", "{}")
			write(root, "apps/a/skip/package.json", "{}")
			write(root, "apps/a/node_modules/package.json", "{}")
			write(root, "apps/a/.hidden/package.json", "{}")
			write(root, "apps/a/.gitmodules", '[submodule "sub"]\n\tpath = sub\n')
			write(root, "apps/b/hooks.py", "")
			with chdir(root):
				gen = node_locks.Generator(node_locks.parse(["--exclude=a/skip", ".", "locks"]))
				# a/.hidden is a frontend as Nix sees it: readDir lists dot-directories, and a
				# package.json one level down needs no lock (lib/node/default.nix candidates).
				self.assertEqual(list(gen.discover()), ["a", "a/.hidden", "a/desk"])
				self.assertEqual(gen.label, "locks")


class TestYarnWorkspaceMembersGetNoFallback(unittest.TestCase):
	"""A nested frontend with no lock of its own that its app root's yarn workspace lists installs
	with the root, from the root's yarn.lock (lib/bench.nix's coveredByYarnWorkspace): no fallback is
	resolved for it. A root without a lock of its own covers nothing."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.root = Path(tmp.name)
		cwd = os.getcwd()
		self.addCleanup(os.chdir, cwd)
		os.chdir(self.root)
		write(self.root, "apps/ws/package.json", '{"workspaces": ["frontend", "packages/*"]}')
		write(self.root, "apps/ws/yarn.lock", "# yarn lockfile v1\n")
		write(self.root, "apps/ws/frontend/package.json", "{}")
		write(self.root, "apps/ws/packages/kit/package.json", "{}")
		write(self.root, "apps/ws/desk/package.json", "{}")

	def run_everything(self, *flags: str):
		gen = node_locks.Generator(node_locks.parse([*flags, ".", "locks"]))
		with mock.patch.object(gen, "generate") as generate, contextlib.redirect_stdout(io.StringIO()):
			gen.everything()
		return generate

	def test_members(self):
		gen = node_locks.Generator(node_locks.parse([".", "locks"]))
		self.assertEqual(gen.workspace_members("ws"), {"frontend", "packages/kit"})

	def test_a_member_gets_no_fallback_and_a_non_member_does(self):
		generate = self.run_everything()
		generate.assert_called_once_with("ws/desk", False)

	def test_a_root_without_its_own_lock_covers_nothing(self):
		os.remove("apps/ws/yarn.lock")
		generate = self.run_everything()
		self.assertEqual(sorted(c.args[0] for c in generate.call_args_list), ["ws", "ws/desk", "ws/frontend"])

	def test_an_excluded_member_is_no_member(self):
		gen = node_locks.Generator(node_locks.parse(["--exclude=ws/frontend", ".", "locks"]))
		self.assertEqual(gen.workspace_members("ws"), {"packages/kit"})


class TestPnpmAppsGetNoYarnFallback(unittest.TestCase):
	"""A pnpm app builds from its pnpm-lock.yaml, with a yarn.lock derived from it beside that or
	not (lib/bench.nix's lockOf): no yarn fallback is resolved for it, named or forced, and none is
	reported as unused (the Nix side's `!isPnpm t` rule). Its npm-scheme leftovers still go."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		self.root = Path(tmp.name)
		cwd = os.getcwd()
		self.addCleanup(os.chdir, cwd)
		os.chdir(self.root)
		write(self.root, "apps/pnapp/package.json", "{}")
		write(self.root, "apps/pnapp/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
		write(self.root, "apps/yapp/package.json", "{}")
		write(self.root, "apps/yapp/yarn.lock", "# yarn lockfile v1\n")

	def run_named(self, *targets: str):
		gen = node_locks.Generator(node_locks.parse([".", "locks", *targets]))
		with mock.patch.object(gen, "generate") as generate, contextlib.redirect_stdout(io.StringIO()) as out:
			gen.named(list(targets))
		return generate, out.getvalue()

	def run_everything(self):
		gen = node_locks.Generator(node_locks.parse([".", "locks"]))
		with mock.patch.object(gen, "generate") as generate, contextlib.redirect_stdout(io.StringIO()) as out:
			gen.everything()
		return generate, out.getvalue()

	def test_a_named_pnpm_app_gets_no_yarn_fallback(self):
		generate, out = self.run_named("pnapp")
		generate.assert_not_called()
		self.assertIn("pnapp builds from its pnpm-lock.yaml; no yarn fallback is resolved for it", out)

	def test_a_named_pnpm_app_with_a_derived_yarn_lock_gets_no_yarn_fallback(self):
		write(
			self.root, "apps/pnapp/yarn.lock", "# yarn lockfile v1\n# derived-from: pnpm-lock.yaml sha256=x\n"
		)
		generate, _ = self.run_named("pnapp")
		generate.assert_not_called()

	def test_a_named_yarn_app_is_resolved_over_its_own_lock(self):
		generate, _ = self.run_named("yapp")
		generate.assert_called_once_with("yapp", True)

	def test_a_pnpm_app_is_neither_resolved_nor_reported_unused(self):
		write(
			self.root, "apps/pnapp/yarn.lock", "# yarn lockfile v1\n# derived-from: pnpm-lock.yaml sha256=x\n"
		)
		write(self.root, "locks/pnapp/yarn.lock", "# a fallback an earlier run left\n")
		generate, out = self.run_everything()
		generate.assert_not_called()
		self.assertNotIn("pnapp", out)
		self.assertTrue(os.path.isfile("locks/pnapp/yarn.lock"))

	def test_a_pnpm_app_forced_by_its_stamp_gets_no_yarn_fallback(self):
		write(self.root, "locks/pnapp/source.json", '{"forced": true}\n')
		generate, out = self.run_everything()
		generate.assert_not_called()
		self.assertNotIn("is unused", out)

	def test_a_pnpm_app_with_no_yarn_lock_gets_no_fallback(self):
		generate, _ = self.run_everything()
		generate.assert_not_called()

	def test_a_pnpm_apps_npm_leftovers_still_go(self):
		write(self.root, "locks/pnapp/package-lock.json", "{}\n")
		generate, out = self.run_everything()
		generate.assert_not_called()
		self.assertFalse(os.path.exists("locks/pnapp/package-lock.json"))
		self.assertIn("pnapp (npm-based lock", out)


# The text tests/node-stamp.nix hashes too, and GOLDEN its value: lib/node-stamp.nix
# and manifest_hash must agree on both, or a stamp one writes is stale to the other.
STAMP_FIXTURE = (
	'{"name":"stamp-fixture","version":"16.5.1","description":"not part of the stamp",'
	'"scripts":{"build":"vite build"},"dependencies":{"left-pad":"^1.3.0","odd":"a/b \\"q\\" \\\\ é"},'
	'"devDependencies":{"esbuild":"~0.19.2"},"optionalDependencies":{},"resolutions":{"react":"18.2.0"},'
	'"workspaces":{"packages":["packages/*"]},"packageManager":"yarn@1.22.22"}'
)
GOLDEN = "d39a26c9aa46ac4c7f068e6a9d6628a0bdfad6b20e451368b214e17df0cce698"


class TestManifestHash(unittest.TestCase):
	def write(self, src: str, text: str) -> str:
		path = os.path.join(src, "package.json")
		with open(path, "w", encoding="utf-8") as f:
			f.write(text)
		return path

	def test_pinned_value(self):
		with tempfile.TemporaryDirectory() as tmp:
			self.assertEqual(node_locks.manifest_hash(self.write(tmp, STAMP_FIXTURE)), GOLDEN)

	def test_a_version_a_name_or_a_script_moves_nothing(self):
		with tempfile.TemporaryDirectory() as tmp:
			before = node_locks.manifest_hash(self.write(tmp, STAMP_FIXTURE))
			doc = json.loads(STAMP_FIXTURE)
			doc.update(version="16.5.2", name="renamed", description="other", scripts={})
			self.assertEqual(node_locks.manifest_hash(self.write(tmp, json.dumps(doc, indent=2))), before)

	def test_a_resolution_field_moves_it(self):
		with tempfile.TemporaryDirectory() as tmp:
			before = node_locks.manifest_hash(self.write(tmp, STAMP_FIXTURE))
			for field, value in (
				("dependencies", {"left-pad": "^1.3.1"}),
				("devDependencies", {}),
				("overrides", {"x": "1"}),
				("peerDependencies", {"react": "*"}),
				("resolutions", {"react": "18.3.0"}),
				("workspaces", ["packages/*"]),
			):
				doc = json.loads(STAMP_FIXTURE)
				doc[field] = value
				self.assertNotEqual(node_locks.manifest_hash(self.write(tmp, json.dumps(doc))), before, field)

	def test_key_order_and_spacing_do_not_matter(self):
		with tempfile.TemporaryDirectory() as tmp:
			doc = json.loads(STAMP_FIXTURE)
			shuffled = dict(reversed(list(doc.items())))
			self.assertEqual(
				node_locks.manifest_hash(self.write(tmp, json.dumps(shuffled, indent=4))), GOLDEN
			)

	def test_no_resolution_fields_hash_the_empty_object(self):
		with tempfile.TemporaryDirectory() as tmp:
			self.assertEqual(
				node_locks.manifest_hash(self.write(tmp, '{"name":"x"}')),
				hashlib.sha256(b"{}").hexdigest(),
			)

	def test_a_whole_file_stamp_matches_while_the_file_is_unchanged(self):
		with tempfile.TemporaryDirectory() as src:
			self.write(src, STAMP_FIXTURE)
			want = node_locks.stamp(src, False)
			self.assertEqual(want, {"package.json": GOLDEN})
			whole = {"package.json": hashlib.sha256(STAMP_FIXTURE.encode("utf-8")).hexdigest()}
			self.assertTrue(node_locks.stamp_matches(want, want, src))
			self.assertTrue(node_locks.stamp_matches(whole, want, src))
			self.assertFalse(node_locks.stamp_matches({"package.json": "0" * 64}, want, src))
			self.assertFalse(node_locks.stamp_matches(None, want, src))
			self.write(src, STAMP_FIXTURE.replace('"16.5.1"', '"16.5.2"'))
			self.assertFalse(node_locks.stamp_matches(whole, node_locks.stamp(src, False), src))


class TestBenchPatches(unittest.TestCase):
	def test_entries(self):
		self.assertEqual(
			bench_patches.entries("# c\n  a  \n\n\t# indented\nb #2\nlast"),
			["a", "b #2", "last"],
		)

	def test_reconcile(self):
		with tempfile.TemporaryDirectory() as tmp:
			shipped = Path(tmp, "shipped")
			shipped.write_text("a\nb\nc\n")
			self.assertIsNone(bench_patches.reconcile(str(Path(tmp, "missing")), tmp))
			Path(tmp, "patches.txt").write_text("\nb\n  \n")
			self.assertEqual(bench_patches.reconcile(str(shipped), tmp), 2)
			self.assertEqual(Path(tmp, "patches.txt").read_text(), "b\na\nc\n")
			self.assertEqual(bench_patches.reconcile(str(shipped), tmp), 0)
			self.assertEqual(sorted(os.listdir(tmp)), ["patches.txt", "shipped"])

	def test_usage(self):
		with contextlib.redirect_stderr(io.StringIO()):
			self.assertEqual(bench_patches.main([]), 2)


class TestSetupRequirements(unittest.TestCase):
	def test_parse(self):
		self.assertEqual(setup_requirements.parse([]), (True, True, False))
		self.assertEqual(setup_requirements.parse(["--node", "--check", "--dev"]), (True, False, True))
		self.assertEqual(setup_requirements.parse(["--python"]), (False, True, False))
		out = io.StringIO()
		with contextlib.redirect_stdout(out), self.assertRaises(setup_requirements._Exit) as e:
			setup_requirements.parse(["--node", "--help", "--bogus"])
		self.assertEqual(e.exception.status, 0)
		self.assertTrue(out.getvalue().startswith("Usage: bench setup requirements"))
		with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(setup_requirements._Exit) as e:
			setup_requirements.parse(["--bogus", "--help"])
		self.assertEqual(e.exception.status, 2)

	def test_help_needs_no_configuration(self):
		out = io.StringIO()
		with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as e:
			bench_cli.main(["setup-requirements", "--help"])
		self.assertEqual(e.exception.code, 0)
		self.assertIn("--check  report only", out.getvalue())


class TestConfig(unittest.TestCase):
	def test_deps_section(self):
		cfg = parse({"restore": RESTORE, "apps": APPS, "deps": DEPS}).deps
		self.assertEqual(cfg.apps_with_node, ["alpha"])
		self.assertEqual(cfg.requirements_check, "/lib/requirements-check.py")

	def test_unknown_and_missing_keys_fail(self):
		with self.assertRaisesRegex(ConfigError, r"config\.deps: unknown key\(s\): nodeLockz"):
			parse({"restore": RESTORE, "apps": APPS, "deps": {**DEPS, "nodeLockz": "x"}})
		partial = dict(DEPS)
		del partial["appMode"]
		with self.assertRaisesRegex(ConfigError, r"config\.deps: missing key\(s\): appMode"):
			parse({"restore": RESTORE, "apps": APPS, "deps": partial})
		with self.assertRaisesRegex(ConfigError, r"appsWithNode\[0\]: expected a string"):
			parse({"restore": RESTORE, "apps": APPS, "deps": {**DEPS, "appsWithNode": [1]}})


class TestUpdateArgs(unittest.TestCase):
	def steps(self, *argv, app_mode=False):
		p = update.parse(list(argv), app_mode=app_mode)
		return (p.pull, p.migrate, p.build, p.node_locks, p.targets)

	def test_flags_switch_steps_off_in_turn(self):
		self.assertEqual(self.steps(), (True, True, True, False, []))
		self.assertEqual(self.steps("--pull"), (True, False, False, False, []))
		self.assertEqual(self.steps("--migrate"), (False, True, False, False, []))
		self.assertEqual(self.steps("--build"), (False, False, True, False, []))
		self.assertEqual(self.steps("--node-locks", "a", "b/c"), (False, False, False, True, ["a", "b/c"]))
		# As the bash read them: each flag turns others off, so two modes cancel.
		self.assertEqual(self.steps("--migrate", "--build"), (False, False, False, False, []))
		self.assertEqual(self.steps("--node-locks", "--pull"), (False, False, False, True, []))
		self.assertEqual(self.steps(app_mode=True), (False, True, True, False, []))

	def test_refusals(self):
		for argv, status in (
			(["--bogus"], 1),
			(["-"], 1),
			(["frappe"], 1),
			(["--help"], 0),
			(["-h", "--bogus"], 0),
		):
			with (
				self.subTest(argv=argv),
				contextlib.redirect_stdout(io.StringIO()),
				contextlib.redirect_stderr(io.StringIO()),
				self.assertRaises(update._Exit) as e,
			):
				update.parse(argv, app_mode=False)
			self.assertEqual(e.exception.status, status)
		err = io.StringIO()
		with contextlib.redirect_stderr(err), self.assertRaises(update._Exit):
			update.parse(["--node-locks"], app_mode=True, lock_dir="locks")
		self.assertIn("locks/node-locks/ is generated", err.getvalue())


class TestRelock(unittest.TestCase):
	def test_parse(self):
		a = relock.parse(["--upgrade-package", "x", "--uv-only"])
		self.assertEqual((a.uv, a.locks, a.uv_args, a.targets), (True, False, ["--upgrade-package", "x"], []))
		a = relock.parse(["--node-locks", "beta", "alpha/desk", "--x"])
		self.assertEqual(
			(a.uv, a.locks, a.uv_args, a.targets), (False, True, ["--x"], ["beta", "alpha/desk"])
		)
		with contextlib.redirect_stderr(io.StringIO()) as err:
			self.assertFalse(relock.parse(["--node-hashes"]).uv)
		self.assertIn("now --node-locks", err.getvalue())
		with self.assertRaises(relock._Help):
			relock.parse(["--uv-only", "-h"])

	def test_help_names_each_modes_files(self):
		self.assertIn("locks/uv.lock", relock.help_text("locks"))
		self.assertIn("Run it from the bench root", relock.help_text(None))

	def test_config(self):
		data = {
			"appMode": True,
			"nodeLocks": "/bin/frappe-nix-node-locks",
			"nodeNestedFrontendExcludes": ["a/b"],
			"buildDepsSync": None,
			"workspace": "/nix/store/w",
			"lockDir": "nix",
			"workspaceTool": None,
			"template": None,
		}
		cfg = load_dataclass(RelockConfig, data, "relock")
		self.assertEqual((cfg.workspace, cfg.node_nested_frontend_excludes), ("/nix/store/w", ["a/b"]))
		with self.assertRaisesRegex(ConfigError, r"relock: missing key\(s\): lockDir"):
			load_dataclass(RelockConfig, {k: v for k, v in data.items() if k != "lockDir"}, "relock")


class TestUpdateDeps(unittest.TestCase):
	def test_arguments(self):
		with contextlib.redirect_stdout(io.StringIO()) as out:
			self.assertEqual(update_deps.main(["--help"]), 0)
		self.assertIn("Usage: update-deps", out.getvalue())
		with contextlib.redirect_stderr(io.StringIO()) as err:
			self.assertEqual(update_deps.main(["--bogus"]), 2)
		self.assertIn("unexpected argument '--bogus'", err.getvalue())

	def test_dashes_reach_the_command(self):
		self.assertTrue({"update", "update-deps", "restore", "provision"} <= bench_cli.KEEP_DASHES)

	def test_a_pnpm_app_is_not_installed_with_yarn(self):
		"""A yarn install would rewrite a pnpm app's derived yarn.lock and unmark it, so the app
		gets none, in app mode and in a bench alike."""
		with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
			write(Path(tmp), "apps/pnapp/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
			write(
				Path(tmp),
				"apps/pnapp/yarn.lock",
				"# yarn lockfile v1\n# derived-from: pnpm-lock.yaml sha256=x\n",
			)
			write(Path(tmp), "apps/yapp/yarn.lock", "# yarn lockfile v1\n")
			with (
				mock.patch.object(update_deps.proc, "attempt", return_value=0) as attempt,
				contextlib.redirect_stdout(io.StringIO()) as out,
			):
				self.assertEqual(update_deps.node_installs(["pnapp", "yapp"], app_mode=True), [])
				attempt.assert_called_once_with(["yarn", "install"], cwd="apps/yapp")
				self.assertIn("skipped: pnapp (a pnpm app, installed with pnpm)", out.getvalue())
				attempt.reset_mock()
				update_deps.node_installs(["yapp"], app_mode=False)
				attempt.assert_called_once_with(["yarn", "install", "--pure-lockfile"], cwd="apps/yapp")

	def test_a_failed_yarn_install_is_reported(self):
		with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
			write(Path(tmp), "apps/yapp/yarn.lock", "# yarn lockfile v1\n")
			with (
				mock.patch.object(update_deps.proc, "attempt", return_value=1),
				contextlib.redirect_stdout(io.StringIO()),
			):
				self.assertEqual(
					update_deps.node_installs(["yapp"], app_mode=True), ["yarn install in apps/yapp"]
				)


PNPM_INSTALL = ["pnpm", "install", "--frozen-lockfile"]
YARN_INSTALL = ["yarn", "install", "--frozen-lockfile"]


class TestInstallCommand(unittest.TestCase):
	"""node_modules.install_command: the manager an app's lockfiles name. A pnpm-lock.yaml
	beside a yarn.lock is pnpm's only as nix-devops's lib.node reads it: the yarn.lock
	is pnpm-to-yarn's derivation, its marker names the pnpm lock's sha256 (the first marker
	line decides), and the package.json declares pnpm in devEngines.packageManager."""

	def setUp(self):
		tmp = tempfile.TemporaryDirectory()
		self.addCleanup(tmp.cleanup)
		cwd = os.getcwd()
		self.addCleanup(os.chdir, cwd)
		os.chdir(tmp.name)
		os.makedirs("apps/suite")
		self.write("package.json", '{"name": "suite"}')

	def write(self, name: str, text: str) -> None:
		with open(f"apps/suite/{name}", "w", encoding="utf-8", newline="") as f:
			f.write(text)

	def remove(self, name: str) -> None:
		os.remove(f"apps/suite/{name}")

	def pnpm_lock(self, text: str = "lockfileVersion: '9.0'\n") -> None:
		self.write("pnpm-lock.yaml", text)

	def marker(self, lock: str = "pnpm-lock.yaml") -> str:
		digest = hashlib.sha256(Path(f"apps/suite/{lock}").read_bytes()).hexdigest()
		return f"# yarn lockfile v1\n# derived-from: pnpm-lock.yaml sha256={digest}\n"

	def declare(self, doc: dict) -> None:
		self.write("package.json", json.dumps({"name": "suite", **doc}))

	def assertRefused(self, pattern: str) -> None:
		with self.assertRaisesRegex(node_modules.Refused, pattern):
			node_modules.install_command("suite")

	def test_a_yarn_or_a_pnpm_lock_alone_picks_its_manager(self):
		self.write("yarn.lock", "# yarn lockfile v1\n")
		self.assertEqual(node_modules.install_command("suite"), YARN_INSTALL)
		self.remove("yarn.lock")
		self.pnpm_lock()
		self.assertEqual(node_modules.install_command("suite"), PNPM_INSTALL)

	def test_a_pnpm_app_with_an_unreadable_manifest_is_refused_with_the_reason(self):
		self.pnpm_lock()
		self.write("package.json", "{not json")
		self.assertRefused("apps/suite/package.json is not readable JSON")

	def test_a_pnpm_app_whose_manifest_is_not_an_object_is_refused(self):
		self.pnpm_lock()
		self.write("package.json", "[]")
		self.assertRefused("apps/suite/package.json is not a JSON object")

	def test_a_lockless_app_is_yarns_as_before(self):
		self.assertEqual(node_modules.install_command("suite"), YARN_INSTALL)

	def test_a_derived_yarn_lock_installs_with_pnpm(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.declare({"devEngines": {"packageManager": {"name": "pnpm", "version": "12.10.1"}}})
		self.assertEqual(node_modules.install_command("suite"), PNPM_INSTALL)

	def test_a_derived_pair_with_no_declaration_installs_with_pnpm(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.assertEqual(node_modules.install_command("suite"), PNPM_INSTALL)

	def test_a_pnpm_lock_alone_declaring_another_manager_is_refused(self):
		# lib.node refuses a declaration that disagrees with the lock, derived or not.
		self.pnpm_lock()
		self.declare({"packageManager": "yarn@1.22.22"})
		self.assertRefused(r"names yarn .*but its lockfile is pnpm-lock.yaml")

	def test_an_unmarked_yarn_lock_is_refused_with_the_fix(self):
		self.pnpm_lock()
		self.write("yarn.lock", "# yarn lockfile v1\n")
		self.assertRefused(
			r"yarn\.lock beside pnpm-lock\.yaml is not generated from it.*pnpm-to-yarn convert"
		)

	def test_a_marker_that_names_an_earlier_pnpm_lock_is_stale(self):
		self.pnpm_lock("lockfileVersion: '9.0'\n")
		self.write("yarn.lock", self.marker())
		self.pnpm_lock("lockfileVersion: '9.0'\n# bumped\n")
		self.assertRefused(r"yarn\.lock is stale; run pnpm-to-yarn convert")

	def test_the_first_marker_line_decides(self):
		self.pnpm_lock()
		stale = self.marker().replace(self.marker().splitlines()[1][-64:], "0" * 64)
		self.write("yarn.lock", stale + self.marker())
		self.assertRefused("is stale")

	def test_a_marker_with_a_carriage_return_does_not_match(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker().replace("\n", "\r\n"))
		self.assertRefused("not generated from it")

	def test_packagemanager_naming_pnpm_beside_a_derived_yarn_lock_is_refused(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.declare({"packageManager": "pnpm@12.10.1"})
		self.assertRefused(r"packageManager, which yarn 1 refuses.*devEngines\.packageManager instead")

	def test_another_declared_manager_beside_a_derived_yarn_lock_is_refused(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.declare({"packageManager": "yarn@1.22.22"})
		self.assertRefused("names yarn .*but its lockfile is pnpm-lock.yaml")

	def test_yarn_berry_declared_beside_a_derived_yarn_lock_is_refused(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.declare({"devEngines": {"packageManager": {"name": "yarn", "version": "4.1.0"}}})
		self.assertRefused("yarn berry")

	def test_every_other_multi_lockfile_folder_is_refused(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.write("package-lock.json", "{}\n")
		self.assertRefused(
			r"has package-lock\.json and pnpm-lock\.yaml and yarn\.lock; one folder installs with one package manager"
		)

	def test_a_pnpm_lock_beside_another_lock_is_refused(self):
		# Not the derived pair, so refused as lib.node refuses it, whatever the other lock is.
		self.pnpm_lock()
		self.write("package-lock.json", "{}\n")
		self.assertRefused("has package-lock.json and pnpm-lock.yaml; one folder installs")
		self.remove("package-lock.json")
		self.write("bun.lock", "{}\n")
		self.assertRefused("has bun.lock and pnpm-lock.yaml; one folder installs")

	def test_a_yarn_lock_beside_an_npm_or_bun_lock_is_refused(self):
		self.write("yarn.lock", "# yarn lockfile v1\n")
		self.write("package-lock.json", "{}\n")
		self.assertRefused("has package-lock.json and yarn.lock; one folder installs")
		self.remove("package-lock.json")
		self.write("bun.lockb", "{}\n")
		self.assertRefused("has bun.lockb and yarn.lock; one folder installs")

	def test_a_bun_or_npm_lock_alone_is_refused(self):
		# yarn 1 would resolve such an app afresh, and the shell installs from pnpm or yarn locks only.
		self.write("bun.lock", "{}\n")
		self.assertRefused(r"apps/suite/bun\.lock is not a lockfile the dev shell installs from")
		self.remove("bun.lock")
		self.write("package-lock.json", "{}\n")
		self.assertRefused(r"apps/suite/package-lock\.json is not a lockfile the dev shell installs from")

	def test_a_lockless_app_with_dependencies_is_refused(self):
		self.declare({"dependencies": {"left-pad": "1.3.0"}})
		self.assertRefused("has dependencies and no lockfile, so nothing says which versions")
		self.declare({"devDependencies": {"typescript": "5.4.5"}})
		self.assertRefused("has dependencies and no lockfile")
		self.declare({"optionalDependencies": {"fsevents": "2.3.3"}})
		self.assertRefused("has dependencies and no lockfile")

	def test_a_lockless_app_with_empty_dependencies_is_yarns_as_before(self):
		self.declare({"dependencies": {}, "devDependencies": {}})
		self.assertEqual(node_modules.install_command("suite"), YARN_INSTALL)

	def test_the_derivation_must_be_the_pnpm_lock_as_it_is_now(self):
		self.pnpm_lock()
		self.write("yarn.lock", self.marker())
		self.assertEqual(node_modules.install_command("suite"), PNPM_INSTALL)
		self.pnpm_lock("lockfileVersion: '9.0'\n# edited\n")
		self.assertRefused("is stale")


if __name__ == "__main__":
	unittest.main()
