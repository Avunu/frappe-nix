"""The lock-manager step (``id: yarn-lock``) of app-lint, app-typecheck, app-deps and app-autofix, run as the
job runs it, against the dev shell's rule (deps/node_modules.py install_command).

The three workflows run one script, which names the manager the shell installs with and refuses
the lock sets the shell refuses, so CI never installs what the shell and lib.node refuse. It runs in
the app's own directory, as the job's working directory (app-root) does. Each fixture folder here
must get the same verdict from both, and the same manager when accepted."""

import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml
from frappe_nix_tools.deps import node_modules

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"
FILES = ("app-lint.yml", "app-typecheck.yml", "app-deps.yml", "app-autofix.yml")

PNPM = "lockfileVersion: '9.0'\nimporters: {}\n"
OTHER_PNPM = "lockfileVersion: '9.0'\n# bumped\n"
YARN = "# yarn lockfile v1\n"


def marker(pnpm_text: str) -> str:
	return f"# yarn lockfile v1\n# derived-from: pnpm-lock.yaml sha256={hashlib.sha256(pnpm_text.encode()).hexdigest()}\n"


def package(**extra) -> str:
	return json.dumps({"name": "fx", **extra})


DEV_PNPM = {"devEngines": {"packageManager": {"name": "pnpm", "version": "12.10.1"}}}
DEV_NPM = {"devEngines": {"packageManager": {"name": "npm", "version": "10.0.0"}}}
DEV_YARN4 = {"devEngines": {"packageManager": {"name": "yarn", "version": "4.1.0"}}}
PM_PNPM = {"packageManager": "pnpm@12.10.1"}
PM_YARN1 = {"packageManager": "yarn@1.22.22"}
DEPS = {"dependencies": {"left-pad": "1.3.0"}}

#: name: ({lockfile: text}, package.json)
FIXTURES = {
	"derived, devEngines pnpm": ({"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM)}, package(**DEV_PNPM)),
	"derived, no declaration": ({"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM)}, package()),
	"unmarked yarn.lock beside pnpm": ({"pnpm-lock.yaml": PNPM, "yarn.lock": YARN}, package(**DEV_PNPM)),
	"stale marker": ({"pnpm-lock.yaml": OTHER_PNPM, "yarn.lock": marker(PNPM)}, package(**DEV_PNPM)),
	"derived, packageManager pnpm": ({"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM)}, package(**PM_PNPM)),
	"derived, devEngines npm": ({"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM)}, package(**DEV_NPM)),
	"derived, yarn berry": ({"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM)}, package(**DEV_YARN4)),
	"pnpm beside package-lock": ({"pnpm-lock.yaml": PNPM, "package-lock.json": "{}\n"}, package(**DEV_PNPM)),
	"three lockfiles": (
		{"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM), "package-lock.json": "{}\n"},
		package(**DEV_PNPM),
	),
	"pnpm beside bun.lock": ({"pnpm-lock.yaml": PNPM, "bun.lock": "{}\n"}, package(**DEV_PNPM)),
	"yarn beside package-lock": ({"yarn.lock": YARN, "package-lock.json": "{}\n"}, package()),
	"yarn beside bun.lockb": ({"yarn.lock": YARN, "bun.lockb": "{}\n"}, package()),
	"bun.lock alone": ({"bun.lock": "{}\n"}, package()),
	"package-lock.json alone": ({"package-lock.json": "{}\n"}, package()),
	"pnpm alone": ({"pnpm-lock.yaml": PNPM}, package(**DEV_PNPM)),
	"pnpm alone, packageManager yarn": ({"pnpm-lock.yaml": PNPM}, package(**PM_YARN1)),
	"yarn alone": ({"yarn.lock": YARN}, package()),
	"lockless, no dependencies": ({}, package()),
	"lockless, dependencies": ({}, package(**DEPS)),
	"derived, CRLF marker": (
		{"pnpm-lock.yaml": PNPM, "yarn.lock": marker(PNPM).replace("\n", "\r\n")},
		package(**DEV_PNPM),
	),
	"derived, first marker stale": (
		{"pnpm-lock.yaml": PNPM, "yarn.lock": marker(OTHER_PNPM) + marker(PNPM)},
		package(**DEV_PNPM),
	),
}


def step_script(workflow: str) -> str:
	with open(WORKFLOWS / workflow, encoding="utf-8") as f:
		doc = yaml.safe_load(f)
	for job in doc["jobs"].values():
		for step in job["steps"]:
			if step.get("id") == "yarn-lock":
				return step["run"]
	raise AssertionError(f"{workflow} has no yarn-lock step")


@unittest.skipUnless(WORKFLOWS.is_dir(), "needs the workflows")
class TestAutofixDoctypes(unittest.TestCase):
	def test_the_fix_step_regenerates_doctypes_before_the_hooks_in_app_root(self):
		doc = yaml.safe_load((WORKFLOWS / "app-autofix.yml").read_text())
		(step,) = [s for s in doc["jobs"]["fix"]["steps"] if s.get("id") == "fix"]
		self.assertEqual(step["env"]["APP_ROOT"], "${{ inputs.app-root }}")
		self.assertEqual(step["with"]["fixers"], 'cd "$APP_ROOT" && frappe-nix ci relock-doctypes')


@unittest.skipUnless(WORKFLOWS.is_dir() and shutil.which("node"), "needs the workflows and node")
class TestLockManagerStep(unittest.TestCase):
	def test_the_three_workflows_run_one_script(self):
		scripts = {f: step_script(f) for f in FILES}
		self.assertEqual(len(set(scripts.values())), 1, "the yarn-lock steps have drifted apart")

	def run_step(self, app: Path) -> tuple[int, dict[str, str], str]:
		out = app.parent / "github-output"
		proc = subprocess.run(
			["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step_script("app-lint.yml")],
			cwd=app,
			env={"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(out)},
			capture_output=True,
			text=True,
			check=False,
		)
		outputs: dict[str, str] = {}
		if out.exists():
			for line in out.read_text(encoding="utf-8").splitlines():
				key, _, value = line.partition("=")
				outputs[key] = value
		return proc.returncode, outputs, proc.stdout + proc.stderr

	def test_it_agrees_with_the_shell_on_every_fixture(self):
		cwd = os.getcwd()
		self.addCleanup(os.chdir, cwd)
		for name, (locks, text) in FIXTURES.items():
			with self.subTest(fixture=name), tempfile.TemporaryDirectory() as base:
				app = Path(base) / "apps" / "fx"
				app.mkdir(parents=True)
				(app / "package.json").write_text(text, encoding="utf-8")
				for fname, body in locks.items():
					(app / fname).write_text(body, encoding="utf-8", newline="")
				rc, outputs, log = self.run_step(app)
				with contextlib.chdir(base):
					try:
						shell = ("accept", node_modules.install_command("fx")[0])
					except node_modules.Refused as e:
						shell = ("refuse", str(e))
				if shell[0] == "refuse":
					self.assertNotEqual(rc, 0, f"CI installs what the shell refuses ({shell[1]})")
					self.assertIn("::error::", log)
				else:
					self.assertEqual(rc, 0, log)
					self.assertEqual(outputs["manager"], shell[1])
					if shell[1] == "yarn" and locks:
						self.assertEqual(
							outputs["sha256"], hashlib.sha256((app / "yarn.lock").read_bytes()).hexdigest()
						)
					if shell[1] == "pnpm":
						self.assertEqual(
							outputs["sha256"],
							hashlib.sha256((app / "pnpm-lock.yaml").read_bytes()).hexdigest(),
						)


if __name__ == "__main__":
	unittest.main()
