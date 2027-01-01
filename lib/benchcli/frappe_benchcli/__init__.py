"""Hand the commands frappe-nix replaces to its own scripts, whichever ``bench`` runs.

Loaded at interpreter start from ``zzz-frappe-benchcli.pth`` inside the
development virtualenv, like ``frappe_nodebuild``.

In the dev shell ``bench`` is the umbrella wrapper (``lib/scripts.nix``), first
on PATH, and it sends ``update`` to ``bench-update``, ``remove-app`` to
``bench-remove-app`` and so on. Put the virtualenv's ``bin/`` ahead of it —
``source env/bin/activate`` does, and so can an editor that activates ``./env``
in the terminals it opens (VS Code's Python extension can, for a directory with
a ``pyvenv.cfg``) — and the stock commands run instead:

``update`` dies in ``is_version_upgrade()``: ``git show upstream/<branch>:<app>/
__init__.py`` needs a remote called ``upstream`` in every app, and a bench's apps
are submodules whose remote is ``origin``. Given one it would go on to write
``maintenance_mode`` into the reconciled ``common_site_config.json``, back up the
sites, install into a read-only environment and ``git pull --rebase`` (or
hard-reset) every app.

``build`` skips ``bench-build``'s node_modules refresh, so an install that
predates an app's package.json surfaces as a missing-package error from a vite
config several apps deep.

``remove-app`` is the worst of them, because it half works: it moves
``apps/<app>`` to ``archived/apps/``, rewrites ``sites/apps.txt`` in place and
pip-uninstalls from an environment that is read-only, and leaves the git
submodule, its ``.gitmodules`` section, the uv workspace entry in
``pyproject.toml`` and ``uv.lock`` behind — a bench that no longer evaluates
until they are removed by hand. ``get-app``, ``new-app`` and ``rename-app`` are
the same story in the other directions (a plain clone instead of a submodule, a
pip install into the read-only environment), ``setup requirements`` installs
every app with ``pip install -e`` and ``yarn install`` where the wrapper's
verifies and repairs, and ``migrate`` skips the offline alter of the large
tables that keeps its metadata lock short.

This wraps ``bench.cli.cli``, which the console script calls, so the command is
handed over before bench logs it or looks at the working directory. A command
is handed over exactly when the wrapper hands it to a script (``$1`` is the
command; ``bench --verbose build`` is stock in both), and with the arguments the
wrapper would have passed. ``ROUTES`` is those arms of the wrapper's ``case`` in
``lib/scripts.nix``; ``tests/test_benchcli.py`` checks the two agree in both
directions, so an arm added to the wrapper without a route here fails the check
rather than waiting for someone to run it from an activated shell.

Not handed over, because the wrapper does not run a script for them either:
``new-site`` and ``install-app`` (the wrapper adds flags to the real bench, or
opens the store, which is a terminal convenience), and ``ui`` and ``provision``
(not upstream commands: the virtualenv's bench answers them with "No such
command").

``_FRAPPE_BENCH_RAW`` is the switch the specialised scripts export so their own
nested ``bench …`` calls reach the real bench; set, nothing is handed over, which
is also how to run a stock command once. A script that is not on PATH — this
virtualenv used outside the dev shell — is refused with the reason, since running
the stock command there is the failure this exists to prevent.

Development only, by construction (``lib/python.nix``): a deployed host has no
``bench-update`` and its units call ``bench`` for workers and the scheduler.
"""

import functools
import os
import shutil
import sys

__all__ = ["RAW", "ROUTES", "install", "match", "route"]

#: Exported by every frappe-nix script that calls the real bench. See
#: ``bench.exec`` in lib/scripts.nix.
RAW = "_FRAPPE_BENCH_RAW"

#: `bench <key> …` -> the script the umbrella wrapper runs instead. A key is the
#: command's words ("setup requirements" is two, as in the wrapper's `setup)`
#: arm). Keep in step with the wrapper's `case`; the test compares them both ways.
ROUTES = {
	"update": "bench-update",
	"build": "bench-build",
	"get-app": "bench-get-app",
	"new-app": "bench-new-app",
	"remove-app": "bench-remove-app",
	"rename-app": "bench-rename-app",
	"restore": "bench-restore",
	"pull": "bench-pull",
	"sanitize": "bench-sanitize",
	"migrate": "bench-migrate",
	"console": "bench-console",
	"clear-cache": "bench-clear-cache",
	"setup requirements": "bench-setup-requirements",
}

_INSTALLED = False

#: The wrappers installed over bench.cli.cli, so patching twice wraps once.
_WRAPPERS = []


def match(argv):
	"""``(command, script, arguments)`` for the route ``argv`` names, else None.

	``argv`` is ``sys.argv``: the program, then the command's words, then its
	arguments. The command is the words straight after the program, as in the
	wrapper's ``case "${1:-}"``, so a flag before them is stock.
	"""
	words = argv[1:]
	for command, script in ROUTES.items():
		route_words = command.split()
		if words[: len(route_words)] == route_words:
			return command, script, words[len(route_words) :]
	return None


def route(argv):
	"""Replace this process with the script ``argv`` names, if it names one.

	Returns when nothing is to be handed over. Otherwise it does not return: it
	execs the script, or exits 2 when the script is not there.
	"""
	if os.environ.get(RAW):
		return
	matched = match(argv)
	if matched is None:
		return
	name, script, arguments = matched

	command = f"bench {name}"
	target = shutil.which(script)
	if target is None:
		sys.stderr.write(
			f"frappe_benchcli: `{command}` is {script} in a frappe-nix bench, and "
			f"{script} is not on PATH. Enter the dev shell (direnv allow, or nix "
			"develop) and run it again.\n"
		)
		raise SystemExit(2)

	sys.stderr.write(
		f"frappe_benchcli: `{command}` is {script} here. This shell reached the "
		"virtualenv's bench ahead of the devenv's, which activating ./env does. "
		f"Running {script}.\n"
	)
	sys.stderr.flush()
	os.execv(target, [script, *arguments])


def _patch_cli(module):
	original = getattr(module, "cli", None)
	if not callable(original):
		raise ImportError(
			"frappe_benchcli: bench.cli.cli is gone, so `bench update` and `bench "
			f"build` cannot be handed to frappe-nix's. Set {RAW}=1 to run the stock "
			"command, and update lib/benchcli for this frappe-bench."
		)
	if any(original is wrapper for wrapper in _WRAPPERS):
		return

	@functools.wraps(original)
	def cli(*args, **kwargs):
		route(sys.argv)
		return original(*args, **kwargs)

	_WRAPPERS.append(cli)
	module.cli = cli


def install():
	"""Hook bench.cli once it is imported. Idempotent."""
	global _INSTALLED
	if _INSTALLED:
		return
	_INSTALLED = True

	from ._hook import on_import

	on_import("bench.cli", _patch_cli)
