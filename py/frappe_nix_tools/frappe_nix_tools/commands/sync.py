"""``frappe-nix sync --write|--check``: standards-core's sync (``standards_core.commands.sync``)
with frappe-nix's product: its handlers, hooks and sync steps (``frappe_nix_tools.plugin``).
``frappe-init --sync`` and ``frappe-init --check`` run it (``frappe_init/app_mode.py``)."""

import argparse

from standards_core.cli import SUMMARY
from standards_core.commands import sync

from frappe_nix_tools.product import PRODUCT


def register(subparsers: argparse._SubParsersAction) -> None:
	sync.register(subparsers, PRODUCT)
	subparsers.choices["sync"].set_defaults(product=PRODUCT)
	for action in subparsers._choices_actions:
		if action.dest == "sync":
			action.help = PRODUCT.help.get("sync" + SUMMARY, action.help)
