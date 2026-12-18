"""GitHub through the ``gh`` CLI: standards-core's ``standards_core.common.github``, with
frappe-nix's gate contexts (spec §4, §5.6).

frappe-nix's own commands (the ``repo`` group, ``listing``) and the core's ``ci`` steps share
one module, so one ``use(fake)`` swaps the transport for both; tests need neither the network
nor ``gh``.
"""

from collections.abc import Sequence

from standards_core.common import github as _core
from standards_core.common.github import (
	ACTIONS_APP_ID,
	GitHubError,
	Result,
	Transport,
	cli,
	get,
	get_or_none,
	request,
	required_contexts,
	use,
)

__all__ = [
	"ACTIONS_APP_ID",
	"GitHubError",
	"Result",
	"Transport",
	"cli",
	"gate_contexts",
	"gates_protected",
	"get",
	"get_or_none",
	"request",
	"required_contexts",
	"use",
]


def gate_contexts(gates: Sequence[str]) -> list[str]:
	"""``ci / <gate>`` for each gate (S3)."""
	from frappe_nix_tools.product import PRODUCT

	return _core.gate_contexts(PRODUCT, gates)


def gates_protected(repo: str, branch: str, gates: Sequence[str]) -> bool:
	"""Whether every enabled gate's context is required on ``branch`` (the auto-merge safety rule, §4.5)."""
	from frappe_nix_tools.product import PRODUCT

	return _core.gates_protected(PRODUCT, repo, branch, gates)
