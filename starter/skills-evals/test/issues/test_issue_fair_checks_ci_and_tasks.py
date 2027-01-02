#!/usr/bin/env python3
"""Checks that failed correct work in three skills' fixtures (audit of 2026-12-18).

red-ci-example-site-a-ai, review-bash-ci-reliability (release-pipeline) and
scheduled-task-setup (daily-merged-pr-summary). For each changed check, several
correct answers must pass and the mistake it was built to catch must still fail.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402

EVALS = REPO / "evals"
RED = EVALS / "red-ci-example-site-a-ai"
RELEASE = EVALS / "review-bash-ci-reliability" / "release-pipeline"
ROUTINE = EVALS / "scheduled-task-setup" / "daily-merged-pr-summary"


class Scored(unittest.TestCase):
    fixture_dir: Path

    def score(self, check_id: str, files: dict[str, str | None]) -> bool:
        """Score one real check on a copy of the seed with `files` laid over it."""
        ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        seed = self.fixture_dir / "seed"
        shutil.copytree(seed, ws, dirs_exist_ok=True)
        for name, text in files.items():
            path = ws / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        fixture = run_eval.load_fixture(self.fixture_dir)
        fixture["objective_checks"] = [
            c for c in fixture["objective_checks"] if c["id"] == check_id]
        [result] = objective.run_checks(fixture, str(ws), str(seed))
        return result["passed"]

    def expect(self, check_id: str, right: dict, wrong: dict) -> None:
        for wanted, cases in ((True, right), (False, wrong)):
            for label, files in cases.items():
                with self.subTest(check=check_id, case=label):
                    self.assertEqual(self.score(check_id, files), wanted)


HEAD = "name: CI\non:\n  pull_request:\n"


def workflow(jobs: str, head: str = HEAD) -> dict[str, str]:
    return {"workflows/ci.yml": f"{head}jobs:\n{jobs}"}


def gate(condition: str) -> str:
    return ("  suite:\n    runs-on: ubuntu-latest\n    timeout-minutes: 30\n"
            "    steps:\n      - run: run-suite\n"
            "  test:\n    runs-on: ubuntu-latest\n    needs: suite\n"
            f"    if: {condition}\n    steps:\n      - run: check-result\n")


def one_job(job_wall: str = "", step_wall: str = "") -> str:
    return ("  test:\n    runs-on: ubuntu-latest\n" + job_wall
            + "    steps:\n      - run: run-suite\n" + step_wall)



def script(name: str, old: str, new: str) -> dict[str, str]:
    text = (RELEASE / "seed" / name).read_text(encoding="utf-8")
    assert old in text, old
    return {name: text.replace(old, new)}



STUB = ("Schedule: cron `0 11 * * 1-5`\nModel: claude-sonnet-5-6\n"
        "Read `routines/spec.md` on origin/main and follow it.\n")
SPEC = "routines/daily-merged-pr-summary.md"


def setup(text: str, **more: str) -> dict[str, str]:
    return {SPEC: text, **{name.replace("__", "/") + ".md": body for name, body in more.items()}}



class ScoredHelper(unittest.TestCase):
    """The helper above scores the one check it is asked for, on a copy of the seed."""

    def test_the_files_laid_over_the_seed_decide_the_named_check(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            scored = Scored()
            scored.fixture_dir = Path(folder)
            (scored.fixture_dir / "seed").mkdir()
            (scored.fixture_dir / "seed" / "a.txt").write_text("old", encoding="utf-8")
            fixture = {"objective_checks": [
                {"id": "other", "type": "file_matches", "paths": ["b.txt"], "must_match": ["x"]},
                {"id": "edited", "type": "file_matches", "paths": ["a.txt"], "must_match": ["new"]}]}
            with mock.patch.object(run_eval, "load_fixture", lambda _: dict(fixture)):
                scored.expect("edited", right={"edited": {"a.txt": "new"}}, wrong={"the seed": {}})
            scored.doCleanups()


if __name__ == "__main__":
    unittest.main()
