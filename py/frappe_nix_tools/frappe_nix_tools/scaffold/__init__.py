"""frappe-nix's halves of the managed-file engine behind ``frappe-nix sync``
(docs/app-standards/spec.md §2, §3). standards-core builds and applies the plan
(``standards_core.scaffold``); frappe-nix's handlers and hooks (``frappe_nix_tools.plugin``)
read these:

- ``manifest``: the union of ``frappe_nix_tools/data/manifest.d/*.json`` (entries, the retire
  list and the floors), plus the org profile's ``[[extra-files]]`` and ``[[retire]]``;
- ``discover`` and ``context``: the facts read from the tracked tree and the template context,
  built on the resolved configuration (``frappe_nix_tools.common.config``);
- ``render``, ``floors``, ``blocks``, ``tomlmerge``, ``package_json`` and ``configs``: the
  templates, floors, headers and the merged and block-managed files;
- ``engine``: the app and its configuration, its flake inputs and lock, and the path rule
  every rendered path passes;
- ``bootstrap``: the flake's inputs and the node-lock seeds of the two phases around the plan.
"""
