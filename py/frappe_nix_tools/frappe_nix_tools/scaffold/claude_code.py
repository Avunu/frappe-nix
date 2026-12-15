"""The ``claude-code`` module's share of ``.claude/settings.json`` and ``.gitignore``
(docs/app-standards/managed-files.md, "Claude Code"; spec §2.22).

``.claude/settings.json`` is json-merge, and the module's key group is one PreToolUse hook:
every hook whose ``command`` runs :data:`SCRIPT` is the module's, and nothing else in the file
is. ``merge`` sets that hook to the one matcher group ``group`` renders, in place when the file
already holds it, else appended to ``hooks.PreToolUse``, and drops every other hook that runs the
script (a stale timeout, a hand-edited copy); with ``None`` it only drops them. A matcher
group that held the module's hook beside the app's own keeps the app's; ``PreToolUse`` and
``hooks`` go when nothing else is left in them. So an app's own hooks, permissions, env and
every other setting stay the app's, and turning the module off leaves the file as the app
would have had it without the module (deleted, when it held nothing else).
"""

import copy
from typing import Any

from frappe_nix_tools.common.report import ConfigError

SETTINGS = ".claude/settings.json"
SCRIPT = ".claude/hooks/prek-pre-commit.sh"
# Through bash, so a checkout that lost the executable bit (core.fileMode = false) still runs it.
COMMAND = f'bash "$CLAUDE_PROJECT_DIR/{SCRIPT}"'
# The .gitignore block's lines while the module is on: Claude Code's per-developer settings.
GITIGNORE = (
	"\n# Claude Code: each developer's own settings and permissions (module claude-code); the\n"
	"# project's are in .claude/settings.json.\n"
	"/.claude/settings.local.json\n"
)


def group(cfg: Any) -> dict:
	"""The matcher group the module renders into ``hooks.PreToolUse``."""
	return {
		"matcher": "Bash",
		"hooks": [{"type": "command", "command": COMMAND, "timeout": cfg["claude-code"]["timeout"]}],
	}


def _ours(hook: Any) -> bool:
	return isinstance(hook, dict) and isinstance(hook.get("command"), str) and SCRIPT in hook["command"]


def merge(doc: Any, wanted: dict | None, path: str = SETTINGS) -> dict:
	"""``doc`` (the parsed file, ``None`` when there is none) with the module's hook set to
	``wanted``, or removed when it is ``None``. A shape the merge can't keep the app's keys in
	(not an object, ``hooks`` not an object, ``PreToolUse`` not a list) is exit 2."""
	if doc is None:
		doc = {}
	if not isinstance(doc, dict):
		raise ConfigError(f"{path} is not a JSON object")
	out = copy.deepcopy(doc)
	hooks = out.get("hooks", {})
	if not isinstance(hooks, dict):
		raise ConfigError(f"{path}: hooks is not an object")
	pre = hooks.get("PreToolUse", [])
	if not isinstance(pre, list):
		raise ConfigError(f"{path}: hooks.PreToolUse is not a list")
	kept: list = []
	placed = False
	for entry in pre:
		if wanted is not None and not placed and entry == wanted:
			kept.append(entry)
			placed = True
			continue
		inner = entry.get("hooks") if isinstance(entry, dict) else None
		if isinstance(inner, list) and any(_ours(h) for h in inner):
			rest = [h for h in inner if not _ours(h)]
			if rest:
				kept.append({**entry, "hooks": rest})
			continue
		kept.append(entry)
	if wanted is not None and not placed:
		kept.append(copy.deepcopy(wanted))
	if kept == pre:
		return out
	if kept:
		hooks["PreToolUse"] = kept
	else:
		hooks.pop("PreToolUse", None)
	if hooks:
		out["hooks"] = hooks
	else:
		out.pop("hooks", None)
	return out
