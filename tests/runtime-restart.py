"""The runner's restart, end to end: the real runner.py and uvicorn, over a real socket.

2026-12-26: erp.avunu.net answered 502 for about four seconds at each restart, every two
hours, because the listening socket closed with uvicorn and came back with the new
process. Clients here never stop sending while the runner restarts, and none may notice.

Frappe and rq are out of scope: stubs stand in, with one worker whose job can be made to
take long. Run with no argument, this is the test; with arguments, it is the runner.
"""

import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from contextlib import suppress
from pathlib import Path
from unittest.mock import MagicMock


def serve() -> None:
	"""The runner over the stubs. It re-execs sys.orig_argv, and so comes back here."""
	job = Path(os.environ["TEST_JOB"])
	born = str(time.monotonic_ns()).encode()

	class Worker:
		"""One last job of $TEST_JOB seconds after the stop, as a poll of redis can give."""

		def __init__(self, queues, **_kwargs):
			self.queues = queues
			self._stop_requested = False

		def work(self, **_kwargs):
			while not self._stop_requested:
				time.sleep(0.01)
			time.sleep(float(job.read_text()))

	async def application(scope, receive, send):
		if scope["type"] == "lifespan":
			while True:
				event = (await receive())["type"]
				await send({"type": event + ".complete"})
				if event == "lifespan.shutdown":
					return
		headers = [(b"connection", b"close"), (b"content-length", str(len(born)).encode())]
		await send({"type": "http.response.start", "status": 200, "headers": headers})
		await send({"type": "http.response.body", "body": born})

	def module(name, **names):
		sys.modules[name] = types.ModuleType(name)
		for key, value in names.items():
			setattr(sys.modules[name], key, value)

	frappe = MagicMock()
	frappe.__path__ = []
	sys.modules["frappe"] = frappe
	sys.modules["frappe.realtime"] = frappe.realtime
	module("frappe.utils", get_bench_path=lambda: "/bench", __path__=[])
	module(
		"frappe.utils.background_jobs",
		FrappeWorkerNoFork=Worker,
		get_queue_list=lambda *_args, **_kwargs: [],
		get_redis_conn=lambda: None,
	)
	module("frappe.utils.scheduler", start_scheduler=lambda: time.sleep(3600))
	module("rq", __path__=[])
	module("rq.timeouts", TimerDeathPenalty=object)
	module("rq.worker", StopRequested=Exception)
	module("frappe_runtime.asgi", application=application)

	from frappe_runtime import runner

	runner.main()


started: list[subprocess.Popen] = []


class Site:
	"""The runner as a process, and clients that ask it for a page without a pause."""

	def __init__(self, tmp: Path, *address: str, job: float = 0):
		self.job = tmp / "job"
		self.job.write_text(str(job))
		self.uds = address[1] if address[0] == "--uds" else None
		self.port = 0 if self.uds else int(address[1])
		self.answers: list[tuple[float, float, bytes]] = []
		self.errors: list[str] = []
		self.done = threading.Event()
		self.process = subprocess.Popen(
			[sys.executable, __file__, *address, "--restart-idle-seconds", "0"],
			env={**os.environ, "TEST_JOB": str(self.job)},
		)
		started.append(self.process)
		deadline = time.monotonic() + 30
		while True:
			try:
				self.get()
				break
			except OSError:
				assert self.process.poll() is None and time.monotonic() < deadline, "the runner did not start"
				time.sleep(0.05)

	def get(self) -> bytes:
		client = socket.socket(socket.AF_UNIX if self.uds else socket.AF_INET)
		with client:
			client.settimeout(20)
			client.connect(self.uds or ("127.0.0.1", self.port))
			client.sendall(b"GET / HTTP/1.1\r\nHost: s\r\n\r\n")
			answer = b""
			while part := client.recv(4096):
				answer += part
		if not answer.startswith(b"HTTP/1.1 200"):
			raise ConnectionError(f"not a page: {answer!r}")
		return answer.partition(b"\r\n\r\n")[2]

	def _ask(self) -> None:
		while not self.done.is_set():
			start = time.monotonic()
			try:
				answer = self.get()
				self.answers.append((start, time.monotonic() - start, answer))
			except OSError as error:
				self.errors.append(f"{type(error).__name__}: {error}")
			time.sleep(0.002)

	def load(self) -> list[threading.Thread]:
		clients = [threading.Thread(target=self._ask, daemon=True) for _ in range(4)]
		for client in clients:
			client.start()
		return clients

	def restarted(self, count: int) -> None:
		"""Wait until `count` processes one after another have answered."""
		deadline = time.monotonic() + 30
		while len({answer[2] for answer in self.answers}) < count:
			assert time.monotonic() < deadline, f"no restart: {len(self.answers)} answers, {self.errors[:3]}"
			time.sleep(0.05)


def stop(site: Site) -> None:
	site.process.send_signal(signal.SIGTERM)
	assert site.process.wait(20) == 0, site.process.returncode


def restarts_lose_no_request(tmp: Path, *address: str) -> None:
	site = Site(tmp, *address)
	clients = site.load()
	for count in range(1, 6):
		site.restarted(count)
		site.process.send_signal(signal.SIGHUP)
	site.restarted(6)
	site.done.set()
	for client in clients:
		client.join()
	assert not site.errors, f"{len(site.errors)} of {len(site.answers)} requests failed: {site.errors[:3]}"
	print(
		f"  {len(site.answers)} requests over 5 restarts; the slowest took {max(a[1] for a in site.answers):.2f}s"
	)
	stop(site)


def the_site_serves_while_the_last_job_runs(tmp: Path, *address: str) -> None:
	site = Site(tmp, *address, job=4)
	clients = site.load()
	site.restarted(1)
	start = time.monotonic()
	site.process.send_signal(signal.SIGHUP)
	time.sleep(3)
	site.job.write_text("0")
	during = [answer for answer in site.answers if start < answer[0] < start + 2.5]
	site.restarted(2)
	site.done.set()
	for client in clients:
		client.join()
	assert not site.errors, site.errors[:3]
	assert len(during) > 50, f"only {len(during)} answers while the job ran"
	stop(site)


def a_stop_refuses_at_once(tmp: Path, *address: str, restarting: bool = False) -> None:
	"""Nobody comes to serve a request that waits, so it must not wait for the job."""
	site = Site(tmp, *address, job=3)
	if restarting:
		site.process.send_signal(signal.SIGHUP)
		time.sleep(0.5)
	site.process.send_signal(signal.SIGTERM)
	time.sleep(1)
	assert site.process.poll() is None, "it did not wait for its job"
	try:
		site.get()
		raise AssertionError("a stopping runner took a request")
	except (ConnectionRefusedError, FileNotFoundError):
		pass
	assert site.process.wait(20) == 0, site.process.returncode
	assert not (site.uds and os.path.exists(site.uds)), "it left its socket behind"


def a_stale_socket_is_replaced(tmp: Path, *address: str) -> None:
	site = Site(tmp, *address)
	site.process.kill()
	site.process.wait()
	assert os.path.exists(address[1])
	stop(Site(tmp, *address))


def main() -> None:
	with socket.create_server(("127.0.0.1", 0)) as free:
		tcp = ("--port", str(free.getsockname()[1]))
	cases = [
		("restarts lose no request, unix socket", restarts_lose_no_request, None, {}),
		("restarts lose no request, TCP", restarts_lose_no_request, tcp, {}),
		("the site serves while the last job runs", the_site_serves_while_the_last_job_runs, None, {}),
		("a stop refuses at once", a_stop_refuses_at_once, None, {}),
		("a stop during a restart is a stop", a_stop_refuses_at_once, None, {"restarting": True}),
		("a stale socket is replaced", a_stale_socket_is_replaced, None, {}),
	]
	for name, case, address, options in cases:
		print(name, flush=True)
		with tempfile.TemporaryDirectory() as tmp:
			try:
				case(Path(tmp), *(address or ("--uds", f"{tmp}/web.sock")), **options)
			finally:
				for process in started:
					with suppress(ProcessLookupError):
						process.kill()
	print("ok")


if __name__ == "__main__":
	serve() if sys.argv[1:] else main()
