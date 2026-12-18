# The `bench` wrapper's environment against the units' (#364): every variable of
# mkCoreEnv, the set both share, reaches both, so a `bench new-site` run by hand
# logs to stderr like the units instead of opening <siteDir>/logs/*.log, which
# nothing creates.
#
# Pure evaluation against a stub bench that is never built, like
# tests/pdf-renderers-unit.nix.
{
  self,
  pkgs,
  checks,
}:

let
  inherit (pkgs) lib;

  site = "erp.example.com";

  stubBench =
    pkgs.runCommand "stub-bench"
      {
        passthru = {
          inherit (pkgs) nodejs;
          pythonEnv = pkgs.emptyDirectory;
          appsPath = _: "/stub/apps";
        };
      }
      ''
        mkdir -p $out/bench
      '';

  inherit
    (import (pkgs.path + "/nixos/lib/eval-config.nix") {
      inherit (pkgs.stdenv.hostPlatform) system;
      modules = [
        self.nixosModules.default
        {
          nixpkgs.pkgs = pkgs;
          system.stateVersion = lib.trivial.release;
          services.frappe-nix = {
            enable = true;
            package = stubBench;
            sites.${site}.enable = true;
            logging.level = "info";
          };
        }
      ];
    })
    config
    ;

  # The inner script: the `bench` on PATH only picks who runs it.
  bench = (lib.findFirst (p: (p.name or "") == "bench") null config.environment.systemPackages).inner;
  unit = config.systemd.services."frappe-${site}".environment;
in
{
  bench-wrapper-env = checks.script "bench-wrapper-env" { } ''
    fails=0
    ok() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
    no() { printf '  \033[31m✗\033[0m %s\n' "$1"; fails=$((fails + 1)); }
    exports() { if grep -qxF -- "export $1=$2" ${bench}; then ok "bench exports $1=$2"; else no "bench does not export $1=$2"; fi; }
    is() { if [ "$2" = "$3" ]; then ok "$1"; else no "$1 (got '$2', want '$3')"; fi; }

    exports FRAPPE_STREAM_LOGGING 1
    exports PYTHONUNBUFFERED 1
    exports FRAPPE_NIX_LOG_LEVEL INFO
    is "the unit still logs to stderr" "${unit.FRAPPE_STREAM_LOGGING or ""}" 1
    is "the unit's log level" "${unit.FRAPPE_NIX_LOG_LEVEL or ""}" INFO
    is "the unit's stdout is unbuffered" "${unit.PYTHONUNBUFFERED or ""}" 1

    [ "$fails" -eq 0 ] || { echo "$fails failed" >&2; exit 1; }
    touch "$out"
  '';
}
