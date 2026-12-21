"""A stand-in `sudo` for a CI runner that has none.

cloud_storage (AgriTheory, a vendored app) runs this from its after_install hook, which
`bench provision` calls when it creates a site:

	has_sudo = is_root() or test_sudo()    # test_sudo runs `sudo -S echo OK`
	... install(module, pwd) ...           # runs `sudo -S apt-get -y install <module>`

On a runner with no sudo, the probe raises FileNotFoundError. The hook does not catch that,
so the site install stops. This module puts a `sudo` first on PATH, only where the runner
has no real one. The stand-in answers the probe, so the hook never asks for a password, and
it runs every other command as the runner's own user. A privileged install then fails with
its own error, which the hook prints and skips. Nothing is elevated.
"""

import os
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

SHIM = """#!/bin/sh
# frappe-nix stand-in for sudo on a runner without it. Nothing is elevated.
if [ "$1" = "-S" ]; then shift; fi
if [ "$1" = "echo" ]; then shift; echo "$@"; exit 0; fi
echo "frappe-nix: no sudo on this runner: running $1 without elevation" >&2
exec "$@"
"""

_shim_dir: Path | None = None


def _dir() -> Path:
	"""The directory holding the stand-in, written once per process."""
	global _shim_dir
	if _shim_dir is None:
		path = Path(tempfile.mkdtemp(prefix="frappe-nix-sudo-"))
		(path / "sudo").write_text(SHIM, encoding="utf-8")
		(path / "sudo").chmod(0o755)
		_shim_dir = path
	return _shim_dir


def env_with_sudo(env: Mapping[str, str]) -> dict[str, str]:
	"""ENV, with the stand-in sudo first on PATH when the runner has no sudo.

	ENV comes back unchanged when a real sudo is on its PATH, so a dev machine keeps its own.
	"""
	out = dict(env)
	if shutil.which("sudo", path=env.get("PATH")) is not None:
		return out
	out["PATH"] = os.pathsep.join(p for p in (str(_dir()), env.get("PATH", "")) if p)
	return out
