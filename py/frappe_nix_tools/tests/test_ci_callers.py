"""The rendered CI callers (spec §4.7, S36, S39; §7 N4 "Callers contain only enabled gates" and
"schedules").

Each test syncs a throwaway app offline and reads the rendered ``.github/`` as YAML. Turning a
gate's module off must remove exactly that gate's caller job (the all-on file with the job's
block removed), or the whole caller file of a workflow module; the context names stay
``ci / <gate>`` because every caller job is named ``ci``.
"""

import copy
import json
import unittest
from pathlib import Path

import yaml
from scaffold_helpers import AppCase, flake_lock

# Every gate on: listing (marketplace) and repo-policy need an org profile's values.
EVERYTHING = """schema = 1
name = "everything"
description = "Every gate and workflow on (a test fixture)"
extends = "recommended@1.0"

[org]
publisher = "Example Org"
email = "apps@example.org"
license = "MIT"
github-owner = "example-org"
website-url = "https://example.org/apps/{app}/"
docs-url = "https://{app_hyphen}.docs.example.org/"

[org.brand]
tile-color = "#336699"

[repo-policy]
enable = true

[pilot-assets]
enable = true

[listing]
enable = true
publish = true
registry-fork = "example-org/marketplace"
"""

TS = "export const answer: number = 42;\n"
WORKFLOWS = ".github/workflows"


def load(path: Path) -> dict:
	return yaml.safe_load(path.read_text())


def on(doc: dict) -> dict:
	# PyYAML reads the bare key `on` as the boolean True.
	return doc.get("on", doc.get(True))


class CallerCase(AppCase):
	profile = "./.standards-profile"

	def setUp(self) -> None:
		super().setUp()
		self.write(".standards-profile/profile.toml", EVERYTHING)
		self.base = self.read("pyproject.toml")
		self.write("flake.lock", json.dumps(flake_lock(["frappe"])))
		self.write("scripts/build.ts", TS)
		self.commit()

	def render(self, table: str = "") -> dict[str, dict]:
		"""Sync with ``table`` added to ``[tool.frappe-nix]``; the rendered .github files as YAML."""
		self.write("pyproject.toml", self.base + table)
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		out = {}
		for path in sorted((self.root / ".github").rglob("*.yml")):
			out[path.relative_to(self.root).as_posix()] = load(path)
		return out


class TestGates(CallerCase):
	def test_every_gate_is_a_caller_job_named_ci(self) -> None:
		files = self.render()
		ci = files[f"{WORKFLOWS}/ci.yml"]
		self.assertEqual(list(ci["jobs"]), ["lint", "typecheck", "test", "marketplace"])
		for gate, job in ci["jobs"].items():
			self.assertEqual(job["name"], "ci", gate)
			self.assertRegex(
				job["uses"], rf"^Avunu/frappe-nix/\.github/workflows/app-{gate}\.yml@[0-9a-f]{{40}}$"
			)
			# test's own test-report job comments on the pull request, and its test job pushes to
			# a niks3 binary cache with its OIDC token (S15).
			if gate == "test":
				expected = {"contents": "read", "pull-requests": "write", "id-token": "write"}
			else:
				expected = {"contents": "read", "pull-requests": "read"}
			self.assertEqual(job["permissions"], expected)
			self.assertEqual(job["with"]["integration-branch"], "develop")
		for name in ("pr-policy", "release", "deps", "nightly", "assets"):
			self.assertIn(f"{WORKFLOWS}/{name}.yml", files)
		self.assertIn(".github/dependabot.yml", files)
		self.assertIn(".github/zizmor.yml", files)
		policy = files[f"{WORKFLOWS}/pr-policy.yml"]
		self.assertEqual(on(policy)["pull_request"]["types"], ["opened", "edited", "synchronize", "reopened"])
		self.assertEqual(list(policy["jobs"]), ["ci"])

	def test_turning_a_gate_off_removes_exactly_its_job(self) -> None:
		full = self.render()
		for module, gate in (("typescript", "typecheck"), ("listing", "marketplace")):
			with self.subTest(module=module):
				off = self.render(f"[tool.frappe-nix.{module}]\nenable = false\n")
				expected = copy.deepcopy(full[f"{WORKFLOWS}/ci.yml"])
				del expected["jobs"][gate]
				self.assertEqual(off[f"{WORKFLOWS}/ci.yml"], expected)

	def test_tests_off_keeps_test_while_python_types_or_nix_lint_need_the_shell(self) -> None:
		files = self.render("[tool.frappe-nix.tests]\nenable = false\n")
		self.assertIn("test", files[f"{WORKFLOWS}/ci.yml"]["jobs"])
		files = self.render(
			"[tool.frappe-nix.tests]\nenable = false\n[tool.frappe-nix.python-types]\nenable = false\n"
			"[tool.frappe-nix.nix-lint]\nenable = false\n"
		)
		self.assertNotIn("test", files[f"{WORKFLOWS}/ci.yml"]["jobs"])
		self.assertIs(files[f"{WORKFLOWS}/nightly.yml"]["jobs"]["nightly"]["with"]["run-integration"], False)

	def test_workflow_modules_remove_their_files(self) -> None:
		cases = (
			# releases needs commits: both go, and with them pr-policy.yml and release.yml.
			(
				"[tool.frappe-nix.commits]\nenable = false\n[tool.frappe-nix.releases]\nenable = false\n"
				"[tool.frappe-nix.pilot-assets]\nenable = false\n",
				["pr-policy.yml", "release.yml", "assets.yml"],
			),
			(
				"[tool.frappe-nix.releases]\nenable = false\n[tool.frappe-nix.pilot-assets]\nenable = false\n",
				["release.yml", "assets.yml"],
			),
			("[tool.frappe-nix.dependabot]\nenable = false\n", ["deps.yml", "../dependabot.yml"]),
			("[tool.frappe-nix.ci]\nnightly = false\n", ["nightly.yml"]),
		)
		full = set(self.render())
		for table, gone in cases:
			with self.subTest(table=table):
				files = set(self.render(table))
				removed = {
					str(Path(f"{WORKFLOWS}/{g}")).replace(".github/workflows/../", ".github/") for g in gone
				}
				self.assertEqual(full - files, removed)

	def test_autofix_is_off_until_asked_for(self) -> None:
		self.assertNotIn(f"{WORKFLOWS}/autofix.yml", self.render())
		files = self.render("[tool.frappe-nix.ci]\nautofix = true\n")
		job = files[f"{WORKFLOWS}/autofix.yml"]["jobs"]["ci"]
		self.assertIn("app-autofix.yml@", job["uses"])
		self.assertEqual(job["permissions"]["contents"], "write")
		self.assertEqual(job["with"]["dispatch"].split(), ["ci.yml", "pr-policy.yml"])
		self.assertNotIn("APP_ID", job["secrets"])
		app = self.render(
			'[tool.frappe-nix.ci]\nautofix = true\n[tool.frappe-nix.ci.github-app]\napp-id = "ID"\nprivate-key = "KEY"\n'
		)
		secrets = app[f"{WORKFLOWS}/autofix.yml"]["jobs"]["ci"]["secrets"]
		self.assertEqual(secrets["APP_PRIVATE_KEY"], "${{ secrets.KEY }}")

	def test_autofix_file_ends_on_its_last_line(self) -> None:
		# prek's oxfmt hook strips a trailing blank line; autofix then pushes that change to .github,
		# which it refuses, and `ci / lint` fails. The rendered file must already be the formatter's.
		self.render("[tool.frappe-nix.ci]\nautofix = true\n")
		text = (self.root / WORKFLOWS / "autofix.yml").read_text()
		self.assertTrue(text.endswith("\n"), repr(text[-40:]))
		self.assertFalse(text.endswith("\n\n"), repr(text[-40:]))

	def test_ci_off_renders_no_caller(self) -> None:
		files = self.render(
			"[tool.frappe-nix.ci]\nenable = false\n[tool.frappe-nix.pilot-assets]\nenable = false\n"
		)
		self.assertEqual([f for f in files if f.startswith(WORKFLOWS)], [])

	def test_release_inputs_follow_the_profile(self) -> None:
		files = self.render()
		release = files[f"{WORKFLOWS}/release.yml"]["jobs"]["release"]
		self.assertEqual(release["with"]["release-branch"], "version-16")
		self.assertIs(release["with"]["pilot-assets"], True)
		self.assertEqual(release["with"]["registry-fork"], "example-org/marketplace")
		self.assertIn("REGISTRY_TOKEN", release["secrets"])
		files = self.render('[tool.frappe-nix.releases]\nbranching = "main+tags"\n')
		release = files[f"{WORKFLOWS}/release.yml"]["jobs"]["release"]
		self.assertEqual(release["with"]["release-branch"], "")
		self.assertEqual(on(files[f"{WORKFLOWS}/ci.yml"])["push"]["branches"], ["main"])
		self.assertIn("refs/tags/v", files[f"{WORKFLOWS}/assets.yml"]["jobs"]["assets"]["if"])


class TestPorts(CallerCase):
	"""``ports``: port.yml and the port skill, on the branch of either Frappe version."""

	def test_off_by_default(self) -> None:
		self.assertNotIn(f"{WORKFLOWS}/port.yml", self.render())
		self.assertFalse((self.root / ".claude/skills/port/SKILL.md").exists())

	def test_the_copyright_hook_leaves_the_skill_alone(self) -> None:
		"""A stamp above a skill's front matter breaks the skill, and the sync takes it out again."""
		self.render(
			"[tool.frappe-nix.test-utils]\nenable = true\n\n"
			'[tool.frappe-nix.ports]\nenable = true\nto = ["develop"]\n'
		)
		doc = load(self.root / ".pre-commit-config.yaml")
		(hook,) = [h for r in doc["repos"] for h in r["hooks"] if h["id"] == "validate_copyright"]
		self.assertTrue((self.root / ".claude/skills/port/SKILL.md").is_file())
		self.assertRegex(".claude/skills/port/SKILL.md", hook["exclude"])
		self.assertNotRegex("my_app/hooks.py", hook["exclude"])

	def test_the_hotfix_branch(self) -> None:
		self.write(
			"pyproject.toml",
			self.base.replace(
				"[tool.frappe-nix]\n",
				'[tool.frappe-nix]\nintegration-branch = "version-16-hotfix"\n',
				1,
			),
		)
		self.base = self.read("pyproject.toml")
		files = self.render(
			'[tool.frappe-nix.ports]\nenable = true\nto = ["develop"]\n'
			'[tool.frappe-nix.ci.github-app]\napp-id = "CI_APP_ID"\nprivate-key = "CI_APP_KEY"\n'
		)
		port = files[f"{WORKFLOWS}/port.yml"]
		self.assertEqual(
			on(port)["pull_request"], {"types": ["closed", "labeled"], "branches": ["version-16-hotfix"]}
		)
		self.assertNotIn("pull_request_target", on(port))
		self.assertEqual(on(port)["workflow_run"]["branches"], ["port/**"])
		for name in on(port)["workflow_run"]["workflows"]:
			self.assertEqual(files[f"{WORKFLOWS}/{name}.yml"]["name"], name)
		job = port["jobs"]["port"]
		self.assertRegex(job["uses"], r"^Avunu/frappe-nix/\.github/workflows/app-port\.yml@[0-9a-f]{40}$")
		self.assertEqual(job["permissions"], {"contents": "read"})
		self.assertEqual(
			job["with"],
			{
				"pull-request": "${{ inputs.pull-request || github.event.pull_request.number || '' }}",
				"again": "${{ inputs.again || false }}",
				"merge-method": "squash",
			},
		)
		self.assertEqual(
			job["secrets"],
			{
				"APP_ID": "${{ vars.CI_APP_ID || secrets.CI_APP_ID }}",
				"APP_PRIVATE_KEY": "${{ secrets.CI_APP_KEY }}",
			},
		)
		self.assertTrue(self.read(".claude/skills/port/SKILL.md").startswith("---\nname: port\n"))
		# Releases still move version-16, from the hotfix branch.
		release = files[f"{WORKFLOWS}/release.yml"]["jobs"]["release"]["with"]
		self.assertEqual(
			(release["integration-branch"], release["release-branch"]), ("version-16-hotfix", "version-16")
		)


# The callers of the workflows that take `nix-cache`, and those whose workflow pushes to it.
CACHE_CALLERS = {"ci.yml": "test", "nightly.yml": "nightly", "deps.yml": "deps"}
CACHE_PUSHERS = {("ci.yml", "test"), ("nightly.yml", "nightly")}


class TestBinaryCache(CallerCase):
	"""The callers of the workflows that take ``nix-cache`` pass the cache's variables and
	secrets (S15); those whose workflow pushes to a niks3 cache grant ``id-token: write``,
	without which GitHub refuses to start the run, and only those."""

	def test_the_cache_inputs_and_secrets(self) -> None:
		files = self.render()
		for name, job_name in CACHE_CALLERS.items():
			with self.subTest(caller=name):
				job = files[f"{WORKFLOWS}/{name}"]["jobs"][job_name]
				self.assertEqual(job["with"]["nix-cache"], "${{ vars.FRAPPE_NIX_CACHE || '' }}")
				self.assertEqual(job["with"]["nix-cache-key"], "${{ vars.FRAPPE_NIX_CACHE_KEY || '' }}")
				self.assertEqual(job["secrets"]["NIX_CACHE_URL"], "${{ secrets.FRAPPE_NIX_CACHE_URL }}")
				self.assertEqual(
					job["secrets"]["NIX_CACHE_READ_TOKEN"], "${{ secrets.FRAPPE_NIX_CACHE_READ_TOKEN }}"
				)

	def test_only_the_pushers_grant_id_token(self) -> None:
		files = self.render()
		for path, doc in files.items():
			for job_name, job in (doc.get("jobs") or {}).items():
				granted = (job.get("permissions") or {}).get("id-token")
				with self.subTest(caller=path, job=job_name):
					if (Path(path).name, job_name) in CACHE_PUSHERS:
						self.assertEqual(granted, "write")
					else:
						self.assertIsNone(granted)


class TestFork(CallerCase):
	"""The callers whose workflows have jobs that can hold the App's key (deps, nightly, release)
	name the frappe-nix repository those jobs install frappe-nix-tools from, when it is a fork:
	the one the app locks, whose workflows they call (spec §2.5, §4.7)."""

	KEY_CALLERS = (("deps", "deps"), ("nightly", "nightly"), ("release", "release"))

	def test_avunu_passes_nothing(self) -> None:
		files = self.render()
		for name, job in self.KEY_CALLERS:
			self.assertNotIn("frappe-nix-repo", files[f"{WORKFLOWS}/{name}.yml"]["jobs"][job]["with"], name)

	def test_a_fork_is_passed_on(self) -> None:
		lock = json.loads(self.read("flake.lock"))
		for half in ("locked", "original"):
			lock["nodes"]["frappe-nix"][half]["owner"] = "Someone"
		self.write("flake.lock", json.dumps(lock))
		ref = lock["nodes"]["frappe-nix"]["original"]["ref"]
		files = self.render(
			f'[tool.frappe-nix.dev-shell]\nfrappe-nix-url = "github:Someone/frappe-nix/{ref}"\n'
		)
		for name, job in self.KEY_CALLERS:
			caller = files[f"{WORKFLOWS}/{name}.yml"]["jobs"][job]
			self.assertTrue(caller["uses"].startswith("Someone/frappe-nix/"), caller["uses"])
			self.assertEqual(caller["with"]["frappe-nix-repo"], "Someone/frappe-nix", name)


class TestSchedules(CallerCase):
	def test_empty_schedules_render_no_schedule(self) -> None:
		files = self.render(
			'[tool.frappe-nix.ci.schedules]\nci = ""\nrelease = ""\ndeps-sweep = ""\ndeps-relock = ""\nnightly = ""\n'
		)
		for name in ("ci", "release", "deps"):
			self.assertNotIn("schedule", on(files[f"{WORKFLOWS}/{name}.yml"]), name)
		self.assertEqual(list(on(files[f"{WORKFLOWS}/nightly.yml"])), ["workflow_dispatch"])
		self.assertEqual(files[f"{WORKFLOWS}/deps.yml"]["jobs"]["deps"]["with"]["relock-cron"], "")

	def test_default_schedules(self) -> None:
		files = self.render()
		self.assertEqual(on(files[f"{WORKFLOWS}/ci.yml"])["schedule"], [{"cron": "0 6 * * *"}])
		self.assertEqual(on(files[f"{WORKFLOWS}/release.yml"])["schedule"], [{"cron": "30 5 * * *"}])
		self.assertEqual(
			on(files[f"{WORKFLOWS}/deps.yml"])["schedule"], [{"cron": "0 9 * * *"}, {"cron": "0 8 * * 1"}]
		)
		self.assertEqual(files[f"{WORKFLOWS}/deps.yml"]["jobs"]["deps"]["with"]["relock-cron"], "0 8 * * 1")


# The callers of frappe-nix's reusable workflows; assets.yml calls pilot's, which has no runner input.
FRAPPE_NIX_CALLERS = {
	"ci": None,
	"pr-policy": ["ci"],
	"release": ["release"],
	"deps": ["deps"],
	"nightly": ["nightly"],
}
SELF_HOSTED = '[tool.frappe-nix.ci]\nruns-on = ["self-hosted", "nixos"]\n'


class TestRunsOn(CallerCase):
	def jobs(self, files: dict[str, dict]) -> list[tuple[str, dict]]:
		out = []
		for name, ids in FRAPPE_NIX_CALLERS.items():
			doc = files[f"{WORKFLOWS}/{name}.yml"]
			out += [(f"{name}:{job}", doc["jobs"][job]) for job in (ids or list(doc["jobs"]))]
		return out

	def test_unset_passes_no_runner(self) -> None:
		for where, job in self.jobs(self.render()):
			self.assertNotIn("runs-on", job["with"], where)

	def test_labels_reach_every_frappe_nix_caller_as_json(self) -> None:
		unset = self.render()
		files = self.render(SELF_HOSTED)
		for where, job in self.jobs(files):
			self.assertEqual(job["with"]["runs-on"], '["self-hosted","nixos"]', where)
			self.assertEqual(json.loads(job["with"]["runs-on"]), ["self-hosted", "nixos"], where)
		for name in FRAPPE_NIX_CALLERS:
			path = self.root / WORKFLOWS / f"{name}.yml"
			self.assertIn('      runs-on: \'["self-hosted","nixos"]\'\n', path.read_text(), name)
		# Nothing else moves: without the input, each file is the unset render.
		for path, doc in files.items():
			for job in doc.get("jobs", {}).values():
				job.get("with", {}).pop("runs-on", None)
			self.assertEqual(doc, unset[path], path)

	def test_a_single_label(self) -> None:
		files = self.render('[tool.frappe-nix.ci]\nruns-on = "big-box"\n')
		for where, job in self.jobs(files):
			self.assertEqual(json.loads(job["with"]["runs-on"]), "big-box", where)

	def test_a_profile_sets_it(self) -> None:
		self.write(
			".standards-profile/profile.toml", EVERYTHING + '\n[ci]\nruns-on = ["self-hosted", "nixos"]\n'
		)
		self.commit()
		for where, job in self.jobs(self.render()):
			self.assertEqual(job["with"]["runs-on"], '["self-hosted","nixos"]', where)

	def test_invalid_values_are_exit_2(self) -> None:
		for value in ("[]", '["self-hosted", "self-hosted"]', '["bad label"]', '""', "3"):
			with self.subTest(value=value):
				self.write("pyproject.toml", self.base + f"[tool.frappe-nix.ci]\nruns-on = {value}\n")
				self.commit()
				code, _, err = self.fn("sync", "--write")
				self.assertEqual(code, 2, err)
				self.assertIn("runs-on", err)


GITHUB_APP = '[tool.frappe-nix.ci.github-app]\napp-id = "ORG_CI_APP_ID"\nprivate-key = "ORG_CI_PRIVATE_KEY"\n'
SCREENSHOTS = "[tool.frappe-nix.demo]\nenable = true\n[tool.frappe-nix.screenshots]\nenable = true\n"
APP_SECRETS = {
	"APP_ID": "${{ vars.ORG_CI_APP_ID || secrets.ORG_CI_APP_ID }}",
	"APP_PRIVATE_KEY": "${{ secrets.ORG_CI_PRIVATE_KEY }}",
}
# The callers whose reusable workflow pushes, opens PRs or enables auto-merge (nightly: `shots`).
APP_CALLERS = {"release": "release", "deps": "deps", "nightly": "nightly"}


class TestGitHubApp(CallerCase):
	def app_secrets(self, files: dict[str, dict]) -> dict[str, dict]:
		out = {}
		for path, doc in files.items():
			for name, job in doc.get("jobs", {}).items():
				got = {k: v for k, v in (job.get("secrets") or {}).items() if k.startswith("APP_")}
				if got:
					out[f"{path}:{name}"] = got
		return out

	def test_unset_passes_no_app(self) -> None:
		self.assertEqual(self.app_secrets(self.render(SCREENSHOTS)), {})

	def test_names_reach_the_callers_that_push(self) -> None:
		unset = self.render(SCREENSHOTS)
		files = self.render(SCREENSHOTS + GITHUB_APP)
		expected = {f"{WORKFLOWS}/{name}.yml:{job}": APP_SECRETS for name, job in APP_CALLERS.items()}
		self.assertEqual(self.app_secrets(files), expected)
		# The id falls back to a secret of the same name: Dependabot's runs see only its secrets.
		deps = (self.root / WORKFLOWS / "deps.yml").read_text()
		self.assertIn("      APP_ID: ${{ vars.ORG_CI_APP_ID || secrets.ORG_CI_APP_ID }}\n", deps)
		# Nothing else moves, and no caller passes every secret.
		for path, doc in files.items():
			for job in doc.get("jobs", {}).values():
				self.assertNotEqual(job.get("secrets"), "inherit", path)
				for key in APP_SECRETS:
					(job.get("secrets") or {}).pop(key, None)
			self.assertEqual(doc, unset[path], path)

	def test_nightly_passes_it_only_for_screenshots(self) -> None:
		files = self.render(GITHUB_APP)
		self.assertEqual(
			set(self.app_secrets(files)),
			{f"{WORKFLOWS}/release.yml:release", f"{WORKFLOWS}/deps.yml:deps"},
		)

	def test_a_profile_sets_it(self) -> None:
		self.write(
			".standards-profile/profile.toml",
			EVERYTHING + '\n[ci.github-app]\napp-id = "ORG_CI_APP_ID"\nprivate-key = "ORG_CI_PRIVATE_KEY"\n',
		)
		self.commit()
		got = self.app_secrets(self.render(SCREENSHOTS))
		self.assertEqual(set(got), {f"{WORKFLOWS}/{name}.yml:{job}" for name, job in APP_CALLERS.items()})

	def test_invalid_values_are_exit_2(self) -> None:
		for table in (
			'app-id = "ORG_CI_APP_ID"\n',  # no private-key
			'app-id = "123456"\nprivate-key = "ORG_CI_PRIVATE_KEY"\n',  # a value, not a name
			'app-id = "ORG_CI_APP_ID"\nprivate-key = "-----BEGIN RSA PRIVATE KEY-----"\n',
			'app-id = "ORG_CI_APP_ID"\nprivate-key = "KEY }} ${{ github.token"\n',
			'app-id = "ORG_CI_APP_ID"\nprivate-key = "ORG_CI_PRIVATE_KEY"\nowner = "x"\n',
		):
			with self.subTest(table=table):
				self.write("pyproject.toml", self.base + "[tool.frappe-nix.ci.github-app]\n" + table)
				self.commit()
				code, _, err = self.fn("sync", "--write")
				self.assertEqual(code, 2, err)
				self.assertIn("github-app", err)


BOT_PRS = '[tool.frappe-nix.dependabot]\nauto-merge-policy = "all"\nupdate-branches = true\n'


class TestBotPRs(CallerCase):
	"""``dependabot.auto-merge-policy`` and ``dependabot.update-branches`` (§4.5, §4.6)."""

	def deps_with(self, files: dict[str, dict]) -> dict:
		return files[f"{WORKFLOWS}/deps.yml"]["jobs"]["deps"]["with"]

	def nightly_with(self, files: dict[str, dict]) -> dict:
		return files[f"{WORKFLOWS}/nightly.yml"]["jobs"]["nightly"]["with"]

	def test_unset_renders_nothing_new(self) -> None:
		files = self.render(SCREENSHOTS)
		self.assertNotIn("auto-merge-policy", self.deps_with(files))
		self.assertNotIn("update-branches", self.deps_with(files))
		self.assertNotIn("push", on(files[f"{WORKFLOWS}/deps.yml"]))
		self.assertNotIn("auto-merge", self.nightly_with(files))

	def test_all_and_update_branches(self) -> None:
		unset = self.render(SCREENSHOTS)
		files = self.render(SCREENSHOTS + BOT_PRS)
		deps = files[f"{WORKFLOWS}/deps.yml"]
		self.assertEqual(self.deps_with(files)["auto-merge-policy"], "all")
		self.assertIs(self.deps_with(files)["update-branches"], True)
		self.assertEqual(on(deps)["push"], {"branches": ["develop"]})
		self.assertEqual(self.nightly_with(files)["auto-merge"], True)
		self.assertEqual(self.nightly_with(files)["merge-method"], "squash")
		# Nothing else moves.
		self.deps_with(files).pop("auto-merge-policy")
		self.deps_with(files).pop("update-branches")
		on(deps).pop("push")
		self.nightly_with(files).pop("auto-merge")
		self.nightly_with(files).pop("merge-method")
		for path, doc in files.items():
			self.assertEqual(doc, unset[path], path)

	def test_no_screenshots_no_nightly_merge(self) -> None:
		files = self.render(BOT_PRS)
		self.assertEqual(self.deps_with(files)["auto-merge-policy"], "all")
		self.assertNotIn("auto-merge", self.nightly_with(files))

	def test_auto_merge_off_wins(self) -> None:
		files = self.render(SCREENSHOTS + BOT_PRS + "auto-merge = false\n")
		self.assertIs(self.deps_with(files)["auto-merge"], False)
		self.assertNotIn("auto-merge-policy", self.deps_with(files))
		self.assertNotIn("auto-merge", self.nightly_with(files))
		# Keeping branches current is its own switch.
		self.assertIs(self.deps_with(files)["update-branches"], True)

	def test_a_profile_sets_it(self) -> None:
		self.write(
			".standards-profile/profile.toml",
			EVERYTHING + '\n[dependabot]\nauto-merge-policy = "all"\nupdate-branches = true\n',
		)
		self.commit()
		files = self.render(SCREENSHOTS)
		self.assertEqual(self.deps_with(files)["auto-merge-policy"], "all")
		self.assertIs(self.deps_with(files)["update-branches"], True)
		self.assertEqual(self.nightly_with(files)["auto-merge"], True)

	def test_invalid_values_are_exit_2(self) -> None:
		for table in ('auto-merge-policy = "everything"\n', 'update-branches = "yes"\n'):
			with self.subTest(table=table):
				self.write("pyproject.toml", self.base + "[tool.frappe-nix.dependabot]\n" + table)
				self.commit()
				code, _, err = self.fn("sync", "--write")
				self.assertEqual(code, 2, err)
				self.assertIn("dependabot", err)


class TestDependabot(CallerCase):
	def test_every_entry_has_a_cooldown_and_targets_the_integration_branch(self) -> None:
		files = self.render()
		updates = files[".github/dependabot.yml"]["updates"]
		self.assertTrue(updates)
		for entry in updates:
			self.assertIn("cooldown", entry, entry["package-ecosystem"])
			self.assertEqual(entry["target-branch"], "develop")
		nix = next(e for e in updates if e["package-ecosystem"] == "nix")
		self.assertEqual(
			[i["dependency-name"] for i in nix["ignore"]],
			["frappe-nix"],
			"a built-in-free org profile is in-repo",
		)
		actions = next(e for e in updates if e["package-ecosystem"] == "github-actions")
		# Dependabot names a reusable workflow by its path, so the exact name alone never matches one.
		self.assertEqual(
			actions["ignore"],
			[{"dependency-name": "Avunu/frappe-nix"}, {"dependency-name": "Avunu/frappe-nix/*"}],
		)
		self.assertEqual(actions["groups"]["pilot"]["patterns"], ["frappe/pilot*"])

	def test_maintenance_branches(self) -> None:
		"""The default branch serves the others: GitHub reads Dependabot's configuration and
		runs schedules from it alone."""
		alone = self.render()
		for name in ("nightly", "deps"):
			self.assertEqual(list(alone[f"{WORKFLOWS}/{name}.yml"]["jobs"]), [name])
		self.base = self.base.replace(
			"[tool.frappe-nix]\n",
			'[tool.frappe-nix]\nmaintenance-branches = ["version-16-hotfix"]\n',
			1,
		)
		files = self.render()
		updates = files[".github/dependabot.yml"]["updates"]
		mine = alone[".github/dependabot.yml"]["updates"]
		self.assertEqual(updates, mine + [{**u, "target-branch": "version-16-hotfix"} for u in mine])
		for name, when in (
			("nightly", "github.event_name == 'schedule'"),
			("deps", "github.event.schedule == '"),
		):
			with self.subTest(name):
				job = files[f"{WORKFLOWS}/{name}.yml"]["jobs"]["maintenance-branches"]
				self.assertTrue(job["if"].startswith(when), job["if"])
				self.assertEqual(job["permissions"], {"actions": "write"})
				step = job["steps"][0]
				self.assertEqual(step["env"]["BRANCHES"], "version-16-hotfix")
				self.assertIn(f"gh workflow run {name}.yml", step["run"])
		cron = files[f"{WORKFLOWS}/deps.yml"]["jobs"]["deps"]["with"]["relock-cron"]
		self.assertIn(cron, files[f"{WORKFLOWS}/deps.yml"]["jobs"]["maintenance-branches"]["if"])

	def test_zizmor_cooldown_follows_the_profile(self) -> None:
		files = self.render("[tool.frappe-nix.dependabot]\ncooldown-days = 5\n")
		self.assertEqual(files[".github/zizmor.yml"]["rules"]["dependabot-cooldown"]["config"]["days"], 5)
		self.assertEqual(files[".github/dependabot.yml"]["updates"][0]["cooldown"]["default-days"], 5)

	def test_plain_recommended_and_the_named_snapshot_are_seven_days(self) -> None:
		# Plain recommended is the newest snapshot. On standards-core's rolling channel a named
		# snapshot (the org profile's extends = "recommended@1.0") resolves to the newest too
		# (G14), so both get its seven days. The prefixes are the template's (spec §2.17):
		# fix(deps) for nix, github-actions, pre-commit and gitsubmodule, npm devDependencies on chore(deps).
		pinned = self.render()
		self.assertEqual(pinned[".github/dependabot.yml"]["updates"][0]["cooldown"]["default-days"], 7)
		self.base = self.base.replace('profile = "./.standards-profile"', 'profile = "recommended"')
		plain = self.render()
		self.assertEqual(plain[".github/dependabot.yml"]["updates"][0]["cooldown"]["default-days"], 7)
		self.assertEqual(plain[".github/zizmor.yml"]["rules"]["dependabot-cooldown"]["config"]["days"], 7)
		for files in (pinned, plain):
			updates = files[".github/dependabot.yml"]["updates"]
			self.assertTrue({"github-actions", "nix"} <= {u["package-ecosystem"] for u in updates})
			for update in updates:
				ecosystem, message = update["package-ecosystem"], update["commit-message"]
				with self.subTest(ecosystem=ecosystem, directory=update["directory"]):
					if ecosystem == "npm" and update["directory"] != "/docs-site":
						self.assertEqual(
							message, {"prefix": "fix(deps)", "prefix-development": "chore(deps)"}
						)
					elif ecosystem == "uv" or update["directory"] == "/docs-site":
						self.assertEqual(message, {"prefix": "chore", "include": "scope"})
					else:
						self.assertEqual(message, {"prefix": "fix", "include": "scope"})
					if ecosystem == "npm":
						# One group per dependency type, so a grouped PR holds one kind of dependency.
						self.assertEqual(
							sorted(group["dependency-type"] for group in update["groups"].values()),
							["development", "production"],
						)

	def test_ignore_goes_into_the_matching_entries(self) -> None:
		"""An ecosystem key reaches every managed entry of it, an ecosystem:directory key one
		entry; both follow the entry's own ignores."""
		self.write("frontend/package.json", json.dumps({"name": "frontend"}))
		files = self.render(
			"[tool.frappe-nix.dependabot.ignore]\n"
			'npm = [{ dependency-name = "tailwindcss", versions = [">=4"] }]\n'
			'"npm:/frontend" = [{ dependency-name = "@vitejs/*", update-types = ["version-update:semver-major"] }]\n'
			'nix = [{ dependency-name = "nixpkgs" }]\n'
			'"github-actions:/" = [{ dependency-name = "actions/checkout", versions = [">=5", "<7"] }]\n'
			'"npm:/docs-site" = [{ dependency-name = "vitepress" }]\n'
		)
		updates = files[".github/dependabot.yml"]["updates"]
		entry = {(e["package-ecosystem"], e["directory"]): e for e in updates}
		tailwind = {"dependency-name": "tailwindcss", "versions": [">=4"]}
		self.assertEqual(entry["npm", "/"]["ignore"], [tailwind])
		self.assertEqual(
			entry["npm", "/frontend"]["ignore"],
			[tailwind, {"dependency-name": "@vitejs/*", "update-types": ["version-update:semver-major"]}],
		)
		self.assertEqual(
			entry["nix", "/"]["ignore"], [{"dependency-name": "frappe-nix"}, {"dependency-name": "nixpkgs"}]
		)
		self.assertEqual(
			entry["github-actions", "/"]["ignore"],
			[
				{"dependency-name": "Avunu/frappe-nix"},
				{"dependency-name": "Avunu/frappe-nix/*"},
				{"dependency-name": "actions/checkout", "versions": [">=5", "<7"]},
			],
		)
		# A directory with no managed entry renders nothing.
		self.assertNotIn(("npm", "/docs-site"), entry)
		self.assertNotIn("vitepress", self.read(".github/dependabot.yml"))

	def test_ignore_lists_are_block_sequences(self) -> None:
		"""oxfmt keeps a block sequence at any length; a long flow list would be rewrapped."""
		self.render(
			"[tool.frappe-nix.dependabot.ignore]\n"
			'npm = [{ dependency-name = "tailwindcss", versions = [">=4"], update-types = ['
			'"version-update:semver-major", "version-update:semver-minor", "version-update:semver-patch"] }]\n'
		)
		self.assertIn(
			'      - dependency-name: "tailwindcss"\n'
			"        versions:\n"
			'          - ">=4"\n'
			"        update-types:\n"
			'          - "version-update:semver-major"\n'
			'          - "version-update:semver-minor"\n'
			'          - "version-update:semver-patch"\n',
			self.read(".github/dependabot.yml"),
		)

	def test_an_npm_directory_with_no_entry_is_a_notice(self) -> None:
		"""A typo in an app's "npm:/<dir>" key would drop the ignore silently: sync says so."""
		self.write("frontend/package.json", json.dumps({"name": "frontend"}))
		self.write(
			"pyproject.toml",
			self.base + "[tool.frappe-nix.dependabot.ignore]\n"
			'"npm:/fronend" = [{ dependency-name = "x" }]\n'
			'"npm:/frontend" = [{ dependency-name = "y" }]\n',
		)
		self.commit()
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		self.assertIn("dependabot.ignore 'npm:/fronend' matches no managed npm entry", err)
		self.assertNotIn("'npm:/frontend'", err)

	def test_ignore_is_validated(self) -> None:
		for value, problem in (
			('{ cargo = [{ dependency-name = "x" }] }', "does not match"),
			('{ "npm:docs-site" = [{ dependency-name = "x" }] }', "does not match"),
			('{ "npm:/frontend/" = [{ dependency-name = "x" }] }', "does not match"),
			('{ "npm:/a/b" = [{ dependency-name = "x" }] }', "does not match"),
			('{ "uv:/" = [{ dependency-name = "x" }] }', "does not match"),
			('{ "nix:/x" = [{ dependency-name = "x" }] }', "does not match"),
			('{ "github-actions:/foo" = [{ dependency-name = "x" }] }', "does not match"),
			('{ npm = [{ versions = [">=4"] }] }', "dependency-name is required"),
			('{ npm = [{ dependency-name = "x", version = ">=4" }] }', "unknown key"),
			('{ npm = [{ dependency-name = "x", update-types = ["major"] }] }', "must be one of"),
			('{ npm = { dependency-name = "x" } }', "expected array"),
		):
			with self.subTest(value=value):
				self.write("pyproject.toml", self.base + f"[tool.frappe-nix.dependabot]\nignore = {value}\n")
				self.commit()
				code, _, err = self.fn("sync", "--write")
				self.assertEqual(code, 2, err)
				self.assertIn("dependabot.ignore", err)
				self.assertIn(problem, err)


class TestOptIn(AppCase):
	profile = "minimal"

	def test_minimal_renders_no_ci(self) -> None:
		code, _, err = self.fn("sync", "--write")
		self.assertEqual(code, 0, err)
		self.assertFalse((self.root / ".github").exists())


if __name__ == "__main__":
	unittest.main()
