"""``frappe-nix repo apply|audit|rollout|doctor|targets``: standards-core's ``repo`` commands
(``standards_core.commands.repo``) with frappe-nix's product: the fleet list's ``apps``, the
not-opted-in app layer, the documentation URL, the doctor's listing rows, the scorecard rows
only frappe-nix has and the rollout's frozen-branch move and relock
(``frappe_nix_tools.plugin.fleet``). Its ``--help`` texts are ``plugin/fleet.py``'s ``HELP``."""

import argparse

from standards_core import cli
from standards_core.commands import repo

from frappe_nix_tools.product import PRODUCT


def register(subparsers: argparse._SubParsersAction) -> None:
	repo.register(subparsers, PRODUCT)
	parser = subparsers.choices["repo"]
	parser.set_defaults(product=PRODUCT)
	for action in subparsers._choices_actions:
		if action.dest == "repo":
			action.help = PRODUCT.help.get("repo" + cli.SUMMARY, action.help)
	cli._summaries(PRODUCT, "repo", parser)
