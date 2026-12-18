"""``frappe-nix <command>``: the dispatcher.

``ci``, ``repo`` and ``sync`` are standards-core's commands with frappe-nix's product
(``commands/ci.py``, ``commands/repo.py``, ``commands/sync.py``); ``EXTRA_COMMANDS`` are the
Frappe-only ones, as standards-core's extra commands (``standards_core.commands.Command``);
``OWN_COMMANDS`` are frappe-nix-tools' own until the core's take them over (``config``,
``profile``, ``data-path`` and ``pin-path`` once the core names a checkout as frappe-nix does;
``policy`` with its PR hooks). The commands are listed by module name, as they always were.
"""

import argparse
import importlib
import os
import sys
import traceback

from standards_core.commands import Command

from frappe_nix_tools import __version__
from frappe_nix_tools.common.report import ENVIRONMENT, INVALID, FrappeNixError

DOCS = "https://github.com/Avunu/frappe-nix/tree/main/docs/app-standards"


def _command(name: str, module: str) -> Command:
	"""``frappe_nix_tools.commands.<module>``'s ``register(subparsers)`` as a ``Command``."""

	def register(subparsers: argparse._SubParsersAction, _product: object) -> None:
		importlib.import_module(f"frappe_nix_tools.commands.{module}").register(subparsers)

	return Command(name, register, sort_key=module)


#: standards-core's commands, with frappe-nix's product.
CORE_COMMANDS = (_command("ci", "ci"), _command("repo", "repo"), _command("sync", "sync"))

#: The Frappe-only commands (standards-core's ``extra_commands``).
EXTRA_COMMANDS = (
	_command("apps-catalog", "apps_catalog"),
	_command("compat", "compat"),
	_command("gate", "gate"),
	_command("icon", "icon"),
	_command("listing", "listing"),
	_command("minibench", "minibench"),
	_command("ratchet", "ratchet"),
	_command("test-report", "test_report"),
	_command("testmap", "testmap"),
	_command("unchecked-js", "unchecked_js"),
)

#: frappe-nix-tools' own until standards-core's take them over.
OWN_COMMANDS = (
	_command("config", "config"),
	_command("data-path", "paths"),
	_command("policy", "policy"),
	_command("profile", "profile"),
)


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="frappe-nix",
		description=f"frappe-nix's app standards tools. See {DOCS}.",
	)
	parser.add_argument("--version", action="version", version=__version__)
	subparsers = parser.add_subparsers(dest="command", metavar="<command>", title="commands")
	from frappe_nix_tools.product import PRODUCT

	commands = [*CORE_COMMANDS, *EXTRA_COMMANDS, *OWN_COMMANDS]
	for command in sorted(commands, key=lambda c: (c.sort_key or c.name, c.name)):
		before = set(subparsers.choices)
		command.register(subparsers, PRODUCT)
		if command.name not in set(subparsers.choices) - before:
			raise RuntimeError(f"command {command.name!r} did not register itself")
	return parser


def main(argv: list[str] | None = None) -> int:
	# Building the parser imports every command module, so a broken module or a missing
	# dependency fails inside the try below too: exit 3, never Python's 1.
	prefix = "frappe-nix"
	try:
		parser = build_parser()
		args = parser.parse_args(argv)
		if args.command is None:
			parser.print_help(sys.stderr)
			return INVALID
		prefix = f"frappe-nix {args.command}"
		return args.func(args)
	except FrappeNixError as e:
		print(f"{prefix}: {e}", file=sys.stderr)
		return e.code
	except Exception as e:
		# A bug, or a failure no command anticipated: never exit 1, which means drift
		# (spec §3.3). FRAPPE_NIX_DEBUG=1 prints the traceback.
		if os.environ.get("FRAPPE_NIX_DEBUG"):
			traceback.print_exc()
		print(f"{prefix}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
		return ENVIRONMENT


if __name__ == "__main__":
	sys.exit(main())
