# lib.sanitizeCopy { pkgs, package }: `frappe-sanitize-copy`, `bench sanitize` for a server that
# has a copy of a site's database and no bench (docs/development/sanitize.md, "On a server").
#
#   package   the site's built bench, whose interpreter has the MariaDB driver and whose apps
#             bring their sanitize.toml. Any bench will do, built by an older frappe-nix too:
#             the sanitizer and its own rules come from this one.
{ pkgs, package }:
pkgs.writeShellApplication {
  name = "frappe-sanitize-copy";
  text = ''
    exec ${package.passthru.pythonEnv}/bin/python -I ${./.}/sanitize_copy.py --apps ${package}/bench/apps "$@"
  '';
  meta.description = "Neutralize and sanitize a copy of a Frappe site's database, in place";
}
