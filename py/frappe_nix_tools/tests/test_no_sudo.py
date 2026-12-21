"""The stand-in sudo (app_tools/no_sudo.py) as cloud_storage's after_install sees it."""

import os
import subprocess
import unittest
from unittest import mock

from frappe_nix_tools.app_tools import no_sudo


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
	return subprocess.run(["sudo", *args], env=env, capture_output=True, text=True, check=False)


class TestStandInSudo(unittest.TestCase):
	def setUp(self) -> None:
		no_sudo._shim_dir = None
		self.no_sudo = mock.patch.object(no_sudo.shutil, "which", return_value=None)
		self.no_sudo.start()
		self.addCleanup(self.no_sudo.stop)

	def test_the_probe_answers_ok(self) -> None:
		env = no_sudo.env_with_sudo({"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
		done = _run(env, "-S", "echo", "OK")
		self.assertEqual((done.returncode, done.stdout), (0, "OK\n"))

	def test_other_commands_run_without_elevation(self) -> None:
		env = no_sudo.env_with_sudo({"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
		done = _run(env, "-S", "sh", "-c", "exit 3")
		self.assertEqual(done.returncode, 3)
		self.assertIn("without elevation", done.stderr)

	def test_the_stand_in_is_first_on_path(self) -> None:
		env = no_sudo.env_with_sudo({"PATH": "/usr/bin:/bin"})
		self.assertEqual(env["PATH"].split(os.pathsep)[0], str(no_sudo._dir()))

	def test_a_real_sudo_leaves_the_environment_alone(self) -> None:
		with mock.patch.object(no_sudo.shutil, "which", return_value="/usr/bin/sudo"):
			env = no_sudo.env_with_sudo({"PATH": "/usr/bin:/bin"})
		self.assertEqual(env, {"PATH": "/usr/bin:/bin"})


if __name__ == "__main__":
	unittest.main()
