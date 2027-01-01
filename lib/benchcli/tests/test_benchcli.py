"""Self-contained tests for frappe_benchcli.

Runs without Frappe or bench. A stub ``bench.cli`` is written to disk so the
post-import hook sees a real import, and a stub for every script a command is
handed to is a shell script on a PATH of its own, so the hand-over is a real
exec. Each case runs in a fresh interpreter: the hook acts once per process, and
a hand-over replaces the process.

Run directly (``python test_benchcli.py [lib/scripts.nix]``) or via ``nix flake
check``. Given the path to ``lib/scripts.nix``, it also checks that ``ROUTES``
and the umbrella wrapper's ``case`` arms name the same scripts, in both
directions: a route the wrapper lacks and an arm ``ROUTES`` lacks both fail.
"""

import os
import re
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE_ROOT = os.path.dirname(HERE)

FAILURES = []

STOCK_CLI = """
import sys

def cli():
    print("STOCK", *sys.argv[1:])
    return 0
"""

MOVED_CLI = """
def main():
    return 0
"""

# What the umbrella wrapper hands each command to, written out here rather than
# read from ROUTES so that this is the spec the module is held to. `bench
# remove-app` is the reason it is complete: from an activated virtualenv it used
# to run the stock command, which archives apps/<app> and leaves the submodule,
# .gitmodules and the uv workspace entry behind.
HANDED_OVER = {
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

# Each prints what it was called with; bench-build also exits 3, so the exit
# status of the script is seen to be the status of the command.
SCRIPTS = {script: f'#!/bin/sh\necho "{script} $*"\n' for script in HANDED_OVER.values()}
SCRIPTS["bench-build"] = '#!/bin/sh\necho "bench-build $*"\nexit 3\n'


def check(label, condition, detail=""):
	if condition:
		print(f"ok   {label}")
	else:
		print(f"FAIL {label} {detail}")
		FAILURES.append(label)


def run(argv, *, cli_source=STOCK_CLI, scripts=True, raw=None, install_first=True, body=None):
	"""Run ``bench <argv>`` through a stub bench.cli under frappe_benchcli.

	install() runs first, as the .pth bootstrap does, unless ``install_first``
	is False. ``body`` replaces the console script's call to ``cli()``.
	"""
	with tempfile.TemporaryDirectory() as root:
		os.makedirs(os.path.join(root, "bench"))
		with open(os.path.join(root, "bench", "__init__.py"), "w") as f:
			f.write("")
		with open(os.path.join(root, "bench", "cli.py"), "w") as f:
			f.write(textwrap.dedent(cli_source))

		bindir = os.path.join(root, "bin")
		os.makedirs(bindir)
		if scripts:
			for name, text in SCRIPTS.items():
				path = os.path.join(bindir, name)
				with open(path, "w") as f:
					f.write(text)
				os.chmod(path, 0o755)

		# The scripts name /bin/sh absolutely, so a PATH of bindir alone is
		# enough, and it keeps a missing script missing.
		env = {k: v for k, v in os.environ.items() if k != "_FRAPPE_BENCH_RAW"}
		env["PATH"] = bindir
		if raw is not None:
			env["_FRAPPE_BENCH_RAW"] = raw
		env["PYTHONPATH"] = os.pathsep.join([PACKAGE_ROOT, root])

		prelude = "import sys, frappe_benchcli\n"
		if install_first:
			prelude += "frappe_benchcli.install()\n"
		# sys.argv as the console script sees it: the program, then the command.
		prelude += f"sys.argv = {['bench', *argv]!r}\n"
		call = body or "from bench.cli import cli\nraise SystemExit(cli())"
		# -S: no site module, so no .pth file runs — whichever interpreter runs
		# this, including a bench virtualenv that carries this graft already.
		return subprocess.run(
			[sys.executable, "-S", "-c", prelude + textwrap.dedent(call)],
			env=env,
			capture_output=True,
			text=True,
		)


def last(text):
	lines = text.strip().splitlines()
	return lines[-1] if lines else ""


print("== handed over ==")
update = run(["update", "--pull"])
check(
	"`bench update --pull` runs bench-update with --pull",
	update.stdout.strip() == "bench-update --pull",
	update.stdout,
)
check("the stock command does not run", "STOCK" not in update.stdout)
check(
	"it says why, once, on stderr",
	update.stderr.count("frappe_benchcli:") == 1 and "`bench update`" in update.stderr,
	update.stderr,
)
build = run(["build", "--app", "wiki"])
check(
	"`bench build --app wiki` runs bench-build with its arguments",
	build.stdout.strip() == "bench-build --app wiki",
	build.stdout,
)
check("the script's exit status is the command's", build.returncode == 3, build.returncode)
check("a bare `bench update` passes no arguments", run(["update"]).stdout.strip() == "bench-update")

print("== every command the wrapper hands to a script ==")
for command, script in HANDED_OVER.items():
	result = run([*command.split(), "--flag", "wiki"])
	check(
		f"`bench {command} --flag wiki` runs {script} with --flag wiki",
		result.stdout.strip() == f"{script} --flag wiki" and "STOCK" not in result.stdout,
		(result.stdout, result.stderr),
	)
	check(
		f"`bench {command}` says why, once, naming itself",
		result.stderr.count("frappe_benchcli:") == 1 and f"`bench {command}`" in result.stderr,
		result.stderr,
	)

# The reported failure: the stock remove-app archives apps/<app> and stops there.
remove = run(["remove-app", "--force", "--no-backup", "wiki"])
check(
	"`bench remove-app` is bench-remove-app, with its flags and the app",
	remove.stdout.strip() == "bench-remove-app --force --no-backup wiki" and "STOCK" not in remove.stdout,
	(remove.stdout, remove.stderr),
)
setup_requirements = run(["setup", "requirements", "--dev"])
check(
	"`bench setup requirements --dev` hands over what follows the two words",
	setup_requirements.stdout.strip() == "bench-setup-requirements --dev",
	setup_requirements.stdout,
)

print("== left to bench ==")
for label, argv, kwargs in (
	("another command", ["start"], {}),
	("no command", [], {}),
	("a flag before the command, as the wrapper treats it", ["--verbose", "build"], {}),
	("a site flag before the command", ["--site", "wiki.localhost", "migrate"], {}),
	("uninstall-app, which is a site's and not the bench's", ["uninstall-app", "wiki"], {}),
	("install-app with an app", ["install-app", "wiki"], {}),
	("new-site, which the wrapper only adds flags to", ["new-site", "wiki.localhost"], {}),
	("bare setup", ["setup"], {}),
	("the rest of setup", ["setup", "nginx"], {}),
	("a command that only starts like a route", ["updates"], {}),
	("a command that only ends like a route", ["not-remove-app", "wiki"], {}),
	("update with _FRAPPE_BENCH_RAW set", ["update"], {"raw": "1"}),
	("build with _FRAPPE_BENCH_RAW set", ["build", "--app", "wiki"], {"raw": "1"}),
	("remove-app with _FRAPPE_BENCH_RAW set", ["remove-app", "wiki"], {"raw": "1"}),
	("migrate with _FRAPPE_BENCH_RAW set", ["migrate"], {"raw": "1"}),
	("setup requirements with _FRAPPE_BENCH_RAW set", ["setup", "requirements"], {"raw": "1"}),
):
	result = run(argv, **kwargs)
	expected = "STOCK" + "".join(f" {a}" for a in argv)
	check(
		f"{label}: stock bench runs",
		result.stdout.strip() == expected and result.stderr == "",
		(result.stdout, result.stderr),
	)

print("== script not on PATH ==")
missing = run(["update"], scripts=False)
check("exits 2", missing.returncode == 2, missing.returncode)
check(
	"names the script and the way out",
	"bench-update" in missing.stderr and "dev shell" in missing.stderr,
	missing.stderr,
)
check("does not run the stock command", "STOCK" not in missing.stdout)
missing_remove = run(["remove-app", "wiki"], scripts=False)
check(
	"remove-app is refused too, rather than run stock",
	missing_remove.returncode == 2
	and "bench-remove-app" in missing_remove.stderr
	and "STOCK" not in missing_remove.stdout,
	(missing_remove.returncode, missing_remove.stderr),
)
check("another command is unaffected", run(["start"], scripts=False).stdout.strip() == "STOCK start")

print("== hook ==")
late = run(
	["update", "--pull"],
	install_first=False,
	body="import bench.cli as m\nfrappe_benchcli.install()\nraise SystemExit(m.cli())",
)
check(
	"install() after bench.cli was imported still patches it",
	late.stdout.strip() == "bench-update --pull",
	late.stdout + late.stderr,
)
twice = run(
	["start"],
	body="import bench.cli as m, frappe_benchcli\nfrappe_benchcli._patch_cli(m)\n"
	"layers = 0\nf = m.cli\nwhile hasattr(f, '__wrapped__'):\n    layers += 1\n    f = f.__wrapped__\n"
	"print('layers', layers)",
)
check("patched twice, wrapped once", last(twice.stdout) == "layers 1", twice.stdout + twice.stderr)

print("== target moved ==")
moved = run(["update"], cli_source=MOVED_CLI, body="import bench.cli")
check(
	"importing bench.cli fails and names the switch",
	moved.returncode != 0 and "_FRAPPE_BENCH_RAW" in moved.stderr,
	last(moved.stderr),
)

print("== routes match the wrapper ==")
if len(sys.argv) > 1:
	# This tree's copy, not one already loaded: run from a bench virtualenv that
	# carries the graft, the interpreter has imported the grafted copy before the
	# first line of this file, and ROUTES would be read from that.
	for loaded in [name for name in sys.modules if name.split(".")[0] == "frappe_benchcli"]:
		del sys.modules[loaded]
	sys.path.insert(0, PACKAGE_ROOT)
	import frappe_benchcli

	check(
		"ROUTES is read from this tree",
		os.path.dirname(os.path.abspath(frappe_benchcli.__file__))
		== os.path.join(PACKAGE_ROOT, "frappe_benchcli"),
		frappe_benchcli.__file__,
	)

	text = open(sys.argv[1]).read()

	# The arms that hand a command to a script on PATH, as scripts.nix spells them:
	#   update)  shift; exec bench-update "$@" ;;
	# and, for a command of two words, an `if` inside the first word's arm:
	#   setup)
	#     if [ "''${2:-}" = requirements ]; then shift 2; exec bench-… "$@"; fi
	# Arms of any other shape (ui, provision, new-site, install-app) run no script
	# and are not routes.
	arms = {
		command: script
		for command, script in re.findall(
			r'^\s*([a-z][a-z-]*)\)\s+shift;\s+exec\s+(bench-\S+)\s+"\$@"\s*;;', text, re.M
		)
	}
	for first, second, script in re.findall(
		r"^\s*([a-z][a-z-]*)\)[ \t]*\n(?:\s*#[^\n]*\n)*\s*if \[ \""
		+ re.escape("''${2:-}")
		+ r"\" = (\S+) \]; "
		r'then shift 2; exec (bench-\S+) "\$@"; fi',
		text,
		re.M,
	):
		arms[f"{first} {second}"] = script
	# The scan has to find what it is checking against, or the reverse direction
	# below passes with nothing to compare.
	check(
		"the scan finds the wrapper's arms",
		{"update", "remove-app", "setup requirements"} <= set(arms),
		sorted(arms),
	)

	for command, script in frappe_benchcli.ROUTES.items():
		check(
			f"the wrapper sends `bench {command}` to {script}",
			arms.get(command) == script,
			arms.get(command, "no such arm in scripts.nix"),
		)
	for command, script in arms.items():
		check(
			f"`bench {command}`, which the wrapper sends to {script}, is a route",
			frappe_benchcli.ROUTES.get(command) == script,
			frappe_benchcli.ROUTES.get(command, "not in ROUTES"),
		)
	check(
		"the test's own table is ROUTES",
		HANDED_OVER == frappe_benchcli.ROUTES,
		(sorted(set(HANDED_OVER) ^ set(frappe_benchcli.ROUTES)),),
	)
else:
	print("skip (pass lib/scripts.nix to check)")

print()
if FAILURES:
	print(f"{len(FAILURES)} check(s) failed.")
	sys.exit(1)
print("All frappe_benchcli checks passed.")
