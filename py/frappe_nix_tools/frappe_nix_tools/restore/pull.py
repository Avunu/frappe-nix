"""``bench pull``: a sanitized copy of production, by signing in.

The copies are made, sanitized and encrypted on the server and handed out by
nix-devops's dev-data service (its docs/proposals/dev-data.md). Its client signs
the developer in through the browser and downloads one, checked against its
SHA-256; from there on it is ``bench restore``'s own restore.
"""

import argparse
import os
import sys
from pathlib import Path

from frappe_nix_tools.restore.command import (
	Abort,
	execvp,
	fail,
	replace_site,
	require_devguard,
	require_site,
	run,
	say,
	seed_site,
)
from frappe_nix_tools.restore.config import ConfigError, RestoreConfig, load

PREFIX = "bench pull"

#: What `bench sanitize` makes of every password (lib/sanitize/frappe_sanitize.py).
DEV_PASSWORD = "admin"


def parser() -> argparse.ArgumentParser:
	p = argparse.ArgumentParser(
		prog=PREFIX,
		description="Sign in in the browser, download a sanitized copy of production and restore it "
		"into $FRAPPE_SITE, whose database it replaces. There is no key to have.",
	)
	p.add_argument("--list", action="store_true", help="show the copies there are and exit")
	p.add_argument(
		"--at",
		metavar="WHEN",
		help="an earlier copy: the newest of this date or time (2026-10-02, 2026-10-02T03:00)",
	)
	p.add_argument("--no-force", action="store_true", help="refuse if the site exists")
	p.add_argument("--no-migrate", action="store_true", help="skip `bench migrate` afterwards")
	p.add_argument(
		"--port",
		type=int,
		default=0,
		help="the loopback port the sign-in comes back to (default: any free one), for a forward over SSH",
	)
	return p


def pull(args: argparse.Namespace, cfg: RestoreConfig) -> int:
	root = os.environ.get("FRAPPE_BENCH_ROOT")
	if not root:
		fail(f"{PREFIX}: FRAPPE_BENCH_ROOT is not set; run this from the dev shell.")
	os.chdir(root)
	os.environ["_FRAPPE_BENCH_RAW"] = "1"
	source = cfg.dev_data
	if source.url is None:
		fail(
			f"{PREFIX}: this bench names no dev-data service.",
			"",
			'  frappe-nix.devData.url = "https://dev-data.example.com";',
		)
	client = [source.command, "list" if args.list else "fetch", source.url, source.project]
	client += ["--port", str(args.port)]
	if args.list:
		execvp(client)

	# All that can be refused is, before anybody signs in and a copy is made.
	require_devguard(cfg, PREFIX)
	site = os.environ.get("FRAPPE_SITE", "")
	require_site(site, PREFIX)
	if args.no_force and (Path("sites") / site / "site_config.json").is_file():
		fail(f"{PREFIX}: {site} exists, and --no-force refuses to replace it.")

	cache = Path(os.environ.get("DEVENV_STATE", ".devenv/state")) / "frappe-nix" / "restore"
	client += ["--dest", str(cache)]
	if args.at:
		client += ["--at", args.at]
	dump = Path(run(client, capture=True).strip())
	if not dump.name.endswith((".sql.gz", ".sql")):
		fail(
			f"{PREFIX}: {dump.name} is not a Frappe database, so {source.project} is another kind of project.",
			"Nothing was changed. Is frappe-nix.devData.project right?",
		)
	seed_site(site)
	replace_site(
		site,
		str(dump),
		dump.name,
		[] if args.no_force else ["--force"],
		# It was where it was made. Again here costs little, and holds
		# whatever the service sent.
		neutralized=True,
		migrate=cfg.migrate and not args.no_migrate,
	)
	say(f"   Sign in as Administrator, or any user, with the password {DEV_PASSWORD!r}.")
	return 0


def main(argv: list[str]) -> int:
	args = parser().parse_args(argv)
	try:
		return pull(args, load().restore)
	except ConfigError as e:
		print(f"{PREFIX}: {e}", file=sys.stderr)
		return 2
	except Abort as e:
		for line in e.lines:
			print(line, file=sys.stderr)
		return e.status
