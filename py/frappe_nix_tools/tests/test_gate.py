"""``frappe-nix gate lint|typecheck|marketplace`` on the fixture app, outside GitHub Actions
(spec S43, §4.2, §7 N4 "gate commands").

The fixture (tests/fixtures/standards-app) is copied into a git repository of its own.
``uv``, ``yarn`` and ``pnpm`` are stubs on PATH that log their arguments (and fail when the log
line matches ``$STUB_FAIL``), and the pinned trees (``pin-path``) are a temporary
directory, so no test needs the network; ``sync --check`` runs for real.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from frappe_nix_tools.commands import gate
from frappe_nix_tools.common import appgates
from frappe_nix_tools.common.report import ConfigError
from helpers import run_cli
from scaffold_helpers import git

# frappe-nix's fixture app: the checkout's, or FRAPPE_NIX_FIXTURE where the tests run without
# one (the package build's source is py/frappe_nix_tools alone; tests/standards/ci.nix sets it).
FIXTURE = Path(
	os.environ.get("FRAPPE_NIX_FIXTURE")
	or Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "standards-app"
)

STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
if [ -n "${STUB_FAIL:-}" ]; then
  case "$(basename "$0") $*" in *"$STUB_FAIL"*) exit 1 ;; esac
fi
# yarn --cwd and pnpm --dir installs create <dir>/node_modules, as they do: EROFS in a store tree.
case "$(basename "$0") $1 $3" in
  "yarn --cwd install" | "pnpm --dir install") mkdir -p "$2/node_modules" || exit 1 ;;
esac
exit 0
"""


@unittest.skipUnless(FIXTURE.is_dir(), "needs the fixture app (FRAPPE_NIX_FIXTURE)")
class GateCase(unittest.TestCase):
	def setUp(self) -> None:
		self._tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self._tmp.cleanup)
		tmp = Path(self._tmp.name)
		self.root = tmp / "app"
		shutil.copytree(FIXTURE, self.root, symlinks=True)
		for path in (self.root, *self.root.rglob("*")):
			if not path.is_symlink():
				path.chmod(path.stat().st_mode | 0o200)  # writable, also when copied from the Nix store
		bin_dir = tmp / "bin"
		bin_dir.mkdir()
		for name in ("uv", "yarn", "pnpm"):
			(bin_dir / name).write_text(STUB)
			(bin_dir / name).chmod(0o755)
		self.log = tmp / "stub.log"
		self.log.write_text("")
		self.pins = tmp / "pins"
		(self.pins / "rules").mkdir(parents=True)
		env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
		env.update(
			{
				"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
				"STUB_LOG": str(self.log),
				"FRAPPE_NIX_OFFLINE": "1",
				"GIT_CONFIG_GLOBAL": os.devnull,
				"HOME": str(tmp),
			}
		)
		for key in ("STUB_FAIL", "FRAPPE_PATH", "FRAPPE_NIX_ALLOW_SKEW", "BASE_SHA", "CI"):
			env.pop(key, None)
		patcher = mock.patch.dict(os.environ, env, clear=True)
		patcher.start()
		self.addCleanup(patcher.stop)
		patcher = mock.patch.object(gate, "pin_path", return_value=self.pins)
		patcher.start()
		self.addCleanup(patcher.stop)
		git(self.root, "init", "-q", "-b", "develop")
		self.commit()

	def commit(self) -> None:
		git(self.root, "add", "-A")
		git(self.root, "commit", "-q", "--allow-empty", "-m", "fixture")

	def gate(self, name: str, *args: str) -> tuple[int, dict, str]:
		code, out, err = run_cli("gate", name, *args, cwd=self.root)
		report = json.loads((self.root / ".dev-dist" / "gate" / f"{name}.json").read_text())
		return code, report, out + err

	@staticmethod
	def steps(report: dict) -> dict[str, dict]:
		return {s["name"]: s for s in report["steps"]}

	def calls(self) -> list[str]:
		return self.log.read_text().splitlines()

	def set_module(self, module: str, on: bool) -> None:
		text = (self.root / "pyproject.toml").read_text()
		text += f"\n[tool.frappe-nix.{module}]\nenable = {'true' if on else 'false'}\n"
		(self.root / "pyproject.toml").write_text(text)
		self.commit()


class TestLint(GateCase):
	def test_fixture_passes(self) -> None:
		code, report, out = self.gate("lint")
		self.assertEqual(code, 0, out)
		steps = self.steps(report)
		self.assertEqual(steps["sync-check"]["status"], "ok", out)
		self.assertEqual(steps["prek"]["status"], "ok")
		self.assertEqual(steps["semgrep"]["status"], "ok")
		self.assertEqual(steps["customizations"]["status"], "skipped")
		self.assertIn("test-utils is off", steps["customizations"]["reason"])
		self.assertEqual(steps["ratchet"]["status"], "skipped")
		self.assertEqual(steps["ci-lint"]["status"], "skipped")
		calls = self.calls()
		self.assertTrue(any("prek run --all-files --show-diff-on-failure" in c for c in calls), calls)
		semgrep = [c for c in calls if " semgrep scan " in c]
		self.assertEqual(len(semgrep), 2, calls)
		self.assertIn(str(self.pins / "rules"), semgrep[0])
		self.assertIn("test-correctness.yml", semgrep[1])

	def test_base_runs_the_ratchet(self) -> None:
		head = git(self.root, "rev-parse", "HEAD").strip()
		code, report, out = self.gate("lint", "--base", head)
		self.assertEqual(code, 0, out)
		self.assertEqual(self.steps(report)["ratchet"]["status"], "ok")

	def test_push_skips_the_ratchet(self) -> None:
		with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "push"}):
			_code, report, _out = self.gate("lint")
		self.assertIn("push", self.steps(report)["ratchet"]["reason"])

	def test_a_failing_step_fails_the_gate_after_all_steps(self) -> None:
		with mock.patch.dict(os.environ, {"STUB_FAIL": "prek run"}):
			code, report, out = self.gate("lint")
		self.assertEqual(code, 1, out)
		steps = self.steps(report)
		self.assertEqual(steps["prek"]["status"], "failed")
		self.assertEqual(steps["semgrep"]["status"], "ok")
		self.assertEqual(report["status"], "failed")

	def test_module_off_is_skipped(self) -> None:
		self.set_module("semgrep", False)
		_code, report, _out = self.gate("lint")
		self.assertEqual(self.steps(report)["semgrep"]["status"], "skipped")
		self.assertIn("semgrep is off", self.steps(report)["semgrep"]["reason"])
		self.assertFalse(any(" semgrep scan " in c for c in self.calls()))

	def test_a_dependabot_entry_without_cooldown_fails(self) -> None:
		"""§7 N4: a planted entry in the updates region, where zizmor would not see it."""
		self.assertEqual(self.steps(self.gate("lint")[1])["dependabot-cooldown"]["status"], "ok")
		path = self.root / ".github" / "dependabot.yml"
		path.write_text(
			path.read_text().replace(
				"  # frappe-nix:local-begin updates\n",
				"  # frappe-nix:local-begin updates\n  - package-ecosystem: npm\n    directory: /planted\n"
				"    schedule:\n      interval: weekly\n",
			)
		)
		self.commit()
		code, report, out = self.gate("lint")
		self.assertEqual(code, 1, out)
		step = self.steps(report)["dependabot-cooldown"]
		self.assertEqual(step["status"], "failed")
		self.assertIn("npm /planted", step["reason"])

	def test_ci_lint_script_runs(self) -> None:
		pkg = json.loads((self.root / "package.json").read_text())
		pkg["scripts"]["ci:lint"] = "true"
		(self.root / "package.json").write_text(json.dumps(pkg))
		self.commit()
		_code, report, _out = self.gate("lint")
		self.assertEqual(self.steps(report)["ci-lint"]["status"], "ok")
		self.assertIn("yarn -s ci:lint", self.calls())


class TestPackageManager(GateCase):
	"""A pnpm app's script steps run through pnpm, and a pnpm frappe tree installs with pnpm."""

	def use_pnpm(self) -> None:
		(self.root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
		self.commit()

	def test_typecheck_runs_through_pnpm(self) -> None:
		self.use_pnpm()
		code, report, out = self.gate("typecheck")
		self.assertEqual(code, 0, out)
		self.assertEqual(self.steps(report)["typecheck"]["status"], "ok")
		self.assertIn("pnpm -s run typecheck", self.calls())
		self.assertNotIn("yarn -s typecheck", self.calls())

	def test_ci_lint_runs_through_pnpm(self) -> None:
		pkg = json.loads((self.root / "package.json").read_text())
		pkg["scripts"]["ci:lint"] = "true"
		(self.root / "package.json").write_text(json.dumps(pkg))
		self.use_pnpm()
		_code, report, _out = self.gate("lint")
		self.assertEqual(self.steps(report)["ci-lint"]["status"], "ok")
		self.assertIn("pnpm -s run ci:lint", self.calls())
		self.assertNotIn("yarn -s ci:lint", self.calls())

	def test_frappe_tree_with_a_pnpm_lock_installs_with_pnpm(self) -> None:
		path = self.root / "pyproject.toml"
		path.write_text(
			path.read_text().replace(
				"[tool.frappe-nix]\n", "[tool.frappe-nix]\nfrappe-node-modules = true\n", 1
			)
		)
		self.commit()
		tree = Path(self._tmp.name) / "frappe"
		tree.mkdir()
		(tree / "package.json").write_text('{"name": "frappe"}\n')
		(tree / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
		with mock.patch.dict(os.environ, {"FRAPPE_PATH": str(tree)}):
			code, report, out = self.gate("typecheck")
		self.assertEqual(code, 0, out)
		self.assertEqual(self.steps(report)["frappe-node-modules"]["status"], "ok", out)
		self.assertIn(f"pnpm --dir {tree} install --frozen-lockfile --ignore-scripts", self.calls())
		self.assertFalse([c for c in self.calls() if c.startswith("yarn --cwd")], self.calls())


class TestCommandForManager(unittest.TestCase):
	def test_yarn_app(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			self.assertEqual(gate.run_script(root, "ci:lint"), ["yarn", "-s", "ci:lint"])
			self.assertEqual(
				gate.run_bin(root, "frappe-types", "--help"), ["yarn", "-s", "frappe-types", "--help"]
			)

	def test_pnpm_app(self) -> None:
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp)
			(root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
			self.assertEqual(gate.run_script(root, "ci:lint"), ["pnpm", "-s", "run", "ci:lint"])
			self.assertEqual(
				gate.run_bin(root, "frappe-types", "--help"), ["pnpm", "-s", "exec", "frappe-types", "--help"]
			)


class TestTypecheck(GateCase):
	def test_fixture_passes(self) -> None:
		code, report, out = self.gate("typecheck")
		self.assertEqual(code, 0, out)
		steps = self.steps(report)
		self.assertEqual(steps["frappe-path"]["status"], "ok")
		self.assertEqual(steps["typecheck"]["status"], "ok")
		self.assertIn("yarn -s typecheck", self.calls())
		for name in ("frappe-node-modules", "unchecked-js", "js-unit", "doctypes", "ci-typecheck"):
			self.assertEqual(steps[name]["status"], "skipped", name)

	def test_typescript_off_skips_its_steps(self) -> None:
		self.set_module("typescript", False)
		_code, report, _out = self.gate("typecheck")
		steps = self.steps(report)
		for name in ("typecheck", "frappe-node-modules", "doctypes", "audit-consumer"):
			self.assertEqual(steps[name]["status"], "skipped", name)
			self.assertIn("typescript is off", steps[name]["reason"])
		self.assertNotIn("yarn -s typecheck", self.calls())

	def frappe_node_modules_on(self) -> None:
		path = self.root / "pyproject.toml"
		path.write_text(
			path.read_text().replace(
				"[tool.frappe-nix]\n", "[tool.frappe-nix]\nfrappe-node-modules = true\n", 1
			)
		)
		self.commit()

	def read_only_tree(self) -> Path:
		"""A frappe tree as the Nix store holds it: read-only, every mtime 1970."""
		tree = Path(self._tmp.name) / "store" / "hash-source"
		(tree / "frappe").mkdir(parents=True)
		(tree / "package.json").write_text('{"name": "frappe"}\n')
		(tree / "frappe" / "__init__.py").write_text("")
		for path in (*tree.rglob("*"), tree):
			os.utime(path, (1, 1))
			path.chmod(0o555 if path.is_dir() else 0o444)
		if os.access(tree, os.W_OK):
			self.skipTest("a read-only directory is writable here (running as root?)")
		return tree

	def test_node_modules_never_go_into_a_read_only_frappe_path(self) -> None:
		"""On a NixOS runner FRAPPE_PATH is the store path: EROFS (carbon_theme#101)."""
		self.frappe_node_modules_on()
		ro = self.read_only_tree()
		with mock.patch.dict(os.environ, {"FRAPPE_PATH": str(ro)}):
			code, report, out = self.gate("typecheck")
		self.assertEqual(code, 0, out)
		step = self.steps(report)["frappe-node-modules"]
		self.assertEqual(step["status"], "ok", out)
		copy = self.root / ".dev-dist" / "frappe-path" / ro.name
		self.assertIn("read-only", step["reason"])
		self.assertFalse((ro / "node_modules").exists())
		self.assertTrue((copy / "node_modules").is_dir())
		self.assertEqual((copy / "package.json").read_text(), '{"name": "frappe"}\n')
		self.assertIn(
			f"yarn --cwd {copy} install --frozen-lockfile --ignore-scripts --non-interactive", self.calls()
		)

	def test_frappe_path_is_writable_when_node_modules_are_installed(self) -> None:
		ro = self.read_only_tree()
		seen: list[bool] = []

		def pin(name: str, lock: Path, *, writable: bool = False) -> Path:
			seen.append(writable)
			return self.pins if writable else ro

		with mock.patch.object(gate, "pin_path", side_effect=pin):
			_code, report, out = self.gate("typecheck")
			self.assertEqual(seen, [False])
			self.frappe_node_modules_on()
			seen.clear()
			code, report, out = self.gate("typecheck")
		self.assertEqual(code, 0, out)
		self.assertEqual(seen, [True])
		self.assertEqual(self.steps(report)["frappe-node-modules"]["reason"], "")
		self.assertTrue((self.pins / "node_modules").is_dir())

	def test_js_unit_without_tests_fails(self) -> None:
		pkg = json.loads((self.root / "package.json").read_text())
		pkg["scripts"]["test:unit"] = "vitest run"
		(self.root / "package.json").write_text(json.dumps(pkg))
		self.commit()
		code, report, _out = self.gate("typecheck")
		self.assertEqual(code, 1)
		self.assertEqual(self.steps(report)["js-unit"]["status"], "failed")


class TestTypecheckPnpmApp(GateCase):
	"""A pnpm app's nested frontends are its workspace's members, installed once with the app's pnpm
	install (locks.md): the gate checks them with pnpm, never with yarn (spec §5, the CI gates install
	with the manager the app's lock names)."""

	def setUp(self) -> None:
		super().setUp()
		bin_dir = self.log.parent / "bin"
		(bin_dir / "pnpm").write_text(STUB)
		(bin_dir / "pnpm").chmod(0o755)
		(self.root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
		(self.root / "desk").mkdir()
		(self.root / "desk" / "package.json").write_text(
			json.dumps({"name": "desk", "scripts": {"typecheck": "tsc --noEmit"}})
		)
		self.commit()

	def test_a_nested_frontend_is_installed_and_checked_with_pnpm(self) -> None:
		_code, report, out = self.gate("typecheck")
		self.assertEqual(self.steps(report)["nested"]["status"], "ok", out)
		calls = self.calls()
		self.assertIn("pnpm --dir desk install --frozen-lockfile", calls)
		self.assertIn("pnpm --dir desk run typecheck", calls)
		self.assertEqual([c for c in calls if c.startswith("yarn --cwd desk")], [], calls)


class TestGenRegistry(GateCase):
	"""The doctypes step's command: frappe-types' ``gen-registry``, with the required siblings."""

	def app(self, siblings: str, required: str) -> gate.AppConfig:
		pyproject = self.root / "pyproject.toml"
		pyproject.write_text(pyproject.read_text().replace("siblings = []", f"siblings = {siblings}"))
		hooks = self.root / "standards_fixture" / "hooks.py"
		hooks.write_text(hooks.read_text().replace("required_apps = []", f"required_apps = {required}"))
		return gate.load_app(self.root)

	def test_no_siblings(self) -> None:
		cmd = gate.gen_registry(self.app("[]", "[]"), Path("B"))
		self.assertEqual(
			cmd,
			[
				"yarn", "-s", "frappe-types", "gen-registry", "--bench", "B", "--app", "standards_fixture",
				"--out", "types/doctypes.d.ts", "--check",
			],
		)  # fmt: skip

	def test_only_required_siblings_are_typed_in_full(self) -> None:
		cmd = gate.gen_registry(self.app('["erpnext", "hrms"]', '["erpnext"]'), Path("B"))
		self.assertIn("gen-registry", cmd)
		self.assertEqual(cmd[cmd.index("--include-siblings") + 1], "erpnext")

	def test_test_only_siblings_are_left_out(self) -> None:
		cmd = gate.gen_registry(self.app('["erpnext", "hrms"]', "[]"), Path("B"))
		self.assertNotIn("--include-siblings", cmd)

	def test_without_check_it_writes_the_same_file(self) -> None:
		app = self.app('["erpnext", "hrms"]', '["erpnext"]')
		self.assertEqual(
			[*gate.gen_registry(app, Path("B"), check=False), "--check"], gate.gen_registry(app, Path("B"))
		)


class TestRelockDoctypes(GateCase):
	"""``frappe-nix ci relock-doctypes``: relock-plan's doctypes step, the gate's without ``--check`` (§4.5)."""

	def setUp(self) -> None:
		super().setUp()
		self.output = Path(self._tmp.name) / "github-output"
		self.output.write_text("")
		patcher = mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.output)})
		patcher.start()
		self.addCleanup(patcher.stop)
		# minibench clones frappe from the network: here it is the logging stub too.
		patcher = mock.patch.object(gate, "frappe_nix", side_effect=lambda *a: ["yarn", "frappe-nix", *a])
		patcher.start()
		self.addCleanup(patcher.stop)

	def track(self) -> Path:
		path = self.root / "types" / "doctypes.d.ts"
		path.parent.mkdir(exist_ok=True)
		path.write_text("// committed\n")
		self.commit()
		return path

	def relock(self, *args: str) -> tuple[int, str]:
		code, out, err = run_cli("ci", "relock-doctypes", *args, cwd=self.root)
		return code, out + err

	def test_untracked_is_a_no_op(self) -> None:
		code, out = self.relock()
		self.assertEqual(code, 0, out)
		self.assertIn("types/doctypes.d.ts is not tracked", out)
		self.assertEqual(self.output.read_text(), "doctypes=false\n")
		self.assertEqual(self.calls(), [])

	def test_untracked_loads_no_profile(self) -> None:
		with mock.patch.object(appgates, "load", side_effect=ConfigError("profile unreachable")) as load:
			code, out = self.relock("--probe")
		self.assertEqual(code, 0, out)
		self.assertEqual(self.output.read_text(), "doctypes=false\n")
		load.assert_not_called()

	def test_typescript_off_is_a_no_op(self) -> None:
		self.track()
		self.set_module("typescript", False)
		code, out = self.relock("--probe")
		self.assertEqual(code, 0, out)
		self.assertIn("typescript is off", out)
		self.assertEqual(self.output.read_text(), "doctypes=false\n")

	def test_probe_runs_nothing(self) -> None:
		self.track()
		code, out = self.relock("--probe")
		self.assertEqual((code, out.strip()), (0, "doctypes=true"))
		self.assertEqual(self.output.read_text(), "doctypes=true\n")
		self.assertEqual(self.calls(), [])

	def test_regenerates_with_the_gates_command(self) -> None:
		self.track()
		code, out = self.relock()
		self.assertEqual(code, 0, out)
		_code, report, out = self.gate("typecheck")
		self.assertEqual(self.steps(report)["doctypes"]["status"], "ok", out)
		bench = self.root.resolve() / ".dev-dist" / "minibench"
		minibench = f"yarn frappe-nix minibench --mode doctypes --dest {bench}"
		gen = [c for c in self.calls() if " gen-registry " in c]
		self.assertEqual(self.calls().count(minibench), 2, self.calls())
		self.assertEqual(len(gen), 2, self.calls())
		self.assertNotIn("--check", gen[0])
		self.assertEqual(f"{gen[0]} --check", gen[1])

	def test_a_failure_keeps_the_committed_file(self) -> None:
		path = self.track()
		partial = ["sh", "-c", "echo partial > types/doctypes.d.ts; exit 1"]
		with mock.patch.object(gate, "gen_registry", return_value=partial):
			code, out = self.relock()
		self.assertEqual(code, 1, out)
		self.assertIn("not regenerated", out)
		self.assertEqual(path.read_text(), "// committed\n")

	def test_a_config_error_leaves_the_file_alone(self) -> None:
		path = self.track()
		with mock.patch.object(gate, "gen_registry", side_effect=ConfigError("bad hooks.py")):
			code, out = self.relock()
		self.assertEqual(code, 2, out)
		self.assertIn("bad hooks.py", out)
		self.assertEqual(path.read_text(), "// committed\n")
		self.assertEqual(self.output.read_text(), "")

	def test_a_minibench_failure_runs_no_gen_registry(self) -> None:
		self.track()
		with mock.patch.dict(os.environ, {"STUB_FAIL": "minibench"}):
			code, out = self.relock()
		self.assertEqual(code, 1, out)
		self.assertIn("minibench exit 1", out)
		self.assertFalse(any("gen-registry" in c for c in self.calls()))


class TestMarketplace(GateCase):
	def test_listing_off_is_skipped(self) -> None:
		code, report, out = self.gate("marketplace")
		self.assertEqual(code, 0, out)
		self.assertEqual(self.steps(report)["listing"]["status"], "skipped")

	def test_unknown_gate_is_exit_2(self) -> None:
		code, _out, _err = run_cli("gate", "test", cwd=self.root)
		self.assertEqual(code, 2)


class TestSummary(unittest.TestCase):
	def test_step_summary_table(self) -> None:
		table = gate.summary("lint", [gate.Step("prek", "", "failed", "exit 1 | x")])
		self.assertIn("| prek | — | failed: exit 1 \\| x |", table)


class TestSelfInvocation(unittest.TestCase):
	"""The steps that run frappe-nix itself (sync-check, ratchet, minibench, listing)."""

	def test_runs_this_package_whatever_the_environment(self) -> None:
		# A dev shell's PYTHONPATH and the working directory can't put a module ahead of
		# ours, and the child carries this process's sys.path (Nix's console script sets
		# it inside the script, so its bare interpreter can't import the package).
		with tempfile.TemporaryDirectory() as tmp:
			shadow = Path(tmp) / "frappe_nix_tools"
			shadow.mkdir()
			(shadow / "__init__.py").write_text("raise SystemExit('shadowed')\n")
			env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": tmp}
			done = subprocess.run(
				gate.frappe_nix("ratchet", "--help"),
				cwd=tmp,
				env=env,
				capture_output=True,
				text=True,
				check=False,
			)
		self.assertEqual(done.returncode, 0, done.stderr)
		self.assertIn("frappe-nix ratchet", done.stdout)


if __name__ == "__main__":
	unittest.main()
