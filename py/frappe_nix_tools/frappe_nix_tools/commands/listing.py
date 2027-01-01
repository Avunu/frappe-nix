"""``frappe-nix listing`` (``frappe-listing``): the README blocks (spec §2.19).

  frappe-listing readme   --write | --check

``readme`` renders or checks the README blocks, as ``frappe-init --sync`` and ``--check`` do.
The listing file (``marketplace/listing.toml``) supplies the tagline and the blocks' text.

Module ``listing`` (``readme`` for ``readme``): with it off, the subcommand prints a notice
and exits 0. ``readme``'s exit codes are sync's (0, 1 drift, 2 a missing marker).
"""

import argparse
import sys
from pathlib import Path

from frappe_nix_tools.common import repo
from frappe_nix_tools.common.report import CLEAN, DRIFT, INVALID, ConfigError, worst
from frappe_nix_tools.listing import target


def _profile(args: argparse.Namespace) -> Path | None:
	return Path(args.profile_path).resolve() if getattr(args, "profile_path", None) else None


def _target(args: argparse.Namespace, module: str = "listing") -> target.Target | None:
	# The app is the current directory (a git work tree), as for sync and compat.
	root = Path.cwd()
	repo.toplevel(root)
	t = target.load(root, _profile(args))
	if not t.modules.get(module):
		print(
			f"frappe-listing: notice: the {module} module is off for this app; nothing to do", file=sys.stderr
		)
		return None
	return t


def run_readme(args: argparse.Namespace) -> int:
	t = _target(args, "readme")
	if t is None:
		return CLEAN
	from standards_core.scaffold import engine

	from frappe_nix_tools.product import PRODUCT

	plan = engine.build(
		PRODUCT,
		t.root,
		only=["README.md"],
		options={"force": False, **PRODUCT.sync.options(argparse.Namespace())},
		profile_dir=_profile(args),
		phases=("b",),
	)
	items = [i for i in plan.items if i.path == "README.md"]
	if not items:
		print(
			"frappe-listing: notice: README.md has no blocks to render (the app has no marketplace/listing.toml)",
			file=sys.stderr,
		)
		return CLEAN
	code = worst(*(i.code for i in items))
	if code >= INVALID:
		for i in items:
			if i.code >= INVALID:
				print(f"frappe-listing readme: {i.problem}", file=sys.stderr)
		return code
	item = items[0]
	if args.check:
		if item.code == DRIFT:
			sys.stdout.write(item.diff())
			print(
				"frappe-listing readme: README.md's blocks differ from what renders: run frappe-listing readme --write"
			)
		return item.code
	if item.code == DRIFT and item.wanted is not None:
		(t.root / "README.md").write_text(item.wanted)
		print("frappe-listing readme: wrote README.md's blocks")
	return CLEAN


def register(subparsers: argparse._SubParsersAction) -> None:
	p = subparsers.add_parser(
		"listing",
		help="the listing file's README blocks (frappe-listing readme)",
		description=__doc__,
		formatter_class=argparse.RawDescriptionHelpFormatter,
	)
	sub = p.add_subparsers(dest="listing_command", metavar="<subcommand>", required=True)

	q = sub.add_parser("readme", help="render (--write) or check (--check) the README blocks")
	mode = q.add_mutually_exclusive_group(required=True)
	mode.add_argument("--write", action="store_true")
	mode.add_argument("--check", action="store_true")
	q.add_argument("--profile-path", help="read the org profile from this directory (profile authors)")
	q.set_defaults(func=run_readme)
