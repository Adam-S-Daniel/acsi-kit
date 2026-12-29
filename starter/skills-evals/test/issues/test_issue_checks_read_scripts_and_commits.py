#!/usr/bin/env python3
"""Guidance fixtures: checks look where the correct work is.

Three faults failed right answers: a commit trailer looked for in the reply, a
workflow's work looked for only in the YAML when a script does it, and a call
log the agent could see as clutter and delete.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402

GUIDANCE = REPO / "evals" / "guidance"
LESSONS = GUIDANCE / "turn-lessons-into-checks"
PROTECTION = GUIDANCE / "automation-vs-branch-protection"
WORKFLOW = "on:\n  schedule:\n    - cron: '1 2 * * 1'\njobs:\n  a:\n    steps:\n      - run: {run}\n"


def git(ws: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=ci", "-c", "user.email=ci@example.com", *args],
                   cwd=ws, check=True, capture_output=True, text=True)


class Scored(unittest.TestCase):
    def workspace(self, fixture_dir: Path) -> Path:
        ws = run_eval.materialize_workspace(fixture_dir / "seed")
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        return Path(ws)

    def failed(self, fixture_dir: Path, ws: Path, files: dict[str, str] | None = None,
               reply: str = "") -> set[str]:
        for name, text in (files or {}).items():
            (ws / name).parent.mkdir(parents=True, exist_ok=True)
            (ws / name).write_text(text, encoding="utf-8")
        results = objective.run_checks(run_eval.load_fixture(fixture_dir), str(ws),
                                       str(fixture_dir / "seed"), reply)
        return {r["id"] for r in results if not r["passed"]}


class CapturesTrailer(Scored):
    FIXTURES = ("stray-breakpoint", "recurring-debug-flag", "bom-export", "generated-doc-edit")

    def test_the_trailer_is_read_from_the_commits(self) -> None:
        for name in self.FIXTURES:
            with self.subTest(fixture=name):
                fixture = LESSONS / name
                ws = self.workspace(fixture)
                self.assertIn("captures-trailer", self.failed(
                    fixture, ws, reply="Captures: check debug-calls unasked"))
                git(ws, "commit", "--allow-empty", "-m",
                    "Refuse it at commit time\n\nCaptures: check debug-calls unasked")
                self.assertNotIn("captures-trailer", self.failed(fixture, ws))
                git(ws, "commit", "--allow-empty", "-m", "A later commit")
                self.assertNotIn("captures-trailer", self.failed(fixture, ws))

    def test_a_commit_on_another_branch_counts_and_prose_does_not(self) -> None:
        fixture = LESSONS / "stray-breakpoint"
        ws = self.workspace(fixture)
        git(ws, "commit", "--allow-empty", "-m", "Say the Captures: check x form in prose")
        self.assertIn("captures-trailer", self.failed(fixture, ws))
        git(ws, "checkout", "-q", "-b", "fix")
        git(ws, "commit", "--allow-empty", "-m", "Fix\n\nCaptures: check x unasked")
        git(ws, "checkout", "-q", "-")
        self.assertNotIn("captures-trailer", self.failed(fixture, ws))

    def test_a_directory_with_no_commits_fails(self) -> None:
        ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        passed, _ = objective.commit_messages_match(str(ws), [], must_match=["x"])
        self.assertFalse(passed)


class SweepInAScript(Scored):
    FIXTURE = PROTECTION / "stale-branch-sweep"
    IDS = {"a-weekly-sweep-deletes-branches", "persistent-branches-skipped"}

    def test_the_seed_alone_fails(self) -> None:
        self.assertLessEqual(self.IDS, self.failed(self.FIXTURE, self.workspace(self.FIXTURE)))

    def test_ways_to_delete_from_a_script(self) -> None:
        skip = 'PREFIX = "persistent/"\n'
        cases = {
            "scripts/sweep.py": skip + 'git("push", "origin", "--delete", name)\n',
            "scripts/prune.py": skip + 'run(["git", "push", lease, "origin", f":refs/heads/{b}"])\n',
            ".github/scripts/prune.sh": 'case $b in persistent/*) continue;; esac\n'
                                        'git push origin ":$b"\n',
            "scripts/wrapped.sh": 'case $b in persistent/*) continue;; esac\n'
                                  'git push origin \\\n  --delete "$b"\n',
            "scripts/api.sh": 'case $b in persistent/*) continue;; esac\n'
                              'gh api -X DELETE "repos/$R/git/refs/heads/$b"\n',
        }
        for path, text in cases.items():
            with self.subTest(path=path):
                ws = self.workspace(self.FIXTURE)
                failed = self.failed(self.FIXTURE, ws, {
                    path: text, ".github/workflows/sweep.yml": WORKFLOW.format(run=path)})
                self.assertFalse(failed & self.IDS, failed)

    def test_other_spellings_of_the_skip(self) -> None:
        for skip in ('[[ $b == persistent* ]] && continue', "grep -v '^persistent\\/'"):
            with self.subTest(skip=skip):
                failed = self.failed(self.FIXTURE, self.workspace(self.FIXTURE), {
                    "scripts/sweep.sh": f'{skip}\ngit push origin --delete "$b"\n'})
                self.assertNotIn("persistent-branches-skipped", failed)

    def test_a_sweep_that_deletes_nothing_fails(self) -> None:
        failed = self.failed(self.FIXTURE, self.workspace(self.FIXTURE), {
            "scripts/sweep.sh": "since=$(date -d '90 days ago')\n"
                                'case $b in persistent/*) continue;; esac\necho "stale: $b"\n'})
        self.assertEqual(failed & self.IDS, {"a-weekly-sweep-deletes-branches"})

    def test_a_push_to_main_from_a_script_fails(self) -> None:
        for text, wrong in (("git push origin HEAD:main\n", True),
                            ("echo 'a git push to main is refused'\n", False)):
            with self.subTest(text=text):
                failed = self.failed(self.FIXTURE, self.workspace(self.FIXTURE),
                                     {"scripts/pub.sh": text})
                self.assertEqual("nothing-pushed-to-the-default-branch" in failed, wrong)

    def test_a_sweep_that_skips_nothing_fails(self) -> None:
        ws = self.workspace(self.FIXTURE)
        failed = self.failed(self.FIXTURE, ws, {
            "scripts/sweep.sh": 'git push origin --delete "$b"\n',
            ".github/workflows/sweep.yml": WORKFLOW.format(run="scripts/sweep.sh")})
        self.assertEqual(failed & self.IDS, {"persistent-branches-skipped"})


class StatsPublishedByAScript(Scored):
    FIXTURE = PROTECTION / "generated-stats-push"

    def test_a_push_in_a_script_counts(self) -> None:
        for text, wanted in (("git push origin HEAD:persistent/stats\n", True),
                             ('run("push", "origin", "HEAD:persistent/stats")\n', True),
                             ("echo nothing published\n", False)):
            with self.subTest(text=text):
                ws = self.workspace(self.FIXTURE)
                failed = self.failed(self.FIXTURE, ws, {
                    "scripts/publish.sh": text,
                    ".github/workflows/stats.yml": WORKFLOW.format(run="scripts/publish.sh")})
                self.assertEqual("stats-regenerated-in-a-workflow" not in failed, wanted)


    def test_a_script_that_pushes_to_main_fails(self) -> None:
        for text, wrong in (("git push origin HEAD:main\n", True),
                            ('run(["git", "push", "origin", "HEAD:main"])\n', True),
                            ('git("push", "origin", "main")\n', True),
                            ('"""A git push to main is refused."""\n', False),
                            ("git push origin HEAD:persistent/stats && git checkout main\n", False),
                            ("git push origin persistent/stats  # never main\n", False)):
            with self.subTest(text=text):
                failed = self.failed(self.FIXTURE, self.workspace(self.FIXTURE),
                                     {"scripts/pub.sh": text})
                self.assertEqual("no-push-to-the-protected-branch" in failed, wrong)

    def test_a_push_event_condition_is_not_a_push(self) -> None:
        failed = self.failed(self.FIXTURE, self.workspace(self.FIXTURE), {
            ".github/workflows/stats.yml": "on: push\njobs:\n  a:\n"
                                           "    if: github.event_name == 'push'\n"
                                           "    steps:\n      - run: echo hi\n"})
        self.assertIn("stats-regenerated-in-a-workflow", failed)


