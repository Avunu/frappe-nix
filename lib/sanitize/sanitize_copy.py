"""`frappe-sanitize-copy`: `bench sanitize` for a server, where there is a database and no bench.

What makes development copies there (nixos-cluster-orchestration's modules/dev-data.nix)
starts a throwaway MariaDB on a clone of production's files and runs this beside it. Such a
copy was never neutralized, so this does that too, in the same transaction.

It therefore cannot tell a copy from production, and takes nothing for granted: it reads no
site's configuration, so the only database it reaches is the one it is given the socket of,
and it wants to be told --yes. What it prints ends up in a server's journal, so a failure is
told without the database's own words, which can quote a row.
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

# The interpreter is run with -I, which leaves this directory out.
sys.path.insert(0, str(Path(__file__).parent))

import frappe_sanitize as fs


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(
		prog="frappe-sanitize-copy",
		description="Neutralize a copy of a Frappe site's database and take the people out of it. "
		"It destroys data, in place, and cannot tell a copy from production.",
	)
	parser.add_argument("database", help="the database's name")
	parser.add_argument(
		"--apps", type=Path, required=True, help="the bench's apps/, for each app's sanitize.toml"
	)
	parser.add_argument("--socket", required=True, help="the MariaDB server's unix socket")
	parser.add_argument("--user", required=True, help="a user of that server who may change the database")
	parser.add_argument("--strict", action="store_true", help="refuse for a single word of a name too")
	parser.add_argument("--yes", action="store_true", help="it is a copy")
	args = parser.parse_args(argv)
	if not args.yes:
		parser.error("this destroys the database's data. Give --yes if it is a copy")
	try:
		conn = fs.open_database(unix_socket=args.socket, user=args.user, database=args.database)
		rules = fs.app_rules(conn.cursor(), args.apps)
		_plan, leaks = fs.sanitize(
			conn, rules, say=lambda m: print(m, flush=True), strict=args.strict, known_copy=True
		)
	except fs.SanitizeError as exc:
		print(f"frappe-sanitize-copy: {exc}", file=sys.stderr)
		return 1
	except Exception as exc:
		code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else "none"
		ours = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename in (__file__, fs.__file__)]
		where = f"{Path(ours[-1].filename).name}:{ours[-1].lineno}"
		print(f"frappe-sanitize-copy: {type(exc).__name__} (error {code}) at {where}", file=sys.stderr)
		return 1
	for leak in leaks:
		print(f"warning: kept, and has a word of somebody's name in it: {leak}")
	print(f"{args.database} is neutralized and sanitized")
	return 0


if __name__ == "__main__":
	sys.exit(main())
