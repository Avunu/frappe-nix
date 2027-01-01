"""``frappe-nix repo audit`` against a mocked GitHub (spec §5.7, §7 N4 "release guard under semver", audit rows)."""

import json
import unittest
from unittest import mock

from frappe_nix_tools.plugin import fleet
from helpers import run_cli
from repo_helpers import RepoCase, write_app
from standards_core.commands.repo import audit

R = "example/demo_app"
SHA = "c" * 40


class TestRepoAudit(RepoCase):
	def _tool(self, product, root, argv, spec):
		self.tool_calls.append(argv)
		if argv[:2] == ["sync", "--check"]:
			return 0, json.dumps({"status": "clean", "files": []})
		return 0, ""

	def setUp(self) -> None:
		super().setUp()
		patches = [
			mock.patch.object(audit, "run_tool", side_effect=self._tool),
			mock.patch.object(fleet, "download_report", return_value=None),
		]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		self.tool_calls: list[list[str]] = []
		self.gh.routes.update(
			{
				("GET", f"repos/{R}"): {"default_branch": "develop", "private": False},
				("GET", f"repos/{R}/tags"): [
					{"name": "v1.2.0", "commit": {"sha": "d" * 40}},
					{"name": "v1.3.0", "commit": {"sha": SHA}},
					{"name": "assets-version-16", "commit": {"sha": "e" * 40}},
				],
				("GET", f"repos/{R}/git/ref/heads/version-16"): {"object": {"sha": SHA}},
				("GET", f"repos/{R}/releases/tags/v1.3.0"): {"author": {"login": "github-actions[bot]"}},
			}
		)

	def rows(self, extra: str = "") -> tuple[int, dict]:
		self.clones[(R, None)] = write_app(self.tmp / f"app{len(self.clones)}", extra)
		code, out, err = run_cli("repo", "audit", "--repo", R, "--format", "json")
		self.assertIn(code, (0, 1), err)
		doc = json.loads(out)
		return code, {row["id"]: row for row in doc["repos"][0]["rows"]}

	def test_every_row_and_n_a_for_modules_that_are_off(self):
		_, rows = self.rows()
		# A14 and A16 were the registry's checks; the scorecard has no rows for them.
		self.assertEqual(list(rows), [f"A{i}" for i in range(1, 19) if i not in (14, 16)])
		for rid in ("A1", "A3", "A12", "A13", "A15", "A17", "A18"):
			self.assertEqual(rows[rid]["status"], "n/a", rid)
		self.assertEqual(rows["A4"]["status"], "green")

	def test_semver_release_rows_are_green_with_v1_tags(self):
		_, rows = self.rows()
		self.assertEqual(rows["A2"]["status"], "green", rows["A2"])
		self.assertEqual(rows["A11"]["status"], "green", rows["A11"])
		self.gh.routes[("GET", f"repos/{R}/git/ref/heads/version-16")] = {"object": {"sha": "f" * 40}}
		_, rows = self.rows()
		self.assertEqual(rows["A2"]["status"], "red")

	def test_a11_takes_a_release_by_the_ci_github_app(self):
		route = ("GET", f"repos/{R}/releases/tags/v1.3.0")
		self.gh.routes[route] = {"author": {"login": "example-ci[bot]"}}
		_, rows = self.rows()
		self.assertEqual(rows["A11"]["status"], "green", rows["A11"])
		self.gh.routes[route] = {"author": {"login": "someone"}}
		_, rows = self.rows()
		self.assertEqual(rows["A11"]["status"], "amber", rows["A11"])
		self.assertIn("released by someone", rows["A11"]["detail"])

	def test_frappe_major_ignores_v1_tags(self):
		_, rows = self.rows('\n[tool.frappe-nix.releases]\nversion-scheme = "frappe-major"\n')
		self.assertEqual(rows["A11"]["status"], "red")
		self.assertEqual(rows["A2"]["status"], "amber")

	def test_unreadable_data_is_unknown(self):
		_, rows = self.rows()
		self.assertEqual(rows["A6"]["status"], "unknown")
		self.assertEqual(rows["A8"]["status"], "unknown")

	def test_a5_reads_the_gate_jobs(self):
		run = {"id": 9, "conclusion": "success"}
		self.gh.routes[
			("GET", f"repos/{R}/actions/workflows/ci.yml/runs?status=completed&per_page=1&branch=develop")
		] = {"workflow_runs": [run]}
		self.gh.routes[
			("GET", f"repos/{R}/actions/workflows/pr-policy.yml/runs?status=completed&per_page=1")
		] = {"workflow_runs": [run]}
		self.gh.routes[
			("GET", f"repos/{R}/actions/workflows/nightly.yml/runs?status=completed&per_page=1")
		] = {"workflow_runs": [run]}
		self.gh.routes[("GET", f"repos/{R}/actions/runs/9/jobs?per_page=100")] = {
			"jobs": [
				{"name": "ci / lint", "conclusion": "success"},
				{"name": "ci / test", "conclusion": "success"},
			]
		}
		_, rows = self.rows()
		self.assertEqual(rows["A5"]["status"], "green", rows["A5"])
		self.gh.routes[("GET", f"repos/{R}/actions/runs/9/jobs?per_page=100")] = {
			"jobs": [{"name": "ci / lint", "conclusion": "failure"}]
		}
		_, rows = self.rows()
		self.assertEqual(rows["A5"]["status"], "red")

	def test_a5_leaves_the_nightly_out_when_the_app_turns_it_off(self):
		run = {"id": 9, "conclusion": "success"}
		self.gh.routes[
			("GET", f"repos/{R}/actions/workflows/ci.yml/runs?status=completed&per_page=1&branch=develop")
		] = {"workflow_runs": [run]}
		self.gh.routes[
			("GET", f"repos/{R}/actions/workflows/pr-policy.yml/runs?status=completed&per_page=1")
		] = {"workflow_runs": [run]}
		self.gh.routes[
			("GET", f"repos/{R}/actions/workflows/nightly.yml/runs?status=completed&per_page=1")
		] = {"workflow_runs": []}
		self.gh.routes[("GET", f"repos/{R}/actions/runs/9/jobs?per_page=100")] = {
			"jobs": [
				{"name": "ci / lint", "conclusion": "success"},
				{"name": "ci / test", "conclusion": "success"},
			]
		}
		_, rows = self.rows()
		self.assertEqual((rows["A5"]["status"], rows["A5"]["detail"]), ("red", "nightly never ran"))
		_, rows = self.rows("\n[tool.frappe-nix.ci]\nnightly = false\n")
		self.assertEqual(rows["A5"]["status"], "green", rows["A5"])

	def test_a9_names_frappes_legacy_tooling(self):
		_, rows = self.rows()
		self.assertEqual(rows["A9"]["status"], "green", rows["A9"])
		root = write_app(self.tmp / "legacy")
		(root / ".pre-commit-config.yaml").write_text(
			"repos:\n  - repo: https://github.com/asottile/pyupgrade\n"
		)
		self.clones[(R, None)] = root
		_, out, _ = run_cli("repo", "audit", "--repo", R, "--format", "json")
		rows = {row["id"]: row for row in json.loads(out)["repos"][0]["rows"]}
		self.assertEqual(
			(rows["A9"]["status"], rows["A9"]["detail"]), ("red", "pyupgrade in .pre-commit-config.yaml")
		)

	def test_issue_is_opened_then_updated(self):
		self.clones[(R, None)] = write_app(self.tmp / "app")
		self.gh.routes[("GET", "repos/example/profile/issues?state=open&per_page=100")] = []
		code, _, err = run_cli("repo", "audit", "--repo", R, "--issue", "--issue-repo", "example/profile")
		self.assertIn(code, (0, 1), err)
		posts = [w for w in self.gh.writes() if w[1] == "repos/example/profile/issues"]
		self.assertEqual(posts[0][2]["title"], f"scorecard: {R}")
		self.gh.routes[("GET", "repos/example/profile/issues?state=open&per_page=100")] = [
			{"number": 3, "title": f"scorecard: {R}"}
		]
		run_cli("repo", "audit", "--repo", R, "--issue", "--issue-repo", "example/profile")
		self.assertIn(("PATCH", "repos/example/profile/issues/3"), [w[:2] for w in self.gh.writes()])

	def test_issue_needs_issue_repo(self):
		code, _, _ = run_cli("repo", "audit", "--repo", R, "--issue")
		self.assertEqual(code, 2)


class TestA15(unittest.TestCase):
	"""Nightly's screenshots are two jobs: ``shots`` runs frappe-shots, ``shots-push`` pushes."""

	def a15(self, jobs: list[dict]) -> tuple[str, str]:
		with (
			mock.patch.object(audit, "latest_run", return_value={"id": 1}),
			mock.patch.object(audit, "run_jobs", return_value=jobs),
			mock.patch.object(audit.github, "get", return_value=[]),
		):
			return fleet.a15(mock.Mock(r=R))

	def test_shots_then_push(self):
		ok = {"name": "nightly / shots", "conclusion": "success"}
		self.assertEqual(
			self.a15([ok, {"name": "nightly / shots-push", "conclusion": "skipped"}])[0], "green"
		)
		self.assertEqual(
			self.a15([ok, {"name": "nightly / shots-push", "conclusion": "success"}])[0], "green"
		)
		self.assertEqual(self.a15([ok])[0], "green")
		status, detail = self.a15(
			[{"name": "nightly / shots-push", "conclusion": "success"}, ok | {"conclusion": "failure"}]
		)
		self.assertEqual((status, detail), ("red", "shots failure"))
		status, detail = self.a15([ok, {"name": "nightly / shots-push", "conclusion": "failure"}])
		self.assertEqual((status, detail), ("red", "shots-push failure"))
		self.assertEqual(
			self.a15([{"name": "nightly / shots-push", "conclusion": "skipped"}]), ("red", "shots absent")
		)


if __name__ == "__main__":
	unittest.main()
