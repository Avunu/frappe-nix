"""frappe-nix's fleet hooks: what standards-core's ``repo`` commands (``apply``, ``audit``,
``doctor``, ``rollout``, ``targets``) ask the product (nix-devops standards/DESIGN.md §7, §16.B).

- ``fleet_table``: a repository that has not opted in is resolved with ``frappe-major = 16``,
  the major the fleet's apps are on.
- ``documentation_url``: ``{documentation}`` in the repository settings is the listing's
  ``documentation`` (``marketplace/listing.toml``) when ``listing`` is on, else the fleet
  entry's (spec §4.9).
- ``doctor_rows``: ``listing.publish``'s ``REGISTRY_TOKEN`` secret and registry fork, and the
  catch-up caveat of §4.7 while auto-merge is on and a CI schedule is off.
- ``AUDIT_ROWS``: the scorecard rows only frappe-nix has (A6-A8, A12-A17, and A9's legacy
  tooling), and frappe-nix's own words for A2, A10 and A11; A5 follows the app's
  ``ci.nightly``.
- ``rollout_prepare``: ``repo rollout --to`` moves a flake off a frozen ``release-<N>``
  branch first (``leave_frozen_release``), and ``ROLLOUT_STEPS`` relocks the bench before
  the sync.

``download_report`` and ``fetch_url`` are the seams the tests replace, like the core's
``audit.run_tool``.
"""

import dataclasses
import json
import re
import tempfile
import tomllib
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

from standards_core.commands.repo import audit, doctor
from standards_core.commands.repo.audit import AMBER, GREEN, NA, RED, UNKNOWN, Audit, RowSpec
from standards_core.commands.repo.doctor import Row
from standards_core.commands.repo.targets import Target
from standards_core.common import github, repo
from standards_core.common.report import EnvError

from frappe_nix_tools.common import flakelock
from frappe_nix_tools.scaffold import context

# --- repo targets, repo apply ----------------------------------------------------------


def fleet_table(repo_name: str, entry: Mapping[str, Any], ref: str) -> dict[str, Any]:
	"""The app layer of a repository without ``[tool.frappe-nix]``: the fleet's Frappe major."""
	return {"frappe-major": 16}


def documentation_url(t: Target) -> str:
	"""``{documentation}`` (§4.9): the listing's, else the fleet entry's, else nothing."""
	if t.modules.get("listing") and t.root is not None:
		path = t.root / "marketplace" / "listing.toml"
		if path.is_file():
			try:
				doc = tomllib.loads(path.read_text())
			except (OSError, tomllib.TOMLDecodeError):
				doc = {}
			url = doc.get("documentation")
			if isinstance(url, str) and url:
				return url
	return t.entry.get("documentation", "")


def description(t: Target) -> str:
	"""``{description}``: the listing's tagline when ``listing`` is on, else the fleet entry's
	``description``, else nothing (the repository's About text is then left as it is)."""
	if t.modules.get("listing") and t.root is not None:
		path = t.root / "marketplace" / "listing.toml"
		if path.is_file():
			try:
				doc = tomllib.loads(path.read_text())
			except (OSError, tomllib.TOMLDecodeError):
				doc = {}
			tagline = doc.get("tagline")
			if isinstance(tagline, str) and tagline:
				return tagline
	return t.entry.get("description", "")


# --- repo doctor -----------------------------------------------------------------------


def doctor_rows(r: str, rc: Any) -> tuple[list[Row], list[str]]:
	"""``listing.publish``'s secret and registry fork, and the §4.7 catch-up notice."""
	cfg, modules = rc.cfg, rc.modules
	rows: list[Row] = []
	notices: list[str] = []
	settings = f"https://github.com/{r}/settings"
	auto_merge = modules.get("dependabot") and cfg.get("dependabot", {}).get("auto-merge", True)
	schedules = cfg.get("ci", {}).get("schedules", {})
	if auto_merge and modules.get("ci") and (not schedules.get("ci") or not schedules.get("release")):
		notices.append(
			"ci.schedules.ci or ci.schedules.release is off while auto-merge is on: a GITHUB_TOKEN"
			" auto-merge raises no push, so the integration branch's CI status and the release PR"
			" catch up only on the next human push (§4.7)"
		)
	listing = cfg.get("listing", {})
	if modules.get("listing") and listing.get("publish"):
		rows.append(
			Row(
				"listing",
				"secret REGISTRY_TOKEN",
				doctor._secret(r, "REGISTRY_TOKEN"),
				f"{settings}/secrets/actions",
			)
		)
		fork = listing.get("registry-fork", "")
		rows.append(
			Row(
				"listing",
				f"registry fork {fork or '(listing.registry-fork is empty)'}",
				doctor._status(lambda: bool(fork) and github.get_or_none(f"repos/{fork}") is not None),
				"listing.registry-fork in the profile",
			)
		)
	return rows, notices


# --- repo audit: the seams tests replace -----------------------------------------------


def fetch_url(url: str) -> str | None:
	"""The body of ``url`` over https, or ``None`` on any failure."""
	try:
		with urllib.request.urlopen(url, timeout=30) as resp:
			return resp.read().decode("utf-8", errors="replace")
	except Exception:
		return None


def download_report(r: str, run_id: int) -> dict | None:
	"""``frappe-test-report.json`` from the run's ``test-report`` artifact."""
	with tempfile.TemporaryDirectory() as d:
		res = github.cli("run", "download", str(run_id), "-R", r, "-n", "test-report", "-D", d)
		if res.code != 0:
			return None
		path = Path(d) / "frappe-test-report.json"
		if not path.is_file():
			return None
		try:
			return json.loads(path.read_text())
		except (OSError, json.JSONDecodeError):
			return None


# --- repo audit: shared reads ----------------------------------------------------------


def test_report(a: Audit) -> dict | None:
	run = audit.latest_run(a, "ci.yml", a.t.integration)
	if not run:
		return None
	return a.once("report", lambda: download_report(a.r, run["id"]))


def pyproject_doc(a: Audit) -> dict:
	try:
		return tomllib.loads((a.root / "pyproject.toml").read_text())
	except (OSError, tomllib.TOMLDecodeError):
		return {}


# --- repo audit: the rows --------------------------------------------------------------


def a2(a: Audit) -> tuple[str, str]:
	if not a.t.release_branch:
		return NA, "no release branch under main+tags"
	return audit.a2(a)


def a5(a: Audit) -> tuple[str, str]:
	"""The core's A5, without the nightly when the app turns it off (``ci.nightly``)."""
	if a.t.cfg.get("ci", {}).get("nightly", True):
		return audit.a5(a)
	product = a.product
	quiet = dataclasses.replace(product, ci=dataclasses.replace(product.ci, nightly_workflow=""))
	return audit.a5(Audit(dataclasses.replace(a.t, product=quiet), a.against, a.cache))


def a6(a: Audit) -> tuple[str, str]:
	report = test_report(a)
	ty = (report or {}).get("ty")
	if not isinstance(ty, dict):
		return UNKNOWN, "no ty result in the test report"
	return (
		(GREEN, f"{ty.get('ignores', 0)} ignores")
		if ty.get("diagnostics") == 0
		else (RED, f"{ty.get('diagnostics')} diagnostics")
	)


def a7(a: Audit) -> tuple[str, str]:
	problems = []
	if "typecheck" in a.t.gates:
		run = audit.latest_run(a, "ci.yml", a.t.integration)
		jobs = {j.get("name"): j.get("conclusion") for j in audit.run_jobs(a, run["id"])} if run else {}
		if jobs.get("ci / typecheck") != "success":
			problems.append(f"ci / typecheck {jobs.get('ci / typecheck', 'absent')}")
	code, _ = audit.tool(a, "compat")
	if code != 0:
		problems.append("frappe-nix compat failed")
	if problems:
		return RED, "; ".join(problems)
	ts = a.t.cfg.get("typescript", {})
	if ts.get("check-js") and a.t.cfg.get("unchecked-js"):
		return AMBER, f"{len(a.t.cfg['unchecked-js'])} unchecked-js file(s)"
	return GREEN, ""


def a8(a: Audit) -> tuple[str, str]:
	report = test_report(a)
	if not report:
		return UNKNOWN, "no test report"
	cov = report.get("coverage") or {}
	percent, floor = cov.get("percent"), cov.get("fail_under")
	untested = (report.get("testmap") or {}).get("untested", [])
	if percent is None or floor is None:
		return UNKNOWN, "no coverage in the test report"
	if percent < floor or untested:
		return RED, f"coverage {percent} (floor {floor}); untested {len(untested)}"
	target = a.t.cfg.get("tests", {}).get("coverage", {}).get("target", 80)
	if floor < target or a.t.cfg.get("coverage-omit"):
		return AMBER, f"coverage {percent}, floor {floor} below the target {target}"
	return GREEN, f"coverage {percent}"


def a9(a: Audit) -> tuple[str, str]:
	"""The core's legacy files, and Frappe's legacy tooling: a tracked ``public/dist``, the
	pyupgrade and codesorter hooks, a ruff ``extend-exclude``."""
	problems = []
	report = audit.sync_report(a) or {}
	legacy = [f["path"] for f in report.get("files", []) if "legacy" in (f.get("problem") or "")]
	if legacy:
		problems.append(f"legacy files: {', '.join(legacy)}")
	dist = repo.ls_files(a.root, ":(glob)**/public/dist/**")
	if dist:
		problems.append(f"{len(dist)} tracked file(s) under public/dist")
	pre = a.root / ".pre-commit-config.yaml"
	text = pre.read_text() if pre.is_file() else ""
	for tool_name in ("pyupgrade", "codesorter"):
		if tool_name in text.lower():
			problems.append(f"{tool_name} in .pre-commit-config.yaml")
	if problems:
		return RED, "; ".join(problems)
	exclude = pyproject_doc(a).get("tool", {}).get("ruff", {}).get("extend-exclude")
	if exclude:
		return AMBER, f"tool.ruff.extend-exclude: {exclude}"
	return GREEN, ""


def a12(a: Audit) -> tuple[str, str]:
	code, _ = audit.tool(a, "listing", "readme", "--check")
	readme = a.root / "README.md"
	link = a.t.cfg.get("org", {}).get("dev-docs-url", "")
	has_link = readme.is_file() and link and link in readme.read_text()
	if code != 0:
		return RED, "listing readme --check failed"
	return (GREEN, "") if has_link else (RED, "README lacks the org.dev-docs-url link")


def a13(a: Audit) -> tuple[str, str]:
	code, _ = audit.tool(a, "icon", "check", "--structural")
	return (GREEN, "") if code == 0 else (RED, "icon check --structural failed")


def a14(a: Audit) -> tuple[str, str]:
	problems = []
	if a.t.entry.get("list", True):
		code, _ = audit.tool(a, "listing", "check", "--links-only")
		if code != 0:
			problems.append("links")
	code, _ = audit.tool(a, "listing", "check")
	if code != 0:
		problems.append("listing check")
	base = a.root / "marketplace" / "semgrep-baseline.json"
	try:
		findings = json.loads(base.read_text()).get("findings", [])
	except (OSError, json.JSONDecodeError):
		findings = []
	if findings:
		problems.append(f"{len(findings)} baseline finding(s)")
	return (RED, "; ".join(problems)) if problems else (GREEN, "")


def a15(a: Audit) -> tuple[str, str]:
	run = audit.latest_run(a, "nightly.yml")
	if not run:
		return RED, "nightly never ran"
	# `shots` runs frappe-shots; `shots-push` pushes its patch, and is skipped when nothing changed.
	jobs = audit.run_jobs(a, run["id"])
	pushes = [j for j in jobs if (j.get("name") or "").endswith("shots-push")]
	shots = [j for j in jobs if "shots" in (j.get("name") or "") and j not in pushes]
	if not shots or shots[0].get("conclusion") != "success":
		return RED, f"shots {shots[0].get('conclusion') if shots else 'absent'}"
	if pushes and pushes[0].get("conclusion") not in ("success", "skipped"):
		return RED, f"shots-push {pushes[0].get('conclusion')}"
	prs = github.get(f"repos/{a.r}/pulls?state=open&per_page=100") or []
	old = [
		p["number"]
		for p in prs
		if any(lb.get("name") == "screenshots" for lb in p.get("labels", []))
		and audit._days_since(p.get("created_at")) > 7
	]
	return (AMBER, f"screenshots PR #{old[0]} older than 7 days") if old else (GREEN, "")


def a16(a: Audit) -> tuple[str, str]:
	if not a.t.cfg.get("listing", {}).get("publish") or not a.t.entry.get("list", True):
		return NA, "not published"
	upstream = a.t.cfg["listing"].get("registry-upstream", "frappe/marketplace")
	app = a.t.config.name if a.t.config else a.t.entry.get("app", "")
	index = fetch_url(f"https://raw.githubusercontent.com/{upstream}/main/apps.json")
	if index is None:
		return UNKNOWN, "apps.json not readable"
	if app not in index:
		return RED, f"{app} is not in {upstream} apps.json"
	newest = audit.release_tags(a)
	doc = fetch_url(f"https://raw.githubusercontent.com/{upstream}/main/apps/{app}.json")
	try:
		version = (json.loads(doc or "{}").get("releases") or [{}])[0].get("version")
	except json.JSONDecodeError:
		version = None
	want = str(newest[0][0]) if newest else None
	return (
		(GREEN, version or "") if version and version == want else (RED, f"registry {version}, latest {want}")
	)


def a17(a: Audit) -> tuple[str, str]:
	pages = github.get_or_none(f"repos/{a.r}/pages")
	if pages is None:
		return RED, "no Pages site"
	var = github.get_or_none(f"repos/{a.r}/actions/variables/DOCS_SITE_ENABLED") or {}
	if not pages.get("cname") or not pages.get("https_enforced"):
		return RED, "Pages needs a CNAME and https enforced"
	return (GREEN, pages["cname"]) if var.get("value") == "true" else (RED, "DOCS_SITE_ENABLED is not true")


AUDIT_ROWS: Mapping[str, RowSpec] = MappingProxyType(
	{
		"A2": RowSpec("release branch equals the newest release tag", "releases", a2),
		"A5": RowSpec("gates green on the integration branch, nightly green", "ci", a5),
		"A6": RowSpec("ty: 0 diagnostics", "python-types", a6),
		"A7": RowSpec("tsc clean, no hand-written frappe globals", "typescript", a7),
		"A8": RowSpec("coverage at or above the floor, testmap passing", "tests", a8),
		"A9": RowSpec("no legacy tooling", None, a9),
		"A10": RowSpec(
			"dependency bumps merge with relock; frappe-nix and profile current", "dependabot", audit.a10
		),
		"A11": RowSpec("a release cut by release-please", "releases", audit.a11),
		"A12": RowSpec("README blocks in sync", "readme", a12),
		"A13": RowSpec("icons pass", "icons", a13),
		"A14": RowSpec("listing check clean, empty semgrep baseline", "listing", a14),
		"A15": RowSpec("screenshots refreshed by nightly", "screenshots", a15),
		"A16": RowSpec("registry index at the newest tag", "listing", a16),
		"A17": RowSpec("docs site served over https", "docs-site", a17),
	}
)


# --- repo rollout ----------------------------------------------------------------------

#: After ``nix flake update frappe-nix``: the bench relock, then the sync.
ROLLOUT_STEPS = (("nix", "run", "--no-pure-eval", ".#relock"),)


def leave_frozen_release(root: Path, cfg: Mapping[str, Any], *, write: bool = True) -> bool:
	"""Point flake.nix's frappe-nix input at ``release`` when the lock follows a frozen
	``release-<N>`` branch (one per major, from before every release moved ``release``).
	Those branches no longer move, so ``nix flake update frappe-nix`` would never reach the
	tag. The release's own sync renders the same URL. An app that sets
	``dev-shell.frappe-nix-url`` chose its URL and is left as it is. Returns whether flake.nix
	changes (with ``write=False``, would change)."""
	if (cfg.get("dev-shell") or {}).get("frappe-nix-url"):
		return False
	try:
		found = flakelock.node_at(flakelock.load(root / "flake.lock"), ["frappe-nix"])
	except EnvError:
		return False
	original = found[1].get("original") if found else None
	if not isinstance(original, dict) or not flakelock.frozen_release_original(original):
		return False
	path = root / "flake.nix"
	if not path.is_file():
		return False
	frozen = re.compile(
		rf'"github:{re.escape(original["owner"])}/{re.escape(original["repo"])}/{re.escape(original["ref"])}"',
		re.I,
	)
	text, n = frozen.subn(f'"{context.default_frappe_nix_url()}"', path.read_text())
	if n and write:
		path.write_text(text)
	return bool(n)


def rollout_prepare(root: Path, rc: Any, write: bool) -> list[str]:
	"""``repo rollout --to``'s edit before the update: off a frozen ``release-<N>``; the
	dry run's line for it."""
	if not leave_frozen_release(root, rc.cfg, write=write):
		return []
	return [f"point flake.nix's frappe-nix at {context.default_frappe_nix_url()} (off a frozen release-<N>)"]


# --- --help: frappe-nix's texts for the core's repo commands ----------------------------

REPO_DESCRIPTION = """``frappe-nix repo apply|audit|rollout|doctor|targets``: the repository-level tools (spec §5.6-§5.8, S40).

``apply`` sets an app's repository settings, labels and rulesets from ``repo-policy/``
(module ``repo-policy``); ``doctor`` reports which settings the enabled modules rely on;
``audit`` is the scorecard (rows A1-A17); ``rollout`` moves apps to a frappe-nix or org
profile release; ``targets`` lists the fleet's repositories. Each takes ``<owner/repo>…``
or ``--all --fleet <file>``, the fleet list an org profile repository keeps.
"""

APPLY_DESCRIPTION = """``frappe-nix repo apply``: settings, labels and rulesets from ``repo-policy/`` (spec §5.6, §4.8, §4.9, S40).

For each target it resolves the configuration (``targets.load``), skips it with a notice
when ``repo-policy.enable`` is false (making no API call), and otherwise reads what the
repository has, compares it with ``common.repo_policy``'s rendering and writes only what
differs: ``PATCH /repos/{r}``, ``PUT …/actions/permissions/workflow``, the
vulnerability-alert and automated-security-fix switches, the labels, and the rulesets
matched by name (``PUT`` when one differs, ``POST`` when it is missing; unknown ones are
listed, never deleted). ``--dry-run`` reads but never writes, and prints a JSON diff per
repository.

Exit codes: 0 applied or already matching; 1 some repository failed (the rest continue);
2 a configuration error.
"""

AUDIT_DESCRIPTION = """``frappe-nix repo audit``: the scorecard, rows A1-A17 (spec §5.7).

For each repository: a shallow clone of the integration branch (resolved as ``repo apply``
resolves it, §5.6), the app's configuration, and the rows below, each ``green``, ``amber``,
``red``, ``n/a`` (its module is off) or ``unknown`` (the data couldn't be read, for example
because the token lacks admin). The commands a row runs on the clone (``sync --check``,
``compat``, ``listing``, ``icon``) run from frappe-nix-tools at the revision the app's
``flake.lock`` pins, through ``uv tool run`` (``--against latest``: the latest release's).

====  ==========================  ==================================================================
A1    repo-policy                 the default branch is the integration branch
A2    releases, develop+version   the release branch equals the newest release tag
A3    repo-policy                 settings and rulesets match repo-policy/ as rendered for the app
A4    (always)                    managed files present and ``sync --check`` clean
A5    ci                          the gates green on the integration branch; pr-policy and nightly green
A6    python-types                ty: 0 diagnostics in the test report
A7    typescript                  the typecheck job green; compat (C7) clean; amber with unchecked-js
A8    tests                       coverage ≥ fail_under, testmap clean; amber below the target
A9    (always)                    no legacy tooling (the retire rules, public/dist, pyupgrade)
A10   dependabot                  the last nix bump auto-merged with relock; frappe-nix and profile current
A11   releases                    a release tag exists, released by a bot (github-actions[bot], or the ci.github-app App)
A12   readme                      README blocks in sync, the dev-docs link present
A13   icons                       ``icon check --structural``
A14   listing                     ``listing check`` (and ``--links-only`` for a listed app); empty baseline
A15   screenshots                 the nightly shots job green; no screenshots PR older than 7 days
A16   listing.publish             the registry index has the app at the newest tag
A17   docs-site                   Pages with a CNAME and https enforced; DOCS_SITE_ENABLED
====  ==========================  ==================================================================

Exit codes: 0 every row green, n/a or unknown; 1 any amber or red; 2 a configuration error.
"""

DOCTOR_DESCRIPTION = """``frappe-nix repo doctor``: the repository settings the enabled modules rely on (spec §5.6).

Read-only, and needs no admin. For the app in the current directory (or a cloned
``<owner/repo>``) it lists each setting as ``ok``, ``missing`` or ``unknown`` (not readable
with this token), with where to change it:

- ``releases``: Actions may create pull requests (release-please); under
  ``develop+version``, GitHub Actions may move ``version-*`` (a ruleset bypass, or no
  ruleset restricting updates there);
- ``dependabot`` with ``auto-merge``: ``allow_auto_merge``, and every enabled gate's
  ``ci / <gate>`` context required on the integration branch (otherwise deps.yml labels
  instead of merging, §4.5);
- ``screenshots`` and ``dependabot``: their labels;
- ``listing.publish``: the ``REGISTRY_TOKEN`` secret and the registry fork;
- an org profile in a private repository: ``FRAPPE_NIX_FETCH_TOKEN`` (Actions, and
  Dependabot with ``dependabot`` on).

With ``ci.schedules.ci`` or ``release`` off while auto-merge is on, it also prints the
catch-up caveat of §4.7 as a notice. Exit 0 when nothing is ``missing``, else 1.
"""

ROLLOUT_DESCRIPTION = """``frappe-nix repo rollout``: move apps to a frappe-nix release or an org profile release (spec §5.8, S5, S38).

A frappe-nix release reaches the fleet through frappe-nix's ``rollout.yml``, which runs this
command's ``--emit-patch`` mode with no write token and publishes the patch only once
``frappe-nix ci verify-rollout-patch`` accepts it. Run by hand, with your own ``gh`` token
(scope ``workflow``: the bump rewrites the caller workflows' ``uses:`` SHAs), it is the
fallback, and the mover for an org profile. For each repository, in a temporary clone of its
integration branch::

    nix flake update frappe-nix                 # with --to
    nix flake update standards-profile         # with --profile-to (the ref in `profile` set first)
    nix run --no-pure-eval .#relock && nix run --no-pure-eval .#frappe-init -- --sync

With ``--to``, a flake whose lock still follows a frozen per-major branch
(``github:Avunu/frappe-nix/release-<N>``) first has that URL in flake.nix pointed at
``github:Avunu/frappe-nix/release``, which the release's sync renders too; those branches no
longer move, so the update would otherwise never reach the tag. An app that sets
``dev-shell.frappe-nix-url`` is left on its own URL.

The ``nix`` commands run the repository's own code, so they get an environment without
``GH_TOKEN``, ``GITHUB_TOKEN`` or any other ``*_TOKEN`` or ``*_KEY`` variable (nor
``SSH_AUTH_SOCK``), and ``GH_CONFIG_DIR`` points at an empty directory: ``gh``'s stored login
is not theirs to use.

By hand, the result is a commit ``chore(deps): frappe-nix vX.Y.Z`` (or ``chore(deps):
standards profile <short rev>``, or both in one subject) on the one branch
``standards/frappe-nix`` (``standards/profile-<short rev>`` for a profile alone), pushed
with ``--force-with-lease`` to the head it saw, a pull request against the integration
branch (edited when it is open already), the old per-release ``standards/frappe-nix-v*``
pull requests closed, and, unless ``--no-auto-merge``, auto-merge under the safety rule of
§4.5 (``frappe-nix ci enable-automerge``): only when the integration branch requires every
enabled gate, else the label ``needs-review``. A branch that has a commit by anyone but
the rollout (a ``chore(deps): frappe-nix`` commit by you, or by the bot rollout.yml commits
as: its ``env.BOT``, read from the locked frappe-nix repository at ``--to``) is left alone, with a comment on its pull request, while that pull request is open or no pull request
holds those commits. Once its latest pull request is merged or closed and the branch is still
that pull request's head, the branch is stale and the next rollout replaces it (with
``--force-with-lease``). An auto-merge an earlier run enabled is turned off before the push
(GitHub keeps it on across one), and auto-merge is enabled only for the commit pushed
(``gh pr merge --match-head-commit``); with ``--no-auto-merge``, or when the safety rule
fails, it stays off. A repository whose ``profile`` is a
built-in is skipped by ``--profile-to``. ``--dry-run`` prints each repository's plan and
runs nothing.

``--emit-patch DIR`` (with one ``--repo``, ``--to`` and ``--base <sha>``) is rollout.yml's
plan job: it checks out exactly ``--base``, which must be on the integration branch, runs
the commands above, stages everything and writes ``DIR/patch`` (``git diff --cached
--binary --full-index <base>``) and ``DIR/meta.json`` (``repo``, ``integration``,
``base_sha``, ``tag``, ``tag_sha``, ``state``, ``tools_version``). ``state`` is ``patch``,
``noop`` (an empty patch) or ``superseded``: frappe-nix's release branch has moved past
``--to``, so a later release's run moves the app instead, and nothing else is written. It
commits, pushes and writes nothing on GitHub. With ``--tag-sha <sha>`` (rollout.yml's plan,
which holds no token) it reads nothing from GitHub either: ``--to``'s commit is that SHA, and
a lock at any other commit after the update is ``superseded``. rollout.yml's publish job never
takes ``state`` on trust: it checks ``superseded`` and ``noop`` against GitHub itself.

``--to`` names the release the bump must reach: after ``nix flake update frappe-nix`` the
locked revision must be that tag's commit (the release branch the app tracks is
fast-forwarded to each tag), else the repository fails and nothing is pushed. Exit 0 when
every repository was rolled out or had nothing to do, 1 when one failed, 2 for a usage
error.
"""

HELP: Mapping[str, str] = MappingProxyType(
	{
		"repo": REPO_DESCRIPTION,
		"repo:summary": "repository settings, rulesets, the scorecard, rollouts and the fleet (apply, audit, rollout, doctor, targets)",
		"repo apply": APPLY_DESCRIPTION,
		"repo apply --self": "frappe-nix's own repo-policy/self/",
		"repo audit": AUDIT_DESCRIPTION,
		"repo audit:summary": "the scorecard (rows A1-A17) for one or more repositories",
		"repo doctor": DOCTOR_DESCRIPTION,
		"repo rollout": ROLLOUT_DESCRIPTION,
		"repo rollout:summary": "move apps to a frappe-nix or org profile release (needs nix and a gh token with `workflow`)",
		"repo rollout --emit-patch": "rollout.yml's plan: write DIR/patch and DIR/meta.json, push nothing (needs --base, --to)",
		"repo rollout --tag-sha": "with --emit-patch: --to's commit, so the plan reads nothing from GitHub (rollout.yml gives no token)",
	}
)
