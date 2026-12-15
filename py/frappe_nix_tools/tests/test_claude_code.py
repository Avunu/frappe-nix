"""The claude-code module (docs/app-standards/spec.md §2.22): .claude/settings.json's hook entry
(json-merge), .claude/hooks/prek-pre-commit.sh (whole, executable), the .gitignore line, their
retraction, and the hook script itself: which commands it acts on, which files and message it
hands prek, and what Claude sees when prek fails."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from frappe_nix_tools.common.report import ConfigError
from frappe_nix_tools.scaffold import claude_code
from frappe_nix_tools.scaffold import render as rendering
from scaffold_helpers import AppCase, git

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


def rendered_script() -> str:
	return rendering.environment().get_template("claude/hooks/prek-pre-commit.sh").render()


class TestSettingsMerge(unittest.TestCase):
	def test_a_new_file_holds_only_the_hook(self):
		self.assertEqual(claude_code.merge(None, WANTED), {"hooks": {"PreToolUse": [WANTED]}})
		self.assertEqual(
			WANTED,
			{
				"matcher": "Bash",
				"hooks": [
					{
						"type": "command",
						"command": 'bash "$CLAUDE_PROJECT_DIR/.claude/hooks/prek-pre-commit.sh"',
						"timeout": 600,
					}
				],
			},
		)

	def test_the_apps_keys_and_hooks_stay_and_it_round_trips(self):
		merged = claude_code.merge(APPS_OWN, WANTED)
		self.assertEqual(merged["hooks"]["PreToolUse"], [*APPS_OWN["hooks"]["PreToolUse"], WANTED])
		self.assertEqual(
			{k: v for k, v in merged.items() if k != "hooks"},
			{"permissions": APPS_OWN["permissions"], "env": {"FOO": "1"}},
		)
		self.assertEqual(merged["hooks"]["PostToolUse"], APPS_OWN["hooks"]["PostToolUse"])
		self.assertEqual(claude_code.merge(merged, WANTED), merged, "a second merge changes nothing")
		self.assertEqual(claude_code.merge(merged, None), APPS_OWN, "retracting leaves the app's file")
		self.assertEqual(claude_code.merge(APPS_OWN, None), APPS_OWN)
		self.assertEqual(claude_code.merge({"hooks": {"PreToolUse": [WANTED]}}, None), {})

	def test_a_stale_or_shared_entry_is_replaced_and_the_apps_hook_kept(self):
		stale = {"matcher": "Bash", "hooks": [{**WANTED["hooks"][0], "timeout": 60}]}
		shared = {
			"matcher": "Bash",
			"hooks": [{"type": "command", "command": "./mine.sh"}, {**WANTED["hooks"][0], "timeout": 5}],
		}
		merged = claude_code.merge({"hooks": {"PreToolUse": [stale, shared]}}, WANTED)
		self.assertEqual(
			merged["hooks"]["PreToolUse"],
			[{"matcher": "Bash", "hooks": [{"type": "command", "command": "./mine.sh"}]}, WANTED],
		)
		# The one it renders, wherever the app moved it, stays where it is.
		doc = {"hooks": {"PreToolUse": [WANTED, *APPS_OWN["hooks"]["PreToolUse"]]}}
		self.assertEqual(claude_code.merge(doc, WANTED), doc)

	def test_a_shape_it_cannot_merge_into_is_exit_2(self):
		for doc in ([], {"hooks": []}, {"hooks": {"PreToolUse": {}}}):
			with self.subTest(doc=doc), self.assertRaises(ConfigError):
				claude_code.merge(doc, WANTED)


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
		self.assertEqual(self.read(SCRIPT), rendered_script())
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


FAKE_PREK = """
# Records each run; with PREK_FAIL set, fails like validate_copyright.
{ printf 'prek'; printf ' %s' "$@"; echo; } >> "$PREK_LOG"
prev=""
for a in "$@"; do
	if [ "$prev" = --commit-msg-filename ]; then { echo "message:"; cat "$a"; } >> "$PREK_LOG"; fi
	prev=$a
done
if [ -n "${PREK_STAMP:-}" ] && [ "${4:-}" = --files ]; then
	# Like validate_copyright on a new file: it adds the header, and prek, which only asks
	# `git diff`, does not see the untracked file change.
	printf '# Copyright\n' | cat - "$PREK_STAMP" > "$PREK_STAMP.new" && mv "$PREK_STAMP.new" "$PREK_STAMP"
fi
if [ -n "${PREK_FAIL:-}" ]; then
	echo "validate_copyright.......................................................Failed"
	echo "- hook id: validate_copyright"
	echo "new.py: missing copyright header"
	exit 1
fi
echo "all hooks passed"
"""


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class TestHookScript(unittest.TestCase):
	"""The rendered script, run as Claude Code runs it, against a fake prek on PATH (with
	frappe-nix beside it: the dev shell)."""

	def setUp(self) -> None:
		self._tmp = tempfile.TemporaryDirectory()
		self.addCleanup(self._tmp.cleanup)
		tmp = Path(self._tmp.name)
		self.script = tmp / "prek-pre-commit.sh"
		self.script.write_text(rendered_script())
		self.bin = tmp / "bin"
		self.bin.mkdir()
		# The build sandbox has no /usr/bin/env: the fakes name bash by its path.
		shebang = f"#!{shutil.which('bash')}"
		(self.bin / "prek").write_text(shebang + FAKE_PREK)
		(self.bin / "frappe-nix").write_text(shebang + "\n")
		for f in self.bin.iterdir():
			f.chmod(0o755)
		self.log = tmp / "prek.log"
		self.repo = tmp / "app"
		self.repo.mkdir()
		git(self.repo, "init", "-q")
		for rel, text in {
			".pre-commit-config.yaml": "repos: []\n",
			".gitignore": "ignored.py\n",
			"kept.py": "a\n",
			"gone.py": "b\n",
			"edited.py": "c\n",
		}.items():
			(self.repo / rel).write_text(text)
		git(self.repo, "add", "-A")
		git(self.repo, "commit", "-qm", "init")
		(self.repo / "gone.py").unlink()
		(self.repo / "edited.py").write_text("c2\n")
		(self.repo / "new.py").write_text("n\n")
		(self.repo / "ignored.py").write_text("i\n")
		(self.repo / "staged.py").write_text("s\n")
		git(self.repo, "add", "staged.py")

	def run_hook(
		self,
		command: str,
		*,
		fail: bool = False,
		path: str | None = None,
		cwd: Path | None = None,
		stamp: str | None = None,
	):
		payload = {
			"session_id": "s",
			"cwd": str(cwd or self.repo),
			"hook_event_name": "PreToolUse",
			"tool_name": "Bash",
			"tool_input": {"command": command, "description": "x"},
		}
		env = {
			**os.environ,
			"PATH": path if path is not None else f"{self.bin}{os.pathsep}{os.environ['PATH']}",
			"PREK_LOG": str(self.log),
			"TMPDIR": self._tmp.name,
		}
		env.pop("PREK_FAIL", None)
		env.pop("PREK_STAMP", None)
		if stamp:
			env["PREK_STAMP"] = str(self.repo / stamp)
		if fail:
			env["PREK_FAIL"] = "1"
		return subprocess.run(
			["bash", str(self.script)],
			input=json.dumps(payload),
			capture_output=True,
			text=True,
			env=env,
			cwd=self._tmp.name,
			check=False,
		)

	def runs(self) -> list[str]:
		return self.log.read_text().splitlines() if self.log.exists() else []

	def parse(self, command: str) -> str:
		return subprocess.run(
			["bash", str(self.script), "--parse", "--cwd", "/w", "--command", command],
			capture_output=True,
			text=True,
			check=True,
		).stdout

	def test_which_commands_are_commits(self):
		heredoc = (
			'git commit -m "$(cat <<\'EOF\'\nfix(sync): keep (parens), "quotes" and $HOME\n\nBody.\nEOF\n)"'
		)
		cases = {
			'git commit -m "fix: x"': "commit dir=/w files=staged message=text\n| fix: x\n",
			'git add -A && git commit -m "a" -m "b"': "commit dir=/w files=all message=text\n| a\n| \n| b\n",
			"git -C sub commit -am wip": "commit dir=/w/sub files=all message=text\n| wip\n",
			"cd app && git commit": "commit dir=/w/app files=staged message=none\n",
			"git -c core.hooksPath=/dev/null --no-pager commit --no-verify -qm ok": (
				"commit dir=/w files=staged message=text\n| ok\n"
			),
			"FOO=1 git commit file.py -m x": "commit dir=/w files=all message=text\n| x\n",
			"git commit -m x -- a.py": "commit dir=/w files=all message=text\n| x\n",
			'git commit -m "$MSG"': "commit dir=/w files=staged message=unknown\n",
			"git commit -F missing.txt": "commit dir=/w files=staged message=unknown\n",
			"git commit -F - <<'EOF'\nchore: stdin\nEOF": "commit dir=/w files=staged message=text\n| chore: stdin\n",
			"git commit --amend --no-edit": "commit dir=/w files=staged message=none\n",
			"git commit --fixup HEAD": "commit dir=/w files=staged message=none\n",
			heredoc: 'commit dir=/w files=staged message=text\n| fix(sync): keep (parens), "quotes" and $HOME\n| \n| Body.\n',
			'(cd x; git commit -m "a;b") 2>&1 | tail -3': "commit dir=/w/x files=staged message=text\n| a;b\n",
			# Not commits.
			"git commit-tree HEAD^{tree}": "",
			'echo "git commit -m x"': "",
			"cat <<EOF\ngit commit -m x\nEOF": "",
			"git log --grep commit": "",
			"ls # git commit": "",
		}
		for command, want in cases.items():
			with self.subTest(command=command):
				self.assertEqual(self.parse(command), want)

	def test_a_chained_add_checks_every_changed_file(self):
		r = self.run_hook('git add -A && git commit -m "fix: x"')
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertEqual(r.stdout, "")
		files, msg = self.runs()[0], self.runs()[1:]
		self.assertEqual(files, "prek run --color never --files staged.py edited.py new.py")
		self.assertEqual(
			msg,
			[
				f"prek run --color never --stage commit-msg --commit-msg-filename {msg[0].rsplit(' ', 1)[1]}",
				"message:",
				"fix: x",
			],
		)

	def test_a_plain_commit_checks_the_staged_files(self):
		r = self.run_hook("git commit --amend --no-edit")
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertEqual(self.runs(), ["prek run --color never --files staged.py"])

	def test_a_failure_blocks_with_prek_output_whatever_no_verify_says(self):
		r = self.run_hook('git add -A && git commit --no-verify -m "fix: x"', fail=True)
		self.assertEqual(r.returncode, 2)
		self.assertIn("validate_copyright", r.stderr)
		self.assertIn("new.py: missing copyright header", r.stderr)
		self.assertIn("`git add` them again", r.stderr)
		self.assertIn("Don't bypass the hooks with --no-verify", r.stderr)

	def test_a_hook_that_rewrites_a_new_file_fails_even_when_prek_passes(self):
		r = self.run_hook('git add -A && git commit -m "fix: x"', stamp="new.py")
		self.assertEqual(r.returncode, 2, r.stderr)
		self.assertIn("The hooks rewrote: new.py", r.stderr)
		self.assertTrue((self.repo / "new.py").read_text().startswith("# Copyright"))

	def test_other_commands_and_other_repositories_are_left_alone(self):
		for command in ("ls -la", "git status", "git commit-tree x", 'echo "git commit"'):
			with self.subTest(command=command):
				r = self.run_hook(command, fail=True)
				self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
		plain = Path(self._tmp.name) / "plain"
		plain.mkdir()
		git(plain, "init", "-q")
		(plain / "x.py").write_text("x\n")
		r = self.run_hook("git add -A && git commit -m x", fail=True, cwd=plain)
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertEqual(self.runs(), [], "a repository without .pre-commit-config.yaml is not checked")

	def test_nothing_to_check_runs_nothing(self):
		git(self.repo, "reset", "-q", "--hard")
		git(self.repo, "clean", "-qfd")
		r = self.run_hook("git commit --allow-empty --no-edit", fail=True)
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertEqual(self.runs(), [])

	def test_without_prek_or_a_dev_shell_it_warns_and_lets_the_commit_run(self):
		bare = Path(self._tmp.name) / "bare"
		bare.mkdir()
		for tool in ("bash", "git", "cat", "mktemp", "rm", "tail"):
			found = shutil.which(tool)
			if found:
				(bare / tool).symlink_to(found)
		r = self.run_hook('git add -A && git commit -m "fix: x"', fail=True, path=str(bare))
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertIn("no prek, direnv or nix on PATH", json.loads(r.stdout)["systemMessage"])


if __name__ == "__main__":
	unittest.main()
