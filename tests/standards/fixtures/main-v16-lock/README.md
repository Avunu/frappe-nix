# main-v16-lock

The `nix/uv.lock` that `nix run .#relock` writes for
`tests/standards/fixtures/lock-check-app`, a version-16 app-mode app that has
not opted in. `standards-relock-main-lock` (tests/standards/runtime.nix) checks
that the root generated for that app is the one this branch makes, and that
`uv lock --check` passes on this file: no re-resolve, and a relock rewrites
nothing.

It has `coverage` and `unittest-xml-reporting` as packages, through the app's
`test` extra, but its root package does not list them in its `dev` group.

## History

- **Before the new overrides** (frappe-nix `main` at e97d588, written by uv
  0.12.17, format revision 3). The version-16 overrides then had no `pytest-cov`,
  `setuptools`, `httpx`, `python-youtube` or `lxml` entries.
- **Now.** Regenerated when the version-16 overrides gained `pytest-cov~=6.0.0`,
  `setuptools==84.2.1`, `httpx>=0.28.1`, `python-youtube>=0.6.0` and
  `lxml>=6.0.2`. Written by uv 0.13.10 (format revision 5). The only package
  that moved is `setuptools` (81.0.0 to 84.2.1). frappe-runtime stays at
  e97d588. uv records all five overrides in the manifest, and it writes no
  `dependency-metadata` entry for `pypika-stubs`: with `UV_NO_CONFIG=1`, which
  the check sets, uv would report that entry as removed.

## What this means for apps

uv treats a changed override list as a stale lock. So after upgrading to a
frappe-nix release with these overrides, the next relock of an existing
version-16 lock rewrites its file once. frappe-nix's rollout relocks the apps
it moves, so they get this in the upgrade PR.

## When to regenerate

Only when the version-16 overrides change again, and say why in the commit.
Regenerate it with the repo's `lib/frappe-workspace.py` and the bench template
(the same steps as `lib/app-workspace.nix`), seeded from the old lock, with
`UV_NO_CONFIG=1 uv lock` and no `--upgrade`. The setting matters: the lock
written without it passes under a normal uv but fails the check.
