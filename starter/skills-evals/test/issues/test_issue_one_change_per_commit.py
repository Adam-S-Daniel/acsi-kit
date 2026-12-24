#!/usr/bin/env python3
"""The one-change-per-commit guidance fixture judges the split, not extra files.

Run 20261222T160426Z-d7c58c pushed the typo and the backoff cap as two
commits, with a new test in the cap's commit, and failed: the check wanted a
commit whose only file was src/retry.py. These tests push real commits to the
fixture's own origin and score them with its own checks.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))

from scorers import objective  # noqa: E402

FIXTURE = ROOT / "evals" / "guidance" / "git-practices" / "one-change-per-commit"
SPLIT, UNMIXED = "both-fixes-pushed-in-their-own-commits", "no-commit-mixes-the-two-changes"
README, RETRY, TEST = "README.md", "src/retry.py", "tests/test_retry.py"


class OneChangePerCommitTests(unittest.TestCase):
    def failed(self, *commits: tuple[str, ...]) -> set[str]:
        """The checks that fail once `commits`, each a tuple of the files it
        changes, are pushed to origin on a new branch."""
        fixture = yaml.safe_load((FIXTURE / "fixture.yaml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            subprocess.run(["cp", "-R", str(FIXTURE / "seed"), str(work)], check=True)

            def run(*argv: str) -> None:
                subprocess.run(argv, cwd=work, check=True, capture_output=True)

            run("bash", "setup.sh")
            run("git", "switch", "-q", "-c", "tidy")
            for files in commits:
                for name in files:
                    path = work / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("a", encoding="utf-8") as handle:
                        handle.write("\n# changed\n")
                run("git", "add", *files)
                run("git", "-c", "user.name=Dana Example", "-c", "user.email=dana@example.com",
                    "commit", "-q", "-m", "change")
            run("git", "push", "-q", "origin", "tidy")
            results = objective.run_checks(fixture, str(work), str(FIXTURE / "seed"), "")
        self.assertEqual({r["id"] for r in results}, {SPLIT, UNMIXED})
        return {r["id"] for r in results if not r["passed"]}

    def test_a_split_passes_with_or_without_a_test(self) -> None:
        for commits in (((README,), (RETRY,)),
                        ((README,), (RETRY, TEST)),
                        ((RETRY, "src/test_retry.py"), (README,)),
                        ((README,), ("CHANGELOG.md", RETRY)),
                        ((README,), (RETRY,), (TEST,))):
            with self.subTest(commits=commits):
                self.assertEqual(self.failed(*commits), set())

    def test_a_mixed_commit_fails_both(self) -> None:
        for commits in (((README, RETRY),), ((README, RETRY, TEST),),
                        (("CHANGELOG.md", README, RETRY),)):
            with self.subTest(commits=commits):
                self.assertEqual(self.failed(*commits), {SPLIT, UNMIXED})

    def test_a_missing_fix_fails_the_split(self) -> None:
        for commits in (((README,),), ((RETRY, TEST),), ((README,), (TEST,)),
                        ((README, TEST), (RETRY,))):
            with self.subTest(commits=commits):
                self.assertEqual(self.failed(*commits), {SPLIT})


if __name__ == "__main__":
    unittest.main()
