---
title: Two Frappe versions
description: "How one app supports Frappe's develop and a released version: a branch for each, and merged pull requests carried between them."
order: 13
tags: [app-standards, branching, ports, releases]
updated: 2026-12-25
---

An app that supports a released Frappe version and the next one has a branch for each. Work starts on `develop`, and with the `ports` module on, a robot carries each merged pull request to the released version's branch, as a pull request of its own. nix-devops's [Branching across versions](https://github.com/Avunu/nix-devops/blob/main/docs/branching.md) has the model, the labels and the rules for what is ported. This page has what is particular to Frappe.

```
 #41 merges to develop ──► port/version-16-hotfix/41 ──checks green──► merges to version-16-hotfix
                                      │                                         │
                                      │                              release PR moves version-16
                                      └─ conflict, or a check failed ──► labelled port-needs-work
```

| Branch | Frappe | Takes pull requests | Releases |
|---|---|---|---|
| `develop` | `develop` (17.0.0-dev) | yes | no |
| `version-16-hotfix` | `version-16` | yes | its release pull request moves `version-16` |
| `version-16` | `version-16` | no, only a release moves it | benches follow this one |

These are Frappe's own names for the same branches.

## Split an app

Create `version-16-hotfix` from `develop`, so unreleased work is kept. Then set each branch's `pyproject.toml` and run `frappe-init --sync` on it:

```toml
# develop
[tool.frappe-nix]
frappe-major = 17
frappe-branch = "develop"
maintenance-branches = ["version-16-hotfix"]

[tool.frappe-nix.releases]
enable = false

[tool.frappe-nix.ports]
enable = true
to = ["version-16-hotfix"]
breaking = false
```

```toml
# version-16-hotfix
[tool.frappe-nix]
frappe-major = 16
integration-branch = "version-16-hotfix"

[tool.frappe-nix.ports]
enable = true
to = ["develop"]
```

`maintenance-branches` goes on the default branch only. GitHub reads Dependabot's configuration and runs schedules from there alone, so that branch's files also update the others, and its schedules start their nightly and weekly relock.

The same key tells frappe-nix which branches to look after: a frappe-nix release opens one pull request per branch, `frappe-nix repo audit` scores each, and `frappe-nix repo apply` gives each its ruleset. A branch counts only when its own `integration-branch` names it.

A change already on a branch is not carried there again, so a fix made on either one reaches the other once. Close the release pull request that is open on `develop`: the hotfix branch has its own.

It needs:

- the [GitHub App](ci.md#a-github-app) with Contents, Pull requests and Workflows write;
- [`repo-policy`](github.md) applied for both branches. A port merges by itself only where the checks are required;
- `port.yml` on the default branch, whichever that is. GitHub reads the trigger that follows a port's checks from there only.

`breaking = false` keeps a breaking change (`feat!:`) on `develop`: a released version's branch cannot take one.

## A port that needs work

Run the `port` skill in Claude Code (`/port`), or do by hand what `.claude/skills/port/SKILL.md` says. For Frappe, keep the target's `pyproject.toml` ranges, `package.json` `frappe` entry, `flake.lock`, `nix/` locks and versions, and run `frappe-init --sync` there in place of merging managed files.

## When Frappe cuts the version

Create `version-17-hotfix` from `develop`, remove `frappe-branch` there, turn its releases on, and release 17.0.0 from it. Move `develop` to `frappe-major = 18`. Ports then run from `develop` to 17 to 16, until 16 is retired.
