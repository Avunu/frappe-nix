# `bench pull`, rendered from lib/scripts.nix and driven against nix-devops's own
# dev-data service, with a stub identity provider and browser (dev_data_stub.py)
# and a stub bench: what a member of the project's group gets, what is refused,
# and that nothing refused reaches the bench.
{
  self,
  pkgs,
  checks,
  nix-devops,
}:

let
  inherit (pkgs) lib;
  base = nix-devops.lib;
  coreRev = nix-devops.rev or null;
  inherit (import ../lib/standards/outputs.nix { inherit pkgs base coreRev; }) frappeNixTools;

  render =
    restore:
    pkgs.writeShellScript "bench-pull"
      (import ../lib/scripts.nix {
        inherit
          lib
          pkgs
          base
          coreRev
          ;
        appsWithNode = [ ];
        benchBin = "bench";
        benchCli = import ../lib/bench-cli.nix { inherit pkgs frappeNixTools; };
        # Nothing of `bench restore`'s own fetching: a pull needs none of it.
        restore = {
          enable = false;
          migrate = true;
          devData = {
            url = "http://127.0.0.1:8480";
            project = "acme";
            command = lib.getExe (
              base.devData.command {
                inherit pkgs;
                label = "frappe-nix";
                python = pkgs.python314;
              }
            );
          };
        }
        // restore;
      }).bench-pull.exec;

  # And through the real module (tests/standards/fixtures/bench-flake.nix): the
  # options' defaults, what they refuse, and that the shim evaluates with them.
  bench =
    devData:
    import ./standards/fixtures/bench-flake.nix { inherit self pkgs; } (_: {
      frappe-nix = {
        enable = true;
        name = "mybench";
        workspaceRoot = ./fixtures/ide-bench;
        # The fixture's requires-python.
        python = pkgs.python314;
        inherit devData;
      };
    });
  evaluates = devData: (builtins.tryEval (shim devData)).success;
  shim = devData: builtins.stringLength (bench devData).devenv.shells.default.scripts.bench-pull.exec;
  url = "https://dev-data.example.com";
  options = {
    expected = {
      project = "mybench";
      unset = true;
      named = true;
      http = false;
      nameless = false;
    };
    actual = {
      inherit ((bench { inherit url; }).frappe-nix.devData) project;
      unset = evaluates { };
      named = evaluates {
        inherit url;
        project = "frappe-acme";
      };
      http = evaluates { url = "http://dev-data.example.com"; };
      nameless = evaluates {
        inherit url;
        project = "";
      };
    };
  };
in
{
  bench-pull =
    checks.script "bench-pull"
      {
        tools = with pkgs; [
          age
          coreutils
          gzip
          jq
          python3
        ];
      }
      ''
        ${lib.optionalString (options.actual != options.expected) ''
          echo ${lib.escapeShellArg "devData: ${builtins.toJSON options.actual}"} >&2
          exit 1
        ''}
        export HOME="$PWD"
        export PULL=${render { }} UNSET=${render { devData = { }; }} UNGUARDED=${render { devguard = false; }}
        export SERVER=${lib.getExe (base.devData.server { inherit pkgs; })}
        export RCLONE=${lib.getExe pkgs.rclone} AGE=${lib.getExe pkgs.age} STUB=${./dev_data_stub.py}
        bash ${./bench-pull.sh} 2>&1 | tee "$out"
      '';
}
