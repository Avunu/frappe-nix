# Prebuilt programs in a node_modules that name a loader Nix does not have.
#
# Most native pieces of a Frappe frontend are static (esbuild) or are loaded into
# node (.node files), and run in the sandbox as they are. sass-embedded's compiler
# is a dynamically linked program: its interpreter is /lib64/ld-linux-x86-64.so.2,
# so spawning it is ENOENT there, and on a NixOS host without nix-ld. Frappe's
# develop (v17) compiles its stylesheets with it. It needs glibc alone, so the
# interpreter is all there is to change; the version stays the lock's.
{ pkgs }:

let
  inherit (pkgs) lib;
  platform = pkgs.stdenv.hostPlatform;
  compiler = "sass-embedded-linux-${if platform.isAarch64 then "arm64" else "x64"}";
in
{
  # Whether a lock's text installs such a program here: node_modules without one
  # keep the derivation they had. Not lib.hasInfix: its ".*" recurses once per
  # character, and overflows the evaluator's stack on a lock the size of frappe's.
  needed = lockText: platform.isLinux && lib.length (builtins.split compiler lockText) > 1;

  # Every copy under $1, a nested node_modules' included.
  fix = pkgs.writeShellScript "frappe-nix-node-prebuilt" ''
    set -euo pipefail
    find "$1" -path '*/${compiler}/dart-sass/src/dart' -type f -print0 |
      while IFS= read -r -d "" program; do
        chmod u+w "$program"
        ${lib.getExe pkgs.patchelf} --set-interpreter ${pkgs.stdenv.cc.bintools.dynamicLinker} "$program"
        echo "frappe-nix: ''${program#"$1"/} runs with Nix's loader"
      done
  '';
}
