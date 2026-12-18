"""frappe-nix's lock rules for a release-driven rollout's patch (``rollout.yml``, spec §5.8, S5).

standards-core's ``ci verify-rollout-patch`` (``standards_core.ci.rolloutpatch``) checks the
patch ``frappe-nix repo rollout --emit-patch`` planned: its hygiene, ``flake.lock``, the render
of every other path, the second line and ``sync --check`` on the result. The lock files besides
``flake.lock`` (``LOCK_PATHS``) are the only other content it takes from the plan, and it asks
``rules`` (the product's ``ci.rollout_lock_rules``) what they say:

- ``uv.lock`` sources: pypi.org (files from files.pythonhosted.org), a git source, URL or
  registry the base's locks already have, a directory inside one the base installs
  editable (verify-relock's ``inside_trusted_tree``: Frappe's flow harness under
  ``apps/frappe``), and the lock's own ``virtual = "."`` root.
  ``frappe-runtime`` is only ever ``nix/uv.lock``'s, once, and exactly the tag's:
  ``source = { git = "https://github.com/Avunu/frappe-nix?subdirectory=runtime#<tag sha>" }``,
  no file to download, and the version and dependencies (names and extras) frappe-nix's
  ``runtime/pyproject.toml`` declares at the tag (read from GitHub); else ``reject``.
- ``yarn.lock`` and ``nix/node-locks/**/yarn.lock`` are read the way ``frappe-nix ci
  verify-relock`` reads a relock's (ci/lockcheck.py, which this module shares): strictly,
  as exactly the shape yarn writes, and as lib/node/yarn-lock.nix reads them (the same
  entries and values both ways), else ``reject``; every ``resolved`` URL is https on
  registry.yarnpkg.com or registry.npmjs.org, or one the base's locks already have; and an
  npm registry URL of a new or changed entry is ``/<name>/-/<base name>-<version>.tgz`` for
  the package (or ``npm:`` alias) and version it names, else ``reject``. Only the app's
  own ``yarn.lock`` may be a berry lock (``needs-review``); under node-locks one is
  ``reject``.
- Each entry is tied to what it names. A uv package whose name and version a base lock
  has must have the same source, files (URL and hash) and dependency edges there; a new
  version's files on files.pythonhosted.org must be named for that package and version
  (else ``reject``). A node-lock ``source.json`` follows verify-relock's stamp rules (the base's,
  the seed's, or that stamp with other hashes, and ``forced`` unchanged, else ``reject``),
  and a ``nix/uv.lock`` deletion, or half of a forced node-lock target deleted, is
  ``reject``.
- A lock change the release does not explain makes the decision ``needs-review``, not
  ``reject``: a package name no base lock of that file had (for a yarn ``a@npm:b@^1``
  alias, ``a`` and ``b`` both), a new yarn ``npm:`` alias, a new or changed yarn entry
  without a ``resolved`` URL or with a ``name`` or ``uid``, a yarn entry whose spec the base
  has with other fields or dependency lines, a uv entry that differs from the base's for
  the same name and version, a new or changed yarn entry whose ``version`` its spec's
  range does not allow, a stamp that is neither the base's nor the seed's, a whole forced
  node-lock target pruned, a uv version that goes down, a version change in
  ``nix/uv.lock`` outside ``frappe-runtime``'s dependency closure, or in ``tools/uv.lock``
  outside the closure of the tools this release raises a floor for. Both closures walk
  trusted edges only: the base lock's, and ``frappe-runtime``'s as the tag declares them,
  never the plan's. A node-lock seed equal to the one this frappe-nix-tools ships is
  explained.

``original_move`` is the one move of the ``frappe-nix`` node's ``original`` a rollout may
make: off a frozen ``release-<N>`` branch onto ``release`` (``repo rollout`` points
``flake.nix`` there first, and the render checks that edit). ``BLOCK_MARKERS`` are the
managed blocks of frappe-nix's ``blocks`` files (``.gitignore``, ``__init__.py``), outside
which the text stays the base's.
"""

import base64
import tomllib
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version
from standards_core.ci.relock import Verification
from standards_core.ci.rolloutpatch import LockReview
from standards_core.common import github

from frappe_nix_tools.ci import lockcheck
from frappe_nix_tools.common import flakelock
from frappe_nix_tools.common.report import EnvError, FrappeNixError
from frappe_nix_tools.scaffold import blocks, context

RUNTIME = "frappe-runtime"
RUNTIME_GIT = "https://github.com/Avunu/frappe-nix?subdirectory=runtime#{rev}"

#: The files besides flake.lock the plan's relock, uv and yarn write (``ci.rollout_lock_paths``).
LOCK_PATHS = ("nix/uv.lock", "tools/uv.lock", "yarn.lock", "nix/node-locks/**")
NODE_LOCKS = lockcheck.NODE_LOCKS
UV_LOCKS = lockcheck.UV_LOCKS

#: The managed blocks of the ``blocks`` files (``ci.rollout_block_markers``).
BLOCK_MARKERS = (
	(blocks.GITIGNORE_BEGIN, blocks.GITIGNORE_END),
	(blocks.INIT_BEGIN, blocks.INIT_END),
)


def _versions(doc: dict) -> dict[str, list[str]]:
	out: dict[str, list[str]] = {}
	for pkg in lockcheck._packages(doc):
		out.setdefault(lockcheck._norm(str(pkg.get("name", ""))), []).append(str(pkg.get("version", "")))
	return {k: sorted(v) for k, v in out.items()}


Edges = frozenset[tuple[str, frozenset[str]]]


@dataclass(frozen=True)
class Group:
	"""One dependency list as ``(name, extras)`` edges: ``required`` (no marker) the lock has
	each of; ``marked`` (an environment marker) it may leave out, as uv does for a marker that
	cannot hold under its ``requires-python`` or ``tool.uv.environments``."""

	required: Edges = frozenset()
	marked: Edges = frozenset()

	def names(self) -> set[str]:
		return {n for n, _x in self.required | self.marked}

	def allows(self, edges: Edges | None) -> bool:
		return edges is not None and self.required <= edges <= self.required | self.marked


@dataclass(frozen=True)
class RuntimeSpec:
	"""``frappe-runtime`` as ``runtime/pyproject.toml`` at the tag declares it: its version, and
	its dependencies (name and extras) and optional ones, by extra."""

	version: str
	deps: Group
	optional: tuple[tuple[str, Group], ...] = ()


def _group(items: list) -> Group:
	from packaging.requirements import InvalidRequirement, Requirement

	required, marked = set(), set()
	for text in items:
		try:
			req = Requirement(str(text))
		except InvalidRequirement as e:
			raise ValueError(f"{text!r} is not a requirement: {e}") from e
		edge = (lockcheck._norm(req.name), frozenset(lockcheck._norm(x) for x in req.extras))
		(marked if req.marker is not None else required).add(edge)
	return Group(frozenset(required), frozenset(marked))


def parse_runtime(text: str) -> RuntimeSpec:
	"""``runtime/pyproject.toml``'s ``[project]`` as a ``RuntimeSpec``; ``ValueError`` if it is not one."""
	try:
		project = tomllib.loads(text).get("project")
	except tomllib.TOMLDecodeError as e:
		raise ValueError(f"not TOML: {e}") from e
	if not isinstance(project, dict) or not isinstance(project.get("version"), str):
		raise ValueError("no [project] with a static version")
	deps = project.get("dependencies") or []
	optional = project.get("optional-dependencies") or {}
	if not isinstance(deps, list) or not isinstance(optional, dict):
		raise ValueError("[project] dependencies are not a list, or optional-dependencies not a table")
	if not all(isinstance(v, list) for v in optional.values()):
		raise ValueError("[project] optional-dependencies has an extra that is not a list")
	return RuntimeSpec(
		project["version"],
		_group(deps),
		tuple(sorted((lockcheck._norm(str(k)), _group(v)) for k, v in optional.items())),
	)


def _edges(group: Any) -> Edges | None:
	"""A uv dependency list as ``{(name, extras)}``; ``None`` when it is not a list of tables."""
	if not isinstance(group, list):
		return None
	out = set()
	for dep in group:
		if not isinstance(dep, dict) or not isinstance(dep.get("name"), str):
			return None
		extras = dep.get("extra") or []
		if not isinstance(extras, list):
			return None
		out.add((lockcheck._norm(dep["name"]), frozenset(lockcheck._norm(str(x)) for x in extras)))
	return frozenset(out)


_RUNTIME_KEYS = frozenset(
	{"name", "version", "source", "dependencies", "optional-dependencies", "resolution-markers"}
)


def runtime_problems(path: str, pkgs: list[dict], tag_sha: str, spec: RuntimeSpec | None) -> list[str]:
	"""Rejects for the ``frappe-runtime`` entries of one ``uv.lock``: only ``nix/uv.lock`` has
	one, at most one, and it is exactly the tag's: ``source = { git = <frappe-nix at the tag,
	subdirectory runtime> }``, no file to download, the version and the dependencies (names and
	extras) ``runtime/pyproject.toml`` declares at the tag: each one without a marker, and none it
	does not declare (one with a marker uv may leave out, where the marker cannot hold)."""
	if not pkgs:
		return []
	if path != lockcheck.UV_LOCK:
		return [f"{path}: has {RUNTIME}, which only nix/uv.lock locks"]
	if len(pkgs) > 1:
		return [f"{path}: locks {RUNTIME} {len(pkgs)} times"]
	pkg = pkgs[0]
	if spec is None:
		return [f"{path}: {RUNTIME} is locked, but runtime/pyproject.toml at the tag was not read"]
	out = []
	if extra := sorted(set(pkg) - _RUNTIME_KEYS):
		out.append(f"{path}: {RUNTIME} has {', '.join(extra)}, which its git source at the tag never has")
	if pkg.get("source") != {"git": RUNTIME_GIT.format(rev=tag_sha)}:
		out.append(f"{path}: {RUNTIME} comes from {pkg.get('source')!r}, not frappe-nix at {tag_sha}")
	if pkg.get("version") != spec.version:
		out.append(f"{path}: {RUNTIME} is {pkg.get('version')!r}, not {spec.version} as the tag declares")
	optional = pkg.get("optional-dependencies") or {}
	declared = dict(spec.optional)
	if isinstance(optional, dict):
		have = {lockcheck._norm(str(k)): _edges(v) for k, v in optional.items()}
		# An extra uv leaves out is one whose every dependency has a marker that cannot hold.
		same = set(have) <= set(declared) and all(
			g.allows(have.get(k, frozenset())) for k, g in declared.items()
		)
	else:
		same = False
	if not same or not spec.deps.allows(_edges(pkg.get("dependencies") or [])):
		out.append(
			f"{path}: {RUNTIME}'s dependencies are not the ones runtime/pyproject.toml declares at the tag"
		)
	return out


def _dep_names(pkg: dict) -> set[str]:
	"""The names one uv package entry depends on, every group."""
	names: set[str] = set()
	groups = [pkg.get("dependencies") or []]
	for table in ("optional-dependencies", "dev-dependencies"):
		groups += list((pkg.get(table) or {}).values()) if isinstance(pkg.get(table), dict) else []
	for group in groups:
		for dep in group if isinstance(group, list) else []:
			if isinstance(dep, dict) and isinstance(dep.get("name"), str):
				names.add(lockcheck._norm(dep["name"]))
	return names


def _graph(doc: dict) -> dict[str, set[str]]:
	"""A uv lock's dependency edges, every group: ``{name: {dependency names}}``."""
	deps: dict[str, set[str]] = {}
	for pkg in lockcheck._packages(doc):
		deps.setdefault(lockcheck._norm(str(pkg.get("name", ""))), set()).update(_dep_names(pkg))
	return deps


def _reach(graph: dict[str, set[str]], roots: set[str]) -> set[str]:
	seen: set[str] = set()
	todo = list(roots)
	while todo:
		n = todo.pop()
		if n not in seen:
			seen.add(n)
			todo += graph.get(n, ())
	return seen


def _lower(new: list[str], base: list[str]) -> bool:
	"""Whether a package's versions went down: its lowest or its highest is below the base's
	(several versions are a fork by marker). A version PEP 440 does not read counts as lower."""
	try:
		n, b = [Version(v) for v in new], [Version(v) for v in base]
	except InvalidVersion:
		return True
	return min(n) < min(b) or max(n) < max(b)


def uv_problems(
	path: str,
	base_text: str | None,
	new_text: str,
	tag_sha: str,
	trusted: lockcheck.BaseLocks,
	explained: frozenset[str] = frozenset(),
	runtime: RuntimeSpec | None = None,
) -> tuple[list[str], list[str]]:
	"""``(rejects, reviews)`` for one ``uv.lock``. ``explained`` (``tools/uv.lock``): the tools
	this release raises a floor for, whose dependency closure may move. ``runtime``
	(``nix/uv.lock``): what the tag declares for ``frappe-runtime``, whose closure may move.

	Both closures are walked in trusted edges only: the base lock's, and for ``frappe-runtime``
	the tag's ``runtime/pyproject.toml``. An entry the base has by name and version keeps its
	source, files and edges, and a new version of a name the base has depends only on names that
	name's base entries, the closure or the plan's new names (which a person sees) do (else a
	person looks), so the plan cannot widen a closure, and no version goes down without a person
	seeing it."""
	try:
		new, base = lockcheck._uv(new_text), lockcheck._uv(base_text)
	except tomllib.TOMLDecodeError as e:
		return [f"{path}: not TOML: {e}"], []
	rejects: list[str] = []
	reviews: list[str] = []
	packages = lockcheck._packages(new)
	runtimes = [p for p in packages if lockcheck._norm(str(p.get("name", ""))) == RUNTIME]
	rejects += runtime_problems(path, runtimes, tag_sha, runtime)
	unknown: list[dict] = []  # entries the base has by name, not by name and version
	for pkg in packages:
		name = str(pkg.get("name", ""))
		version = str(pkg.get("version", ""))
		if lockcheck._norm(name) == RUNTIME:
			continue  # runtime_problems: exactly the tag's, nothing else
		known = trusted.artifacts.get((lockcheck._norm(name), version))
		if known is not None:
			if lockcheck._artifacts(pkg) not in known:
				reviews.append(
					f"{path}: {name} {version} has another source, other files (URL or hash) or other"
					" dependencies than the base locks for it"
				)
		else:
			unknown.append(pkg)
			# verify-relock's rule: a new version's PyPI files are that package's and version's.
			for url in lockcheck._uv_urls(pkg):
				if (urllib.parse.urlsplit(url).hostname or "") in lockcheck.PYPI_FILES and (
					problem := lockcheck.pypi_file_problem(name, version, url)
				):
					rejects.append(f"{path}: {problem}")
		source = pkg.get("source")
		if not isinstance(source, dict) or not source:
			rejects.append(f"{path}: {name} has no source")
			continue
		for kind, value in source.items():
			key = f"{kind}={value}"
			if key in trusted.sources:
				continue
			if kind == "registry" and value == lockcheck.PYPI:
				continue
			if lockcheck.inside_trusted_tree(kind, value, trusted):
				continue
			if kind == "virtual" and value == ".":
				continue  # the lock's own root, which installs nothing (a tools/uv.lock that is new)
			rejects.append(f"{path}: {name} comes from {kind} {value!r}, which is not allowed")
		for url in lockcheck._uv_urls(pkg):
			host = urllib.parse.urlsplit(url).hostname or ""
			if not (url.startswith("https://") and host in lockcheck.PYPI_FILES) and url not in trusted.urls:
				rejects.append(f"{path}: {name} downloads {url}, which is not on PyPI")
	new_versions = _versions(new)
	base_versions = _versions(base)
	added = sorted(set(new_versions) - set(base_versions))
	if added:
		reviews.append(f"{path} adds {lockcheck._more(added)}")
	graph = _graph(base)
	if path == lockcheck.UV_LOCK:
		if runtime is not None:
			graph[RUNTIME] = runtime.deps.names().union(*(g.names() for _e, g in runtime.optional))
		closure, why = _reach(graph, {RUNTIME}), f"outside {RUNTIME}'s dependencies"
	else:
		closure, why = (
			_reach(graph, {lockcheck._norm(r) for r in explained}),
			("outside the tools this release raises a floor for"),
		)
	# A new version of a base name (or one relabelled, such as 0.16.0.0 for 0.16.0) brings no
	# edge to a base package the closure does not install, such as a dev group's.
	for pkg in unknown:
		n = lockcheck._norm(str(pkg.get("name", "")))
		if n not in base_versions:
			continue  # a new name: `added` above
		if beyond := sorted(_dep_names(pkg) - closure - graph.get(n, set()) - set(added)):
			reviews.append(
				f"{path}: {pkg.get('name')} {pkg.get('version')} depends on {lockcheck._more(beyond)},"
				f" {why}, which its base entries do not"
			)
	both = sorted(n for n in set(new_versions) & set(base_versions) if n != RUNTIME)
	moved = [n for n in both if new_versions[n] != base_versions[n] and n not in closure]
	if moved:
		reviews.append(f"{path} moves {lockcheck._more(moved)}, {why}")
	lower = [
		n for n in both if new_versions[n] != base_versions[n] and _lower(new_versions[n], base_versions[n])
	]
	if lower:
		reviews.append(f"{path} moves {lockcheck._more(lower)} to an older version")
	return rejects, list(dict.fromkeys(reviews))


def yarn_problems(
	path: str, base_text: str | None, new_text: str, trusted: lockcheck.BaseLocks, seed: bool
) -> tuple[list[str], list[str]]:
	"""``(rejects, reviews)`` for ``yarn.lock`` or a ``nix/node-locks/**/yarn.lock``: verify-relock's
	reading (``lockcheck.yarn_problems``: strict, as lib/node/yarn-lock.nix reads it, registry
	URLs tied to their entries, ``npm:`` aliases and both their names, a new or changed entry's
	dependency lines included), plus the rollout's own rule: an entry whose spec the base has
	keeps its fields and dependency lines, or a person looks. ``seed`` (the node-lock seed this
	frappe-nix-tools ships) is explained, so only its rejects count. The app's own ``yarn.lock``
	may be a berry lock, which is shown to a person; relock never writes one under node-locks."""
	if path == "yarn.lock" and "__metadata:" in new_text:
		return [], [f"{path} is a yarn berry lock, which this check does not read"]
	rejects, reviews = lockcheck.yarn_problems(path, base_text, new_text, trusted)
	if seed or rejects:
		return rejects, []
	before = lockcheck.strict_yarn(base_text).specs if base_text else {}
	changed = [
		spec for spec, fields in lockcheck.strict_yarn(new_text).specs.items()
		if spec in before and before[spec] != fields
	]  # fmt: skip
	if changed:
		reviews.append(
			f"{path} changes the version, URL, integrity or dependencies of {lockcheck._more(changed)}"
		)
	return rejects, reviews


def stamp_problems(
	path: str, before: bytes | None, data: bytes, major: int | None
) -> tuple[list[str], list[str]]:
	"""``(rejects, reviews)`` for a node-lock ``source.json``: verify-relock's stamp rules
	(``lockcheck.stamp_problems``: the base's or the seed's, or that stamp with other hashes;
	``forced`` as the base, or for a new target the seed, has it), and a stamp that is neither
	the base's nor the seed's goes to a person."""
	rejects = lockcheck.stamp_problems(path, before, data, lockcheck._seed(path, major))
	if rejects:
		return rejects, []
	if data != before and not lockcheck.node_lock_seed(path, data, major):
		return [], [f"{path} is neither the base's stamp nor the seed's"]
	return [], []


# --- c: the render ---------------------------------------------------------------------


def tools_floor_roots(root: Path) -> frozenset[str]:
	"""The tools whose ``tools/uv.lock`` version at the base is below this release's floor: sync
	upgrades them (``uv lock --upgrade-package``), so their closure may move."""
	from standards_core.ci import rolloutpatch
	from standards_core.common.report import StandardsError
	from standards_core.scaffold import floors

	from frappe_nix_tools.plugin import handlers
	from frappe_nix_tools.product import PRODUCT

	try:
		plan = rolloutpatch._plan(PRODUCT, root)
		return frozenset(floors.lock_shortfalls(root / "tools/uv.lock", handlers.tools_floors(plan)))
	except (FrappeNixError, StandardsError, OSError, ValueError):
		return frozenset()


# --- GitHub reads ----------------------------------------------------------------------


def fetch_runtime(tag_sha: str) -> RuntimeSpec:
	"""``runtime/pyproject.toml`` at ``tag_sha``, as what ``frappe-runtime`` must lock."""
	doc = github.get(f"repos/Avunu/frappe-nix/contents/runtime/pyproject.toml?ref={tag_sha}") or {}
	try:
		return parse_runtime(base64.b64decode(doc.get("content", "")).decode())
	except (ValueError, UnicodeDecodeError) as e:
		raise EnvError(f"frappe-nix's runtime/pyproject.toml at {tag_sha}: {e}") from e


def _decode(data: bytes, path: str) -> str:
	try:
		return data.decode("utf-8")
	except UnicodeDecodeError as e:
		raise ValueError(f"{path} is not UTF-8 text") from e


# --- the product hooks ------------------------------------------------------------------


def rules(review: LockReview, runtime: RuntimeSpec | None = None) -> Verification:
	"""``ci.rollout_lock_rules``: what the changed lock files besides ``flake.lock`` say,
	against the base. ``runtime`` stands in for ``runtime/pyproject.toml`` at the tag."""
	res = Verification()
	base_locks = dict(review.base)
	trusted = lockcheck.trusted_locks(base_locks)
	major = review.rc.cfg.get("frappe-major")
	head_locks = {
		p: d
		for p in sorted(set(base_locks) | set(review.changes))
		if (d := review.changes[p] if p in review.changes else base_locks[p]) is not None
	}
	for path, data in review.changes.items():
		if data is None:
			# verify-relock's rules for a deletion: nix/uv.lock stays, and a forced node-lock
			# target goes whole (needs-review) or not at all.
			if path == lockcheck.UV_LOCK:
				res.rejects.append(f"{path}: deleted")
			elif path.startswith(NODE_LOCKS) and (
				pruned := lockcheck._pruned_forced(path, base_locks, head_locks)
			):
				(res.rejects if pruned[0] == lockcheck.REJECT else res.reviews).append(pruned[1])
			continue
		before = base_locks.get(path)
		try:
			text = _decode(data, path)
		except ValueError as e:
			res.rejects.append(str(e))
			continue
		before_text = before.decode(errors="replace") if before is not None else None
		if path in UV_LOCKS:
			explained = tools_floor_roots(review.root) if path == "tools/uv.lock" else frozenset()
			if path == lockcheck.UV_LOCK and runtime is None:
				runtime = fetch_runtime(review.tag_sha)
			rejects, reviews = uv_problems(
				path, before_text, text, review.tag_sha, trusted, explained, runtime
			)
		elif path == "yarn.lock" or (path.startswith(NODE_LOCKS) and path.endswith("/yarn.lock")):
			seed = before is None and lockcheck.node_lock_seed(path, data, major)
			rejects, reviews = yarn_problems(path, before_text, text, trusted, seed)
		elif path.startswith(NODE_LOCKS) and path.endswith("/source.json"):
			# The stamp decides which lock the build takes (``forced`` puts the fallback over the
			# app's own).
			rejects, reviews = stamp_problems(path, before, data, major)
		else:
			rejects, reviews = [f"{path}: not a file relock writes under {NODE_LOCKS}"], []
		res.rejects += rejects
		res.reviews += reviews
	return res


def original_move(base: Mapping[str, Any], new: Mapping[str, Any]) -> bool:
	"""``ci.rollout_original_move``: off a frozen ``release-<N>`` branch onto ``release``."""
	return flakelock.frozen_release_original(base) and new == {**base, "ref": context.RELEASE_BRANCH}
