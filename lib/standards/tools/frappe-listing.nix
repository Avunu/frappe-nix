# `frappe-listing` = `frappe-nix listing` (docs/app-standards/spec.md §2.19): the listing file's
# README blocks. A wrapper around frappe-nix-tools' bin/frappe-nix, like tools/frappe-nix.nix,
# with git appended to PATH (so the app's own copy wins), which the block rendering uses.
{
  pkgs,
  lib,
  frappeNixTools,
  ...
}:
pkgs.runCommand "frappe-listing-${frappeNixTools.version}"
  {
    inherit (frappeNixTools) version;
    nativeBuildInputs = [ pkgs.makeWrapper ];
    meta = {
      description = "The README blocks of a Frappe app's listing file";
      mainProgram = "frappe-listing";
    };
  }
  ''
    makeWrapper ${lib.getExe frappeNixTools} "$out/bin/frappe-listing" \
      --add-flags listing \
      --suffix PATH : ${
        lib.makeBinPath [
          pkgs.git
        ]
      }
  ''
