# `bench sanitize`: take the people out of a restored copy of a production site
# (docs/development/sanitize.md). It runs on the bench's interpreter for its
# MariaDB driver, and imports no Frappe.
{ pythonBin, ... }:
{
  bench-sanitize = {
    exec = ''
      cd "$FRAPPE_BENCH_ROOT" || exit 1
      exec ${pythonBin} -I ${../sanitize}/frappe_sanitize.py "$@"
    '';
    description = "Take the people out of a restored copy of a production site, so it can be handed on. Destroys data, in place.";
  };
}
