"""Exit codes, errors and the drift report format the commands share (spec §3.3).

Every command exits with one of these codes, and when several apply the highest wins:

====  =================================================================================
0     clean: nothing to write, or everything written
1     drift: a managed file is missing, differs or should not exist (``--check`` only)
2     invalid configuration that sync cannot fix (schema, unknown sibling, bad argument)
3     environment error: not an app, not a git repository, unreadable lock, version skew
====  =================================================================================

The codes, the errors and ``Finding`` are standards-core's (``standards_core.common.report``),
so an error the core raises for frappe-nix (``pin-path``, F2) is one a frappe-nix command
catches, and the reverse. ``FrappeNixError`` is the core's ``StandardsError`` under the name
frappe-nix-tools' modules use until they are repointed. ``render`` keeps frappe-nix's
signature (the engine table as ``frappe_nix``) over the core's, which takes the product.
"""

from standards_core.common.report import (
	CLEAN,
	DRIFT,
	ENVIRONMENT,
	INVALID,
	STATUS,
	ConfigError,
	EnvError,
	Finding,
	annotation,
	worst,
)
from standards_core.common.report import StandardsError as FrappeNixError
from standards_core.common.report import render as _render

__all__ = [
	"CLEAN",
	"DRIFT",
	"ENVIRONMENT",
	"INVALID",
	"STATUS",
	"ConfigError",
	"EnvError",
	"Finding",
	"FrappeNixError",
	"annotation",
	"render",
	"worst",
]


def render(findings: list[Finding], fmt: str, code: int, frappe_nix: dict | None = None) -> str:
	"""Format ``findings`` as ``text``, ``json`` or ``github`` (text plus ``::error`` annotations).

	In ``github`` the text part (paths, problems and diffs, which hold file contents) is
	wrapped in ``::stop-commands::``, so no line of it runs as a workflow command, and the
	annotations follow it, escaped.
	"""
	# Imported here: the product reads common.config, which imports this module.
	from frappe_nix_tools.product import PRODUCT

	return _render(findings, fmt, code, frappe_nix, product=PRODUCT)
