"""What frappe-test, frappe-demo and frappe-shots share: running commands in the
dev shell, the bench's processes, and the guard on dropping an existing site.

Process semantics follow the bash these replace: output that
is not captured streams through unchanged; a step's failure is the caller's to
handle, as the bash checked each one; Ctrl-C reaches the child from the terminal
along with this process, which waits for the child to finish with it, then stops
with exit 130 (running the caller's cleanup on the way, as a bash EXIT trap did).
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from frappe_nix_tools.app_tools import no_sudo

#: The bench's app processes. Provisioning runs with them stopped: each start of
#: the runtime (or of `web`, without it) re-runs the frappe:apps-reconcile task,
#: and once new-site has made the site's directory that task installs the same
#: apps alongside `bench provision`, which then fails on a duplicate Module Def or
#: Role. Started again afterwards, the task finds every app installed.
APP_PROCESSES = ("runtime", "web", "worker", "scheduler", "socketio")

#: Seconds a bench has to come up in, unless FRAPPE_NIX_UP_TIMEOUT says otherwise.
UP_TIMEOUT = 300

#: The processes whose logs a bench that did not come up is reported with: the
#: lease, the public listener, and what serves behind it (split or not).
DIAGNOSED_PROCESSES = ("frappe-ports", "nginx", "runtime", "web", "mailpit")


class Stop(Exception):
	"""Stop the tool with CODE; whatever had to be said has been said."""

	def __init__(self, code: int) -> None:
		super().__init__(code)
		self.code = code


def flush() -> None:
	sys.stdout.flush()
	sys.stderr.flush()


def say(text: str) -> None:
	print(text, flush=True)


def warn(text: str) -> None:
	sys.stdout.flush()
	print(text, file=sys.stderr, flush=True)


def up_timeout() -> int:
	"""How long frappe-test, frappe-demo and frappe-shots wait for the bench to
	come up: FRAPPE_NIX_UP_TIMEOUT seconds, for a host that is slow by design
	(UP_TIMEOUT when it is unset; a value that is not a positive whole number is
	ignored, with a warning)."""
	raw = os.environ.get("FRAPPE_NIX_UP_TIMEOUT", "").strip()
	if not raw:
		return UP_TIMEOUT
	if raw.isdigit() and int(raw) > 0:
		return int(raw)
	warn(f"frappe-nix: FRAPPE_NIX_UP_TIMEOUT={raw!r} is not a number of seconds; waiting {UP_TIMEOUT} s")
	return UP_TIMEOUT


def up_tries() -> int:
	"""up_timeout() as tries two seconds apart (at least one)."""
	return max(1, up_timeout() // 2)


def _wait(proc: subprocess.Popen) -> int:
	try:
		return proc.wait()
	except KeyboardInterrupt:
		try:
			proc.wait()
		except KeyboardInterrupt:
			proc.kill()
			proc.wait()
		raise Stop(130) from None


def call(
	cmd: Sequence[str],
	*,
	cwd: str | os.PathLike[str] | None = None,
	env: Mapping[str, str] | None = None,
	stdin_text: str | None = None,
	quiet: bool = False,
	no_stdout: bool = False,
) -> int:
	"""Run CMD, its output streaming through (none with QUIET, no stdout with
	NO_STDOUT); its exit status, 127 when it cannot be started."""
	flush()
	try:
		proc = subprocess.Popen(
			list(cmd),
			cwd=cwd,
			env=None if env is None else dict(env),
			stdin=subprocess.PIPE if stdin_text is not None else None,
			stdout=subprocess.DEVNULL if quiet or no_stdout else None,
			stderr=subprocess.DEVNULL if quiet else None,
			text=True,
		)
	except OSError as e:
		if not quiet:
			warn(f"{cmd[0]}: {e.strerror}")
		return 127
	if stdin_text is not None and proc.stdin is not None:
		try:
			proc.stdin.write(stdin_text)
			proc.stdin.close()
		except BrokenPipeError:
			pass
	return _wait(proc)


def ok(cmd: Sequence[str], *, cwd: str | os.PathLike[str] | None = None) -> bool:
	"""CMD succeeds, its output discarded: a question, not a step."""
	return call(cmd, cwd=cwd, quiet=True) == 0


def capture(
	cmd: Sequence[str],
	*,
	cwd: str | os.PathLike[str] | None = None,
	env: Mapping[str, str] | None = None,
) -> tuple[int, str]:
	"""CMD's exit status and its stdout without the trailing newlines, as
	``$(…)`` has it; its stderr streams through."""
	flush()
	try:
		proc = subprocess.Popen(
			list(cmd),
			cwd=cwd,
			env=None if env is None else dict(env),
			stdout=subprocess.PIPE,
			text=True,
		)
	except OSError as e:
		warn(f"{cmd[0]}: {e.strerror}")
		return 127, ""
	try:
		out, _ = proc.communicate()
	except KeyboardInterrupt:
		_wait(proc)
		raise Stop(130) from None
	return proc.returncode, out.rstrip("\n")


def capture_quiet(cmd: Sequence[str], timeout: float = 15) -> tuple[int, str]:
	"""CMD's exit status and its stdout and stderr together, for a diagnosis:
	nothing streams through, and a command that hangs or cannot start is a
	failure (127), not the caller's."""
	try:
		proc = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, check=False)
	except (OSError, subprocess.TimeoutExpired):
		return 127, ""
	return proc.returncode, (proc.stdout + proc.stderr).rstrip("\n")


def jq_raw(value: Any) -> str:
	"""VALUE as ``jq -r`` prints a scalar."""
	if isinstance(value, str):
		return value
	return json.dumps(value)


def alt(value: Any, fallback: Any) -> Any:
	"""jq's ``VALUE // FALLBACK``: FALLBACK when VALUE is null or false."""
	return fallback if value is None or value is False else value


def truthy(value: Any) -> bool:
	"""jq's truth: everything but null and false."""
	return value is not None and value is not False


#: The Administrator password the tools give a site. FRAPPE_TEST_ADMIN_PASSWORD,
#: its name before the FRAPPE_NIX_* rule (nix-devops docs/conventions.md,
#: Tool-owned variables), is not read since frappe-nix 2.0.0.
ENV_ADMIN_PASSWORD = "FRAPPE_NIX_TEST_ADMIN_PASSWORD"


def admin_password() -> str:
	return os.environ.get(ENV_ADMIN_PASSWORD) or "admin"


def repo_root() -> str | None:
	"""The app's repository: $DEVENV_ROOT, else the git work tree around the
	working directory; None when there is neither."""
	root = os.environ.get("DEVENV_ROOT", "")
	if root:
		return root
	rc, out = capture(["git", "rev-parse", "--show-toplevel"])
	return out if rc == 0 and out else None


def ports_file() -> Path | None:
	"""Where `devenv up` records the ports it leased and the bench's identity
	($FRAPPE_NIX_PORTS_FILE); None in a shell that does not lease them."""
	path = os.environ.get("FRAPPE_NIX_PORTS_FILE", "")
	return Path(path) if path else None


def stop_flow_server(grace: float = 5) -> None:
	"""On GitHub Actions, stop the bench's flow server.

	Frappe (from 16.60) starts it when a site is installed or migrated, detached
	and with an environment of its own. So process-compose does not know it, and
	the runner, which finds a job's leftovers by a variable in their environment,
	does not either: on a self-hosted runner each one stayed until a reboot.

	Only there: at a desk nothing but a migrate would start it again. Frappe's own
	`bench flow-server stop` needs a site and Redis, which are gone by now, so this
	reads its pid file, and signals that pid only while it is this bench's server."""
	bench = os.environ.get("FRAPPE_BENCH_ROOT", "")
	if not bench or not os.environ.get("GITHUB_ACTIONS"):
		return
	runtime = Path(bench).resolve() / "flow-server"
	try:
		pid = int((runtime / "daemon.pid").read_text())
	except (OSError, ValueError):
		return
	if pid <= 1:
		return

	def running() -> bool:
		rc, args = capture_quiet(["ps", "-ww", "-p", str(pid), "-o", "args="])
		return rc == 0 and str(runtime / "flow.sock") in args

	for sig in (signal.SIGTERM, signal.SIGKILL):
		if not running():
			return
		try:
			os.kill(pid, sig)
		except OSError:
			return
		deadline = time.monotonic() + grace
		while running() and time.monotonic() < deadline:
			time.sleep(0.1)


class Compose:
	"""The dev shell's process-compose, over its socket (which may be unset)."""

	def __init__(self, socket: str) -> None:
		self.socket = socket

	@classmethod
	def from_env(cls) -> "Compose":
		return cls(os.environ.get("PC_SOCKET_PATH", ""))

	def cmd(self, *args: str) -> list[str]:
		return ["process-compose", "-U", "-u", self.socket, *args]

	def up(self) -> bool:
		"""The bench is up: process-compose answers on its socket."""
		return bool(self.socket) and ok(self.cmd("process", "list"))

	def down(self) -> None:
		call(self.cmd("down"), quiet=True)
		stop_flow_server()

	def stop(self, settle: float = 30) -> int:
		"""`process-compose down`, its exit status, for a caller that reports it.

		process-compose answers /project/stop only once every process has
		stopped, and its main loop exits on that same event, so the server can
		be gone before the reply is flushed: the client then fails with
		``Post "http://unix/project/stop": EOF`` although the bench did stop.
		A server that answered before the down and stops answering within
		SETTLE seconds after it is taken as stopped (0)."""
		was_up = self.up()
		rc = call(self.cmd("down"))
		stop_flow_server()
		if rc == 0 or not was_up:
			return rc
		deadline = time.monotonic() + settle
		while self.up():
			if time.monotonic() >= deadline:
				return rc
			time.sleep(0.5)
		warn("frappe-nix: process-compose exited before it answered the down; the bench is stopped")
		return 0

	def stop_app_processes(self) -> list[str]:
		"""Stop those of APP_PROCESSES that exist (one between restarts is
		present, but `stop` refuses it); the names it stopped."""
		stopped: list[str] = []
		if not self.socket:
			return stopped
		for proc in APP_PROCESSES:
			if ok(self.cmd("process", "get", proc)):
				call(self.cmd("process", "stop", proc), quiet=True)
				stopped.append(proc)
		return stopped

	def start(self, procs: Sequence[str]) -> None:
		for proc in procs:
			call(self.cmd("process", "start", proc), quiet=True)

	def diagnose(self, procs: Sequence[str] = DIAGNOSED_PROCESSES, lines: int = 40) -> str:
		"""What a bench that did not come up was doing, for the failure's
		message: process-compose's process list (status, health, exit code;
		"Skipped" names a process that will never start), the last LINES of
		each of PROCS' logs, and the lease ($FRAPPE_NIX_PORTS_FILE). "" when
		there is nothing to ask."""
		parts: list[str] = []
		if self.socket:
			rc, out = capture_quiet([*self.cmd("process", "list", "-o", "wide")])
			if rc == 0 and out:
				parts.append(f"── process-compose process list\n{out}")
				for proc in procs:
					rc, out = capture_quiet([*self.cmd("process", "logs", proc, "--tail", str(lines))])
					if rc == 0 and out:
						parts.append(f"── {proc} (last {lines} lines)\n{out}")
		path = ports_file()
		if path is not None:
			try:
				parts.append(f"── {path}\n{path.read_text().rstrip()}")
			except OSError as e:
				parts.append(f"── {path}: {e.strerror}")
		return "\n".join(parts)


def report_not_up(compose: Compose, tool: str) -> None:
	"""Before a bench-did-not-come-up failure: what its processes were doing, on
	stderr, folded in a group on GitHub Actions."""
	text = compose.diagnose()
	if not text:
		return
	sys.stdout.flush()
	gha = bool(os.environ.get("GITHUB_ACTIONS"))
	print(
		f"::group::{tool}: the bench's processes" if gha else f"{tool}: the bench's processes",
		file=sys.stderr,
	)
	print(text, file=sys.stderr)
	if gha:
		print("::endgroup::", file=sys.stderr)
	sys.stderr.flush()


def devenv_up(*, cwd: str | None = None) -> int:
	"""``devenv up -d``, detached, without the TUI."""
	env = {**os.environ, "DEVENV_IN_DIRENV_SHELL": "true", "PC_TUI_ENABLED": "0"}
	return call(["devenv", "up", "-d"], cwd=cwd, env=env)


def db_answers() -> bool:
	return ok(
		[
			"mariadb-admin",
			f"--socket={os.environ.get('FRAPPE_DB_SOCKET', '')}",
			"--connect-timeout=3",
			"ping",
		]
	)


def leased(path: str | os.PathLike[str] | None = None) -> dict[str, Any] | None:
	"""ports.json while the holder that wrote it runs; None before `devenv up`,
	after the bench stops, or when a killed holder left it behind."""
	path = path if path is not None else ports_file()
	if path is None:
		return None
	try:
		data = json.loads(Path(path).read_text())
	except (OSError, ValueError):
		return None
	if not isinstance(data, dict):
		return None
	pid = data.get("pid")
	if not isinstance(pid, int) or pid <= 0:
		return None
	try:
		os.kill(pid, 0)
	except ProcessLookupError:
		return None
	except PermissionError:
		pass
	return data


def bench_id() -> str | None:
	"""This bench's identity, as its nginx answers it at /__frappe_nix/bench;
	None in a shell that does not lease ports, before the lease is up, or when
	nothing on the web port serves it (sockets off: no nginx, ports.json's
	identity false)."""
	data = leased()
	value = data.get("bench_id") if data and data.get("identity", True) else None
	return value if isinstance(value, str) and value else None


def webserver_port(bench: str | os.PathLike[str]) -> str:
	"""The port the bench serves on: the leased one in a shell that leases
	ports ("" until `devenv up` has), else ``.webserver_port // empty`` of the
	bench's common_site_config.json, "" when that is missing or unreadable."""
	if ports_file() is not None:
		data = leased()
		value = data.get("web") if data else None
		return str(value) if isinstance(value, int) else ""
	try:
		data = json.loads((Path(bench) / "sites" / "common_site_config.json").read_text())
	except (OSError, ValueError):
		return ""
	value = data.get("webserver_port") if isinstance(data, dict) else None
	return "" if value is None or value is False else jq_raw(value)


def web_answers(port: str, expect: str | None = None) -> bool:
	"""Any HTTP answer on the port is "up": nginx says 404 until the site exists.
	With EXPECT, the answer has to come from that bench: its nginx serves its
	identity at /__frappe_nix/bench, so a neighbour's on the same port does not
	count. Straight to loopback, past any proxy the environment names."""
	opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
	if expect is not None:
		try:
			with opener.open(f"http://127.0.0.1:{port}/__frappe_nix/bench", timeout=3) as resp:
				return resp.read().decode(errors="replace").strip() == expect
		except (OSError, ValueError):
			return False
	try:
		with opener.open(f"http://127.0.0.1:{port}/", timeout=3):
			return True
	except urllib.error.HTTPError:
		return True
	except (OSError, ValueError):
		return False


def who(port: str) -> str:
	"""`frappe-nix-ports who PORT`: the bench, or the kind of process, holding
	PORT, for an environment failure's message; "" without the command."""
	if not port or shutil.which("frappe-nix-ports") is None:
		return ""
	rc, out = capture(["frappe-nix-ports", "who", port])
	return out if rc == 0 else ""


def provision(site: str, compose: Compose) -> bool:
	"""``bench provision`` for SITE, with the app processes stopped meanwhile.

	bench new-site asks for the MariaDB root password through getpass, which
	reads a line from stdin without a tty; the dev bench's root has none.
	bench provision creates $FRAPPE_SITE: it is pointed at SITE.
	"""
	stopped = compose.stop_app_processes()
	rc = call(
		["bench", "provision", admin_password()],
		env=no_sudo.env_with_sudo({**os.environ, "FRAPPE_SITE": site}),
		stdin_text="\n",
	)
	# A start runs each process's tasks first (the apps reconcile waits on the site lock,
	# which takes minutes on a loaded runner): say when it begins and when it returns.
	if stopped:
		say(f"frappe-nix: starting {', '.join(stopped)}")
	began = time.monotonic()
	compose.start(stopped)
	if stopped:
		say(f"frappe-nix: started in {time.monotonic() - began:.0f} s")
	return rc == 0


def has_terminal() -> bool:
	"""A terminal to ask on: stdin to read the answer, stderr to ask."""
	return sys.stdin.isatty() and sys.stderr.isatty()


def ask_recreate(question: str) -> bool:
	"""QUESTION, then `  Recreate it? [y/N] ` on stderr; whether the answer is yes.
	As `read -r` read it: one line, the blanks around it dropped."""
	sys.stdout.flush()
	sys.stderr.write(f"{question}\n  Recreate it? [y/N] ")
	sys.stderr.flush()
	try:
		answer = sys.stdin.readline()
	except KeyboardInterrupt:
		raise Stop(130) from None
	return answer.strip(" \t\n") in ("y", "Y", "yes", "YES")


def faked_env(env: Mapping[str, str]) -> dict[str, str]:
	"""ENV, on frappe-shots' fake clock when it set one (FRAPPE_NIX_SHOTS_FAKETIME).

	Without libfaketime's shared-memory clock, whose process-shared semaphore can
	deadlock a process. libfaketime reads FAKETIME in the process's zone, so
	TZ=UTC makes it the same instant on every host.
	"""
	out = dict(env)
	faketime = env.get("FRAPPE_NIX_SHOTS_FAKETIME", "")
	if faketime:
		preload = env.get("FRAPPE_NIX_SHOTS_PRELOAD", "")
		if env.get("LD_PRELOAD"):
			preload = f"{preload}:{env['LD_PRELOAD']}"
		out.update(
			LD_PRELOAD=preload,
			FAKETIME=faketime,
			FAKETIME_DONT_FAKE_MONOTONIC="1",
			FAKETIME_DISABLE_SHM="1",
			TZ="UTC",
		)
	return out


def node_json(script: str, path: str) -> Any:
	"""What the ES module SCRIPT prints for PATH (its argv[1]), as JSON; None when
	node fails or prints something else."""
	rc, out = capture(["node", "--input-type=module", "-e", script, path])
	if rc != 0:
		return None
	try:
		return json.loads(out)
	except ValueError:
		return None
