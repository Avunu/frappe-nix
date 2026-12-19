"""The fixture contexts of spec §7 N3: the shapes of app the fleet has, which every template
must render for. ``frappe-nix profile validate`` renders an org profile against each (§5.13),
and frappe-nix's standards-manifest check (tests/standards/sync-contexts.py) syncs each under
every profile. The app is named ``ctx_app``.

The same contexts are standards-core's fixture checkouts (``FIXTURES``, ``Product.fixtures``;
nix-devops standards/DESIGN.md §3.4), written by ``write`` (``hooks.write_fixture``) as
``frappe-nix profile validate``'s throwaway app is.
"""

import json
from pathlib import Path
from types import MappingProxyType

from standards_core.product import Fixture

from frappe_nix_tools.common import config

APP = "ctx_app"

SPA_ROOT = (
	'typescript.spa = [{ root = ".", include = ["ctx_app/public/js/app/**"], tsconfig = "tsconfig.json",'
	' check = "vue-tsc --noEmit -p tsconfig.json" }]\n'
)
SPA_PORTAL = (
	'typescript.spa = [{ root = "portal", include = ["portal/src/**"], tsconfig = "portal/tsconfig.json",'
	' check = "vue-tsc --noEmit -p portal/tsconfig.json" }]\n'
)

# name: (extra [tool.frappe-nix] lines, required_apps, files)
CONTEXTS = {
	"plain": ("", [], {}),
	"erpnext+hrms": ('siblings = ["erpnext", "hrms"]\n', ["erpnext", "hrms"], {}),
	"scss": ("", [], {"ctx_app/public/scss/a.scss": "a { color: red; }\n"}),
	"nested-frontend": (
		"",
		[],
		{
			"frontend/package.json": '{"name": "fe"}\n',
			"frontend/vite.config.ts": "export default {};\n",
			"package.json": '{"name": "ctx-app", "scripts": {"build": "cd frontend && yarn build"}}\n',
		},
	),
	"spa-root": (
		SPA_ROOT,
		[],
		{
			"tsconfig.json": "{}\n",
			"vite.config.ts": "export default {};\n",
			"ctx_app/public/js/app/main.ts": "export {};\n",
			"package.json": '{"name": "ctx-app", "scripts": {"build": "vite build"}}\n',
		},
	),
	"spa-portal": (
		SPA_PORTAL,
		[],
		{
			"portal/tsconfig.json": "{}\n",
			"portal/src/main.ts": "export {};\n",
			"package.json": '{"name": "ctx-app", "scripts": {"build": "vite build --config portal/vite.config.ts"}}\n',
		},
	),
	"docs-site": ("", [], {"docs-site/package.json": '{"name": "docs"}\n'}),
	"pilot-assets": ("pilot-assets.enable = true\n", [], {}),
	"vite": (
		"",
		[],
		{
			"vite.config.ts": "export default {};\n",
			"ctx_app/public/js/x.bundle.ts": "export {};\n",
			"ctx_app/ctx_app/doctype/a/a.js": "frappe.ui.form.on('A', {});\n",
			"ctx_app/www/p.js": "frappe.ready(() => {});\n",
			# test_ts and unit_tests: tsconfig.test.json and the test:unit script.
			"test/unit/a.test.ts": "export {};\n",
			"package.json": '{"name": "ctx-app", "scripts": {"build": "vite build"}}\n',
		},
	),
}


# The modules a context needs on under the profile alone: pilot-assets needs ci and
# releases (§8.2), so a profile that leaves either off skips it.
_REQUIRES = {"pilot-assets": config.NEEDS["pilot-assets"]}


def _fixture(name: str, extra: str, required: list[str], files: dict[str, str]) -> Fixture:
	hooks = f'app_title = "Ctx App"\nrequired_apps = {json.dumps(required)}\n'
	return Fixture(
		table=extra,
		files=MappingProxyType({f"{APP}/hooks.py": hooks, **files}),
		requires=_REQUIRES.get(name, ()),
	)


FIXTURES = MappingProxyType({name: _fixture(name, *context) for name, context in CONTEXTS.items()})


def pyproject(profile: str, extra: str) -> str:
	"""The throwaway app's ``pyproject.toml``: ``[tool.frappe-nix]`` naming ``profile``."""
	return (
		f'[project]\nname = "{APP}"\ndescription = "Ctx App"\ndynamic = ["version"]\n\n'
		f'[tool.frappe-nix]\nschema = 1\nprofile = "{profile}"\nfrappe-major = 16\n' + extra
	)


# A throwaway's flake.lock: frappe-nix locked at one made-up commit, as standards-core's
# conformance check fakes it after the first sync (standards_core.testing.fakes.flake_lock: its
# REV, the owner lowercased), so the
# caller workflows pin the same commit on every render of the throwaway.
LOCK_REV = "a" * 40
_OWNER, _REPO = "Avunu/frappe-nix".lower().split("/")
LOCK = {
	"nodes": {
		"frappe-nix": {
			"locked": {
				"type": "github",
				"owner": _OWNER,
				"repo": _REPO,
				"rev": LOCK_REV,
				"narHash": "sha256-x",
			},
			"original": {"type": "github", "owner": _OWNER, "repo": _REPO, "ref": "release"},
		},
		"root": {"inputs": {"frappe-nix": "frappe-nix"}},
	},
	"root": "root",
	"version": 7,
}


def write(root: Path, name: str, fixture: Fixture, profile: str) -> None:
	"""``hooks.write_fixture``: the app's ``pyproject.toml`` naming ``profile``, its package,
	a ``flake.lock`` (``LOCK``) and the context's files."""
	(root / APP).mkdir(parents=True, exist_ok=True)
	(root / "flake.lock").write_text(json.dumps(LOCK, indent=2) + "\n")
	(root / "pyproject.toml").write_text(pyproject(profile, fixture.table))
	(root / APP / "__init__.py").write_text('__version__ = "16.0.0"\n')
	for rel, text in fixture.files.items():
		path = root / rel
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(text)
