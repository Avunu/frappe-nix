---
title: Asset builds
description: How frappe-nix makes Frappe's esbuild pipeline resolve packages the way apps assume, which target it compiles for, and how it heals a stale assets.json.
order: 8
tags: [esbuild, assets, bench-build, watch]
updated: 2026-12-23
---

Frappe's esbuild pipeline compiles each app's JavaScript and CSS bundles. frappe-nix runs it in the dev shell (`bench build` and `watch`) and in `builtBench`, and corrects three things that break apps that work on a stock bench.

## Compile target

`esbuildTarget` (default `es2022`) is the target Frappe's esbuild pipeline compiles bundles for. It is exported as `ESBUILD_TARGET` to `bench build` in the dev shell, to the `watch` process (which, unlike stock `bench watch`, passes it on) and to `builtBench`.

Frappe's own default is es2017. That cannot lower async generators or BigInt literals, which are common in current npm packages such as frappe-react-sdk and temporal-polyfill, so the build fails outright on them.

Object rest and spread are still lowered as es2017 lowers them, whatever the target. Code written against Frappe's default relies on a rest-only parameter accepting `undefined`; see below. Frappe reads `esbuild_target` in `common_site_config.json` ahead of this option, but that file is the operator's and never reaches the Nix build.

## Resolution the way apps assume

[`lib/js/esbuild-preload.js`](../../lib/js/esbuild-preload.js) corrects two things for every build that Frappe's `esbuild/esbuild.js` starts, in the dev shell and in `builtBench` alike.

- **Frappe's `node_modules` comes first.** A bare import that an app's own `node_modules` cannot answer goes through `nodePaths`: every app's `node_modules`, in the order the filesystem lists `apps/`, not `apps.txt`'s. An app that imports a package Frappe provides (`vue`, `pinia`) without declaring it gets the copy from whichever app with its own sorts first, while a package only Frappe ships keeps resolving from Frappe's. One bundle can then carry two copies of a library. For `vue` that means two reactivity systems, and a page that loads its state but never renders it, with no error. A dependency an app declares itself still comes from its own `node_modules`.
- **Object rest and spread are lowered** as Frappe's es2017 default lowers them, whatever `esbuildTarget` says. Natively, a rest-only parameter such as `(name, { ...args }) => …` throws when the argument is left out. The es2017 helper returns `{}`, and code written against that default leaves the argument out. Only that syntax is lowered. Async generators and BigInt, the reason for es2022, stay native.

The preload reaches `bench build` and `bench watch` through `frappe_nodebuild` ([`lib/nodebuild`](../../lib/nodebuild)), grafted into both virtualenvs the way `frappe_unixsock` is. Frappe starts node with `NODE_OPTIONS` from `frappe.build.get_node_env()`, which replaces the caller's, so exporting `--require` beforehand never arrives. `frappe_nodebuild` appends `--require=$FRAPPE_NIX_ESBUILD_PRELOAD`, which the dev shell and `builtBench`'s build phase set and a deployed host does not. Unset the variable for one command to build stock:

```bash
env -u FRAPPE_NIX_ESBUILD_PRELOAD bench build --app <APP>
```

The preload also changes what happens when an app's own build fails. Frappe ends a build by running `yarn build` in every app that has one, in the order the filesystem lists `apps/`, and the first app to fail ends the loop: the apps after it are never started. With `FRAPPE_NIX_KEEP_GOING=1`, which the dev shell sets, the failure is named where it happens, that app's remaining commands are skipped, the other apps are built, and the process exits 1 when they have been. Only a command that ran and exited non-zero is carried past. A signal such as Ctrl-C, or a `yarn` that cannot start, still ends the build. `builtBench` leaves it unset, so an image build stops at the first failure. It applies to Frappe up to version-16; `develop` builds the apps several at a time and handles a failure itself (the builds already running finish, no new one starts, and each failure is named), and the preload leaves that alone. Unset it for one command to build the way Frappe does:

```bash
env -u FRAPPE_NIX_KEEP_GOING bench build
```

It also replaces `sites/assets/assets.json` and `assets-rtl.json` whole. Frappe writes them in place, so a `bench build` beside the running `watch` process could read one while it was empty and fail with `SyntaxError: Unexpected end of JSON input`. The preload writes a temporary file and renames it.

## Vite bundles, registered

Frappe's esbuild writes `sites/assets/assets.json` from what esbuild built, then runs every app's `yarn build`. A bundle an app builds with Vite (`public/dist/js/<name>.bundle.<hash>.js`) gets no key, so `app_include_js = ["<name>.bundle.js"]` or `bundled_asset("<name>.bundle.js")` asks for a file that is not there. After each app's `yarn build` that succeeds, the preload reads the app's Vite manifests and adds a `<name>.bundle.js` / `.css` key for every entry, as Frappe's own `--using-cached` path names the same files. It is the code an app that opted in to the app standards ships as `scripts/vite-register.mjs` for stock benches, and running both changes nothing the second time. It is always on, for every app in app mode, and a registration that fails is a warning, never a failed build. [App assets](../app-standards/assets.md) has the details and the naming conventions.

## Frappe's own yarn installs

From 16.60 Frappe's build runs yarn on some frontends itself, not only `yarn build`:

- for the island toolchain (`frappe/island-toolchain`), `yarn check --integrity`, and `yarn install --frozen-lockfile` when the check fails;
- for `frappe/studio/frontend` and `frappe/flow`, `yarn install --frozen-lockfile` before every build.

None of them passes `--offline`, and the package build has no network. They are harmless as long as yarn finds each `node_modules` installed, which takes three things. The first two are the node target's ([`link:` dependencies](locks.md#link-dependencies)); the third is the build's.

1. **The recorded lock is the tree's.** `node_modules/.yarn-integrity` names every lock entry as the app's own `yarn.lock` does.
2. **The link is in the tree**, so the build finds `@framework/ui` once yarn has stepped aside.
3. **`YARN_IGNORE_SCRIPTS=true`.** The install ran with `--ignore-scripts`, yarn records that, and a later yarn without the flag reports "Flags don't match" and reinstalls. `builtBench` exports the variable for a bench that has a target with a `link:` dependency, and so does `frappe-test`'s build in CI mode, which runs over the same `node_modules` ([Compiled assets](../app-standards/testing.md#compiled-assets)). It does not affect `yarn run` or `yarn build`. It also keeps a `postinstall` from running against the store's packages.

`NODE_ENV=production` must stay unset around these calls: yarn skips its "already up to date" shortcut under it. `builtBench` does not set it.

A `bench build` run later over the package's tree needs the same variable, or yarn tries the network and then the read-only store.

`frappe/studio/frontend`'s build script removes `node_modules/frappe-ui` when it is a symlink and reinstalls, taking it for a developer's local link. In the bench tree every entry is a link into the store, so that one entry is made a real directory of links instead.

## Asset-shadow staleness

Some Frappe apps ship their own JS and CSS build tooling that shadows Frappe's own bundle keys in `sites/assets/assets.json`. Carbon-themed desk skins are the case this was found from, though frappe-nix has no knowledge of any specific one.

Frappe's esbuild pipeline writes that file two different ways for the same logical bundle:

1. One keyed by the _source_ entry file's basename. It runs on every `bench build` **and every `bench watch` rebuild**.
2. One keyed by the _built_ file's basename with its content hash stripped. It runs only on `bench build --using-cached`.

An app whose `hooks.py` names the second key can have a `bench watch` rebuild touch only the first, while esbuild's own dist cleanup deletes the file the second key still points at. Frappe's own resolution, `bundled_asset()`, is a bare dict lookup with no existence check, so the browser gets a 404 with no server-side signal. `bench watch` alone is enough to trigger this. No devenv restart and no second app is involved.

### watch.reassert

`watch.reassert.hooks` (formerly `assets.reassert.hooks`) is the fix. It ships with **zero built-in hooks and names no app**. It is a list of `bench execute`-able dotted paths that you point at your own app's asset-shadow fixup:

```nix
frappe-nix.watch.reassert.hooks = [ "<APP>.<MODULE>.<FUNCTION>" ];
```

Whenever `sites/assets/assets.json` names a bundle file that does not exist on disk, every configured hook runs, in order, against `defaultSite`. Two triggers cover the two ways this goes stale:

- A `frappe:assets-reassert` task runs the check once at `devenv up`, so a bench that sat idle with a stale `assets.json` heals before the first page load.
- An `assetsWatch` process watches `assets.json` for the writes that `bench watch`'s own rebuilds make, using [fswatch](https://github.com/emcrisostomo/fswatch) for file-change detection, which is portable across Linux and Darwin. It is debounced by `watch.reassert.debounceMs` (default 750 ms).

esbuild's writer truncates and writes with no temp-file-and-rename, so a read can land mid-write. The check retries a failed JSON parse a few times before giving up, and a parse failure is never treated as a missing-file invariant failure, because it would otherwise fire the hooks on every rebuild instead of only when something is actually missing.

`assets-reassert`, a plain devenv script present only when hooks are configured, runs the same check on demand.
