"""The claude-code module, standards-core's optional core module that frappe-nix opts into
(docs/app-standards/spec.md §2.22): .claude/settings.json's hook entry (json-merge),
.claude/hooks/prek-pre-commit.sh (whole, executable), the .gitignore line frappe-nix's block
appends, and their retraction, through ``frappe-nix sync``. The merge and the hook script
itself are the core's, tested there (devops-nix standards/tests/test_claude_code.py)."""

import json
import unittest

from scaffold_helpers import AppCase, git
from standards_core.scaffold import claude_code

SCRIPT = claude_code.SCRIPT
SETTINGS = claude_code.SETTINGS
WANTED = claude_code.group({"claude-code": {"timeout": 600}})
# What an app may already have in its settings: its own hooks and settings stay its own.
APPS_OWN = {
	"permissions": {"allow": ["Bash(yarn test:*)"]},
	"hooks": {
		"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "./lint-edit.sh"}]}],
		"PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo done"}]}],
	},
	"env": {"FOO": "1"},
}


class ClaudeCase(AppCase):
	"""An app on ``recommended`` (hook modules on), with ``claude-code`` turned on."""

	on = "claude-code.enable = true\n"

	def setUp(self) -> None:
		super().setUp()
		self.table(self.on)
		self.commit()

	def sync(self) -> tuple[int, str]:
		code, out, err = self.fn("sync", "--write")
		return code, out + err

	def executable(self, rel: str) -> bool:
		return bool((self.root / rel).stat().st_mode & 0o100)


class TestModule(ClaudeCase):
	def test_sync_renders_both_files_and_the_gitignore_line(self):
		self.synced()
		self.assertTrue(self.read(SCRIPT).startswith("#!/usr/bin/env bash\n# frappe-nix:managed"))
		self.assertTrue(self.executable(SCRIPT))
		self.assertEqual(git(self.root, "ls-files", "-s", SCRIPT).split()[0], "100755")
		self.assertEqual(json.loads(self.read(SETTINGS)), {"hooks": {"PreToolUse": [WANTED]}})
		self.assertIn("\n/.claude/settings.local.json\n", self.read(".gitignore"))
		before = self.snapshot()
		self.assertEqual(self.sync()[0], 0)
		self.assertEqual(self.snapshot(), before, "a second sync changed bytes")

	def test_timeout_is_a_parameter(self):
		self.table("claude-code.timeout = 900\n")
		self.synced()
		self.assertEqual(
			json.loads(self.read(SETTINGS))["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"], 900
		)

	def test_a_lost_executable_bit_is_drift_sync_restores(self):
		self.synced()
		(self.root / SCRIPT).chmod(0o644)
		code, out = self.check()
		self.assertEqual(code, 1, out)
		self.assertIn(f"{SCRIPT} (whole): not executable", out)
		self.assertEqual(self.sync()[0], 0)
		self.assertTrue(self.executable(SCRIPT))
		self.assertEqual(self.check()[0], 0)

	def test_an_edited_script_is_drift(self):
		self.synced()
		self.write(SCRIPT, self.read(SCRIPT).replace("exit 2", "exit 0"))
		code, out = self.check()
		self.assertEqual(code, 1, out)
		self.assertIn(f"{SCRIPT} (whole): differs", out)

	def test_the_apps_own_settings_stay(self):
		self.write(SETTINGS, json.dumps(APPS_OWN, indent=2) + "\n")
		self.commit()
		self.synced()
		doc = json.loads(self.read(SETTINGS))
		self.assertEqual(claude_code.merge(doc, None), APPS_OWN)
		self.assertEqual(doc["hooks"]["PreToolUse"][-1], WANTED)
		# Removing the hook by hand is drift; sync puts it back and keeps the rest.
		self.write(SETTINGS, json.dumps(APPS_OWN) + "\n")
		code, out = self.check()
		self.assertEqual(code, 1, out)
		self.assertIn(f"{SETTINGS} (json-merge): managed keys differ", out)
		self.assertEqual(self.sync()[0], 0)
		self.assertEqual(json.loads(self.read(SETTINGS)), doc)

	def test_turning_it_off_retracts_and_back_on_restores(self):
		self.write(SETTINGS, json.dumps(APPS_OWN, indent=2) + "\n")
		self.commit()
		self.synced()
		before = self.snapshot()
		self.write("pyproject.toml", self.read("pyproject.toml").replace(self.on, ""))
		code, out = self.sync()
		self.assertEqual(code, 0, out)
		self.assertFalse((self.root / SCRIPT).exists())
		self.assertEqual(json.loads(self.read(SETTINGS)), APPS_OWN)
		self.assertNotIn("settings.local.json", self.read(".gitignore"))
		self.fake_locks()
		self.commit()
		self.assertEqual(self.check()[0], 0)
		self.table(self.on)
		self.assertEqual(self.sync()[0], 0)
		after = self.snapshot()
		for path in sorted(set(before) | set(after)):
			if path in ("yarn.lock", "tools/uv.lock"):
				continue
			self.assertEqual(after.get(path), before.get(path), path)
		self.assertTrue(self.executable(SCRIPT))

	def test_a_settings_file_that_held_only_the_hook_goes(self):
		self.synced()
		self.write(
			"pyproject.toml", self.read("pyproject.toml").replace(self.on, "claude-code.enable = false\n")
		)
		code, out = self.sync()
		self.assertEqual(code, 0, out)
		self.assertFalse((self.root / SETTINGS).exists())
		self.assertFalse((self.root / SCRIPT).exists())
		self.fake_locks()
		self.commit()
		self.assertEqual(self.check()[0], 0)

	def test_invalid_settings_while_on_is_exit_2(self):
		self.write(SETTINGS, '{"hooks": []}\n')
		self.commit()
		code, out = self.sync()
		self.assertEqual(code, 2, out)
		self.assertIn("hooks is not an object", out)


class TestOffByDefault(AppCase):
	def test_recommended_renders_nothing_and_leaves_an_apps_settings(self):
		self.write(SETTINGS, '{"hooks": []}\n')
		self.commit()
		self.synced()
		self.assertFalse((self.root / SCRIPT).exists())
		self.assertEqual(self.read(SETTINGS), '{"hooks": []}\n')
		self.assertNotIn("settings.local.json", self.read(".gitignore"))


class TestNothingToRun(ClaudeCase):
	"""On over a profile with no hook module, there is no .pre-commit-config.yaml for the hook to
	run: neither file is rendered (the .gitignore line is, with the module)."""

	profile = "minimal"

	def test_minimal(self):
		self.synced()
		self.assertFalse((self.root / ".pre-commit-config.yaml").exists())
		self.assertFalse((self.root / SCRIPT).exists())
		self.assertFalse((self.root / SETTINGS).exists())


if __name__ == "__main__":
	unittest.main()
