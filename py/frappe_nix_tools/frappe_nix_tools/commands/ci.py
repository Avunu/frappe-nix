"""``frappe-nix ci <step>``: standards-core's ``ci`` steps (``standards_core.commands.ci``) with
frappe-nix's product: its labels, decision table, old flag names, ``relock-doctypes`` step and
lock rules (``frappe_nix_tools.plugin.ci``). Its ``--help`` texts are ``plugin/ci.py``'s ``HELP``."""

import argparse

from standards_core import cli
from standards_core.commands import ci

from frappe_nix_tools.product import PRODUCT


def register(subparsers: argparse._SubParsersAction) -> None:
	ci.register(subparsers, PRODUCT)
	parser = subparsers.choices["ci"]
	parser.set_defaults(product=PRODUCT)
	for action in subparsers._choices_actions:
		if action.dest == "ci":
			action.help = PRODUCT.help.get("ci" + cli.SUMMARY, action.help)
	cli._summaries(PRODUCT, "ci", parser)
