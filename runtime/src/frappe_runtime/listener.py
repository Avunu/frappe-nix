"""The listening socket of the runner, which stays open across a restart.

The runner restarts itself with execv. Uvicorn closes the socket that it opened, thus
from the shutdown until the new process listened, each request got a 502 from nginx
(erp.avunu.net, 2026-12-26: about 4 seconds, each two hours). Here the runner owns the
socket, and uvicorn gets a duplicate of it. The kernel queues the connections that come
while no process accepts them, and the new process, which inherits the socket, serves
them. This module does not import frappe, thus a check can run it without a bench.
"""

from __future__ import annotations

import logging
import os
import socket
import stat
from contextlib import suppress

logger = logging.getLogger("frappe.runner")

# The file descriptors that a runner gives to itself through execv.
ENV = "FRAPPE_NIX_LISTEN_FDS"
BACKLOG = 2048
# The permissions that uvicorn gives to a new unix socket. The directory controls the access.
UDS_MODE = 0o666


class Listener:
	"""The sockets on one address. Only a host name can give more than one."""

	def _identity(self) -> tuple[int, int] | None:
		"""Which file is at the path of the unix socket, or None if it is not a socket."""
		if not self.uds:
			return None
		with suppress(FileNotFoundError):
			info = os.stat(self.uds)
			if stat.S_ISSOCK(info.st_mode):
				return info.st_dev, info.st_ino
		return None

	def _inherited(self) -> list[int]:
		# Remove the variable: a child process must not take these numbers for its own.
		value = os.environ.pop(ENV, "")
		if not value:
			return []
		fds = [int(fd) for fd in value.split(",")]
		for fd in fds:
			os.set_inheritable(fd, False)
		if self.uds and self._identity() is None:
			# Someone removed the file. No client can reach the socket without it.
			for fd in fds:
				os.close(fd)
			return []
		return fds

	def _bind(self) -> list[int]:
		if self.uds:
			# A killed process leaves its file, and bind() fails on a file that exists.
			with suppress(FileNotFoundError):
				os.unlink(self.uds)
			sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
			sock.bind(self.uds)
			os.chmod(self.uds, UDS_MODE)
			sock.listen(BACKLOG)
			return [sock.detach()]

		addresses = socket.getaddrinfo(
			self.host or None, self.port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE
		)
		return [
			socket.create_server(address, family=family, backlog=BACKLOG).detach()
			for family, address in dict.fromkeys((family, address) for family, _, _, _, address in addresses)
		]

	def __init__(self, host: str, port: int, uds: str | None = None):
		self.host = host
		self.port = port
		self.uds = uds
		self.fds = self._inherited() or self._bind()
		self._file = self._identity()
		logger.info("listening on %s", f"unix socket {uds}" if uds else f"http://{host}:{port}")

	def sockets(self) -> list[socket.socket]:
		"""Duplicates for uvicorn, which closes what it gets."""
		return [socket.socket(fileno=os.dup(fd)) for fd in self.fds]

	def hand_over(self) -> None:
		"""Keep the sockets open through the execv that comes next."""
		for fd in self.fds:
			os.set_inheritable(fd, True)
		if self.fds:
			os.environ[ENV] = ",".join(map(str, self.fds))

	def close(self) -> None:
		"""Refuse new connections. For a stop: no process comes to serve them."""
		fds, self.fds = self.fds, []
		for fd in fds:
			os.close(fd)
		# The path can belong to a runner that started after this one.
		if self.uds and self._file and self._identity() == self._file:
			with suppress(FileNotFoundError):
				os.unlink(self.uds)
