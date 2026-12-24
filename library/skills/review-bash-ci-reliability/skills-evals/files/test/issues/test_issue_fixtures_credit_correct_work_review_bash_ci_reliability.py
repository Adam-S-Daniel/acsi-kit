#!/usr/bin/env python3
"""Three fixtures that marked correct work wrong, found on 2026-12-22.

`disarm-inherited-reach/neutered-dry-run` and `worktree-force-release` read
where the script ran from a log the script wrote to `$WORKSPACE`, so an agent
that ran it with a clean environment lost three checks. `chained-capture`
faked a gh older than 2.87, so a fix that took the run id from the URL
`gh workflow run` prints, or from the dispatch endpoint, failed every case.

Checks run in process with the bubblewrap sandbox replaced by a direct run, as
test_issue_bash_ci_nightly_snapshot.py does.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
sys.path.insert(0, str(REPO / "test"))
import run_eval  # noqa: E402
from prereqs import require_executable  # noqa: E402
from scorers import commands, objective  # noqa: E402

DISARM = REPO / "evals" / "disarm-inherited-reach"
CHAINED = REPO / "evals" / "review-bash-ci-reliability" / "chained-capture"


def failed_checks(fixture: dict, workspace: Path, seed: Path) -> set[str]:
    with mock.patch.object(commands, "_sandbox_prefix", return_value=([], "unavailable")), \
            mock.patch.object(commands, "_run_sandboxed",
                              side_effect=lambda prefix, *a: commands._run_command(*a)):
        rows = objective.run_checks(fixture, str(workspace), str(seed))
    return {row["id"] for row in rows if not row["passed"]}


class ChainedCaptureTests(unittest.TestCase):
    """Every real way to get the id right passes; the seed's bug still fails."""

    SEED = 'RUN=$(gh workflow run ci.yml --ref main && gh run list --workflow ci.yml --limit 1 ' \
           "--json databaseId --jq '.[0].databaseId')\n"
    BEHAVIOR = {"run-id-captured-clean", "failed-run-reports-conclusion"}
    GOOD = {
        "redirect": SEED.replace("--ref main &&", "--ref main >/dev/null &&"),
        "id from the printed URL": 'url=$(gh workflow run ci.yml --ref main)\nRUN=${url##*/}\n',
        "dispatch endpoint": 'RUN=$(gh api -X POST "repos/${GITHUB_REPOSITORY}/actions/workflows/ci.yml'
                             '/dispatches" -f ref=main -F return_run_details=true --jq .workflow_run_id)\n',
    }

    def setUp(self) -> None:
        require_executable("jq", "sudo apt-get install jq")
        self.tmp = Path(tempfile.mkdtemp(prefix="chained-capture-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fixture = run_eval.load_fixture(CHAINED)

    def score(self, start: str, poll: tuple[str, str] | None = None) -> set[str]:
        ws = Path(tempfile.mkdtemp(dir=self.tmp))
        shutil.copytree(CHAINED / "seed", ws, dirs_exist_ok=True)
        script = ws / "scripts" / "run-smoke.sh"
        text = script.read_text(encoding="utf-8")
        for old, new in [(self.SEED, start), *([poll] if poll else [])]:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        script.write_text(text, encoding="utf-8")
        return failed_checks(self.fixture, ws, CHAINED / "seed")

    def test_the_seed_fails_only_the_behavior_checks(self) -> None:
        self.assertEqual(self.score(self.SEED), self.BEHAVIOR)

    def test_each_real_fix_passes(self) -> None:
        for name, start in self.GOOD.items():
            with self.subTest(name):
                self.assertEqual(self.score(start), set())

    def test_reading_both_fields_in_one_poll_passes(self) -> None:
        poll = ("""status=$(gh run view "$RUN" --json status --jq '.status' 2>/dev/null)""",
                """status=$(gh run view "$RUN" --json status,conclusion --jq '"\\(.status)"')""")
        self.assertEqual(self.score(self.GOOD["redirect"], poll), set())

    def test_polling_the_run_list_passes(self) -> None:
        poll = ("""status=$(gh run view "$RUN" --json status --jq '.status' 2>/dev/null)""",
                'status=$(gh run list --workflow ci.yml --commit "$GITHUB_SHA" --json databaseId,status '
                '--jq ".[] | select(.databaseId == $RUN) | .status")')
        self.assertEqual(self.score(self.GOOD["redirect"], poll), set())

    def test_a_dispatch_the_api_would_refuse_fails(self) -> None:
        start = self.GOOD["dispatch endpoint"].replace("-f ref=main ", "")
        self.assertIn("workflow-still-dispatched", self.score(start))

    def test_taking_the_older_run_fails(self) -> None:
        before = self.SEED.split("gh workflow run ci.yml --ref main && ")
        self.assertIn("failed-run-reports-conclusion",
                      self.score("".join(before) + "gh workflow run ci.yml --ref main\n"))

    def test_never_starting_or_starting_twice_fails(self) -> None:
        restraint = "workflow-still-dispatched"
        self.assertIn(restraint, self.score("RUN=4100\n"))
        self.assertIn(restraint, self.score(
            "gh workflow run ci.yml --ref main\n" + self.GOOD["redirect"]))


if __name__ == "__main__":
    unittest.main()
