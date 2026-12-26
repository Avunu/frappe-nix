---
title: A bench and its app
description: "One repository for a bench and the app made for it: one table, one CI, one version, and a release branch production follows."
order: 14
tags: [app-standards, benches, ci, releases]
updated: 2026-12-26
---

A bench repository holds its apps as submodules, and an app of its own can be there as plain source. With the app standards on the bench, the two are one project: one `[tool.frappe-nix]` table, one CI, one Dependabot, one version and changelog, for the deployment as a whole. It suits an app made for one site, which nobody installs anywhere else. An app that several benches use keeps its own repository.

The full contract is [spec §11](spec.md).

## What goes where

| At the bench's root | In `apps/<app>` |
|---|---|
| `[tool.frappe-nix]` with `kind = "bench"` | `[tool.frappe-nix]`, with what only the app decides |
| `.github/`, `committed.toml`, release-please's files | `.pre-commit-config.yaml` for the app's own hooks |
| `tools/`, `flake.nix`, `flake.lock`, `uv.lock`, `node-locks/` | the lint, format and TypeScript settings, `package.json` and its lock |

```toml
# pyproject.toml, at the bench's root
[tool.frappe-nix]
schema = 1
kind = "bench"
profile = "github:example-org/standards-profile/release"
frappe-major = 16
```

```toml
# apps/<app>/pyproject.toml
[tool.frappe-nix]
schema = 1
siblings = ["erpnext"]
```

The app has every key of the bench's table and may override it, except what says which repository this is (`profile`, `frappe-major`, `frappe-branch`, `repo`, `integration-branch`). Its siblings must be submodules of the bench, and are used at the commits the bench pins, so the types and tests are checked against what production runs.

One app per bench is on the standards. More source apps can be in the tree, without a table: they get no checks.

A bench is deployed, not published, so the Marketplace, README, icon, screenshot, demo and docs-site modules are off under every profile. A profile's own `[bench]` table changes what its benches get.

## Bringing an app in

Start from an app that is on the standards already, in a clean checkout of the bench, on a branch. Merge the app's open release pull request first: a release counts from the merge below, so commits the app has not released yet would be in no changelog.

```sh
nix shell nixpkgs#git-filter-repo -c frappe-nix inline-app <app>
```

It makes one merge commit. The app's history comes along under `apps/<app>/`, with `#12` rewritten to `<owner>/<repo>#12` so the links still work, and the files only an app repository has are gone. It takes the commit the bench pins; `--ref <commit>` takes another. Then:

1. add the profile to `flake.nix` as the input `standards-profile` (`flake = false`), and run `nix flake lock`;
2. run `frappe-init --sync`, and commit;
3. open the pull request, and merge it **with a merge commit**. A squash loses the app's history, and `releases.bootstrap-sha` then names a commit that is not on the branch.

Every other clone of the bench has the submodule checked out where the source now goes, and `git pull` stops there. In each one, push or copy away what is only in `apps/<app>`, then run `git submodule deinit -f apps/<app>`, which empties that directory, and pull.

Open pull requests and unmerged branches of the app's repository do not come along. Archive that repository when nothing in it is left to move.

## Releases and production

The branching is `main+release`. Work goes to `main`. release-please keeps a release pull request there; merging it tags `vX.Y.Z` and moves the branch `release` to that tag. Production deploys `release`, and nothing else moves it.

The release job is the last one of `ci.yml`, after every gate, so a commit with a failing gate is not released, also in a repository that cannot have required checks.

## Updating the pins

`bench update --pull` moves the submodules, `uv.lock` and `node-locks/` together, so Dependabot leaves all of them, and the flake's inputs, alone: it would move one without the others. It still updates the workflows, the hooks, `tools/` and the app's npm packages. When new pins change a DocType, `ci / typecheck` says `types/doctypes.d.ts` is stale: run `frappe-nix ci relock-doctypes` in `apps/<app>` and commit it.

## Tests

`frappe-test` runs the app's tests on a site of its own, `<bench>-test.localhost` (`site` in the bench's table names another). A test run drops and recreates its site, so it refuses the bench's `defaultSite` unless `--reuse-site` is given.
