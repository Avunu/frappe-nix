---
title: Upgrading frappe-nix
description: Move a bench or an app repository to a newer frappe-nix, what the shell reconciles for you on entry, and what to commit afterwards.
order: 9
tags: [upgrade, flake-update, reconcile, release]
updated: 2026-12-18
---

To pick up a newer frappe-nix, update the pin and reload the shell:

```bash
nix flake update frappe-nix   # or `nix flake update` for every pin
direnv reload                 # or: nix develop --no-pure-eval
```

That is the whole procedure.

## Releases

frappe-nix is a rolling release, like nixpkgs-unstable. Every release tag fast-forwards one branch, `release`, and there is no other channel. release-please cuts the releases: a `fix:` merged to `main` makes a patch release, a `feat:` a minor one, and a breaking change (`feat!:`, or a `BREAKING CHANGE:` footer) a major one. A major is an ordinary release whose [changelog](https://github.com/Avunu/frappe-nix/blob/main/CHANGELOG.md) entry says what to change.

| `frappe-nix.url`                  | Follows                             |
| --------------------------------- | ----------------------------------- |
| `github:Avunu/frappe-nix/release` | every release                       |
| `github:Avunu/frappe-nix/vX.Y.Z`  | that one release                    |
| `github:Avunu/frappe-nix`         | `main`, unreleased changes included |

Your `flake.lock` is what keeps you on the release you have: it moves only when you update it, or, for an app, when a rollout PR passes its checks. The scaffolder writes plain `github:Avunu/frappe-nix` for a bench; an app that opted in to the [app standards](../app-standards/versioning.md) follows `release`. A flake that names a per-major branch (`release-1`, `release-2`) is pinned to a branch that no longer moves: point it at `release`. An app's next rollout PR does that for it.

**Renames warn, then refuse.** A renamed option keeps working, with a warning that names the new one, for about three months. After that the old name is refused, with a message that names its replacement, so evaluating your flake after an update shows what is left to change. A change that would alter a running deployment without anyone asking for it ships opt-in first, and becomes the default after the same window, in a release whose changelog says so. Profile and `[tool.frappe-nix]` keys follow the same window; see [Versioning](../app-standards/versioning.md).

## What the shell reconciles on entry

A frappe-nix bump can ask something new of a bench's **workspace root**, such as a required dependency: `frappe-runtime` is one, with a name in `[project].dependencies`, a `[tool.uv.sources]` entry and a build backend named in `[tool.uv.extra-build-dependencies]`. A bench scaffolded by an older frappe-nix has no way to know.

So `enterShell` reconciles `pyproject.toml` on every entry, with the same `ensure-root` step `frappe-init` runs:

- It **adds what is missing** and changes nothing that is already there. Your name, your `requires-python`, your override list and your comments stay, because the file is edited with tomlkit and not rewritten. The one group it rewrites is `bench-dev`, which it keeps in step with the apps' `[tool.bench.dev-dependencies]` (see [Apps' dev dependencies](locks.md#apps-dev-dependencies)). The first entry after the upgrade adds it, with frappe's entries, and re-locks.
- The one requirement already there that it changes is a `frappe-bench` with no lower bound, which gets `>=5.29.0`. With no floor, a conflict between frappe-bench's own pins and an app's does not fail the lock: uv settles on frappe-bench 4.1.2, from 2017, and every `bench` command dies at import. A lower bound of your own stays as you wrote it. If the floor makes the lock fail, override the package uv names, as below; see [the troubleshooting entry](../reference/troubleshooting.md#every-bench-command-dies-with-packageloader-could-not-find-a-templates-directory-in-the-benchconfig-package).
- It runs `uv lock` only when that changed the file. On the common path it is one TOML parse and says nothing.

When it does change something, it says so, lists what it added, and tells you to **commit `pyproject.toml` and `uv.lock` and re-enter the shell**, because the shell you are in was built from the previous lock. Under direnv, a bench whose `.envrc` watches `uv.lock` and `pyproject.toml` (the template's does) rebuilds at the next prompt; one scaffolded from an older template needs the line, see [The shell keeps the old Python env after `uv lock`](../reference/troubleshooting.md#the-shell-keeps-the-old-python-env-after-uv-lock). Until the shell is rebuilt, `devenv up` runs whatever shape the old lock supports. A bench whose lock predates the runtime gets the split `web`, `socketio`, `worker` and `scheduler` processes for that session, and the banner says so. Nothing about that shape is degraded: it is `runtime.enable = false`, which `checks.socket` covers.

If `uv lock` fails, because there is no network or because the new requirement genuinely conflicts with an app's pins, both files are put back exactly as they were, mtimes included, and the shell opens anyway. A `pyproject.toml` that declares what `uv.lock` does not carry would fail the _next_ evaluation (see [Dependencies and locks](locks.md#a-stale-uvlock-is-an-evaluation-error)), which is the one outcome this hook exists to avoid: you would be back to fixing the shell from outside it. The next entry retries. To resolve a conflict by hand, make the listed additions in `pyproject.toml`, add the override `uv` asks for, and run `uv lock` in the shell.

It does not touch `[tool.uv.extra-build-dependencies]` beyond adding a frappe-nix entry a hand-kept list lacks. A bench scaffolded before frappe-nix derived that table from `uv.lock` keeps its list until you move it; see [Moving a bench to the derived list](locks.md#moving-a-bench-to-the-derived-list). If the bench's `pythonOverrides` lists `lib.overrides.pycups`, `python-ldap`, `pyvips` or `cairocffi`, evaluation fails, naming it: every bench gets those fixes now, so remove them.

## What it deliberately does not do

The shell hook does not register submodules, vendor apps, edit `.gitignore` or `common_site_config.json`, or `git add` anything. That is [the reconciler's](../scaffolding/migrate.md) job, and the reconciler still does all of it for the cases a shell hook should not decide:

```bash
nix run github:Avunu/frappe-nix -- -y
```

A change to the _options_ a bench's `flake.nix` sets cannot be reconciled from inside the shell. A renamed option warns and keeps working until you make the edit, and a removed one is an evaluation error that names it.

## In app mode

In an [app repository](../scaffolding/app-mode.md) the pins are flake inputs, so a newer frappe-nix is the same `nix flake update frappe-nix`. Moving the Frappe pin or a sibling is `nix flake update frappe`, then `nix run .#relock`, and you commit `flake.lock` with `nix/`.

The bench root's dev group has `coverage` and `unittest-xml-reporting`, which [`frappe-test`](../app-standards/testing.md) runs the tests under. An app that has not opted in to the [app standards](../app-standards/README.md) gets neither unless the root package in the committed `nix/uv.lock` already lists it in its `dev` group, so on version-15 and version-16 alike its generated root, dev environment and lock stay as they are, and `nix run .#relock` leaves `nix/uv.lock` alone. A version-16 lock does have both packages, through Frappe's `test` extra, but that does not put them in the dev environment.

`frappe-test` then has no coverage to run under and says so (exit 10): pass `--no-coverage`, or opt in and run `nix run .#relock`, which adds them.

The generated root of an app that has opted in also has the `bench-dev` group: each app's `[tool.bench.dev-dependencies]`, which is what `bench setup requirements --dev` installs (see [Apps' dev dependencies](locks.md#apps-dev-dependencies)). When the group changes, the next `nix run .#relock` rewrites `nix/uv.lock` for it, so commit that. Until then the dev environment has the packages that the lock carries. A version-16 lock carries all of frappe's, through its `test` and `dev` extras. If the lock lacks one, as a version-15 lock does (frappe 15 has no `test` extra) and as one can for an app's own entries, the dev shell's evaluation stops and names `nix run .#relock`. The production environment, and with it the containers, `builtBench` and the NixOS module, does not install the group and is not held to it, so those still build from the old lock. An app that has not opted in gets no such group, and its root and lock stay as they were.

## The runtime moves with frappe-nix

The unified runtime's source is the `runtime/` directory of this repository, so a bump of frappe-nix is also a bump of the runtime, with no relock in any bench. The one exception is a runtime release that changes its dependencies. That needs one relock:

```bash
nix run .#relock
```

Use that and not a plain `uv lock`, which keeps an already resolved git revision and reports success without changing anything. `relock`, `bench update` (when it re-locks) and `update-deps` all run `uv lock --upgrade-package frappe-runtime`. See [The unified runtime](../production/runtime.md#how-a-bench-gets-it).
