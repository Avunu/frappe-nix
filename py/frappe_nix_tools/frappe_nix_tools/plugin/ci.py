"""frappe-nix's ``ci`` configuration (standards-core's ``CiConfig``, spec §4.4, §4.5, §5.8).

standards-core runs the steps (``standards_core.commands.ci``); frappe-nix gives them its
labels, its auto-merge decision table (§4.5), its old flag names, its own step
``relock-doctypes``, what a relock's lock files may say (``ci/lockcheck.py``) and what a
rollout patch's may (``ci/rolloutpatch.py``).
"""

import argparse
from types import MappingProxyType

from standards_core.ci import output
from standards_core.ci.verdict import DecisionRule
from standards_core.commands import CiStep
from standards_core.common.report import CLEAN, DRIFT
from standards_core.product import CiConfig

from frappe_nix_tools.ci import lockcheck, rolloutpatch
from frappe_nix_tools.scaffold import context

# name → (color, description, module): the labels the jobs apply, each while its module is on
# (repo-settings.json lists them for `repo apply`).
LABELS = MappingProxyType(
	{
		"dependencies": ("0366d6", "Dependency updates", "dependabot"),
		"needs-review": ("d93f0b", "Not merged automatically; a person reviews it", "dependabot"),
		"screenshots": ("c5def5", "Screenshot refresh from nightly", "screenshots"),
	}
)

# The §4.5 table: a github-actions PR that moves only frappe-nix pins closes (they move
# through the release rollout), a github-actions PR that moves a frappe-nix pin among other
# actions stays for review under every policy, every other github-actions PR is reviewed under
# the decision table and merges under policy "all" (its checks are the gate there), and a nix
# bump waits for its relock unless it moves a rollout input.
DECISION_TABLE = (
	DecisionRule("github_actions", "close", names=("$engine",), every_name=True),
	DecisionRule("github_actions", "review", names=("$engine",), sticky=True),
	DecisionRule("github_actions", "review"),
	DecisionRule("npm_and_yarn", "review", directories=("/docs-site",)),
	DecisionRule("npm_and_yarn", "auto", update="minor-patch"),
	DecisionRule("uv", "auto", update="minor-patch"),
	DecisionRule("pre_commit", "review", groups=("test-utils",)),
	DecisionRule("pre_commit", "review", names=("*agritheory/test_utils*",)),
	DecisionRule("pre_commit", "auto", groups=("hooks",)),
	DecisionRule("pre_commit", "auto", ungrouped_named=True),
	DecisionRule("nix", "close", names=("$rollout-inputs",)),
	DecisionRule("nix", "relock"),
	DecisionRule("submodules", "auto"),
)

# frappe-nix-tools' old flag names, which the reusable workflows of released frappe-nix
# versions still pass.
ARG_ALIASES = MappingProxyType(
	{
		"--frappe-nix-repo": "--engine-repo",
		"--docs-patterns": "--param docs-patterns",
		"--frappe-major": "--set frappe-major",
		"--pilot-assets": "--dispatch-after assets.yml",
		"--frappe-nix-lock": "--engine-lock",
	}
)


# --- relock-doctypes --------------------------------------------------------------------


def _no_doctypes(why: str) -> int:
	print(f"doctypes=false ({why})")
	output(doctypes="false")
	return CLEAN


def run_relock_doctypes(args: argparse.Namespace) -> int:
	from frappe_nix_tools.commands import gate
	from frappe_nix_tools.common import appgates, repo

	root = repo.find_up("pyproject.toml").parent
	tracked = repo.ls_files(root)
	# Before the profile is loaded: an app without the file has nothing here that can fail.
	if gate.DOCTYPES not in tracked:
		return _no_doctypes(f"{gate.DOCTYPES} is not tracked")
	app = appgates.load(root)
	if why := gate.doctypes_off(app, tracked):
		return _no_doctypes(why)
	if args.probe:
		print("doctypes=true")
		output(doctypes="true")
		return CLEAN
	status, reason = gate.doctypes(gate.Gate(app, "text", None, ""), check=False)
	if status != "ok":
		# gen-registry may have written part of the file: the patch keeps the committed one.
		repo.git(root, "checkout", "HEAD", "--", gate.DOCTYPES)
		print(f"{gate.DOCTYPES} not regenerated: {reason}")
		return DRIFT
	print(f"{gate.DOCTYPES} regenerated")
	return CLEAN


def _register_relock_doctypes(sub: argparse._SubParsersAction, _product: object) -> None:
	q = sub.add_parser(
		"relock-doctypes", help="regenerate types/doctypes.d.ts as the typecheck gate checks it (§4.5)"
	)
	q.add_argument("--probe", action="store_true", help="only say whether the app has the file to regenerate")
	q.set_defaults(func=run_relock_doctypes)


# --- help -------------------------------------------------------------------------------
# frappe-nix's words for the core's ``ci`` parser, so ``frappe-nix ci --help`` reads as it did.
CI_DESCRIPTION = """``frappe-nix ci <step>``: the decisions the reusable workflows delegate (spec §4.4, §4.5, §4.6, S29).

These are the steps of ``app-release.yml``, ``app-deps.yml`` and ``app-nightly.yml`` that
decide something; the workflows only set up the job and call them. See
``frappe_nix_tools.ci`` for each. ``--repo`` defaults to ``$GITHUB_REPOSITORY``; the GitHub
steps use the token ``gh`` holds (``GH_TOKEN``). Where a step's ``--gates`` or release
parameters are omitted, they are read from the app in the current directory, as sync
renders them.

=====================  ============================================================  ==========================
step                   prints                                                        ``$GITHUB_OUTPUT``
=====================  ============================================================  ==========================
``verdict``            ``auto`` | ``review`` | ``relock`` | ``close``                ``verdict``
``automerge``          what it did                                                   ``result``
``enable-automerge``   what it did                                                   ``result``
``hold``               what it did                                                   —
``verify-relock``      ``ok`` | ``needs-review``, and why (exit 1 on ``reject``)     ``decision``
``relock-inputs``      ``ok`` | ``rollout-input-moved``                              ``state``, ``moved``
``relock-doctypes``    ``doctypes=true|false`` (``--probe``), or what it did         ``doctypes``
``relock-patch``       ``empty=true|false``                                          ``empty``
``refuse-workflows``   the workflow paths (exit 1) or nothing                        —
``dispatch-ci``        each dispatch                                                 ``dispatched``
``sweep``              each dispatch                                                 ``dispatched``
``update-branches``    what it did to each bot PR that was behind                    ``updated``
``fast-forward``       ``<branch> = <tag> = <sha>``                                  —
``drift``              one line per issue                                            —
=====================  ============================================================  ==========================

``verify-relock`` checks what the lock files of a relock say before a job that can hold the App's
key pushes them (``frappe_nix_tools.ci.lockcheck``). ``hold`` turns off a PR's auto-merge and labels
it ``needs-review``, for a relock that a person must look at; it fails when auto-merge stays on.
``automerge`` and ``enable-automerge`` take ``--head-sha``: the head the verdict was computed on,
passed to ``gh pr merge --auto --match-head-commit``.

``relock-doctypes`` is the typecheck gate's doctypes step without ``--check`` (``gate.doctypes``,
one command for both): it rewrites ``types/doctypes.d.ts``, which a nix bump leaves stale, so
relock-plan's patch carries it. It does nothing for an app that does not track the file (which
it checks before it loads the profile), or whose ``typescript`` module is off. When it fails it
restores the file from ``HEAD`` and exits 1; relock-plan then pushes the lock without it (§4.5).

Exit codes: 0, or 1 when a refusal, the fast-forward guard or ``relock-doctypes`` fails; 2 for
a bad argument; 3 when GitHub or git cannot be reached.
"""

VERIFY_ROLLOUT_PATCH_DESCRIPTION = """The publish side of the release-driven rollout (``rollout.yml``, spec §5.8, S5).

``rollout.yml``'s plan job runs the consumer's own code (its flake, ``relock``, uv, yarn and
sync phase B) with no write token and no secret, and hands over a patch
(``frappe-nix repo rollout --emit-patch``). Its publish job holds the App token, so before
the token is minted it runs ``frappe-nix ci verify-rollout-patch`` from the tag's own
frappe-nix and acts only on the decision. The patch is never trusted; it is checked against
the base tree the job checked out itself:

a. **Hygiene.** Applied to the base in a temporary index (``git read-tree <base>``,
   ``git apply --cached``): every entry it adds or changes is a regular ``100644`` file (no
   symlink, executable bit, submodule or mode change); a deletion removes a regular file or a
   link; no rename or copy; no absolute path, ``..``, control character or ``.git``
   component. ``git write-tree`` on that index is the ``tree_id`` the job re-derives.
b. **Lock files** are the only content taken from the plan: ``flake.lock``,
   ``nix/uv.lock``, ``nix/node-locks/**``, ``tools/uv.lock`` and ``yarn.lock``.

   - ``flake.lock``: the root ``frappe-nix`` node locks ``Avunu/frappe-nix`` at exactly the
     tag's commit; every node reachable from the root other than through ``frappe-nix`` is
     the base's (``standards-profile`` included); the nodes under ``frappe-nix`` are
     frappe-nix's own ``flake.lock`` at the tag, except a ``follows`` the base already had.
     The node's ``original`` is the base's, or, when the base followed a frozen
     ``release-<N>`` branch, the same with ``ref = "release"`` (the rollout's one-time move
     off it).
   - ``uv.lock`` sources: pypi.org (files from files.pythonhosted.org), a git source, URL or
     registry the base's locks already have, a directory inside one the base installs
     editable (verify-relock's ``inside_trusted_tree``: Frappe's flow harness under
     ``apps/frappe``), and the lock's own ``virtual = "."`` root.
     ``frappe-runtime`` is only ever ``nix/uv.lock``'s, once, and exactly the tag's:
     ``source = { git = "https://github.com/Avunu/frappe-nix?subdirectory=runtime#<tag sha>" }``,
     no file to download, and the version and dependencies (names and extras) frappe-nix's
     ``runtime/pyproject.toml`` declares at the tag (read from GitHub); else ``reject``.
   - ``yarn.lock`` and ``nix/node-locks/**/yarn.lock`` are read the way ``frappe-nix ci
     verify-relock`` reads a relock's (ci/lockcheck.py, which this module shares): strictly,
     as exactly the shape yarn writes, and as lib/node/yarn-lock.nix reads them (the same
     entries and values both ways), else ``reject``; every ``resolved`` URL is https on
     registry.yarnpkg.com or registry.npmjs.org, or one the base's locks already have; and an
     npm registry URL of a new or changed entry is ``/<name>/-/<base name>-<version>.tgz`` for
     the package (or ``npm:`` alias) and version it names, else ``reject``. Only the app's
     own ``yarn.lock`` may be a berry lock (``needs-review``); under node-locks one is
     ``reject``.
   - Each entry is tied to what it names. A uv package whose name and version a base lock
     has must have the same source, files (URL and hash) and dependency edges there; a new
     version's files on files.pythonhosted.org must be named for that package and version
     (else ``reject``). A node-lock ``source.json`` follows verify-relock's stamp rules (the base's,
     the seed's, or that stamp with other hashes, and ``forced`` unchanged, else ``reject``),
     and a ``nix/uv.lock`` deletion, or half of a forced node-lock target deleted, is
     ``reject``.
   - A lock change the release does not explain makes the decision ``needs-review``, not
     ``reject``: a package name no base lock of that file had (for a yarn ``a@npm:b@^1``
     alias, ``a`` and ``b`` both), a new yarn ``npm:`` alias, a new or changed yarn entry
     without a ``resolved`` URL or with a ``name`` or ``uid``, a yarn entry whose spec the base
     has with other fields or dependency lines, a uv entry that differs from the base's for
     the same name and version, a new or changed yarn entry whose ``version`` its spec's
     range does not allow, a stamp that is neither the base's nor the seed's, a whole forced
     node-lock target pruned, a uv version that goes down, a version change in
     ``nix/uv.lock`` outside ``frappe-runtime``'s dependency closure, or in ``tools/uv.lock``
     outside the closure of the tools this release raises a floor for. Both closures walk
     trusted edges only: the base lock's, and ``frappe-runtime``'s as the tag declares them,
     never the plan's. A node-lock seed equal to the one this frappe-nix-tools ships is
     explained.
c. **Every other path** is computed here with this (the tag's) sync engine, the plan
   ``sync --check`` builds, from the base tree plus the verified lock files. The patch's
   content for it must be those bytes; a path the engine does not change is ``reject``. A
   ``.json`` file that differs only in layout (the same data: oxfmt settles a merged
   ``package.json`` after sync writes it) is ``needs-review``.
   As a second line, a ``frappe-nix:local`` region and the text outside a ``blocks`` file's
   managed block stay byte-identical to the base, and a seed is only ever created.
d. ``sync --check --expect-rev <tag sha>`` (the same checks, in process) passes on the
   result. A problem the base already has, word for word, is ``needs-review``.

The decision (``--out``, a JSON object) is ``publish`` | ``needs-review`` | ``reject`` |
``noop`` (an empty patch), with ``reasons``, ``patch_sha256``, ``tree_id``, ``branch``,
``title``, ``body``, ``merge_method`` (the base's first ``repo-policy.merge-methods``),
``automerge`` (whether every enabled gate's ``ci / <gate>`` check is required on the
integration branch, the auto-merge safety rule of §4.5, from the branch's rules) and
``legacy_prs`` (the open ``standards/frappe-nix-v*`` pull requests, which the single branch
``standards/frappe-nix`` replaces). The step exits 0 with any decision, and writes
``decision``, ``tree_id`` and ``patch_sha256`` to ``$GITHUB_OUTPUT``; 2 is a bad argument
and 3 an environment error. It runs no nix, uv or yarn, and makes no write call: its GitHub
reads (frappe-nix's ``flake.lock`` and ``runtime/pyproject.toml`` at the tag, the branch
rules, the open pull requests) go through ``gh`` with the job's read-only ``GH_TOKEN``. The
``body`` shows each needs-review reason as inline code: reasons carry names and paths the plan
chose.

``frappe-nix ci rollout-contract`` prints ``CONTRACT``: rollout.yml's resolve job skips a
tag whose frappe-nix-tools lacks it (or prints another number).
"""

HELP = MappingProxyType(
	{
		"ci": CI_DESCRIPTION,
		"ci automerge --docs-patterns": "docs-site.action-patterns, as a JSON list",
		"ci automerge --frappe-nix-repo": "the <owner>/<repo> the app locks frappe-nix from",
		"ci automerge --gates": "the enabled gates, comma-separated (default: the app's)",
		"ci automerge --head-sha": "the PR head the decision was made on: gh pr merge --auto --match-head-commit",
		"ci automerge --integration": "branches.integration",
		"ci automerge --moved": "the rollout inputs a nix PR moves, comma-separated",
		"ci automerge:summary": "apply the auto-merge verdict under the safety rule (§4.5)",
		"ci dispatch-ci --context": "a required check and the workflow that reports it (repeatable; default: 'ci / lint=ci.yml' and 'ci / pr-policy=pr-policy.yml')",
		"ci dispatch-ci:summary": "dispatch CI on the open release PR (§4.4)",
		"ci drift:summary": "keep the frappe-nix and profile update issues (§4.6)",
		"ci enable-automerge --gates": "the enabled gates, comma-separated (default: the app's)",
		"ci enable-automerge --head-sha": "the PR head the decision was made on: gh pr merge --auto --match-head-commit",
		"ci enable-automerge --integration": "branches.integration",
		"ci enable-automerge:summary": "gh pr merge --auto under the safety rule (§4.5)",
		"ci fast-forward:summary": "move the release branch to the release and guard it (§4.4)",
		"ci hold:summary": "turn a PR's auto-merge off and label it needs-review (§4.5)",
		"ci refuse-workflows:summary": "exit 1 when a change touches .github/workflows/ (S29)",
		"ci rollout-contract:summary": "the rollout.yml contract this frappe-nix-tools implements",
		"ci sweep:summary": "dispatch CI on bot PRs whose head has no ci runs (§4.5)",
		"ci update-branches --context": "with --dispatch-ci, a required check and the workflow that reports it (as dispatch-ci)",
		"ci update-branches --integration": "branches.integration",
		"ci update-branches:summary": "bring bot PRs that are behind up to date (§4.5)",
		"ci verdict --docs-patterns": "docs-site.action-patterns, as a JSON list",
		"ci verdict --frappe-nix-repo": "the <owner>/<repo> the app locks frappe-nix from",
		"ci verdict:summary": "the auto-merge verdict for a Dependabot PR (§4.5)",
		"ci verify-relock --base": "a commit the integration branch holds (full SHA)",
		"ci verify-relock:summary": "check what a relock's lock files say before they are pushed (§4.5)",
		"ci verify-rollout-patch": VERIFY_ROLLOUT_PATCH_DESCRIPTION,
		"ci verify-rollout-patch --frappe-nix-lock": "frappe-nix's own flake.lock at the tag (default: read from GitHub)",
		"ci verify-rollout-patch:summary": "check a rollout plan's patch against the tag's render before it is pushed (§5.8)",
		"ci:summary": "the steps the reusable workflows run (auto-merge, relock, release, drift)",
	}
)


CI = CiConfig(
	gates=context.GATES,
	labels=LABELS,
	decision_table=DECISION_TABLE,
	nightly_workflow="nightly.yml",
	arg_aliases=ARG_ALIASES,
	extra_steps=(CiStep("relock-doctypes", _register_relock_doctypes, after="relock-inputs"),),
	verify_relock=lockcheck.verify,
	rollout_lock_paths=rolloutpatch.LOCK_PATHS,
	rollout_lock_rules=rolloutpatch.rules,
	rollout_original_move=rolloutpatch.original_move,
	rollout_block_markers=rolloutpatch.BLOCK_MARKERS,
)
