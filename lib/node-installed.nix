# `yarn install` and `pnpm install` inside builtBench: already done.
#
# From v17, Frappe's build installs each app's node packages before it builds the
# app, on every build. Here Nix has installed them (lib/bench.nix, nodeModules),
# read-only and without the metadata either manager needs to see that, so each would
# reinstall from the network the sandbox does not have. These stand before them on
# PATH: an install where node_modules exists is reported done, and anything else runs
# the real one.
#
# yarn's is a node program that loads the real yarn, not a script that execs it:
# `yarn run` puts a launcher of its own first on PATH for what it starts, which runs
# the program yarn itself was started from (process.argv[1]). Frappe's build is a
# `yarn run`, and its installs are nested in it.
{ pkgs, nodejs }:

let
  inherit (pkgs) lib;

  yarn = pkgs.writeScript "yarn" ''
    #!${lib.getExe nodejs}
    if (process.argv[2] === "install" && require("fs").existsSync("node_modules")) {
      console.log(`frappe-nix: node_modules of ''${process.cwd()} come from Nix; yarn install skipped`);
    } else {
      require(require("fs").realpathSync("${lib.getExe pkgs.yarn}"));
    }
  '';

  pnpm = pkgs.writeScript "pnpm" ''
    #!${pkgs.runtimeShell}
    if [ "''${1-}" = install ] && [ -d node_modules ]; then
      echo "frappe-nix: node_modules of $PWD come from Nix; pnpm install skipped"
      exit 0
    fi
    # The real one: the next on PATH, at the version the app's lock wants.
    here=$(dirname "$0")
    IFS=: read -ra dirs <<< "$PATH"
    for dir in "''${dirs[@]}"; do
      [ "$dir" = "$here" ] && continue
      [ -x "$dir/pnpm" ] && exec "$dir/pnpm" "$@"
    done
    echo "frappe-nix: no pnpm on PATH" >&2
    exit 127
  '';
in
pkgs.runCommand "frappe-nix-node-installed" { } ''
  mkdir -p $out/bin
  cp ${yarn} $out/bin/yarn
  cp ${pnpm} $out/bin/pnpm
''
