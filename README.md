# frappe-nix

Reproducible Nix infrastructure for [Frappe](https://frappeframework.com/) and ERPNext, from the development shell to OCI images and a multi-site NixOS module. A project that uses it stays a thin `flake.nix` around its lock files.

**Documentation:** [docs.avunu.net/frappe-nix/](https://docs.avunu.net/frappe-nix/). The same pages are in [`docs/`](docs/README.md), so they also read on GitHub.

## What it provides

-   **A scaffolder**, `nix run github:Avunu/frappe-nix`, that creates a bench, migrates an existing `bench init` bench in place, or sets up a single app's repository.
-   **A devenv development shell** with MariaDB, Redis, the Frappe runtime, an asset watcher and Mailpit, and [guard rails](docs/development/guard-rails.md) that stop a bench restored from production from mailing customers or touching production storage.
-   **Reproducible builds** from your committed `uv.lock` and each app's `yarn.lock`, with assets compiled at build time (`builtBench`).
-   **OCI container images** and a multi-tenant **NixOS module**, `services.frappe-nix`, with sandboxed per-site units and snapshot-protected migrations on deploy.
-   **The unified runtime**, one process per bench for web, realtime, jobs and the scheduler.
-   **Age-encrypted secrets** shared by the dev shell and the server, and opt-in **app standards** (lint, CI and release gates) for app repositories.

It is consumed as a [flake-parts](https://flake.parts/) module.

## Quick start

```sh
nix run github:Avunu/frappe-nix -- --version version-15 --apps erpnext,hrms --name mybench mybench
cd mybench && direnv allow
devenv up               # MariaDB, Redis, the Frappe runtime, the watcher, Mailpit
bench provision         # (another shell) create the site and install the apps
```

The shell's banner prints the site's address. Run the scaffolder with no arguments to be prompted, or in an existing bench or app repository to convert it. See [Getting started](docs/getting-started.md).

## Where to read more

| I want to… | Read |
| --- | --- |
| try it | [Getting started](docs/getting-started.md) |
| decide whether to adopt it | [Why frappe-nix](docs/why-frappe-nix.md) |
| scaffold a bench, set up an app repository, or migrate a bench | [Choose a mode](docs/scaffolding/README.md) |
| write or understand the flake | [Write the flake by hand](docs/scaffolding/write-the-flake.md) |
| work in the dev shell | [The development shell](docs/development/README.md), [Everyday commands](docs/development/commands.md) |
| restore production data | [Secrets](docs/development/secrets.md), [Restore a production backup](docs/development/restore-from-production.md) |
| deploy | [From development to production](docs/production/README.md), [Build production images](docs/production/images.md), [Run Frappe as a NixOS service](docs/production/nixos-service.md) |
| keep an app repository to one standard, with CI | [App standards](docs/app-standards/README.md) |
| upgrade frappe-nix | [Upgrading frappe-nix](docs/development/upgrading.md) |
| look up an option or output | [Reference](docs/reference/README.md) |
| fix an error | [FAQ and troubleshooting](docs/reference/troubleshooting.md) |

## Development

```sh
direnv allow              # or: nix develop --no-pure-eval
nix fmt                   # format the Nix files
nix flake check           # the flake checks CI runs
prek run --all-files      # the hooks CI's lint job runs
```

Commits follow [Conventional Commits](https://www.conventionalcommits.org/), as `committed.toml` defines them. See [Repository layout](docs/reference/layout.md) for where things live and what CI runs.

**Renamed and removed options.** A renamed option is `lib.mkRenamedOptionModule`, which warns and keeps working. About three months later it becomes `lib.mkRemovedOptionModule`, which refuses the old name with a message naming its replacement. Both work as they do in nixpkgs, in the NixOS module, in its `sites.<name>` submodule and in the development shell's `perSystem`, which each declare `assertions` and `warnings` for them. `tests/removed.nix` covers each one. Profile and `[tool.frappe-nix]` keys are not Nix options: devops-nix's standards-core renames and removes those through its `Modules.renamed` and `Modules.removed` tables.

## License

MIT, Copyright (c) 2026 Avunu LLC. See [LICENSE](LICENSE).
