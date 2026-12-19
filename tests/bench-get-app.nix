# `bench-get-app`, rendered from lib/scripts.nix and driven against file://
# remotes: what lands in .gitmodules (the branch above all — a submodule
# registered without one is never pulled), in pyproject.toml and in sites/.
#
# The script is a shim that execs the Python command (frappe-nix-bench
# get-app, py/frappe_nix_tools/frappe_nix_tools/apps/get_app.py) with the
# configuration lib/scripts.nix generates, so this drives the real thing: the
# shim, the generated JSON, the command and frappe-nix-sources' clone.
{
  pkgs,
  checks,
  nix-devops,
}:

let
  inherit (pkgs) lib;
  base = nix-devops.lib;
  coreRev = nix-devops.rev or null;
  inherit (import ../lib/standards/outputs.nix { inherit pkgs base coreRev; }) frappeNixTools;
  shellTools = import ../lib/shell-tools.nix {
    inherit pkgs;
    base = nix-devops.lib;
  };

  rendered =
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
      sources = lib.getExe shellTools.sources;
    }).bench-get-app.exec;
  workspaceTool = import ../lib/workspace-tool.nix { inherit pkgs; };
in
{
  bench-get-app =
    checks.script "bench-get-app"
      {
        tools = with pkgs; [
          git
          coreutils
          python3
          shellcheck
        ];
        drvArgs = {
          script = rendered;
          passAsFile = [ "script" ];
        };
      }
      ''
        export HOME="$PWD" WORKSPACE_TOOL=${workspaceTool}/bin/frappe-nix-workspace
        shellcheck -s bash -S warning -e SC2317 "$scriptPath"
        bash ${./bench-get-app.sh} "$scriptPath" | tee "$out"
      '';
}
