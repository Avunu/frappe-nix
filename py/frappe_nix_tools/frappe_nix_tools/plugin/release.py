"""frappe-nix's version scheme and branching models (spec §4.4, §5.9, S12, S41).

``frappe-major``: an app's major is the Frappe major it targets (``frappe-major``), so
the scheme never raises it. A ``type!:`` subject, a ``BREAKING CHANGE`` footer and a
``Release-As`` whose major is another are refused (``frappe-nix policy``), and the
release branch takes only ``<tag-prefix><major>.*`` tags (``ci fast-forward``).

``develop+version``: pull requests go to ``develop``; release-please tags on it, and
``ci fast-forward`` moves ``version-<frappe-major>`` to each tag. ``main+tags``: pull
requests go to ``main``, release-please tags there, and no branch follows the tags.
"""

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from standards_core.common.report import ConfigError
from standards_core.product import Branching, Facts, Level

_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _major(cfg: Mapping[str, Any]) -> int:
	return int(cfg["frappe-major"])


class FrappeMajor:
	"""``frappe-major``: ``<frappe-major>.<minor>.<patch>``, the major never bumped."""

	name = "frappe-major"

	def valid(self, version: str, cfg: Mapping[str, Any], facts: Facts) -> str | None:
		m = _SEMVER.fullmatch(version)
		if not m:
			return f"{version} is not <major>.<minor>.<patch>"
		if int(m[1]) != _major(cfg):
			return f"{version} is not on Frappe major {_major(cfg)}"
		return None

	def bump(self, version: str, level: Level, cfg: Mapping[str, Any], facts: Facts) -> str:
		m = _SEMVER.fullmatch(version)
		if not m or level == "major":
			raise ConfigError(
				f"frappe-major cannot raise {version} by {level}: the major is the Frappe major"
			)
		major, minor, patch = (int(g) for g in m.groups())
		if level == "minor":
			return f"{major}.{minor + 1}.0"
		return f"{major}.{minor}.{patch + 1}"

	def message_problems(self, text: str, cfg: Mapping[str, Any], facts: Facts) -> list[str]:
		from frappe_nix_tools.commands import policy

		return policy.message_problems(text, _major(cfg))

	def tag_problem(self, tag: str, cfg: Mapping[str, Any], facts: Facts) -> str | None:
		want = f"{cfg.get('releases', {}).get('tag-prefix', 'v')}{_major(cfg)}."
		return None if tag.startswith(want) else f"it does not start with {want}"


VERSION_SCHEMES = MappingProxyType({"frappe-major": FrappeMajor()})

BRANCHING = MappingProxyType(
	{
		"develop+version": Branching(
			name="develop+version",
			flow="tags",
			integration=lambda cfg: "develop",
			release_branch=lambda cfg, facts: f"version-{_major(cfg)}",
			release_pattern="refs/heads/version-*",
			release_label="version-*",
			tags=True,
		),
		"main+tags": Branching(
			name="main+tags",
			flow="tags",
			integration=lambda cfg: "main",
			release_branch=lambda cfg, facts: "",
			tags=True,
		),
	}
)
