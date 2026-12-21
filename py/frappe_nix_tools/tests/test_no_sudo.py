"""The sudo stand-in (app_tools/no_sudo.py): sudo steps pass through and nothing runs."""

import os
import subprocess
import tempfile
import unittest

from frappe_nix_tools.app_tools import no_sudo

BASE_PATH = "/usr/bin:/bin"


def _sudo(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
	return subprocess.run(["sudo", *args], env=env, capture_output=True, text=True, check=False)


class TestPassThroughSudo(unittest.TestCase):
	def setUp(self) -> None:
		no_sudo._shim_dir = None

	def env(self) -> dict[str, str]:
		return no_sudo.env_with_sudo({"PATH": BASE_PATH})

	def test_the_probe_answers_ok(self) -> None:
		done = _sudo(self.env(), "-S", "echo", "OK")
		self.assertEqual((done.returncode, done.stdout), (0, "OK\n"))

	def test_a_sudo_step_passes_and_runs_nothing(self) -> None:
		with tempfile.TemporaryDirectory() as d:
			marker = os.path.join(d, "ran")
			done = _sudo(self.env(), "-S", "touch", marker)
			self.assertEqual((done.returncode, done.stdout), (0, ""))
			self.assertFalse(os.path.exists(marker))
			self.assertIn("passed without running", done.stderr)

	def test_the_stand_in_goes_first_on_path(self) -> None:
		self.assertEqual(self.env()["PATH"].split(os.pathsep)[0], str(no_sudo._dir()))

	def test_the_environment_keeps_the_rest_of_its_variables(self) -> None:
		env = no_sudo.env_with_sudo({"PATH": BASE_PATH, "FRAPPE_SITE": "x.localhost"})
		self.assertEqual(env["FRAPPE_SITE"], "x.localhost")


if __name__ == "__main__":
	unittest.main()
