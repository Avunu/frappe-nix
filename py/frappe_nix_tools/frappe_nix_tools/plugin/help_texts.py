"""--help texts for the core's ``config``, ``data-path``, ``policy`` and ``profile`` as
frappe-nix words them (the core's ``help_text`` keys, ``Product.help``).

They are frappe-nix-tools' own texts from before these commands ran on the core, except
where the core's behaviour differs: ``profile list`` and ``policy --major-free`` follow the
one rolling release channel (devops-nix DESIGN §16.D).
"""

CONFIG = """\
``frappe-nix config <key>``: print one value of the app's resolved configuration (spec §5.13, §8.4).

The key is a dotted ``[tool.frappe-nix]`` key with every layer and default applied
(``tests.coverage.target``, ``nightly-suites``), ``modules.<module>`` (the effective
switch, after the module rules of §8.2), or ``profile.name|source|rev``.

A list prints one item per line, so a shell can ``while read`` it; a table, or a list item
that is a table, prints as one line of JSON; a boolean prints as ``true``/``false``; an
unset key with no default prints nothing. ``--json`` prints the value as JSON instead. An
unknown key exits 2, and so does an app without ``[tool.frappe-nix]`` (S35).

``--github-output modules`` appends ``<module>=true|false`` for every module to
``$GITHUB_OUTPUT`` (the CI ``cfg`` step, §4.2).
"""

PROFILE = """\
``frappe-nix profile show|validate|list``: profiles, resolved and checked (spec §5.13, §8).

``show`` prints the app's resolved configuration (§8.4) and its module switches;
``--explain`` adds, per value, the layer that set it (``builtin:recommended@2.10``,
``org:<source>@<rev>``, ``app`` or ``default``), which answers "why is this gate on".

``validate <profile.toml>`` checks an org profile on its own, before it is published: the
profile schema, an ``extends`` that names a built-in, no app-only key, every module's needs
met under the profile's own switches, a ``requires-frappe-nix`` that admits this
frappe-nix-tools, ``[[extra-files]]`` paths that frappe-nix doesn't manage, and every file
in its ``templates/`` (or ``--templates``): each replaces an overridable template or is an
``[[extra-files]]`` template, and renders for each fixture context of §7 N3 (plain,
erpnext+hrms, scss, a nested frontend, an SPA at the root and in portal/, a docs site,
pilot-assets, Vite; ``scaffold/fixtures.py``) without an undefined variable, and every
``[[retire]]`` ``contains`` is a regular expression.

``list`` prints ``minimal`` and ``recommended`` with their descriptions. There is one
rolling channel (devops-nix DESIGN §16.D): a named snapshot (``recommended@<minor>``) still
resolves, to ``recommended``, with a warning listing the defaults that differ, and is not
listed.

Exit codes as sync's: 0, 2 (invalid) or 3 (environment).
"""

POLICY = """\
``frappe-nix policy``: the commit-msg hook and the ``pr-policy`` check (spec §4.3, §5.9, S12).

``--commit-msg-file F`` is the commit-msg hook. Under ``releases.version-scheme =
"frappe-major"`` (with ``releases`` on) it rejects a ``type!:`` subject, a
``BREAKING[ -]CHANGE:`` footer and a ``Release-As: X.y.z`` whose major is not
``frappe-major``. Under ``"semver"``, with ``releases`` off, or in an app that has not
opted in, it rejects nothing (``committed`` checks the rest).

``--pr`` runs in CI (``app-pr-policy.yml``), from the environment the reusable workflow
passes: ``INTEGRATION``, ``EVENT_NAME``, ``BASE_REF``, ``HEAD_SHA``, ``PR_TITLE``,
``REF_NAME``, ``PR_AUTHOR`` (and ``GH_TOKEN`` for ``gh``; ``HEAD_REF`` or ``GITHUB_HEAD_REF``
names the head branch on a ``pull_request``). On a ``workflow_dispatch`` the PR is looked up
with ``gh pr list --head $REF_NAME``; its ``headRefOid`` must equal ``HEAD_SHA``, and its
title, base and author replace the empty ``PR_TITLE``, ``BASE_REF`` and ``PR_AUTHOR``. No PR
passes. Then:

1. the base is allowed: the integration branch, a ``commits.pr-allowed-bases`` glob, or
   (with ``commits.allow-stacked``) the head branch of another open PR;
2. the title passes ``committed --commit-file`` and the subject rules above that apply;
3. every commit in ``git rev-list --no-merges base..head`` passes ``committed <sha>`` and the
   rules above, the ``Release-As`` major rule included;
4. on a ``release-please--*`` branch: ``frappe-nix compat``.

A Dependabot PR (``PR_AUTHOR``, from ``github.event.pull_request.user.login``, or the
looked-up PR's ``author.login``, is Dependabot) is exempt from ``committed``'s
``subject_length`` alone, for its title and for its commits whose author is Dependabot: its
generated subjects name SHA pins and run past any length. Every other rule still applies.

``--major-free`` (frappe-nix itself, §4.10, which has no ``[tool.frappe-nix]``) drops the
subject rules above and check 4, and takes the integration branch from ``--base-branch``.
It no longer refuses ``!`` or ``BREAKING CHANGE``: there is one rolling release channel,
and ``feat!`` is how frappe-nix ships a major (devops-nix DESIGN §16.D).

Exit 0 or 1; 2 for a bad argument.
"""

PINNED = "the flake.lock an org profile is pinned in"

HELP = {
	"config": CONFIG,
	"config key": "a dotted key: tests.coverage.target, modules.ssort, profile.name",
	"config --lock": f"{PINNED} (default: beside the pyproject.toml)",
	"data-path": "Print the absolute path of frappe_nix_tools/data/<rel>, e.g. `known-apps.json`.",
	"data-path:summary": "print the absolute path of a file shipped in frappe_nix_tools/data",
	"data-path rel": "path relative to frappe_nix_tools/data",
	"policy": POLICY,
	"policy:summary": "the commit-msg hook and the pr-policy check (§5.9)",
	"policy --major-free": "frappe-nix itself: no frappe-major rules and no compat; `!` makes a major",
	"profile": PROFILE,
	"profile show --pyproject": "the pyproject.toml to read (default: the nearest one)",
	"profile show --lock": PINNED,
	"profile show --profile-path": "read the org profile from this directory",
}
