"""Sudo steps pass through in a frappe-nix deployment. Nothing runs them.

Apps reach for sudo for one reason: to install system software on a Debian or Ubuntu host.
A frappe-nix deployment is Nix-managed, so Nix bundles that software and no app elevates
privileges. cloud_storage (AgriTheory, a vendored app) is the case in point. Its after_install
hook, which `bench provision` runs, asks for sudo and then runs `sudo -S apt-get -y install`:

	has_sudo = is_root() or test_sudo()    # test_sudo runs `sudo -S echo OK`
	... install(module, pwd) ...           # runs `sudo -S apt-get -y install <module>`

The stand-in is a `sudo` first on PATH in the processes frappe-nix starts for provisioning and
tests. It runs nothing. The probe gets OK, so the hook never asks for a password, and every
other sudo step is logged and passes with no output. The stand-in goes first even where a real
sudo exists, so no app in a frappe-nix deployment reaches a real sudo through these processes.
"""

import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

SHIM = """#!/bin/sh
# frappe-nix: system software is bundled by Nix. Nothing runs here.
if [ "$1" = "-S" ]; then shift; fi
if [ "$1" = "echo" ]; then shift; echo "$@"; exit 0; fi
echo "frappe-nix: sudo step passed without running: $* (system software is bundled by Nix)" >&2
exit 0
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
	"""ENV, with the stand-in first on PATH, whether or not the host has a real sudo."""
	out = dict(env)
	out["PATH"] = os.pathsep.join(p for p in (str(_dir()), env.get("PATH", "")) if p)
	return out
