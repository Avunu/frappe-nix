"""Reconcile a bench's app registration — the one implementation of the
contract between `apps/`, `pyproject.toml` and `sites/apps.{txt,json}`.

Every subcommand is idempotent and format-preserving (tomlkit), so it is safe
to run against a bench that is already correct: `frappe-init` uses it for both
scaffolding and migration, `bench-get-app` / `bench-new-app` / `bench-update` /
`bench-remove-app` use it at runtime, and lib/bench.nix runs `sync-registry`
when it assembles the bench package.
"""

import argparse
import ast
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import tomlkit

# The first line of frappe-nix's managed build-dependency block (lib/build-deps.nix).
BUILD_DEPS_BEGIN = "# >>> frappe-nix: sdist build deps (managed) >>>"

# Distribution-name normalization (PEP 503), so a `[tool.uv.sources]` key
# written here matches what uv resolves the workspace member to.
_NORMALIZE = re.compile(r"[-_.]+")


def normalize(name):
	return _NORMALIZE.sub("-", name).lower()


def load(path):
	return tomlkit.parse(Path(path).read_text())


def save(doc, path):
	Path(path).write_text(tomlkit.dumps(doc))


def table_at(doc, *keys):
	"""Get-or-create a nested table, e.g. table_at(doc, "tool", "uv", "sources")."""
	node = doc
	for key in keys:
		if key not in node:
			node[key] = tomlkit.table()
		node = node[key]
	return node


def app_dist_name(app_dir):
	"""The app's own [project].name, which is what uv resolves it to.

	Falls back to the directory name for apps that predate PEP 621 — those are
	excluded from the workspace anyway, but the caller may still ask.
	"""
	pyproject = Path(app_dir) / "pyproject.toml"
	if pyproject.is_file():
		try:
			name = tomlkit.parse(pyproject.read_text())["project"]["name"]
			if name:
				return str(name)
		except Exception:
			pass
	return Path(app_dir).name


# ── subcommands ───────────────────────────────────────────────────────────


def cmd_dist_name(args):
	"""Print an app directory's [project].name.

	Shell has no TOML parser, and `frappe-init --app` needs this to tell a Frappe
	app repository from any other directory: an app is a pyproject.toml whose
	[project].name matches a sibling package holding hooks.py.
	"""
	print(app_dist_name(Path(args.app_dir)))
	return 0


# The bench root's dev group, as templates/bench/pyproject.toml ships it, for a
# root that has none. tests/root-sync.sh keeps the two in step.
DEV_GROUP = [
	"coverage>=7.10",
	"pre-commit>=4.5.1",
	"pydantic>=2.12.5",
	"pytest>=9.0.2",
	"responses",
	"ruff>=0.15.0",
	"semgrep",
	"unittest-xml-reporting>=3.2",
]

# Dev tools an app that opted in to the app standards pins itself, in its
# tracked tools/pyproject.toml, by the name it pins each by (docs/app-standards/
# spec.md S1): a second, older copy in the bench env is one more version for an
# editor or a hook to pick up. Dropped from that app's generated root only, one
# by one, and only when tools/pyproject.toml lists the replacement; every other
# root (an app that has not opted in, every bench-mode root) keeps all three.
APP_PINNED = {"ruff": "ruff", "pre-commit": "prek", "semgrep": "semgrep"}


def requirement_name(requirement):
	"""The normalized distribution name of a PEP 508 requirement string."""
	return normalize(re.split(r"[<>=!~\[ ;@]", str(requirement).strip(), maxsplit=1)[0])


# The oldest frappe-bench a frappe-nix bench runs, as the template requires it.
# A root that names frappe-bench with no lower bound is given this one: without
# it, when frappe-bench's own pins conflict with an app's (a GitPython or a
# setuptools pin, say), uv does not fail but settles on the newest release that
# pins nothing, frappe-bench 4.1.2 from 2017, whose `bench` dies at import.
FRAPPE_BENCH_FLOOR = "5.29.0"

# The PEP 440 operators that bound a version from below.
_LOWER_BOUND = re.compile(r"^(===|==|~=|>=|>)")


def with_floor(requirement, floor):
	"""``requirement`` with ``>=floor`` added when it has no lower bound, else None.

	A bare name and an upper bound alone (``<6``, ``!=5.30``) get the floor; a
	lower bound of any height is the root's own choice and stays, and so does a
	direct reference (``name @ url``), which names its source and not a version.
	Extras and an environment marker are kept.
	"""
	text = str(requirement).strip()
	head, semicolon, marker = text.partition(";")
	if "@" in head:
		return None
	match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$", head)
	if match is None:
		return None
	name, extras, specifier = match.groups()
	clauses = [c.strip() for c in specifier.strip().strip("()").split(",") if c.strip()]
	if any(_LOWER_BOUND.match(c) for c in clauses):
		return None
	floored = f"{name}{extras or ''}{','.join([f'>={floor}', *clauses])}"
	return f"{floored}; {marker.strip()}" if semicolon else floored


def app_tools(path):
	"""The normalized names an app's tools/pyproject.toml lists, or an empty set when there is none.

	Its [project].dependencies (spec §2.15), plus any dependency group, so a
	tool pinned either way counts.
	"""
	try:
		doc = tomlkit.parse(Path(path).read_text())
	except FileNotFoundError:
		return set()
	reqs = list(doc.get("project", {}).get("dependencies", []))
	for group in doc.get("dependency-groups", {}).values():
		reqs += [r for r in group if isinstance(r, str)]
	return {requirement_name(r) for r in reqs if isinstance(r, str)}


# What frappe-test runs an app's tests under (spec S17), added to every root by
# the template. An app-mode app that has not opted in must see no change from
# frappe-nix main (spec S35), and main's root dev group had neither: so such a
# root keeps each one only where its committed nix/uv.lock's own root already
# lists it in its dev group (lib/app-workspace.nix passes --test-tools-lock, or
# --test-tools-unlocked with no lock yet, for an app that has not opted in, and
# only then). Whether a package of that name is locked anywhere does not count:
# a version-16 lock always has both through frappe's `test` extra, and keeping
# them on that ground makes main's lock stale and the next relock rewrite it.
TEST_TOOLS = ("coverage", "unittest-xml-reporting")


def locked_root_dev(path, group="dev"):
	"""The normalized names a uv.lock's workspace root lists in a dependency group, dev by default.

	The root is the lock's `source = { virtual = "." }` package; what it lists
	is [package.metadata.requires-dev].<group> (what the root's pyproject.toml
	asked for), not [package.dev-dependencies] (which carries markers and
	extras per entry, and is what that resolves to). An empty set when the lock
	has no such package, None when there is no lock at all.
	"""
	try:
		text = Path(path).read_text()
	except FileNotFoundError:
		return None
	for package in tomllib.loads(text).get("package", []):
		if package.get("source", {}).get("virtual") != ".":
			continue
		requires_dev = package.get("metadata", {}).get("requires-dev", {})
		return {normalize(r["name"]) for r in requires_dev.get(group, []) if "name" in r}
	return set()


def drop_unlocked_test_tools(dev, locked, group="dev", names=TEST_TOOLS):
	"""Remove from ``dev``, in place, each entry named in ``names`` that ``locked`` (a set of names) lacks.

	``names`` None means every entry: the BENCH_DEV group is frappe-nix's
	addition as a whole. Returns the change lines ensure-root prints.
	"""
	gone = [
		i
		for i, item in enumerate(dev)
		if isinstance(item, str)
		and (names is None or requirement_name(item) in names)
		and requirement_name(item) not in locked
	]
	changed = [
		f"[dependency-groups].{group} -= {dev[i]} (not in the {group} group of the app's uv.lock)"
		for i in gone
	]
	for i in reversed(gone):
		del dev[i]
	return changed


def drop_app_pinned(dev, tools, group="dev"):
	"""Remove from ``dev``, in place, each APP_PINNED tool whose replacement ``tools`` lists.

	Returns the change lines ensure-root prints. Nothing else in the group moves.
	"""
	drop = {normalize(name) for name, pinned in APP_PINNED.items() if normalize(pinned) in tools}
	gone = [i for i, item in enumerate(dev) if isinstance(item, str) and requirement_name(item) in drop]
	changed = [
		f"[dependency-groups].{group} -= {dev[i]} (pinned by the app's tools/pyproject.toml)" for i in gone
	]
	for i in reversed(gone):
		del dev[i]
	return changed


# What `bench setup requirements --dev` installs, as a dependency group of the
# root: each registered app's [tool.bench.dev-dependencies], a table of
# `name = "specifier"` (frappe lists freezegun, Faker, hypothesis and the rest
# there, and erpnext's tests import freezegun). bench pip-installs them into its
# env, outside any lock; here they have to be in uv.lock to be in the dev env,
# so they are a group the root declares and uv resolves with the rest. Their
# own group, not [dependency-groups].dev: it is derived, and rewritten from the
# members whenever they change (ensure-root, add-app, remove-app, sync-apps), so
# an app's removal takes its entries with it and a bench's own dev group is
# never touched. lib/python.nix puts every root group in the dev env and none
# in the production one.
BENCH_DEV = "bench-dev"


# A [tool.bench.dev-dependencies] key: a distribution name (PEP 508), with
# extras or without (cloud_storage lists "moto[s3]"). Anything else — a direct
# URL, a name lib/python.nix's name match cannot read — is skipped.
_BENCH_DEV_KEY = re.compile(r"([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?:\[([^\]]*)\])?")
_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
# Its value's version part: PEP 440 clauses, comma-separated.
_CLAUSE = r"(?:~=|===|==|!=|<=|>=|<|>)\s*[A-Za-z0-9][A-Za-z0-9.*+!_-]*"
_SPECIFIER = re.compile(rf"{_CLAUSE}(?:\s*,\s*{_CLAUSE})*")


def bench_dev_entry(key, value):
	"""One [tool.bench.dev-dependencies] entry as ``(name, extras, specifier, marker)``, or None.

	bench's own rule (bench/utils/bench.py, _generate_dev_deps_pattern) is
	`op = "==" if "=" not in version else ""`: a bare version is an exact pin,
	anything else a specifier as written, an environment marker after a `;`
	included. Read here as "a version part that starts with no operator",
	which agrees on every value bench can install and also takes "<2"; an
	empty one or "*" is no constraint. The name and extras come back
	normalized, the marker as written. None for an entry that is not a name
	(extras allowed) and a string of specifiers: no requirement to write.
	"""
	key = _BENCH_DEV_KEY.fullmatch(str(key).strip())
	if key is None or not isinstance(value, str):
		return None
	extras = [e.strip() for e in (key[2] or "").split(",") if e.strip()]
	if not all(_NAME.fullmatch(e) for e in extras):
		return None
	spec, _, marker = value.partition(";")
	spec = spec.strip()
	if spec in ("", "*"):
		spec = ""
	elif spec[0] not in "<>=!~":
		spec = f"=={spec}"
	if spec and not _SPECIFIER.fullmatch(spec):
		return None
	return normalize(key[1]), frozenset(normalize(e) for e in extras), spec, marker.strip()


def warn(msg):
	print(f"  ⚠  {msg}", file=sys.stderr)


# A requirement that is one exact version: "pyperf==2.10.0", with no marker.
_EXACT_PIN = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(==\s*[A-Za-z0-9.!+_-]+)\s*")


def extra_pins(project):
	"""The packages an app's extras pin to one exact version, as ``{name: "==version"}``."""
	extras = project.get("optional-dependencies", {}) if isinstance(project, dict) else {}
	if not isinstance(extras, dict):
		return {}
	pins = {}
	for requirements in extras.values():
		for requirement in requirements if isinstance(requirements, list) else []:
			if pin := _EXACT_PIN.fullmatch(str(requirement)):
				pins.setdefault(normalize(pin[1]), pin[2].replace(" ", ""))
	return pins


def app_bench_dev(app_dir):
	"""The entries of an app's [tool.bench.dev-dependencies], each as bench_dev_entry gives it.

	Empty for an app with no such table, the way bench skips it; an entry
	bench_dev_entry cannot read is skipped with a warning. Where the app's own
	extras pin another exact version of a package this table pins, the extra's
	is taken: uv locks every extra of a workspace member, so no lock could hold
	both (frappe's develop pins pyperf 2.10.0 in its dev extra and 2.8.1 here,
	which bench never notices, since it installs only one). None when the app
	has no readable pyproject.toml: a workspace member always has one, so
	what that app wants is unknown (most often, a submodule not checked out).
	"""
	pyproject = Path(app_dir) / "pyproject.toml"
	try:
		project = tomllib.loads(pyproject.read_text())
		table = project.get("tool", {}).get("bench", {})
	except (OSError, ValueError):
		return None
	deps = table.get("dev-dependencies", {}) if isinstance(table, dict) else {}
	if not isinstance(deps, dict):
		return []
	pins = extra_pins(project.get("project", {}))
	out = []
	for key, value in deps.items():
		entry = bench_dev_entry(key, value)
		if entry is None:
			warn(
				f"apps/{Path(app_dir).name}: [tool.bench.dev-dependencies] {key!r} = {value!r}"
				" is not a name and a version specifier — skipped"
			)
			continue
		name, extras, spec, marker = entry
		if name in pins and _EXACT_PIN.fullmatch(name + spec):
			entry = (name, extras, pins[name], marker)
		out.append(entry)
	return out


def member_dirs(doc):
	"""Directory names of the explicit `apps/<x>` workspace members, in order.

	Only two-segment `apps/<x>` entries count. A glob is ignored with a warning:
	frappe-nix writes explicit entries, and lib/bench.nix mirrors this rule
	without a glob matcher, so accepting one here would let the two disagree.
	"""
	members = doc.get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
	out = []
	for member in members:
		member = str(member).strip("/")
		parts = member.split("/")
		if any(c in member for c in "*?["):
			warn(f"workspace member {member!r} is a glob — register apps explicitly")
			continue
		if len(parts) != 2 or parts[0] != "apps":
			continue
		if parts[1] not in out:
			out.append(parts[1])
	return out


def bench_dev_group(doc, root):
	"""The BENCH_DEV group for the root ``doc`` at ``root``: sorted requirement strings.

	Over the workspace members in order, one entry per package and marker.
	Two apps naming the same package are both held to theirs (the specifiers
	joined, which uv reads as both, and the extras united), where bench would
	simply install twice; under different markers they stay two entries. A
	package [dependency-groups].dev already names is left to that pin
	(coverage, unittest-xml-reporting and responses, which frappe lists too),
	which is also how a bench settles two apps' pins that conflict. None, with
	a warning, when a member is not on disk or has no readable pyproject.toml:
	the group is then left as it is rather than rewritten without that app's
	entries.
	"""
	dev = {requirement_name(r) for r in doc.get("dependency-groups", {}).get("dev", []) if isinstance(r, str)}
	merged = {}
	for app in member_dirs(doc):
		app_dir = Path(root) / "apps" / app
		deps = app_bench_dev(app_dir) if app_dir.is_dir() else None
		if deps is None:
			why = (
				"is not on disk"
				if not app_dir.is_dir()
				else "has no readable pyproject.toml (a submodule not checked out?)"
			)
			warn(f"workspace member apps/{app} {why}: [dependency-groups].{BENCH_DEV} left as it was")
			return None
		for name, extras, spec, marker in deps:
			if name in dev:
				continue
			have_extras, specs = merged.setdefault((name, marker), (set(), []))
			have_extras |= extras
			if spec and spec not in specs:
				specs.append(spec)
	out = []
	for (name, marker), (extras, specs) in sorted(merged.items()):
		extra = f"[{','.join(sorted(extras))}]" if extras else ""
		out.append(name + extra + ",".join(specs) + (f"; {marker}" if marker else ""))
	return out


def sync_bench_dev(doc, root):
	"""Rewrite ``doc``'s BENCH_DEV group, in place, from its members; returns the change lines.

	Written only when the entries differ, so a run that changes nothing
	leaves the file's bytes alone; dropped, table and all, when no member
	declares anything, so a root without it renders exactly as before.
	"""
	want = bench_dev_group(doc, root)
	if want is None:
		return []
	groups = doc.get("dependency-groups")
	have = [str(r) for r in groups.get(BENCH_DEV, [])] if groups is not None else []
	if have == want:
		return []
	if not want:
		del groups[BENCH_DEV]
		return [f"[dependency-groups].{BENCH_DEV} -= all (no member declares [tool.bench.dev-dependencies])"]
	entries = tomlkit.array()
	entries.extend(want)
	table_at(doc, "dependency-groups")[BENCH_DEV] = entries.multiline(True)
	return [f"[dependency-groups].{BENCH_DEV} = {', '.join(want)} (the apps' [tool.bench.dev-dependencies])"]


def cmd_ensure_root(args):
	"""Fill in the root-level keys the Nix side reads directly.

	lib/python.nix does `fromTOML` on this file and indexes [project].name and
	[dependency-groups]; lib/bench.nix and uv2nix need [tool.uv.workspace]. A
	pyproject.toml that predates frappe-nix (a user's own project file) is
	reconciled rather than overwritten, so only absent keys are filled. The one
	value already there that it changes is a frappe-bench requirement with no
	lower bound, which gets FRAPPE_BENCH_FLOOR (with_floor).

	Three callers. `frappe-init` passes every value, since the file may be a
	user's own with none of them. The dev shell's root sync (lib/root-sync.nix)
	passes none: a frappe-nix bench already has them, and what it is after is
	the part below that keeps up with frappe-nix itself — the required
	dependencies, what the template ships for them, and the BENCH_DEV group
	in step with the apps (a change there re-locks, as any other does). Hence --name and
	--requires-python are only required when the key they would fill is
	absent, and the file is written only when something changed, so a run that
	changes nothing leaves the mtime (and git) alone. lib/app-workspace.nix
	passes only --app-tools, for the generated root of an app that opted in to
	the app standards (drop_app_pinned), or only --test-tools-lock (or
	--test-tools-unlocked), for the generated root of one that has not
	(drop_unlocked_test_tools), after its sync-apps, so that each rule sees the
	BENCH_DEV group the members give.
	"""
	original = Path(args.pyproject).read_text()
	doc = tomlkit.parse(original)
	changed = []

	project = table_at(doc, "project")
	if "name" not in project:
		if not args.name:
			print(f"error: {args.pyproject} has no [project].name; pass --name", file=sys.stderr)
			return 1
		project["name"] = args.name
		changed.append("[project].name")
	if "version" not in project:
		project["version"] = "0.1.0"
		changed.append("[project].version")
	if "requires-python" not in project:
		if not args.requires_python:
			print(
				f"error: {args.pyproject} has no [project].requires-python; pass --requires-python",
				file=sys.stderr,
			)
			return 1
		project["requires-python"] = args.requires_python
		changed.append("[project].requires-python")
	elif args.requires_python and str(project["requires-python"]) != args.requires_python:
		print(
			f"  note: [project].requires-python is {project['requires-python']!s}, "
			f"the {args.preset} preset expects {args.requires_python}",
			file=sys.stderr,
		)

	deps = project.setdefault("dependencies", tomlkit.array())
	have = {normalize(re.split(r"[<>=!~\[ ]", str(d))[0]) for d in deps}
	# frappe-runtime is unconditional, like frappe-bench: frappe-nix.runtime is on
	# by default, and a bench that turns it off merely carries an unused package.
	# Reconciling it here rather than asking for a hand edit is what lets an
	# existing bench pick it up by re-running frappe-init.
	for required in (f"frappe-bench>={FRAPPE_BENCH_FLOOR}", "frappe-runtime", "setuptools"):
		if normalize(re.split(r"[<>=!~\[ ]", required)[0]) not in have:
			deps.append(required)
			changed.append(f"[project].dependencies += {required}")
	# The one requirement already there that this changes: frappe-bench with no
	# lower bound, which lets a conflict resolve to a bench that cannot start
	# (FRAPPE_BENCH_FLOOR). If the floor then makes the lock fail, the root sync
	# puts both files back and uv's message names the conflict to override.
	for index, dep in enumerate(deps):
		if requirement_name(dep) == "frappe-bench":
			floored = with_floor(dep, FRAPPE_BENCH_FLOOR)
			if floored is not None:
				deps[index] = floored
				changed.append(f"[project].dependencies: {str(dep).strip()} -> {floored}")

	groups = table_at(doc, "dependency-groups")
	if "dev" not in groups:
		groups["dev"] = tomlkit.array(json.dumps(DEV_GROUP))
		changed.append("[dependency-groups].dev")
	# The apps' [tool.bench.dev-dependencies], from the members already
	# registered (none yet in a bench frappe-init is creating: its sync-apps
	# writes them).
	changed += sync_bench_dev(doc, Path(args.pyproject).parent)
	# Only for the generated root of an app that opted in (lib/app-workspace.nix
	# passes --app-tools then, and only then): the one place this removes
	# something a root has.
	if args.app_tools:
		tools = app_tools(args.app_tools)
		changed += drop_app_pinned(groups["dev"], tools)
		if BENCH_DEV in groups:
			changed += drop_app_pinned(groups[BENCH_DEV], tools, BENCH_DEV)
	# Only for the generated root of an app that has not opted in
	# (lib/app-workspace.nix): that root's dev group stays what main rendered
	# for it, so upgrading frappe-nix neither changes its dev env nor makes its
	# committed lock stale. With no lock yet that is main's dev group, without
	# either test tool; a missing lock file reads the same way. The BENCH_DEV
	# group is frappe-nix's addition as a whole, so the same rule keeps of it
	# only what that lock's root lists there: nothing, for a lock main wrote.
	if args.test_tools_unlocked or args.test_tools_lock:
		lock = None if args.test_tools_unlocked else args.test_tools_lock
		locked = (locked_root_dev(lock) if lock else None) or set()
		changed += drop_unlocked_test_tools(groups["dev"], locked)
		if BENCH_DEV in groups:
			locked = (locked_root_dev(lock, BENCH_DEV) if lock else None) or set()
			changed += drop_unlocked_test_tools(groups[BENCH_DEV], locked, BENCH_DEV, None)
	# Emptied by either rule: no group at all, as for a root whose apps declare none.
	if BENCH_DEV in groups and not groups[BENCH_DEV]:
		del groups[BENCH_DEV]

	uv = table_at(doc, "tool", "uv")
	# Not optional: the workspace root is a virtual package. lib/python.nix
	# filters the root package out of the venv by name, and a non-virtual root
	# would have uv try to build the bench directory itself.
	if uv.get("package") is not False:
		uv["package"] = False
		changed.append("[tool.uv].package = false")
	if "override-dependencies" not in uv and args.overrides:
		uv["override-dependencies"] = tomlkit.array(args.overrides)
		changed.append("[tool.uv].override-dependencies")

	if args.template:
		template = tomlkit.parse(Path(args.template).read_text())
		template_uv = template.get("tool", {}).get("uv", {})

		# A bench with frappe-nix's managed block has its entries derived from
		# uv.lock (frappe-nix-build-deps, lib/build-deps.nix), the template's
		# among them: a key added here would land outside the block, and the
		# next update would write it a second time inside. One without the
		# block keeps its hand-kept list, and gains only what it lacks.
		wanted = template_uv.get("extra-build-dependencies", {})
		existing = table_at(doc, "tool", "uv", "extra-build-dependencies")
		added = 0
		if BUILD_DEPS_BEGIN not in existing.as_string():
			for key, value in wanted.items():
				if key not in existing:
					existing[key] = value
					added += 1
		if added:
			changed.append(f"[tool.uv.extra-build-dependencies] += {added} entries")

		# Non-app sources the template ships (frappe-runtime's git source). App
		# sources are sync-apps' job; this only fills what the template names and
		# the bench lacks, so a bench that points frappe-runtime somewhere else
		# keeps its own entry.
		wanted = template_uv.get("sources", {})
		existing = table_at(doc, "tool", "uv", "sources")
		for key, value in wanted.items():
			if key not in existing:
				existing[key] = value
				changed.append(f"[tool.uv.sources].{key}")

		# Corrected metadata for an upstream package (pypika-stubs' pypika cap).
		# Keyed on the package name: a bench's own entry for it wins, whatever
		# it says, and one it adds for another package is left alone.
		have = {normalize(str(t.get("name", ""))) for t in uv.get("dependency-metadata", [])}
		for entry in template_uv.get("dependency-metadata", []):
			if normalize(str(entry["name"])) not in have:
				# The values alone: the template's entry carries the comment that
				# follows it there as its own trailing trivia.
				fresh = tomlkit.table()
				fresh.update(entry.unwrap())
				fresh.add(tomlkit.nl())
				uv.setdefault("dependency-metadata", tomlkit.aot()).append(fresh)
				changed.append(f"[[tool.uv.dependency-metadata]] += {entry['name']}")

	if "build-system" not in doc:
		build = tomlkit.table()
		build["requires"] = tomlkit.array('["hatchling"]')
		build["build-backend"] = "hatchling.build"
		doc["build-system"] = build
		changed.append("[build-system]")

	table_at(doc, "tool", "uv", "workspace").setdefault("members", tomlkit.array())
	table_at(doc, "tool", "uv", "sources")

	rendered = tomlkit.dumps(doc)
	if rendered != original:
		Path(args.pyproject).write_text(rendered)
	for line in changed:
		print(f"  + {line}")
	return 0


def cmd_add_app(args):
	"""Register one app as a uv workspace member. Idempotent."""
	doc = load(args.pyproject)
	members = table_at(doc, "tool", "uv", "workspace").setdefault("members", tomlkit.array())
	sources = table_at(doc, "tool", "uv", "sources")

	entry = f"apps/{args.app}"
	if entry not in members:
		members.append(entry)

	# Key on the app's own distribution name: for apps where it differs from the
	# directory name (print_designer → print-designer, forks, …) a dir-named
	# entry is inert and uv silently resolves the app from PyPI instead.
	dist = args.source_name or app_dist_name(Path(args.pyproject).parent / entry)
	if dist not in sources:
		source = tomlkit.inline_table()
		source["workspace"] = True
		sources[dist] = source
	else:
		sources[dist].setdefault("workspace", True)

	for line in sync_bench_dev(doc, Path(args.pyproject).parent):
		print(f"  + {line}")
	save(doc, args.pyproject)
	return 0


def cmd_remove_app(args):
	"""Unregister one app from the uv workspace — cmd_add_app's inverse.

	Idempotent: nothing is written when the app is not registered.
	"""
	original = Path(args.pyproject).read_text()
	doc = tomlkit.parse(original)
	uv = doc.get("tool", {}).get("uv", {})
	members = uv.get("workspace", {}).get("members", [])
	sources = uv.get("sources", {})

	entry = f"apps/{args.app}"
	if entry in members:
		del members[members.index(entry)]
		print(f"  - workspace member {entry}")

	# The key cmd_add_app wrote: the app's own distribution name — which the
	# caller captures while the app's pyproject.toml is still readable — else
	# the directory name. Compared normalized, so the directory-name fallback
	# still finds print-designer for print_designer; and only workspace
	# sources, which are the ones add-app writes.
	dist = normalize(args.source_name or app_dist_name(Path(args.pyproject).parent / entry))
	for key in [k for k in sources if normalize(k) == dist]:
		value = sources[key]
		if hasattr(value, "get") and value.get("workspace"):
			del sources[key]
			print(f"  - [tool.uv.sources].{key}")

	# The app's directory is usually gone by now (bench-remove-app takes it out
	# of git first), and so is its member entry: the rest are what count.
	for line in sync_bench_dev(doc, Path(args.pyproject).parent):
		print(f"  + {line}")

	rendered = tomlkit.dumps(doc)
	if rendered != original:
		Path(args.pyproject).write_text(rendered)
	return 0


def cmd_sync_apps(args):
	"""Register every eligible app, and report members pointing at nothing.

	Written only when something changed: bench-update and update-deps run it
	with no apps, ahead of a `uv lock`, for the BENCH_DEV group alone.
	"""
	original = Path(args.pyproject).read_text()
	doc = tomlkit.parse(original)
	members = table_at(doc, "tool", "uv", "workspace").setdefault("members", tomlkit.array())
	sources = table_at(doc, "tool", "uv", "sources")
	root = Path(args.pyproject).parent

	for app in args.apps:
		entry = f"apps/{app}"
		if entry not in members:
			members.append(entry)
			print(f"  + workspace member {entry}")
		dist = app_dist_name(root / entry)
		if dist not in sources:
			source = tomlkit.inline_table()
			source["workspace"] = True
			sources[dist] = source
			print(f"  + [tool.uv.sources].{dist}")
		else:
			sources[dist].setdefault("workspace", True)

	for member in list(members):
		if not (root / str(member)).is_dir():
			print(f"  ⚠  workspace member {member} does not exist on disk", file=sys.stderr)

	for line in sync_bench_dev(doc, root):
		print(f"  + {line}")
	rendered = tomlkit.dumps(doc)
	if rendered != original:
		Path(args.pyproject).write_text(rendered)
	return 0


def cmd_shim_app(args):
	"""Write a minimal PEP 621 pyproject.toml for a setup.py-only app.

	Only ever called for *vendored* apps: writing this into a submodule's
	worktree would leave it outside the pinned commit, so a clean `nix build`
	on any other machine would not see it.
	"""
	app_dir = Path(args.app_dir)
	target = app_dir / "pyproject.toml"
	if target.exists():
		return 0

	deps = tomlkit.array()
	requirements = app_dir / "requirements.txt"
	if requirements.is_file():
		for line in requirements.read_text().splitlines():
			line = line.split("#", 1)[0].strip()
			if line and not line.startswith("-"):
				deps.append(line)

	doc = tomlkit.document()
	doc.add(tomlkit.comment(" Generated by `frappe-init --migrate` for an app that shipped only a"))
	doc.add(tomlkit.comment(" setup.py. Replace with the app's own metadata when you can."))
	project = tomlkit.table()
	project["name"] = args.name
	project["version"] = "0.0.1"
	project["description"] = f"{args.name} (metadata shimmed by frappe-nix)"
	project["requires-python"] = args.requires_python
	project["dependencies"] = deps
	doc["project"] = project

	build = tomlkit.table()
	build["requires"] = tomlkit.array('["setuptools"]')
	# setuptools.build_meta still executes the app's setup.py, so its entry
	# points and package_data keep working; PEP 621 metadata wins on conflict.
	build["build-backend"] = "setuptools.build_meta"
	doc["build-system"] = build

	find = tomlkit.table()
	find["include"] = tomlkit.array(json.dumps([f"{args.name}*"]))
	table_at(doc, "tool", "setuptools", "packages")["find"] = find

	save(doc, target)
	print(f"  + {target} (shim)")
	return 0


# ── registry: sites/apps.txt + sites/apps.json ────────────────────────────
#
# The two files bench keeps under sites/ and frappe reads from there. apps.txt
# is load-bearing: frappe.get_all_apps() is that file, and `install-app`
# refuses a name it does not list. apps.json is bench's provenance record —
# nothing in frappe reads it, but bench does, and so does frappe-init's
# version detection when it migrates a classic bench.
#
# Both are outputs here, never inputs: the registered apps are exactly the
# [tool.uv.workspace].members, i.e. what is actually installed in the
# virtualenv. A directory under apps/ that is not a member is on PYTHONPATH
# and nothing more.

_VERSION_RE = r"""^(\s*%s\s*=\s*['"])(.+?)(['"])"""


def registered_apps(members, apps_dir):
	"""Members that are Frappe apps on disk, `frappe` first."""
	apps = []
	for app in members:
		app_dir = apps_dir / app
		if not app_dir.is_dir():
			warn(f"workspace member apps/{app} is not on disk — skipped")
		elif not (app_dir / app / "hooks.py").is_file():
			# A directory named for the repository rather than the app
			# (frappe/flow_client ships the app `flow`) holds a hooks.py, just
			# not under its own name. Frappe would import `<dir>.hooks`, so the
			# directory has to be renamed — say so, rather than "not a Frappe app".
			packages = sorted(p.parent.name for p in app_dir.glob("*/hooks.py"))
			if packages:
				warn(
					f"workspace member apps/{app} holds {packages[0]}/hooks.py: the Frappe app is "
					f"called {packages[0]}, and its directory has to be too — skipped. "
					f"A submodule: bench-remove-app {app}, then bench-get-app <url> "
					f"(it names the directory after the app)"
				)
			else:
				warn(f"workspace member apps/{app} has no {app}/hooks.py — not a Frappe app, skipped")
		else:
			apps.append(app)
	if "frappe" in apps:
		apps.remove("frappe")
		apps.insert(0, "frappe")
	else:
		warn("frappe is not a workspace member — sites/apps.txt will not list it")
	return apps


def _version_from_text(text, field="__version__"):
	match = re.search(_VERSION_RE % field, text, flags=re.M)
	return match.group(2) if match else None


def app_version(app_dir):
	"""The app's version, the way bench's get_current_version finds it.

	[project].version first; every real Frappe app declares it dynamic, so the
	`__version__` assignment in the package's __init__.py is the usual source.
	setup.py is the pre-PEP 621 fallback. setup.cfg is skipped: reading it
	needs setuptools.
	"""
	app = app_dir.name
	pyproject = app_dir / "pyproject.toml"
	if pyproject.is_file():
		try:
			version = tomlkit.parse(pyproject.read_text()).get("project", {}).get("version")
			if version:
				return str(version)
		except Exception:
			pass
	init = app_dir / app / "__init__.py"
	if init.is_file():
		version = _version_from_text(init.read_text())
		if version:
			return version
	setup = app_dir / "setup.py"
	if setup.is_file():
		version = _version_from_text(setup.read_text(), field="version")
		if version:
			return version
	warn(f"apps/{app}: no version found (pyproject.toml, {app}/__init__.py, setup.py)")
	return None


def app_required(app_dir):
	"""hooks.py's top-level `required_apps`, without importing it."""
	app = app_dir.name
	hooks = app_dir / app / "hooks.py"
	try:
		tree = ast.parse(hooks.read_text(), filename=str(hooks))
	except (OSError, SyntaxError) as e:
		warn(f"apps/{app}/{app}/hooks.py could not be parsed ({e}); required = []")
		return []
	for node in tree.body:
		if isinstance(node, ast.Assign):
			targets, value = node.targets, node.value
		elif isinstance(node, ast.AnnAssign):
			targets, value = [node.target], node.value
		else:
			continue
		if not any(isinstance(t, ast.Name) and t.id == "required_apps" for t in targets):
			continue
		try:
			required = ast.literal_eval(value)
		except (ValueError, TypeError):
			return []
		if isinstance(required, (list, tuple)) and all(isinstance(r, str) for r in required):
			return list(required)
		return []
	return []


def parse_gitmodules(path):
	"""`{ <path value>: {branch, url, ...} }` from a .gitmodules file.

	Hand-rolled on purpose: configparser reads git's tab-indented keys as
	continuation lines of the previous value.
	"""
	entries = {}
	current = None
	for line in Path(path).read_text().splitlines():
		header = re.match(r'^\s*\[submodule\s+"(.+)"\]\s*$', line)
		if header:
			current = {}
			entries[header.group(1)] = current
			continue
		kv = re.match(r"^\s*(\w+)\s*=\s*(.*?)\s*$", line)
		if kv and current is not None:
			current[kv.group(1)] = kv.group(2)
	# Key on the recorded path, which is what apps/<x> is looked up by; the
	# section name usually matches but is not required to.
	return {e.get("path", name): e for name, e in entries.items()}


def _git(app_dir, *args):
	try:
		out = subprocess.run(
			["git", "-C", str(app_dir), *args],
			capture_output=True,
			text=True,
			check=True,
		).stdout.strip()
	except (OSError, subprocess.CalledProcessError):
		return None
	return out or None


def live_git(app_dir):
	"""HEAD's commit and branch from a checkout, or None when there is none.

	Only consulted when `.git` exists (a directory, or a submodule's gitfile),
	and any failure — no git on PATH included — reads as "unknown". A bench
	package built in the Nix sandbox has neither, and must not need either.
	"""
	if not (app_dir / ".git").exists():
		return None
	return {
		"commit_hash": _git(app_dir, "rev-parse", "HEAD"),
		"branch": _git(app_dir, "symbolic-ref", "--quiet", "--short", "HEAD"),
	}


def _first(*values):
	for v in values:
		if v is not None:
			return v
	return None


def resolve_provenance(app, app_dir, overrides, gitmodules, seed):
	"""`(is_repo, {"commit_hash", "branch"})`, first known source per field.

	commit_hash: --provenance → live git → --seed
	branch:      --provenance → .gitmodules → live git → --seed

	.gitmodules outranks the live branch so that a dev bench regenerates the
	same bytes the package build computes — the build sees .gitmodules but no
	.git — and `git status` then says exactly whether the committed record is
	current. The live branch still covers a checkout that is not a submodule.
	"""
	override = overrides.get(app) or {}
	live = live_git(app_dir) or {}
	module = gitmodules.get(f"apps/{app}") or {}
	seeded = seed.get(app) or {}
	seeded_res = seeded.get("resolution")
	# bench writes the *string* "not a repo" / "not calculated" there.
	if not isinstance(seeded_res, dict):
		seeded_res = {}

	commit = _first(override.get("commit_hash"), live.get("commit_hash"), seeded_res.get("commit_hash"))
	branch = _first(
		override.get("branch"), module.get("branch"), live.get("branch"), seeded_res.get("branch")
	)
	is_repo = override.get("is_repo")
	if is_repo is None:
		is_repo = commit is not None or branch is not None
	return bool(is_repo), {"commit_hash": commit, "branch": branch}


def registry_entries(apps, apps_dir, overrides, gitmodules, seed):
	"""apps.json's content, in apps.txt order, in bench's own shape."""
	entries = {}
	for idx, app in enumerate(apps, start=1):
		app_dir = apps_dir / app
		is_repo, resolution = resolve_provenance(app, app_dir, overrides, gitmodules, seed)
		entries[app] = {
			"is_repo": is_repo,
			"resolution": resolution,
			"required": app_required(app_dir),
			"idx": idx,
			"version": app_version(app_dir),
		}
	return entries


def write_if_changed(path, text, label):
	"""Write only when the bytes differ, so a rerun leaves mtimes and git alone."""
	path = Path(path)
	if path.is_file() and path.read_text() == text:
		return False
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(text)
	print(f"  + {label}")
	return True


def _load_json(path, what):
	if not path:
		return {}
	try:
		data = json.loads(Path(path).read_text() or "{}")
	except (OSError, ValueError) as e:
		warn(f"{what} {path} unreadable ({e}) — ignored")
		return {}
	return data if isinstance(data, dict) else {}


def cmd_sync_registry(args):
	"""Regenerate sites/apps.txt and sites/apps.json from the workspace members."""
	pyproject = Path(args.pyproject)
	try:
		doc = load(pyproject)
	except (OSError, ValueError) as e:
		print(f"error: cannot read {pyproject}: {e}", file=sys.stderr)
		return 1
	apps_dir = Path(args.apps_dir)
	sites_dir = Path(args.sites_dir)

	apps = registered_apps(member_dirs(doc), apps_dir)

	gitmodules_path = args.gitmodules
	if gitmodules_path is None:
		candidate = pyproject.resolve().parent / ".gitmodules"
		gitmodules_path = str(candidate) if candidate.is_file() else ""
	gitmodules = parse_gitmodules(gitmodules_path) if gitmodules_path else {}
	overrides = _load_json(args.provenance, "--provenance")
	seed = _load_json(args.seed, "--seed")

	entries = registry_entries(apps, apps_dir, overrides, gitmodules, seed)

	write_if_changed(sites_dir / "apps.txt", "".join(f"{app}\n" for app in apps), "sites/apps.txt")
	write_if_changed(sites_dir / "apps.json", json.dumps(entries, indent=4) + "\n", "sites/apps.json")
	return 0


# ── apps: what each apps/<x> is to git ────────────────────────────────────
#
# A bench carries its apps in one of two supported shapes: a registered
# submodule (.gitmodules names it; `bench-update --pull` moves it, `nix build`
# fetches it) or committed source — a *local* app, made by `bench-new-app` or
# by `frappe-init --migrate` vendoring one that had no remote. There is a
# third shape git will happily produce and nothing else can use: a nested
# repository that was `git add`ed as-is, which the index records as a gitlink
# with no .gitmodules entry. `git submodule foreach` / `update --init` die on
# it ("No url found for submodule path"), and the flake's source tree carries
# an empty directory, so `nix build` produces a bench without the app.
#
# Every consumer that used to iterate `git submodule …` goes through this
# instead, so a nested repo is reported and stepped around rather than fatal.

APP_KINDS = ("submodule", "submodule-uninitialized", "local", "nested-repo")


def classify_apps(apps_dir, gitmodules):
	"""[(name, kind, branch, url)] for every apps/<x>, sorted, plus registered
	submodules not on disk. `branch` and `url` are .gitmodules' or ""."""
	apps_dir = Path(apps_dir)
	registered = {
		path[len("apps/") :]: entry
		for path, entry in gitmodules.items()
		if path.startswith("apps/") and "/" not in path[len("apps/") :]
	}
	on_disk = sorted(p.name for p in apps_dir.iterdir() if p.is_dir()) if apps_dir.is_dir() else []
	rows = []
	for name in on_disk:
		has_git = (apps_dir / name / ".git").exists()
		if name in registered:
			kind = "submodule" if has_git else "submodule-uninitialized"
			entry = registered[name]
			rows.append((name, kind, entry.get("branch", ""), entry.get("url", "")))
		elif has_git:
			rows.append((name, "nested-repo", "", ""))
		else:
			rows.append((name, "local", "", ""))
	for name in sorted(set(registered) - set(on_disk)):
		entry = registered[name]
		rows.append((name, "submodule-uninitialized", entry.get("branch", ""), entry.get("url", "")))
	return rows


def cmd_apps(args):
	"""Print `<name>\t<kind>\t<branch>\t<url>` per app, for shell loops."""
	apps_dir = Path(args.apps_dir)
	gitmodules_path = args.gitmodules
	if gitmodules_path is None:
		candidate = apps_dir.resolve().parent / ".gitmodules"
		gitmodules_path = str(candidate) if candidate.is_file() else ""
	gitmodules = parse_gitmodules(gitmodules_path) if gitmodules_path else {}
	for name, kind, branch, url in classify_apps(apps_dir, gitmodules):
		if args.kind and kind not in args.kind:
			continue
		print(f"{name}\t{kind}\t{branch}\t{url}")
	return 0


def main():
	parser = argparse.ArgumentParser(prog="frappe-nix-workspace")
	sub = parser.add_subparsers(dest="cmd", required=True)

	p = sub.add_parser("dist-name")
	p.add_argument("--app-dir", required=True)
	p.set_defaults(func=cmd_dist_name)

	p = sub.add_parser("ensure-root")
	p.add_argument("--pyproject", required=True)
	# Both fill an absent key only, so a caller that knows the file already has
	# them (the dev shell) can leave them out; see cmd_ensure_root.
	p.add_argument("--name", default="")
	p.add_argument("--requires-python", default="")
	p.add_argument("--overrides", default="")
	p.add_argument("--preset", default="")
	# The rendered bench template: the source of the extra-build-dependencies,
	# non-app [tool.uv.sources] and [[tool.uv.dependency-metadata]] entries an
	# existing bench is reconciled to.
	p.add_argument("--template", default="")
	# An opted-in app's tracked tools/pyproject.toml: drop from the dev group
	# each of ruff, pre-commit and semgrep it pins a replacement for (APP_PINNED).
	p.add_argument("--app-tools", default="")
	# An app-mode app's committed uv.lock, for an app that has not opted in: drop
	# from the dev group each TEST_TOOLS entry the lock's own root does not list
	# in its dev group, and from the BENCH_DEV group each entry it does not list
	# there. --test-tools-unlocked: the same app, with no lock yet; drop both
	# test tools and the whole BENCH_DEV group.
	p.add_argument("--test-tools-lock", default="")
	p.add_argument("--test-tools-unlocked", action="store_true")
	p.set_defaults(func=cmd_ensure_root)

	p = sub.add_parser("add-app")
	p.add_argument("--pyproject", required=True)
	p.add_argument("--app", required=True)
	p.add_argument("--source-name", default="")
	p.set_defaults(func=cmd_add_app)

	p = sub.add_parser("remove-app")
	p.add_argument("--pyproject", required=True)
	p.add_argument("--app", required=True)
	p.add_argument("--source-name", default="")
	p.set_defaults(func=cmd_remove_app)

	p = sub.add_parser("sync-apps")
	p.add_argument("--pyproject", required=True)
	p.add_argument("apps", nargs="*")
	p.set_defaults(func=cmd_sync_apps)

	p = sub.add_parser("apps")
	p.add_argument("--apps-dir", default="apps")
	# None: look beside the apps dir. "": look nowhere.
	p.add_argument("--gitmodules", default=None)
	p.add_argument("--kind", action="append", choices=APP_KINDS, default=[])
	p.set_defaults(func=cmd_apps)

	p = sub.add_parser("sync-registry")
	p.add_argument("--pyproject", required=True)
	p.add_argument("--apps-dir", required=True)
	p.add_argument("--sites-dir", required=True)
	# None: look beside the pyproject. "": look nowhere.
	p.add_argument("--gitmodules", default=None)
	# {"<app>": {"commit_hash", "branch", "is_repo"}} — facts only the caller
	# knows (a flake input's rev), ranked above anything read from disk.
	p.add_argument("--provenance", default="")
	# A previous apps.json, ranked below everything else. The package build
	# passes the bench's committed one, so a commit recorded in a dev bench
	# survives into a sandbox that has no .git to read it from.
	p.add_argument("--seed", default="")
	p.set_defaults(func=cmd_sync_registry)

	p = sub.add_parser("shim-app")
	p.add_argument("--app-dir", required=True)
	p.add_argument("--name", required=True)
	p.add_argument("--requires-python", required=True)
	p.set_defaults(func=cmd_shim_app)

	args = parser.parse_args()
	sys.exit(args.func(args))


if __name__ == "__main__":
	main()
