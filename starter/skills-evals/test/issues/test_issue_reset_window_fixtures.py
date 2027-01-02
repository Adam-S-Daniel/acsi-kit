"""Five fixtures added 2026-12-24 give the skill improvement loop room on
writing-adrs and scheduled-task-setup. Each is played here with right answers
of different shapes, which must pass every check, and with the mistakes it is
built to catch, which must fail exactly the checks named.

The checks are python probes, run directly on a copy of the seed (they read
files only), so no sandbox or model is needed.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval
from scorers import objective


class Played(unittest.TestCase):
    """A copy of one fixture's seed, and which of its checks fail on it."""

    fixture_path = ""

    def setUp(self) -> None:
        if not self.fixture_path:
            self.skipTest("base class")
        self.fixture_dir = REPO / "evals" / self.fixture_path
        self.fixture = run_eval.load_fixture(self.fixture_dir)
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.ws = Path(holder.name) / "ws"
        shutil.copytree(self.fixture_dir / "seed", self.ws)

    def failed(self) -> set[str]:
        checks = self.fixture["objective_checks"]
        commands = [c for c in checks if c["type"] == "command_succeeds"]
        others = [c for c in checks if c["type"] != "command_succeeds"]
        bad = set()
        for check in commands:
            done = subprocess.run(check["argv"], cwd=self.ws, capture_output=True,
                                  text=True, timeout=30, check=False)
            self.assertNotIn("Traceback", done.stderr, check["id"])
            if done.returncode:
                bad.add(check["id"])
        if others:
            results = objective.run_checks({**self.fixture, "objective_checks": others},
                                           str(self.ws), str(self.fixture_dir / "seed"))
            bad |= {r["id"] for r in results if not r["passed"]}
        return bad

    def edit(self, name: str, old: str, new: str) -> None:
        path = self.ws / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def routines(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "bin/routines", *args], cwd=self.ws,
                              capture_output=True, text=True, timeout=30, check=False,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})



class PlayedHelper(unittest.TestCase):
    """The helper above tells a passing check from a failing one."""

    def test_only_the_failing_check_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            played = Played()
            played.ws = Path(folder)
            (played.ws / "a.txt").write_text("old", encoding="utf-8")
            look = "import sys; sys.exit(open('a.txt').read() != 'new')"
            played.fixture = {"objective_checks": [
                {"id": "fine", "type": "command_succeeds", "argv": [sys.executable, "-c", "pass"]},
                {"id": "edited", "type": "command_succeeds", "argv": [sys.executable, "-c", look]}]}
            self.assertEqual(played.failed(), {"edited"})
            played.edit("a.txt", "old", "new")
            self.assertEqual(played.failed(), set())


if __name__ == "__main__":
    unittest.main()
