"""frappe-nix's sync steps (``Product.sync``): its flags, the tools phase B needs, and the
steps after the core's lock commands (spec §3.3 steps 8 to 11).

- ``--init-listing``, ``--frappe-version`` and ``--site`` after ``--only``, as frappe-nix
  has always listed them; ``frappe-init`` spells the last two ``--version`` and
  ``--default-site`` when sync hands over to it.
- Phase B needs ``uv`` and ``yarn``; the dev shell it re-enters for them evaluates the bench
  workspace, which needs ``nix/uv.lock``: relock first when there is none.
- After the locks: oxfmt over what sync wrote (the merged files; the whole ones are in its
  form already) and ``ruff format`` over ``<app>/__init__.py``; then the node-lock seeds of
  the apps the bench carries, and the bench relock (``.#relock``) when ``flake.lock``
  changed or there is no ``nix/uv.lock``.
- ``repo rollout``: the bench relock after ``nix flake update frappe-nix``, and, first, the
  move off a frozen ``release-<N>`` branch (``plugin/fleet.py``).
- ``--skip-lock`` is the core's: it skips phase A's Nix steps as well as the relock. A dry
  run that does not lock still says it would (frappe-nix's text, offline too).
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

from standards_core.commands import sync as core_sync
from standards_core.common.report import ConfigError
from standards_core.product import SyncHooks
from standards_core.scaffold import bootstrap as core_bootstrap
from standards_core.scaffold.bootstrap import Runner
from standards_core.scaffold.engine import Plan

from frappe_nix_tools.common import data_path
from frappe_nix_tools.plugin import fleet
from frappe_nix_tools.scaffold import engine

# frappe_nix_tools/data/node-locks/version-<major>/<key>: the seeds per app (bootstrap.NODE_LOCKS).
from frappe_nix_tools.scaffold.bootstrap import NODE_LOCKS


def add_arguments(parser: argparse.ArgumentParser, after: str) -> None:
	if after != "--only":
		return
	parser.add_argument(
		"--init-listing", action="store_true", help="--write: also seed marketplace/listing.toml"
	)
	parser.add_argument(
		"--frappe-version", metavar="version-<N>", help="the Frappe major when [tool.frappe-nix] is created"
	)
	parser.add_argument(
		"--site",
		metavar="NAME",
		help="the dev site when [tool.frappe-nix] is created and differs from <app-hyphen>.localhost",
	)


def options(args: argparse.Namespace) -> dict:
	"""``ctx.options``: ``init_listing`` (the listing seed's ``when``), and the two flags the
	created table and the version check read."""
	return {
		"init_listing": bool(getattr(args, "init_listing", False)),
		"frappe_version": getattr(args, "frappe_version", None),
		"site": getattr(args, "site", None),
	}


def passthrough(args: argparse.Namespace, init: bool) -> list[str]:
	"""``frappe-init`` 2.x refuses ``--frappe-version`` and ``--site``; it reads ``--version``
	and ``--default-site``."""
	out = []
	if getattr(args, "init_listing", False):
		out.append("--init-listing")
	if getattr(args, "frappe_version", None):
		out += ["--version" if init else "--frappe-version", args.frappe_version]
	if getattr(args, "site", None):
		out += ["--default-site" if init else "--site", args.site]
	return out


def before_reentry(runner: Runner) -> None:
	"""The dev shell evaluates the bench workspace, which needs ``nix/uv.lock`` first."""
	if not (runner.root / "nix" / "uv.lock").is_file():
		runner.run(["nix", "run", "--no-pure-eval", *core_bootstrap.nix_args(runner.product), ".#relock"])


def phase_a_after(plan: Plan, runner: Runner, args: argparse.Namespace, changed: bool) -> None:
	"""A dry run that does not lock (``--offline``, ``--skip-lock``) still names the lock
	step, as frappe-nix always has; under ``--skip-lock`` alone phase B renders against
	the rev that lock would take."""
	if not runner.dry_run or not core_sync._flake_step(plan, args):
		return
	if not (args.offline or args.skip_lock):
		return  # the core said it
	print(
		"would run: nix flake lock (when flake.lock is missing or stale, or frappe-nix is not locked from"
		" flake.nix's URL)"
	)
	if not args.offline:
		node = core_bootstrap.dry_run_lock(runner.product, plan.root, plan.ctx.engine.url)
		if node is not None:
			args.dry_run_lock = node


def post_write(plan: Plan, runner: Runner, touched: list[str]) -> list[str]:
	"""Formatting (§3.2): whole files are already in oxfmt's form; this settles the merged
	ones. Then ``ruff format`` over a written ``<app>/__init__.py``."""
	root = plan.root
	oxfmt = root / "node_modules" / ".bin" / "oxfmt"
	written = [p for p in touched if (root / p).is_file() and not p.endswith(".lock")]
	if written and oxfmt.exists() and engine._js_oxc(plan.ctx):
		# The installed binary itself, not through yarn: --offline runs no yarn (and may have none).
		runner.run([str(oxfmt), "--no-error-on-unmatched-pattern", *written], network=False)
	init_py = f"{plan.checkout.name}/__init__.py"
	if (
		init_py in touched
		and plan.ctx.modules.get("python-lint")
		and (root / plan.ctx.tools_dir / "uv.lock").is_file()
		and shutil.which("uv")
	):
		runner.run(["uv", "run", "--frozen", "--project", plan.ctx.tools_dir, "ruff", "format", init_py])
	return []


def seed_node_locks(root: Path, major: int, siblings: list[str], *, dry_run: bool) -> list[str]:
	"""Step 10: copy ``frappe_nix_tools/data/node-locks/version-<major>/<key>`` for each present
	app whose ``nix/node-locks/<key>`` has no ``yarn.lock`` yet. Returns the paths written."""
	written: list[str] = []
	if not siblings:
		# frappe's own lock comes with the siblings' (§7 N3: minimal on an app without
		# siblings writes nothing else); relock makes it otherwise.
		return written
	for app in ["frappe", *siblings]:
		for key in NODE_LOCKS.get(app, ()):
			dest = root / "nix" / "node-locks" / key
			# Every component, the seeds included, must be a real directory or file: a committed
			# (even dangling) link would have copyfile write outside the checkout. Exit 2.
			for name in ("yarn.lock", "source.json"):
				engine.inside(root, f"nix/node-locks/{key}/{name}")
			if os.path.lexists(dest / "yarn.lock"):
				continue
			try:
				src = data_path(f"node-locks/version-{major}/{key}")
			except ConfigError:
				continue
			for name in ("yarn.lock", "source.json"):
				rel = f"nix/node-locks/{key}/{name}"
				if not dry_run:
					dest.mkdir(parents=True, exist_ok=True)
					shutil.copyfile(src / name, dest / name)
				written.append(rel)
	return written


def phase_b_after(
	plan: Plan, runner: Runner, args: argparse.Namespace, lock_changed: bool, touched: list[str]
) -> list[str]:
	"""Steps 10 and 11: the node-lock seeds for the apps the bench carries, then the bench
	lock, which follows the flake inputs."""
	if core_sync._only(args):
		return []
	root = plan.root
	out = seed_node_locks(
		root, plan.ctx.frappe.major, [s.name for s in plan.ctx.siblings], dry_run=runner.dry_run
	)
	for path in out:
		print(f"frappe-nix sync: + {path} (seed)", file=sys.stderr)
	core_sync._stage(root, out, runner)  # before relock, which may fail
	if not args.skip_lock and (lock_changed or not (root / "nix/uv.lock").is_file()):
		runner.run(["nix", "run", "--no-pure-eval", *core_bootstrap.nix_args(runner.product), ".#relock"])
		# Relock stages what it writes (nix/uv.lock, nix/node-locks/); never the rest of nix/.
		out.append("nix/uv.lock")
	return out


# ``frappe-nix sync --help`` (Product.help): frappe-nix's own words for the command and the
# core flags it describes its own way.
DESCRIPTION = """``frappe-nix sync --write|--check``: the managed files of a Frappe app (spec §2, §3).

``frappe-init --sync`` and ``frappe-init --check`` run this (``frappe_init/app_mode.py``). It
works in the current directory, which must be an app: a git work tree whose
``pyproject.toml`` ``[project].name`` names a package holding ``hooks.py``.

Only an app that opted in is synced (S35): one whose ``pyproject.toml`` has a
``[tool.frappe-nix]`` table. ``--standards <profile>`` creates the table; without either,
both modes exit 2 with the opt-in hint and write nothing.

``--write`` runs both phases (S32): phase A writes ``flake.nix`` and ``.envrc`` and locks the
flake; phase B renders every other managed file, retracts what a module that turned off
left, deletes what is retired, and brings the locks up (``tools/uv.lock``, ``yarn.lock``,
node-lock seeds, relock). The README blocks are a managed file like the others (N5's
``handler: readme``). It stages what it wrote with ``git add`` and commits nothing; a file
that had changes of yours is written but left unstaged, and sync says so.

``--check`` computes the same plan in memory and runs nothing (no nix, uv or yarn), so it
works in a CI job without Nix. Exit codes: 0 clean, 1 drift, 2 invalid configuration that
sync can't fix, 3 environment (not an app, unreadable lock, version skew).
"""
HELP = {
	"sync": DESCRIPTION,
	"sync:summary": "render, write or check the frappe-nix managed files of the app in the current directory",
	"sync --check": "report drift and write nothing (frappe-init --check)",
	"sync --force": "--write: replace an unmanaged flake.nix or .envrc on first opt-in (review the diff first)",
	"sync --skip-lock": "--write: do not lock the flake or relock the bench (nix run .#relock)",
	"sync --offline": (
		"--write: run no nix, uv or yarn command (also FRAPPE_NIX_OFFLINE=1); the locks they make are reported"
	),
}


SYNC = SyncHooks(
	add_arguments=add_arguments,
	options=options,
	passthrough=passthrough,
	required_tools=("uv", "yarn"),
	before_reentry=before_reentry,
	phase_a_after=phase_a_after,
	post_write=post_write,
	phase_b_after=phase_b_after,
	rollout_steps=fleet.ROLLOUT_STEPS,
	rollout_prepare=fleet.rollout_prepare,
)
