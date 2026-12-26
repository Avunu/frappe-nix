# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: MIT. See LICENSE
"""Frappe runner: the web app, realtime, the jobs, and the scheduler in one process.
SIGHUP restarts, SIGTERM and SIGINT stop. All the signals support a graceful shutdown of the web app and the jobs.
"""

from __future__ import annotations

import argparse
import asyncio
import errno
import logging
import os
import signal
import sys
import threading
import time
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import Any

import frappe
from frappe.utils import get_bench_path
from frappe.utils.background_jobs import FrappeWorkerNoFork, get_queue_list, get_redis_conn
from frappe.utils.scheduler import start_scheduler
from rq.timeouts import TimerDeathPenalty
from rq.worker import StopRequested

from frappe_runtime.journald import setup_logging
from frappe_runtime.listener import Listener
from frappe_runtime.util import enter_sites_dir

logger = logging.getLogger("frappe.runner")

# The time that the job worker stays in one blocking dequeue. After this time the
# worker looks at the stop flag again.
JOB_POLL_SECONDS = 5
RESTART_CHECK_SECONDS = 10
# The time between two tries of a scheduler lock that another process holds.
SCHEDULER_RETRY_SECONDS = 60
# The time between the last accept and the close of the connections without a request.
ACCEPT_SETTLE_SECONDS = 0.1
SOCKETIO_PATH = "/socket.io"
# No user waits for these requests. Thus they do not increase a count, and they do
# not make the process busy.
HEALTH_CHECK_PATHS = ("/api/method/ping",)
# A burst of writes (a formatter, a rename across files) leads to one reload.
SOURCE_QUIET_SECONDS = 1
# watchdog's inotify thread wakes about once a second to see the stop.
SOURCE_STOP_SECONDS = 5


@dataclass(frozen=True)
class Config:
	"""The options of the runner. main() makes it from the command line."""

	host: str
	port: int
	queue: str | None
	verbose: bool
	web_threads: int
	job_threads: int
	restart_after_requests: int
	restart_after_jobs: int
	restart_idle_seconds: float
	request_drain_seconds: float
	job_drain_seconds: float
	dev: bool
	serve_assets: bool = False
	uds: str | None = None

	@property
	def queue_names(self) -> list[str] | None:
		return [name.strip() for name in self.queue.split(",")] if self.queue else None

	@property
	def has_restart_limit(self) -> bool:
		return bool(self.restart_after_requests or self.restart_after_jobs or self.restart_idle_seconds)


class StatusRecorder:
	"""The send function of one ASGI request. It keeps the status of the response."""

	def __init__(self, send):
		self.send = send
		self.status = 0

	async def __call__(self, message):
		if message["type"] == "http.response.start":
			self.status = message["status"]
		await self.send(message)


class Traffic:
	"""The counts of the work of the process, and the time of the last web request."""

	def __init__(self):
		self._lock = threading.Lock()
		self.counts = {"web": 0, "realtime": 0, "jobs": 0}
		self.in_flight = 0
		self.last_web_request = time.monotonic()

	@contextmanager
	def busy(self):
		"""Count one web request or one job as work in progress for the block."""
		with self._lock:
			self.in_flight += 1
		try:
			yield
		finally:
			with self._lock:
				self.in_flight -= 1

	def count(self, name: str) -> None:
		with self._lock:
			self.counts[name] += 1

	def count_web(self, status: int) -> None:
		"""Only a 2xx response increases the count. Each request sets the time."""
		with self._lock:
			self.last_web_request = time.monotonic()
			if 200 <= status < 300:
				self.counts["web"] += 1

	@property
	def idle_seconds(self) -> float:
		# Only the web requests set this time. The realtime polls and the scheduled
		# jobs continue always, thus a process that counts them is never idle.
		return time.monotonic() - self.last_web_request

	@property
	def summary(self) -> str:
		return ", ".join(f"{name} {count}" for name, count in self.counts.items())


class TrafficMiddleware:
	"""The ASGI app of the runner. It counts the web requests and the realtime
	requests separately, and it disconnects the realtime clients at shutdown."""

	def __init__(self, app, traffic: Traffic):
		self.app = app
		self.traffic = traffic
		self.loop = None

	@classmethod
	def load(cls, config: Config, traffic: Traffic) -> TrafficMiddleware:
		"""Initialize frappe and get its ASGI app."""
		if config.dev or config.serve_assets:
			os.environ["FRAPPE_SERVE_ASSETS"] = "1"
		if config.web_threads:
			os.environ["FRAPPE_WEB_THREADS"] = str(config.web_threads)

		# Do this before the import of frappe.asgi. That module reads FRAPPE_SERVE_ASSETS
		# to know if it must send the static files, and it builds the embedded realtime
		# server. frappe.app also needs an initialized frappe.
		# frappe.init defaults sites_path to ".", so every later lookup resolves against
		# the cwd. Started anywhere but sites/, get_config() then reads a
		# common_site_config.json that is not there and silently falls back to its
		# defaults -- wrong redis, wrong port, no error. frappe/app.py resolves the same
		# path from SITES_PATH, so agree with it and keep "." as the fallback.
		frappe.init(site="", sites_path=os.environ.get("SITES_PATH") or ".")

		from frappe_runtime.asgi import application

		return cls(application, traffic)

	async def serve_web(self, scope, receive, send):
		recorder = StatusRecorder(send)
		with self.traffic.busy():
			try:
				await self.app(scope, receive, recorder)
			finally:
				self.traffic.count_web(recorder.status)

	async def _close_realtime(self, sio) -> None:
		from engineio import packet

		open_sockets = [s for s in list(sio.eio.sockets.values()) if not (s.closed or s.closing)]
		logger.info("realtime: disconnect %d client(s)", len(open_sockets))
		for socket in open_sockets:
			# The NOOP packet completes the poll request that the client holds. The abort
			# then gives a 400 response to the next poll request. Without the abort, that
			# request waits for one more ping timeout. The client reads the two packets as
			# a failure of the transport, and it connects again. The client reads a CLOSE
			# packet as an intentional disconnection by the server, and does not connect
			# again.
			await socket.send(packet.Packet(packet.NOOP))
			await socket.close(wait=False, abort=True)
		await sio.shutdown()

	def close_realtime(self) -> None:
		"""Disconnect the realtime clients from a different thread.

		An open long-poll request of a client stops the shutdown of uvicorn until
		engine.io gets a timeout. The web requests continue to their end.
		"""
		sio = getattr(self.app, "engineio_server", None)
		if sio is None or self.loop is None:
			return
		asyncio.run_coroutine_threadsafe(self._close_realtime(sio), self.loop)

	async def __call__(self, scope, receive, send):
		if scope["type"] == "lifespan":
			self.loop = asyncio.get_running_loop()
			await self.app(scope, receive, send)
		elif scope["type"] == "websocket" or scope["path"].startswith(SOCKETIO_PATH):
			self.traffic.count("realtime")
			await self.app(scope, receive, send)
		elif scope["path"] in HEALTH_CHECK_PATHS:
			await self.app(scope, receive, send)
		else:
			await self.serve_web(scope, receive, send)


class WebServer:
	"""Uvicorn and the ASGI app of frappe."""

	def __init__(self, config: Config, traffic: Traffic):
		import uvicorn

		self.app = TrafficMiddleware.load(config, traffic)
		# A unix socket wins over host/port.
		self.listener = Listener(config.host, config.port, config.uds)
		self.sockets = self.listener.sockets()
		# uvicorn honors X-Forwarded-* only from a trusted client address, and a
		# unix socket peer has none, so the proxy's https was dropped and Frappe
		# built http:// URLs (OAuth discovery, redirects). Only the proxy in front
		# can reach the socket, and it sets these headers itself.
		trust: dict[str, Any] = {"forwarded_allow_ips": "*"} if config.uds else {}

		self.server = uvicorn.Server(
			uvicorn.Config(
				self.app,
				log_config=None,
				access_log=False,
				# Annotated int, but uvicorn hands it to asyncio.wait_for, which takes a float.
				timeout_graceful_shutdown=config.request_drain_seconds,  # ty: ignore[invalid-argument-type]
				**trust,
			)
		)
		self.handle_exit = self.server.handle_exit

	def serve(self, on_signal) -> None:
		"""Run the server until a signal comes. Uvicorn sends its signals to on_signal."""
		self.server.handle_exit = on_signal
		shutdown = self.server.shutdown

		async def settle_and_shutdown(sockets=None) -> None:
			# Uvicorn closes each connection that has no request yet at the moment when it
			# stops to accept. Read the request of a connection that just came before that:
			# its client got a reset.
			for server in self.server.servers:
				server.close()
			await asyncio.sleep(ACCEPT_SETTLE_SECONDS)
			await shutdown(sockets)

		self.server.shutdown = settle_and_shutdown
		self.server.run(sockets=self.sockets)

	def stop(self, sig, frame=None) -> None:
		self.handle_exit(sig, frame)

	def close_realtime(self) -> None:
		self.app.close_realtime()


def _init_frappe_for_thread() -> None:
	"""Initialize frappe in the calling thread.

	frappe.local is a ContextVar-backed frappe.utils.local.Local, and a worker
	thread does not inherit the main thread's context: hasattr(frappe.local,
	"conf") is False inside the thread even though it is created after
	frappe.init() ran on the main thread.

	Whether that matters depends on the Frappe version. Up to v16.10.9,
	get_redis_conn() guarded on frappe.local.conf and raised "You need to call
	frappe.init", so the thread died before it took a job. From v16.20.0 it goes
	through frappe.get_conf(), which falls back to SITES_PATH when the thread has
	no local, and the init here is redundant. It stays because this package
	supports the older releases, and because an explicit init is what frappe's own
	`bench worker` and `bench schedule` processes do. Matches the sites_path
	resolution in TrafficMiddleware.load.
	"""
	frappe.init(site="", sites_path=os.environ.get("SITES_PATH") or ".")


class ThreadedWorker(FrappeWorkerNoFork):
	"""The no-fork worker of frappe, adjusted for a thread that is not the main thread."""

	# SIGALRM operates only on the main thread. TimerDeathPenalty causes the timeout
	# in the applicable thread. RQ also uses TimerDeathPenalty on Windows.
	death_penalty_class = TimerDeathPenalty

	def __init__(self, queues, traffic: Traffic, **kwargs):
		super().__init__(queues, **kwargs)
		self.traffic = traffic

	def stop(self):
		"""Stop the worker in a smooth manner. A job in progress continues to its end."""
		self._stop_requested = True

	def execute_job(self, job, queue):
		with self.traffic.busy():
			super().execute_job(job, queue)
		self.traffic.count("jobs")

	def dequeue_job_and_maintain_ttl(self, timeout, max_idle_time=None):
		# The method of RQ blocks on one long BLPOP, and it does not look at the stop
		# flag while it waits. Short polls make a stop request effective in some
		# seconds. The method returns a job that it got, and does not lose it.
		while not self._stop_requested:
			job = super().dequeue_job_and_maintain_ttl(JOB_POLL_SECONDS, JOB_POLL_SECONDS)
			if job:
				return job
		raise StopRequested

	def kill_horse(self, sig=None):
		# The worker does not fork. Thus the "horse" is this thread. The method of the
		# parent class sends SIGKILL to the process, and this also stops the web app.
		logger.warning("kill_horse ignored: the jobs run on a thread, the job continues")

	def start_frappe_scheduler(self):
		# The Scheduler of the runner owns the scheduler. The method of the parent class
		# starts one more thread at each maintenance cycle of RQ.
		pass

	def _install_signal_handlers(self):
		# signal.signal() causes the error "signal only works in main thread".
		pass


class JobThread:
	"""One no-fork worker of frappe on a daemon thread. It stops between two jobs."""

	def _work(self) -> None:
		_init_frappe_for_thread()
		# work() returns after RQ_MAX_JOBS jobs. Thus make a new worker and continue.
		while not self.stopping.is_set():
			queues = get_queue_list(self.config.queue_names, build_queue_name=True)
			self.worker = ThreadedWorker(queues, self.traffic, connection=get_redis_conn())
			logger.info("%s: jobs on %s", self.thread.name, ", ".join(q.name for q in self.worker.queues))
			self.worker.work(logging_level="INFO" if self.config.verbose else "WARNING")

	def __init__(self, config: Config, traffic: Traffic, index: int):
		self.config = config
		self.traffic = traffic
		self.stopping = threading.Event()
		self.worker = None
		self.thread = threading.Thread(target=self._work, name=f"rq-worker-{index}", daemon=True)

	def start(self) -> None:
		self.thread.start()

	def stop(self) -> None:
		self.stopping.set()
		if self.worker:
			self.worker.stop()

	def wait(self, timeout: float) -> None:
		if not self.thread.is_alive():
			return
		self.thread.join(timeout)
		if self.thread.is_alive():
			logger.warning("the job continues after %.0fs: the runner stops without it", timeout)


class BackgroundJobs:
	"""The job threads of the runner. Each thread runs one job at a time."""

	def __init__(self, config: Config, traffic: Traffic):
		self.threads = [JobThread(config, traffic, index) for index in range(config.job_threads)]

	def start(self) -> None:
		for thread in self.threads:
			thread.start()

	def stop(self) -> None:
		for thread in self.threads:
			thread.stop()

	def wait(self, timeout: float) -> None:
		"""Wait for the threads. All of them together get the time of the timeout."""
		deadline = time.monotonic() + timeout
		for thread in self.threads:
			thread.wait(max(0.0, deadline - time.monotonic()))


class Scheduler:
	"""The scheduler of frappe on a daemon thread of its own.

	start_scheduler holds a lock file of the bench. A second scheduler, in this
	process or in a different one, sees the lock and returns immediately, and
	frappe logs that only at debug. Thus the thread says so here, and tries the
	lock again: a holder that goes away (a hand-run `bench schedule`, a flock that
	a network filesystem kept) must not leave the process without a scheduler.
	Each try also runs frappe's set_niceness again. On Linux nice is per thread,
	so that lowers only this thread, which mostly sleeps and only enqueues.

	start_scheduler can also raise, and that must not end the thread either. On
	2026-10-19 filelock 3.20's O_NOFOLLOW refused the scheduler_process symlink
	with ELOOP; the exception killed this thread and the site ran ~30h with no
	scheduled job, while the web app and the jobs looked healthy. So a failure is
	logged once, with its traceback, and retried like a busy lock.
	"""

	def _run(self) -> None:
		_init_frappe_for_thread()
		lock_file = os.path.join(get_bench_path(), "config", "scheduler_process")
		while True:
			try:
				start_scheduler()
			except Exception:
				if not self.start_failed:
					logger.exception(
						"scheduler: could not start (lock file %s), no scheduled job runs here;"
						" retry every %ds",
						lock_file,
						SCHEDULER_RETRY_SECONDS,
					)
					self.start_failed = True
			else:
				if not self.lock_busy:
					logger.error(
						"scheduler: %s is locked by another scheduler, no scheduled job runs here;"
						" retry every %ds",
						lock_file,
						SCHEDULER_RETRY_SECONDS,
					)
					self.lock_busy = True
			time.sleep(SCHEDULER_RETRY_SECONDS)

	def __init__(self):
		# Log the busy lock, and a failed start, once per process, not at each retry.
		self.lock_busy = False
		self.start_failed = False
		self.thread = threading.Thread(target=self._run, name="scheduler", daemon=True)

	def start(self) -> None:
		self.thread.start()


class RestartWatch:
	"""Send SIGHUP when the process is at a limit, or idle, and nothing is in flight."""

	def _watch(self) -> None:
		while not self.draining.wait(RESTART_CHECK_SECONDS):
			if self.traffic.in_flight:
				continue
			if self.is_limit_reached or self.is_idle:
				logger.info(
					"restart (%s), idle %.0fs",
					self.traffic.summary,
					self.traffic.idle_seconds,
				)
				os.kill(os.getpid(), signal.SIGHUP)
				return

	def __init__(self, config: Config, traffic: Traffic, draining: threading.Event):
		self.config = config
		self.traffic = traffic
		self.draining = draining
		self.thread = threading.Thread(target=self._watch, name="restart-watch", daemon=True)

	def start(self) -> None:
		self.thread.start()

	@property
	def is_limit_reached(self) -> bool:
		counts = self.traffic.counts
		config = self.config
		return bool(config.restart_after_requests and counts["web"] >= config.restart_after_requests) or bool(
			config.restart_after_jobs and counts["jobs"] >= config.restart_after_jobs
		)

	@property
	def is_idle(self) -> bool:
		"""No web request for the configured time, after some work. A process that did
		nothing holds nothing to release, thus an unused bench does not restart."""
		return bool(
			self.config.restart_idle_seconds
			and any(self.traffic.counts.values())
			and self.traffic.idle_seconds >= self.config.restart_idle_seconds
		)


class SourceWatch:
	"""Reload when the python source of an app changes.

	SIGHUP already drains the web app and the jobs and then re-execs, thus one signal
	brings uvicorn, the job threads and the scheduler back on the new code. Only the
	python package of each app is watched, so node_modules and .git stay out.

	watchdog wants no more than dispatch() on a handler, so this class is its own."""

	# inotify calls a plain read "opened" and "closed_no_write", and an import reads
	# the file it loads. Anything wider than a real write reloads without end.
	CHANGES = frozenset(("created", "modified", "moved", "deleted"))

	def __init__(self, draining: threading.Event):
		self.draining = draining
		self.fired = threading.Event()
		self.observer = None

	def start(self) -> None:
		try:
			from watchdog.observers import Observer
		except ImportError as e:
			# --dev promises a reload. Not starting beats reloading in silence.
			raise SystemExit("--dev needs watchdog: pip install 'frappe[dev]'") from e

		paths = []
		for app in frappe.get_all_apps():
			# apps.txt can name an app that this bench cannot import. build.setup()
			# steps over those as well.
			with suppress(ImportError):
				paths.append(frappe.get_app_path(app))
		observer = Observer()
		observer.daemon = True
		try:
			for path in paths:
				# Duck-typed: watchdog only calls dispatch(), and importing its base
				# class at module level would make watchdog a hard dependency.
				observer.schedule(self, path, recursive=True)  # ty: ignore[invalid-argument-type]
			observer.start()
		except OSError as e:
			# Out of inotify watches (ENOSPC) or instances (EMFILE): the host's
			# limit is shared by every bench and editor on it. A dev server that
			# does not reload beats one that does not start.
			if e.errno not in (errno.ENOSPC, errno.EMFILE):
				raise
			with suppress(Exception):
				observer.stop()
			logger.warning(
				"dev: not reloading on source changes: %s (raise fs.inotify.max_user_watches"
				" or max_user_instances, or stop another watcher); restart by hand",
				e,
			)
			return
		self.observer = observer
		logger.info("dev: watching %s", ", ".join(paths))

	def stop(self) -> None:
		"""Close the inotify instance before a re-exec.

		watchdog opens it with inotify_init() and not inotify_init1(IN_CLOEXEC), thus
		the fd and its watches live on through execv, in a process that never reads
		or closes it. Each reload then leaked one full set of watches.
		2026-12-08: one bench held 517820 of the host's 524288 after five days of
		reloads, and other dev servers could not start their watchers."""
		observer, self.observer = self.observer, None
		if observer is None:
			return
		observer.stop()
		observer.join(SOURCE_STOP_SECONDS)

	def dispatch(self, event) -> None:
		"""One reload for each change. The process re-execs, thus this fires once."""
		# A rename carries both paths; the new name holds the code now.
		path = getattr(event, "dest_path", "") or event.src_path
		if event.is_directory or event.event_type not in self.CHANGES or not path.endswith(".py"):
			return
		if self.draining.is_set() or self.fired.is_set():
			return
		self.fired.set()
		logger.info("dev: %s changed, reloading", path)
		threading.Timer(SOURCE_QUIET_SECONDS, self.reload).start()

	def reload(self) -> None:
		if not self.draining.is_set():
			os.kill(os.getpid(), signal.SIGHUP)


class Runner:
	"""Starts, stops, and restarts the web app, realtime, and the jobs together."""

	def _stop_web(self, sig, frame=None) -> None:
		if not self.web_stopping.is_set():
			# One time only: at the next signal the event loop can be closed.
			self.web_stopping.set()
			self.web.close_realtime()
		# Uvicorn stops to accept new requests, completes the open requests, and runs
		# the ASGI lifespan shutdown. In that shutdown realtime releases its redis
		# bridge and its clients. A second signal stops the process immediately.
		self.web.stop(sig, frame)

	def _restart(self) -> None:
		"""Stop the web app for a restart, on a thread, after the last job.

		A worker looks at its stop flag only between two polls of redis, and it can still
		get a long job from the last poll. The web app continues to serve for that time."""
		self.jobs.wait(self.config.job_drain_seconds)
		if self.restarting.is_set():
			self._stop_web(signal.SIGHUP)

	def __init__(self, config: Config):
		self.config = config
		self.traffic = Traffic()
		self.web = WebServer(config, self.traffic)
		self.jobs = BackgroundJobs(config, self.traffic)
		self.scheduler = Scheduler()
		self.restart = threading.Thread(target=self._restart, name="restart", daemon=True)
		self.draining = threading.Event()
		self.restarting = threading.Event()
		self.web_stopping = threading.Event()
		self.source = SourceWatch(self.draining) if config.dev else None

	def run(self) -> None:
		for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
			signal.signal(sig, self.drain)

		if self.config.has_restart_limit:
			RestartWatch(self.config, self.traffic, self.draining).start()
		if self.source:
			self.source.start()
		self.jobs.start()
		self.scheduler.start()

		# Uvicorn takes SIGINT and SIGTERM for the time of run(). It sends them to
		# server.handle_exit, and it sends them again to the process at the end. The
		# runner replaces that function. Thus the jobs stop at the same time as the web
		# app, and not after it.
		self.web.serve(self.drain)

		self.jobs.stop()
		if not self.restarting.is_set():
			# A restart waited for the jobs before it stopped the web app.
			self.jobs.wait(self.config.job_drain_seconds)
		if self.restarting.is_set():
			# execv keeps the PID. Thus a supervisor sees one good process at all times.
			# Use orig_argv and not argv: "-m frappe.runner" must come back in the same
			# form. The path of this file puts the frappe directory on sys.path.
			logger.info("re-exec")
			if self.source:
				self.source.stop()
			self.web.listener.hand_over()
			os.execv(sys.executable, sys.orig_argv)

	def drain(self, sig, frame=None) -> None:
		"""Stop the work in a smooth manner. SIGHUP restarts, SIGINT and SIGTERM stop.

		An exit signal has more priority than SIGHUP. A SIGHUP that comes during the
		shutdown must not start the process again. The restart watch can send such a
		SIGHUP."""
		first = not self.draining.is_set()
		if first:
			self.draining.set()
			logger.info("%s: shutdown starts (%s)", signal.Signals(sig).name, self.traffic.summary)
			self.jobs.stop()

		if sig == signal.SIGHUP:
			if first:
				self.restarting.set()
				self.restart.start()
			return

		self.restarting.clear()
		self.web.listener.close()
		self._stop_web(sig, frame)


class HelpFormatter(argparse.ArgumentDefaultsHelpFormatter, argparse.RawDescriptionHelpFormatter):
	"""Show the default of each flag, and keep the line breaks of the description."""


def main() -> None:
	"""Read the command line and run the process. Each flag has the name of a field
	of Config, thus the namespace of argparse is the config."""
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=HelpFormatter)
	parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
	parser.add_argument("--port", type=int, default=8000, help="port to listen on")
	parser.add_argument("--uds", help="unix socket to listen on; it wins over --host and --port")
	parser.add_argument("--queue", help="comma separated queues; unset means all of them")
	parser.add_argument("--verbose", action="store_true", help="log each job and each realtime packet")
	parser.add_argument(
		"--dev",
		action="store_true",
		help="reload on a change of a python file, and send the assets",
	)
	parser.add_argument(
		"--serve-assets",
		action="store_true",
		help="send /assets and /files without --dev's reload, for a dev bench that does not want it",
	)
	parser.add_argument(
		"--web-threads", type=int, default=0, help="concurrent web requests (0 = the default of frappe.asgi)"
	)
	parser.add_argument("--job-threads", type=int, default=1, help="concurrent background jobs")
	parser.add_argument(
		"--restart-after-requests", type=int, default=5000, help="web requests before a restart (0 = never)"
	)
	parser.add_argument(
		"--restart-after-jobs", type=int, default=500, help="jobs before a restart (0 = never)"
	)
	parser.add_argument(
		"--restart-idle-seconds",
		type=float,
		default=300,
		help="time without a web request before a restart (0 = never)",
	)
	parser.add_argument(
		"--request-drain-seconds", type=float, default=60, help="how long to wait for the open requests"
	)
	parser.add_argument(
		"--job-drain-seconds", type=float, default=600, help="how long to wait for a job in progress"
	)

	config = Config(**vars(parser.parse_args()))

	# Run from sites/, the way frappe's own worker and scheduler processes do, and
	# the way frappe_runtime.server.serve() already does for the standalone server.
	# frappe's execute_job() calls frappe.init(site, force=True) with the default
	# sites_path="." for every job, so from anywhere else each job dies with
	# "IncorrectSitePath: 404 Not Found: <site> does not exist". A re-exec keeps the
	# cwd, so enter_sites_dir() must give the same cwd when it runs again from sites/.
	enter_sites_dir()
	# INFO, not the level services.frappe-nix.logging.level sets: what reaches the root
	# logger here is mostly the runner's own lifecycle (restarts, drains), which is
	# what an operator reads the unit's journal for. Frappe's application loggers
	# do not propagate to it; FRAPPE_NIX_LOG_LEVEL governs those.
	setup_logging(logging.INFO)
	if config.verbose:
		logging.getLogger("frappe.realtime.packets").setLevel(logging.INFO)
	Runner(config).run()


if __name__ == "__main__":
	main()
