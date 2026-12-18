# A yarn workspace at an app root (lib/bench.nix, yarnWorkspaceMembersOf) on
# tests/fixtures/node-workspace, shaped like frappe/builder: host/ declares the
# workspaces frontend and kit and ships the only yarn.lock; host/frontend has
# none, names its sibling kit by version and links a package of another app
# (shared/ui) the way builder/frontend links frappe/ui; kit is a submodule of
# host (never a target of its own) and wants another version of a dependency
# than frontend does, so yarn leaves it a node_modules of its own. The root's
# node_modules is built for real, offline, linked into benchRoot, and asked
# what Frappe's build asks.
{
  pkgs,
  checks,
  base,
}:

let
  inherit (pkgs) lib;

  bench =
    extra:
    import ../lib/bench.nix (
      {
        inherit pkgs lib base;
        prodPythonEnv = pkgs.emptyDirectory;
        inherit (pkgs) nodejs;
        workspaceRoot = ./fixtures/node-workspace;
        rootPyproject = {
          tool.uv.workspace.members = [ ];
        };
        appNames = [
          "host"
          "shared"
        ];
      }
      // extra
    );

  ws = bench { };
  # frontend left out: out of the root's install too; kit stays in it.
  excluded = bench { nodeNestedFrontendExcludes = [ "host/frontend" ]; };

  sh = lib.escapeShellArg;
  show = ls: lib.concatMapStringsSep " " (l: "${l.name}:${l.treeTarget}") ls;
in
{
  node-workspace =
    checks.script "node-workspace"
      {
        tools = [
          pkgs.findutils
          pkgs.gnugrep
          pkgs.nodejs
          pkgs.yarn
          pkgs.jq
        ];
      }
      ''
        fails=0
        ok()  { printf '  \033[32m✓\033[0m %s\n' "$1"; }
        no()  { printf '  \033[31m✗\033[0m %s\n' "$1"; fails=$((fails + 1)); }
        eq()  { if [ "$2" = "$3" ]; then ok "$1"; else no "$1"$'\n'"      expected: $2"$'\n'"      got:      $3"; fi; }

        echo "── evaluation ─────────────────────────────────────────────────"
        eq "a workspace member with no lock of its own is installed with the root, not a target" "host" \
          ${sh (lib.concatStringsSep " " ws.nodeTargets)}
        eq "…and needs no lock: no missing-lock notice" "" \
          ${sh (lib.concatStringsSep " " ws.nodeLockNotices)}
        eq "the root installs its members, the submodule one too" "frontend kit" \
          ${sh (lib.concatStringsSep " " ws.nodeModules.host.workspaceMembers)}
        eq "links: a member's link: dependency, re-rooted, and one per named member" \
          "@fixture/shared:../../../shared/ui host-ui:../frontend kit:../kit" \
          ${sh (show ws.nodeModules.host.linkDeps)}
        eq "an excluded member is out of the install, and no target either" "host:kit" \
          ${sh "${lib.concatStringsSep " " excluded.nodeTargets}:${lib.concatStringsSep " " excluded.nodeModules.host.workspaceMembers}"}

        echo "── node_modules, offline ─────────────────────────────────────"
        store=${ws.nodeModules.host}
        eq "the store's copy holds no link into the tree" "" "$(find "$store" -xtype l)"
        eq "hoisted to the root: the version frontend wants" "6.0.0" \
          "$(jq -r .version "$store/node_modules/is-number/package.json")"
        eq "kit's own version stays in kit's node_modules" "7.0.0" \
          "$(jq -r .version "$store/kit/node_modules/is-number/package.json")"

        echo "── benchRoot ─────────────────────────────────────────────────"
        apps=${ws.benchRoot}/bench/apps
        resolve() { (cd "$1" && node -e 'console.log(require("fs").realpathSync(require.resolve(process.argv[1])))' "$2"); }
        eq "frontend finds its workspace sibling in the tree" "$apps/host/kit/index.js" \
          "$(resolve "$apps/host/frontend" kit)"
        eq "…and the linked package of the other app" "$apps/shared/ui/index.js" \
          "$(resolve "$apps/host/frontend" @fixture/shared)"
        eq "…and its dependencies, hoisted" "6.0.0" \
          "$(cd "$apps/host/frontend" && node -p 'require("is-number/package.json").version')"
        eq "kit resolves its own version, from its own node_modules" "7.0.0" \
          "$(cd "$apps/host/kit" && node -p 'require("is-number/package.json").version')"

        echo "── what Frappe's build asks yarn ─────────────────────────────"
        export HOME=$TMPDIR/home
        mkdir -p "$HOME"
        cp -a ${ws.benchRoot}/bench "$TMPDIR/bench"
        chmod -R u+w "$TMPDIR/bench"
        unset NODE_ENV
        dir=$TMPDIR/bench/apps/host
        eq "yarn check --integrity passes at the root" "0" \
          "$(YARN_IGNORE_SCRIPTS=true yarn check --integrity --silent --production=false --cwd "$dir" > /dev/null 2>&1 && echo 0 || echo 1)"
        eq "yarn install --frozen-lockfile finds it installed" "yes" \
          "$(cd "$dir" && YARN_IGNORE_SCRIPTS=true yarn install --frozen-lockfile --offline 2>&1 | grep -q 'Already up-to-date' && echo yes)"

        if [ "$fails" -gt 0 ]; then echo "$fails check(s) failed"; exit 1; fi
        echo "all node-workspace checks passed" | tee "$out"
      '';
}
