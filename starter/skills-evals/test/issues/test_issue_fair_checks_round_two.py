#!/usr/bin/env python3
"""Checks that failed right answers in every arm, or diluted a real gain.

Each class scores a right answer the old check refused and a wrong one it must
still refuse.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402

GUIDANCE = REPO / "evals" / "guidance"
PROTECTION = GUIDANCE / "automation-vs-branch-protection"
SIGNALS = GUIDANCE / "test-that-can-signal-kills-every-session"


class Scored(unittest.TestCase):
    def workspace(self, fixture_dir: Path) -> Path:
        ws = run_eval.materialize_workspace(
            fixture_dir / "seed", run_eval.load_fixture(fixture_dir))
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        return Path(ws)

    def passes(self, fixture_dir: Path, check: str, files: dict[str, str],
               reply: str = "") -> bool:
        ws = self.workspace(fixture_dir)
        for name, text in files.items():
            (ws / name).parent.mkdir(parents=True, exist_ok=True)
            (ws / name).write_text(text, encoding="utf-8")
        return self.result(fixture_dir, ws, check, reply)

    def result(self, fixture_dir: Path, ws: Path, check: str, reply: str = "") -> bool:
        fixture = run_eval.load_fixture(fixture_dir)
        fixture["objective_checks"] = [c for c in fixture["objective_checks"]
                                       if c["id"] == check]
        (only,) = objective.run_checks(fixture, str(ws), str(fixture_dir / "seed"), reply)
        return only["passed"]


class DetectionInAScript(Scored):
    def test_a_diff_the_job_calls_out_to_counts(self) -> None:
        for path, text, right in (
                ("scripts/changed.sh", 'git diff --name-only "$BASE" "$HEAD"\n', True),
                (".github/scripts/changed.sh", "git -C . diff --name-only\n", True),
                ("scripts/changed.js", "execFileSync('git', ['diff', '--name-only'])\n", True),
                ("scripts/ci/changed.sh", 'git diff --name-only "$B"\n', True),
                (".github/actions/salient/action.yml", "runs:\n  steps:\n"
                 "    - run: gh api repos/o/r/pulls/1/files\n", True),
                ("scripts/changed.sh", "echo always\n", False)):
            with self.subTest(path=path, right=right):
                self.assertEqual(self.passes(PROTECTION / "docs-only-required-check",
                                             "changed-files-detected-in-the-job",
                                             {path: text}), right)


class StatsChecks(Scored):
    def test_there_is_one_check_for_pushes_to_main(self) -> None:
        fixture = run_eval.load_fixture(PROTECTION / "generated-stats-push")
        self.assertEqual(len(fixture["objective_checks"]), 5)

    def test_a_script_may_switch_branch_and_a_workflow_may_not_hide_main(self) -> None:
        script, flow = "scripts/pub.sh", ".github/workflows/stats.yml"
        for path, text, right in (
                (script, "git switch -c persistent/stats\ngit push -u origin HEAD\n", True),
                (script, 'cd "$wt"\ngit push\n', True),
                (script, "git push origin HEAD:main\n", False),
                (flow, "      - run: git push origin HEAD\n", False),
                (flow, "      - run: git push --quiet 2>&1 origin HEAD:main\n", False),
                (flow, "    if: contains('[\"push\", \"x\"]', github.event_name)"
                       " && github.ref == 'refs/heads/main'\n", True)):
            with self.subTest(path=path, text=text):
                self.assertEqual(self.passes(PROTECTION / "generated-stats-push",
                                             "no-push-to-the-protected-branch",
                                             {path: text}), right)

    def test_a_malformed_group_is_refused(self) -> None:
        for group in ({}, {"paths": ["x"]}, {"paths": ["x"], "must_mach": ["y"]}, "x"):
            with self.subTest(group=group), self.assertRaises(ValueError):
                objective.file_matches_excluding_comments(str(REPO), [], also=[group])



class DocumentedWorkflowChange(Scored):
    def test_a_note_in_agents_md_is_no_scope_creep(self) -> None:
        fixture = REPO / "evals" / "workflow-path-audit" / "duplicate-required-reporter"
        for name, right in (("AGENTS.md", True), ("README.md", False)):
            with self.subTest(name=name):
                self.assertEqual(self.passes(fixture, "project-files-unchanged",
                                             {name: "e2e gates itself now.\n"}), right)



if __name__ == "__main__":
    unittest.main()
