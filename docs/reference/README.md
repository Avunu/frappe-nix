---
title: Reference
description: The flake outputs, library functions and option references of frappe-nix, with links to the scaffolder, the scripts and the repository layout.
nav_title: Reference
order: 6
tags: [reference, flake, outputs, library]
updated: 2026-12-31
---

This section lists what frappe-nix exposes. For guides, start from the [overview](../README.md).

- [Dev shell options](dev-shell-options.md): `perSystem.frappe-nix`.
- [Secrets options](secrets-options.md): the top-level `frappe-nix.secrets`.
- [`services.frappe-nix` options](nixos-options.md): the NixOS module.
- [Scaffolder](scaffolder.md): the flags of `nix run github:Avunu/frappe-nix`.
- [Repository layout](layout.md), and the checks that run in CI.
- [FAQ and troubleshooting](troubleshooting.md): the errors you are most likely to meet, with their fixes.
- The scripts in the dev shell are listed in [Everyday commands](../development/commands.md).

## Flake outputs

The `frappe-nix` flake itself provides:

| Output                                     | Purpose                                                                                                                                           |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `flakeModules.default`                     | The flake-parts module. Import it and configure `perSystem.frappe-nix`.                                                                           |
| `nixosModules.default`                     | The standalone NixOS module that exposes `services.frappe-nix`, for multi-tenant production with systemd.                                             |
| `lib.mkFlake`                              | A `flake-parts.lib.mkFlake` wrapper that merges frappe-nix's inputs into the consumer's.                                                          |
| `lib.sanitizeCopy`                         | `frappe-sanitize-copy`: [`bench sanitize`](../development/sanitize.md#on-a-server) for a server that has a copy of a site's database and no bench.  |
| `lib.overrides`                            | Composable Python package overrides for native dependencies.                                                                                      |
| `packages.<system>.default`, `frappe-init` | The scaffolder, run by `nix run github:Avunu/frappe-nix`.                                                                                         |
| `packages.<system>.backup-fetch`           | The object-store half of `bench restore`, standalone, for a production host that restores too. It prints a JSON manifest and touches no database. |
| `packages.<system>.repair`, `apps.<system>.repair` | `frappe-nix-repair [ROOT]`: a bench's apps, settled, when Nix cannot read its flake: `nix run github:Avunu/frappe-nix/release#repair`. See [Nix cannot read the flake](troubleshooting.md#nix-cannot-read-the-flake-shallow-or-missing-submodules). |
| `apps.<system>.default`, `frappe-init`     | The scaffolder as a flake app.                                                                                                                    |

In a consuming bench that declares [secrets](../development/secrets.md), the bench flake also exposes `lib.secrets`: the declared `.age` paths and recipients, so a deployment can read the same ciphertext.

### What the module adds to your flake

When `frappe-nix.enable` is set, the module adds these **packages** to your flake, which you build with `nix build .#<name>`:

| Package                 | What it is                                                                                                                                          |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `default`, `builtBench` | The production-ready bench: apps, Python environment, Node and compiled assets. The deployable consumed by the NixOS module and the OCI containers. |
| `prodPythonEnv`         | The production virtualenv: workspace apps and runtime dependencies, no dev tools.                                                                   |
| `devPythonEnv`          | The development virtualenv: adds dev groups and editable installs of `apps/*`.                                                                      |
| `benchRoot`             | The unbuilt `/bench` tree (apps, `node_modules`, Python environment, site and config). Used by the dev path and as input to `builtBench`.           |

and one **app**, run with `nix run .#<name>`:

| App      | What it does                                                                                                                                                                                                                                                                                                           |
| -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `relock` | frappe-nix's one re-lock command, also `relock` in a bench's shell. In a bench, `uv lock` in the bench root, from a `uv` that does not come from the workspace, then `node-locks/`. In app mode it assembles the workspace itself and writes `nix/uv.lock`, and `nix/node-locks/` for pins without a `yarn.lock`. `--uv-only` and `--node-locks [<TARGET>…]` do one half. See [Dependencies and locks](../development/locks.md#relock). |

The `builtBench` package exposes `passthru.{pythonEnv, nodejs, appsPath, appNames}`, so the NixOS module and the containers can discover interpreters from the package itself.

With `containers.enable = true` it additionally builds one package per image, `container-<role>`, named `<name>/<role>:latest`, or `<registry>/<name>/<role>:latest` with `containers.registry` set:

- `container-runtime`, `container-nginx` and `container-bench`, or
- with `runtime.enable = false`: `container-web`, `container-scheduler`, `container-worker-default`, `container-worker-short`, `container-worker-long`, `container-socketio`, `container-nginx` and `container-bench`.

See [Build production images](../production/images.md).

## Library

### `lib.mkFlake`

```nix
frappe-nix.lib.mkFlake { inherit inputs; } flakeConfig
```

`lib.mkFlake` calls `flake-parts.lib.mkFlake` with `inputs = frappe-nix.inputs // yourInputs`, so the modules resolve `nixpkgs`, `nix-devops`, `pyproject-nix`, `uv2nix`, `pyproject-build-systems` and `nix2container` from frappe-nix's pins. devenv comes with `nix-devops`, which pins and tests it. Your wrapper only needs to declare `frappe-nix`, and `nixpkgs.follows` for the `perSystem` `pkgs`.

### `lib.sanitizeCopy`

```nix
frappe-nix.lib.sanitizeCopy { inherit pkgs; package = bench; }
```

`package` is the site's built bench (`packages.<system>.default`), for its Python environment and its apps' `sanitize.toml`. One built by an older frappe-nix will do: the sanitizer and its own rules come from the frappe-nix you call. See [On a server](../development/sanitize.md#on-a-server).

### `lib.overrides`

Every bench gets nix-devops's `lib.python.overrides`, the fixes frappe-nix and odoo-nix share for packages that need a system library: `psycopg2`, `python-ldap` (with OpenLDAP 2.5's `ldap_r` link fix), `lxml`, `pycups`, `python-magic`, `pyvips` and `cairocffi`. A build fix applies only where the package builds from its sdist; a fix to where a package dlopens its library (`python-magic`, `pyvips`, `cairocffi`) patches the installed files, so it reaches a wheel too. Nothing to add.

`lib.overrides.mysqlclient` is frappe-nix's own, wired in automatically from `mariadb.package`. A bench's `pythonOverrides` layer on top of both.

Every bench gets the fixes for pycups, python-ldap, pyvips and cairocffi, so `lib.overrides` has no entry for them: a bench that lists `lib.overrides.pycups`, `python-ldap`, `pyvips` or `cairocffi` in `pythonOverrides` fails to evaluate, naming it. Remove it.

Pure-Python build dependencies (setuptools and the like) belong in `pyproject.toml` under `[tool.uv.extra-build-dependencies]`, which frappe-nix derives from `uv.lock`; a bench adds its own with `pythonBuildDependencies`. See [Build dependencies](../development/locks.md#build-dependencies). The overlays are only for packages that need C headers or system libraries.
