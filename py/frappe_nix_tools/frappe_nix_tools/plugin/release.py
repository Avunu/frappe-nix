"""frappe-nix's version scheme and branching models (spec §4.4, §5.9, S12, S41).

``frappe-major``: an app's major is the Frappe major it targets (``frappe-major``), so
the scheme never raises it. A ``type!:`` subject, a ``BREAKING CHANGE`` footer and a
``Release-As`` whose major is another are refused (``frappe-nix policy``), and the
release branch takes only ``<tag-prefix><major>.*`` tags (``ci fast-forward``).

``develop+version``: pull requests go to ``develop``; release-please tags on it, and
``ci fast-forward`` moves ``version-<frappe-major>`` to each tag. ``main+tags``: pull
requests go to ``main``, release-please tags there, and no branch follows the tags.
``main+release``, a bench's: as ``main+tags``, and ``ci fast-forward`` moves ``release``, which
production deploys from, to each tag.
"""

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from standards_core.common.report import ConfigError
from standards_core.product import Branching, Facts, Level

from frappe_nix_tools.common import benches
from frappe_nix_tools.common.appgates import RELEASE

_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_BANG = re.compile(r"^[a-z]+(\([^)]*\))?!:")
_BREAKING = re.compile(r"^BREAKING[ -]CHANGE:", re.M)
_RELEASE_AS = re.compile(r"^Release-As:\s*v?(\d+)\.\d+\.\d+\S*\s*$", re.M | re.I)


def _major(cfg: Mapping[str, Any]) -> int:
	return int(cfg["frappe-major"])


def major_problems(text: str, major: int) -> list[str]:
	"""The major rules (S12) a commit message or PR title breaks under ``frappe-major``: no
	``!``, no ``BREAKING CHANGE`` footer, and a ``Release-As`` only on the Frappe major.
	``text`` comes without its comment lines (``policy.message_problems``)."""
	lines = text.splitlines()
	subject = next((line for line in lines if line.strip()), "")
	why = f"the major is the Frappe major ({major})"
	out = []
	if _BANG.match(subject):
		out.append(f"{subject!r}: `!` marks a major bump, and {why}")
	if _BREAKING.search(text):
		out.append(f"a BREAKING CHANGE footer marks a major bump, and {why}")
	for m in _RELEASE_AS.finditer(text):
		if int(m[1]) != major:
			out.append(f"Release-As: {m[0].split(':', 1)[1].strip()} — its major must be {major}")
	return out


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
		return major_problems(text, _major(cfg))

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
		"main+release": Branching(
			name="main+release",
			flow="tags",
			integration=lambda cfg: "main",
			release_branch=lambda cfg, facts: RELEASE,
			release_pattern=f"refs/heads/{RELEASE}",
			release_label=RELEASE,
			tags=True,
		),
	}
)


def pr_checks(pr: Any) -> list[str]:
	"""``policy --pr``'s own check (``hooks.pr_checks``): a release-please PR's head passes
	``frappe-nix compat`` (spec §5.9, check 4), with ``GITHUB_HEAD_REF`` naming that branch."""
	if not pr.head_ref.startswith("release-please--"):
		return []
	import os

	from frappe_nix_tools.commands import compat

	old = os.environ.get("GITHUB_HEAD_REF")
	os.environ["GITHUB_HEAD_REF"] = pr.head_ref
	try:
		# A bench's version is its in-tree app's, which has the rules (spec §11).
		root = benches.app_root(pr.root) if benches.is_bench(pr.root) else pr.root
		return [f"compat: {v}" for v in compat.violations(root)]
	finally:
		if old is None:
			os.environ.pop("GITHUB_HEAD_REF", None)
		else:
			os.environ["GITHUB_HEAD_REF"] = old
