"""``frappe-nix sync``, ``config`` and ``pin-path`` in a bench on the standards (spec §11).

A bench is two checkouts to the core: its root, and the in-tree app at ``apps/<app>``. ``sync``
at either plans both, against the bench's one ``flake.lock`` and org profile, and refuses or
writes them together. The flake is the bench's own file: sync never writes or locks it, and
says which inputs it lacks. The bench's app locks (``uv.lock``, ``node-locks/``, the submodules)
are ``bench update``'s, not sync's.
"""

import argparse
import dataclasses
import json
import os
import shutil
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path

import standards_core.cli
from standards_core.commands import Command
from standards_core.commands import config as core_config_command
from standards_core.commands import sync as core_sync
from standards_core.common import config as core_config
from standards_core.common import skew
from standards_core.common.report import CLEAN, DRIFT, INVALID, Finding, StandardsError, render, worst
from standards_core.scaffold import bootstrap as core_bootstrap
from standards_core.scaffold import context as core_context
from standards_core.scaffold import engine as core_engine
from standards_core.scaffold.engine import Item, Plan

from frappe_nix_tools import __version__
from frappe_nix_tools.common import benches, config, pins, pyproject, repo
from frappe_nix_tools.common.report import ConfigError, EnvError
from frappe_nix_tools.scaffold import engine

#: What an app repository has at its root and a bench has once, at its own.
MISPLACED = (
	".envrc",
	".git-blame-ignore-revs",
	".release-please-manifest.json",
	"committed.toml",
	"flake.lock",
	"flake.nix",
	"release-please-config.json",
)
#: Managed in an app repository, and a bench's own at its root.
OWN = (".envrc", ".github/workflows/nightly.yml", ".github/workflows/release.yml", "flake.nix")
MISPLACED_DIRS = (".github/", "nix/", "tools/")


# --- what the bench committed ----------------------------------------------------------------


def _committed(root: Path, sha: str, path: str) -> dict | None:
	try:
		return pyproject.parse(repo.git(root, "show", f"{sha}:{path}"), Path(path))
	except (ConfigError, EnvError):
		return None


def _state(bench: Path, app: str | None, sha: str, cache: dict) -> tuple[core_context.NS | None, bool]:
	"""``(state, last)``: what the bench's root (``app`` is ``None``) or in-tree app resolved to at
	``sha``, and whether nothing older counts: the bench had not opted in. An app folded into a
	bench had a table before that: the newest one is its last state."""
	bench_doc = _committed(bench, sha, "pyproject.toml") or {}
	on = (pyproject.tool_frappe_nix(bench_doc) or {}).get("kind") == benches.BENCH
	doc, root = bench_doc, bench
	if app is not None:
		doc = _committed(bench, sha, f"apps/{app}/pyproject.toml")
		if doc is None or pyproject.tool_frappe_nix(doc) is None:
			return None, doc is not None and not on
		root = bench if on else bench / "apps" / app
	elif not on:
		return None, True
	try:
		if app is not None and on:
			doc = benches.inherit(doc, bench, bench_doc)
		profile_doc, _ = engine._profile_at(root, sha, doc, None, cache)
		# Read as hosted on GitHub: what a GitHub-only module left counts wherever it is now.
		resolved = config.resolve_doc(doc, profile_doc=profile_doc, on_github=True)
	except ConfigError:
		return None, not on
	return core_context.ns({"modules": resolved.modules, "cfg": resolved.cfg}), not on


def set_history(plan: Plan) -> None:
	"""``ctx.previous`` and ``ctx.history`` (what sync may retract), from the bench's commits."""
	inside = plan.checkout.extra.get("app")
	bench = plan.root if inside is not None else plan.root.parent.parent
	app = None if inside is not None else plan.root.name
	history = core_context.History()
	history.noun = "bench"
	plan.ctx["previous"], plan.ctx["history"] = None, history
	paths = ["pyproject.toml", "flake.lock"]
	if app is not None:
		paths.append(f"apps/{app}/pyproject.toml")
	if directory := engine._in_repo_dir(plan.cfg.get("profile", "")):
		paths.append(directory)
	try:
		shas = repo.git(bench, "log", f"-n{engine.HISTORY_DEPTH}", "--format=%H", "--", *paths).split()
	except EnvError:
		return  # no commit yet
	cache: dict = {}
	try:
		plan.ctx["previous"], _ = _state(bench, app, "HEAD", cache)
	except EnvError:
		pass
	last = len(shas) >= engine.HISTORY_DEPTH
	for sha in shas:
		try:
			state, last = _state(bench, app, sha, cache)
		except EnvError as e:
			history.unknown = history.unknown or (
				f"retracting what a module that is off now left behind needs the org profile commit {sha[:12]}"
				f" locked, and it could not be read: {e}"
			)
			continue
		if state is not None and state not in history:
			history.append(state)
		if last:
			break
	if shas and not last:
		history.truncated = repo.git(bench, "rev-parse", "--is-shallow-repository").strip() == "true"


# --- what only a bench can get wrong -----------------------------------------------------------


def misplaced(tracked: list[str]) -> list[str]:
	"""The in-tree app's files that belong to a repository of its own: a workflow or a Dependabot
	file there never runs, and a second flake or lock pins nothing."""
	return [p for p in tracked if p in MISPLACED or p.startswith(MISPLACED_DIRS)]


def problems(root: Plan, app: Plan) -> list[Item]:
	"""The checks neither checkout has on its own. Every one is the user's to fix."""
	bench, prefix = root.root, f"apps/{app.root.name}/"
	planned = {i.path for i in app.items if i.code == DRIFT and i.wanted is None}
	out = [
		Item(
			f"{prefix}{p}",
			"bench",
			None,
			None,
			"belongs at the bench's root, not in its app: delete it (or move what you need to the root)",
			DRIFT,
		)
		for p in misplaced(app.checkout.tracked)
		if p not in planned and (app.root / p).exists()
	]
	specs = core_engine.flake_input_specs(engine.read(bench, "flake.nix") or "")
	needed = {"frappe-nix": "the frappe-nix this bench is built with"}
	if source := root.ctx.profile_input:
		needed["standards-profile"] = f'`standards-profile = {{ url = "{source}"; flake = false; }}`'
		have, want = specs.get("standards-profile"), core_engine.input_spec("url", source)
		if have is not None and have != want:
			out.append(
				Item(
					"flake.nix",
					"bench",
					None,
					None,
					f"standards-profile follows {have}, but [tool.frappe-nix].profile is {source}",
					DRIFT,
				)
			)
	out += [
		Item("flake.nix", "bench", None, None, f"has no {name} input: add {what} to `inputs`", DRIFT)
		for name, what in needed.items()
		if name not in specs
	]
	subs = benches.submodules(bench)
	out += [
		Item(
			f"{prefix}pyproject.toml",
			"bench",
			None,
			None,
			f"sibling {name} is no submodule of the bench (apps/{name})",
			DRIFT,
		)
		for name in ["frappe", *(s.name for s in app.ctx.siblings)]
		if name not in subs
	]
	return out


# --- sync ------------------------------------------------------------------------------------


def _split(only: list[str] | None, prefix: str) -> tuple[list[str] | None, list[str] | None]:
	"""``--only`` paths, relative to the bench, as the root's and the app's."""
	if only is None:
		return None, None
	return [p for p in only if not p.startswith(prefix)], [
		p.removeprefix(prefix) for p in only if p.startswith(prefix)
	]


def _locked_profile(product, bench: Path) -> Path | None:
	"""The bench's org profile, for the app, which has no ``flake.lock`` to find it by."""
	name = (benches._table(bench) or {}).get("profile", "minimal")
	if not isinstance(name, str) or core_config.is_builtin(name):
		return None
	return core_config.org_profile_dir(product, name, bench)[0]


def _plans(product, bench: Path, args: argparse.Namespace) -> list[Plan]:
	"""The root's plan and its app's. A checkout ``--only`` leaves nothing of has no items."""
	inside = benches.app_root(bench)
	profile = args.profile_dir or _locked_profile(product, bench)
	lock = core_engine.locked_engine(product, bench)
	out = []
	for root, only in zip(
		(bench, inside), _split(core_sync._only(args), f"apps/{inside.name}/"), strict=True
	):
		plan = core_engine.build(
			product,
			root,
			only=only,
			options=core_sync._options(product, args),
			profile_dir=args.profile_dir if root == bench else profile,
			standards=args.standards,
			engine_lock=lock,
			args=args,
		)
		if only == []:
			plan.items = []
		if root == bench:
			plan.items = [i for i in plan.items if i.path not in OWN]
		out.append(plan)
	return out


def _prefixed(plan: Plan, items: list[Item]) -> list[Finding]:
	"""``items`` as findings whose paths are the bench's."""
	at = "" if "app" in plan.checkout.extra else f"apps/{plan.root.name}/"
	found = [i.finding() for i in items]
	return [dataclasses.replace(f, path=at + f.path) for f in found]


def check(product, bench: Path, args: argparse.Namespace) -> int:
	if args.profile_dir is not None and os.environ.get("CI"):
		raise EnvError("--profile-path is for profile authors: --check in CI reads the locked profile")
	root, app = _plans(product, bench, args)
	for plan in (root, app):
		core_sync._notices(product, plan, args.format)
	extra = []
	if not core_sync._only(args):
		extra = [
			*core_engine.lock_problems(root),
			*core_engine.untracked_lock_problems(root),
			*problems(root, app),
		]
	extra += skew.problems(product, root, args.expect_rev)
	code = worst(CLEAN, *(i.code for i in [*root.problems, *app.problems, *extra]))
	findings = [
		*_prefixed(root, root.problems),
		*_prefixed(app, app.problems),
		*(i.finding() for i in extra),
	]
	sys.stdout.write(core_sync._report(product, findings, args.format, code, root))
	return code


def _same_engine(runner: core_bootstrap.Runner) -> None:
	"""The files say which frappe-nix wrote them, so the one ``flake.lock`` pins writes them. An
	app's sync hands over to that one; a bench's dev shell has it."""
	if core_engine.allow_skew(runner.product):
		return
	pinned = core_bootstrap.locked_engine_version(runner)
	if pinned is not None and pinned.strip() != __version__:
		raise EnvError(
			f"flake.lock pins frappe-nix {pinned.strip()}; this is {__version__}: run it in the bench's dev"
			" shell (nix develop), or lock this one first (nix flake update frappe-nix)"
		)


def write(product, bench: Path, args: argparse.Namespace) -> int:
	only = core_sync._only(args)
	plans = _plans(product, bench, args)
	runners = []
	for plan in plans:
		runner = core_bootstrap.Runner(plan.root, product, dry_run=args.dry_run, offline=args.offline)
		out = repo.git(plan.root, "diff", "--name-only", "--relative", "-z")
		runner.unstaged = {p for p in out.split("\0") if p}
		runners.append(runner)
	_same_engine(runners[0])
	if not (args.offline or args.dry_run) and shutil.which("uv") is None:
		raise EnvError("uv is not on PATH: run it in the bench's dev shell (nix develop)")
	code = worst(CLEAN, *(core_sync._invalid(product, p.items) for p in plans))
	if code:
		return code  # neither checkout is written
	for plan, runner in zip(plans, runners, strict=True):
		core_sync._notices(product, plan)
		if "app" not in plan.checkout.extra:
			print(f"frappe-nix sync: in apps/{plan.root.name}:", file=sys.stderr)
		touched = core_sync._apply(product, plan.root, plan.items, runner)
		core_sync._stage(plan.root, touched, runner)
		touched += core_sync.lock_steps(product, plan, runner, touched)
		touched += product.sync.post_write(plan, runner, list(touched))
		left = [] if runner.dry_run or only else core_engine.untracked_locks(product, plan.root)
		core_sync._stage(plan.root, [p for p in touched if (plan.root / p).exists()] + left, runner)
		core_sync._report_unstaged(product, runner)
	if args.dry_run:
		return CLEAN
	root, app = _plans(product, bench, args)
	left = [*_prefixed(root, root.problems), *_prefixed(app, app.problems)]
	codes = [i.code for i in [*root.problems, *app.problems] if not (args.offline and i.command)]
	if not only:
		extra = [*core_engine.lock_problems(root), *problems(root, app)]
		left += [i.finding() for i in extra]
		codes += [i.code for i in extra]
	for found in left:
		print(f"frappe-nix sync: {found.path}: {found.problem}", file=sys.stderr)
	return worst(CLEAN, *codes)


def sync(args: argparse.Namespace, bench: Path) -> int:
	product = args.product
	args.profile_dir = core_sync._profile_dir(product, args)
	if not args.check:
		args.offline = args.offline or os.environ.get("FRAPPE_NIX_OFFLINE") == "1"
		return write(product, bench, args)
	try:
		return check(product, bench, args)
	except StandardsError as e:
		if args.format == "text":
			raise
		# CI's annotations always get a document.
		core_sync._stderr([f"frappe-nix sync: {e}"], args.format)
		found = [Finding("pyproject.toml" if e.code == INVALID else ".", "", str(e))]
		info = {"rev": core_engine.locked_rev(product, bench) or "", "version": __version__}
		sys.stdout.write(render(found, args.format, e.code, info, product=product))
		return e.code


# --- config, pin-path ------------------------------------------------------------------------


def show_config(args: argparse.Namespace, root: Path) -> int:
	"""``frappe-nix config`` for the in-tree app at ``root``: the core reads one file, and this
	app's table is the bench's and its own."""
	resolved = config.resolve(
		root / "pyproject.toml",
		lock_path=Path(args.lock) if args.lock else None,
		profile_dir=Path(args.profile_path) if args.profile_path else None,
	)
	if args.github_output:
		if args.github_output != "modules":
			raise ConfigError(f"--github-output takes `modules`, not {args.github_output!r}")
		if not (out := os.environ.get("GITHUB_OUTPUT")):
			raise EnvError("--github-output needs $GITHUB_OUTPUT")
		with open(out, "a") as f:
			f.writelines(f"{m}={'true' if on else 'false'}\n" for m, on in resolved.modules.items())
		return CLEAN
	if not args.key:
		raise ConfigError("give a key, or --github-output modules")
	value = resolved.get(args.key)
	for line in [json.dumps(value, sort_keys=True)] if args.json else core_config_command.lines(value):
		print(line)
	return CLEAN


def show_pin(name: str, bench: Path) -> int:
	"""``frappe-nix pin-path <app>``: the submodule's own directory, checked out if it is empty;
	any other name is an input of the bench's ``flake.lock``."""
	if name in benches.submodules(bench):
		print(benches.checkout_submodule(bench, name))
	else:
		print(pins.pin_path(name, bench / "flake.lock"))
	return CLEAN


def main(product, argv: Sequence[str], extra_commands: Sequence[Command]) -> int | None:
	"""Run ``argv`` when a bench on the standards answers it its own way, else ``None``."""
	if not argv or argv[0] not in ("sync", "config", "pin-path"):
		return None
	bench = benches.at(Path.cwd())
	args = None
	if argv[0] == "config" and "--pyproject" in " ".join(argv):
		args = standards_core.cli.build_parser(product, extra_commands).parse_args(list(argv))
		given = Path(args.pyproject).resolve()
		bench = benches.owner(given.parent)
		here = given.parent
	elif bench is not None:
		here = Path.cwd().resolve()
	if bench is None:
		return None
	try:
		if argv[0] == "config" and not here.is_relative_to(benches.app_root(bench)):
			return None  # the bench's root is a checkout the core reads as it is
		args = args or standards_core.cli.build_parser(product, extra_commands).parse_args(list(argv))
		args.product = product
		if argv[0] == "sync":
			return sync(args, bench)
		if argv[0] == "config":
			return show_config(args, benches.app_root(bench))
		return show_pin(args.input, bench)
	except StandardsError as e:
		print(f"frappe-nix {argv[0]}: {e}", file=sys.stderr)
		return e.code
	except Exception as e:
		if os.environ.get("FRAPPE_NIX_DEBUG"):
			traceback.print_exc()
		print(f"frappe-nix {argv[0]}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
		return EnvError.code
