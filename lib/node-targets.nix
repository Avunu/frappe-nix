# The one discovery rule for "what needs a node lock": which directories under
# apps/ get their own node_modules in the bench package.
#
# A target is an app whose root has a package.json, plus each immediate
# subdirectory of it that has one too — a nested frontend (erpnext/banking,
# hrms/frontend, commit/dashboard), built by the parent app's own build script.
# One level deep by default: deeper package.json files are fixtures and
# DocType JSON (frappe/frappe/core/doctype/package/package.json is one), not
# projects. A directory one level further down counts only when it ships a
# lockfile of its own beside its package.json (frappe/studio/frontend): a
# lock is what says "this is installed here", and Frappe's build installs
# and builds such a frontend where it stands.
#
# Not a target: node_modules itself; a subdirectory the app tracks as a git
# submodule (hrms/frappe-ui is a whole other project nothing in the bench
# builds); anything the consumer excludes by "app/subdir" key — including,
# in app mode, each of `frappe-nix.app.excludeNodeTargets` (appExcludes).
#
# The layout is nix-devops's lib.node.candidates, which states it as data
# (levels, lockFrom, lockFiles, skip, submodules, exclude); this file only
# says what frappe-nix's layout is. The dev-shell tool finds the same
# candidates with python/node.py's candidates, the same function in Python
# (frappe_nix_tools.deps.node_locks, which the dev shell must run before it has
# re-evaluated), and tests/node-targets.nix and tests/node-locks.sh check both
# against the same fixture tree.
{ lib }:
{
  # frappe-nix.app.excludeNodeTargets as "app/subdir" keys: top-level
  # directories of the app under development that are never node targets
  # (docs-site, while an opted-in app's docs-site module is on; spec §5.11).
  # The same keys reach the node-locks tool as --exclude flags, so both
  # discoveries leave them out.
  appExcludes = { app, dirs }: map (dir: "${app}/${dir}") dirs;

  # base:     nix-devops's lib (lib.node.candidates)
  # names:    ordered app directory names
  # appSrcOf: app -> path to that app's bytes
  # excludes: "app/subdir" keys to leave out
  discover =
    {
      base,
      names,
      appSrcOf,
      excludes ? [ ],
    }:
    map
      (
        c:
        let
          parts = lib.splitString "/" c.key;
        in
        {
          inherit (c) key src;
          app = builtins.head parts;
          subdir =
            if builtins.length parts == 1 then null else lib.concatStringsSep "/" (builtins.tail parts);
        }
      )
      (
        base.node.candidates {
          roots = map (app: {
            key = app;
            src = appSrcOf app;
          }) names;
          # A nested frontend needs a package.json; one a level further down
          # needs a lock of its own, of the two kinds frappe-nix installs.
          levels = 2;
          lockFrom = 2;
          lockFiles = [
            "pnpm-lock.yaml"
            "yarn.lock"
          ];
          exclude = excludes;
        }
      );
}
