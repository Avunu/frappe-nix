"""``frappe-nix <command>``: standards-core's dispatcher (``standards_core.cli``) with frappe-nix's
product.

The core's commands (``ci``, ``config``, ``data-path``, ``pin-path``, ``policy``, ``profile``,
``repo``, ``sync``) run with ``PRODUCT``; ``EXTRA_COMMANDS`` are the Frappe-only ones, as the
core's extra commands (``standards_core.commands.Command``), listed by module name as they
always were.
"""

import argparse
import importlib
import sys
from collections.abc import Sequence

import standards_core.cli
from standards_core.commands import Command

from frappe_nix_tools.plugin import bench
from frappe_nix_tools.product import PRODUCT


def _command(name: str, module: str) -> Command:
	"""``frappe_nix_tools.commands.<module>``'s ``register(subparsers)`` as a ``Command``."""

	def register(subparsers: argparse._SubParsersAction, _product: object) -> None:
		importlib.import_module(f"frappe_nix_tools.commands.{module}").register(subparsers)

	return Command(name, register, sort_key=module)


#: The Frappe-only commands (standards-core's ``extra_commands``).
EXTRA_COMMANDS = (
	_command("apps-catalog", "apps_catalog"),
	_command("compat", "compat"),
	_command("gate", "gate"),
	_command("icon", "icon"),
	_command("inline-app", "inline_app"),
	_command("listing", "listing"),
	_command("minibench", "minibench"),
	_command("ratchet", "ratchet"),
	_command("test-report", "test_report"),
	_command("testmap", "testmap"),
	_command("unchecked-js", "unchecked_js"),
)


def build_parser() -> argparse.ArgumentParser:
	return standards_core.cli.build_parser(PRODUCT, EXTRA_COMMANDS)


def main(argv: Sequence[str] | None = None) -> int:
	argv = sys.argv[1:] if argv is None else list(argv)
	code = bench.main(PRODUCT, argv, EXTRA_COMMANDS)
	return code if code is not None else standards_core.cli.main(PRODUCT, argv, EXTRA_COMMANDS)


if __name__ == "__main__":
	sys.exit(main())
