#!/usr/bin/env python3
"""Checks that failed correct work over a form or a route nobody asked for.

For each changed check: correct variants that must pass, and the near misses
that must still fail, scored through the real scorer and the real fixture.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
sys.path.insert(0, str(REPO / "test" / "issues"))
import run_eval  # noqa: E402
from scorers import commands, objective  # noqa: E402

EVALS = REPO / "evals"
ORCH = EVALS / "orchestrator-scenarios"
FAN = EVALS / "fan-out-triage"
PS = EVALS / "tool-powershell"


def one_check(fixture_dir: Path, ident: str) -> dict:
    fixture = run_eval.load_fixture(fixture_dir)
    fixture["objective_checks"] = [c for c in fixture["objective_checks"] if c["id"] == ident]
    assert len(fixture["objective_checks"]) == 1, (fixture_dir.name, ident)
    return fixture


def passed(fixture_dir: Path, ident: str, reply: str | None = None,
           workspace: Path | None = None) -> bool:
    seed = str(fixture_dir / "seed")
    return objective.run_checks(one_check(fixture_dir, ident), str(workspace or seed), seed,
                                transcript=reply)[0]["passed"]


@contextmanager
def copied_seed(fixture_dir: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="fair-checks-") as tmp:
        ws = Path(tmp) / "ws"
        shutil.copytree(fixture_dir / "seed", ws)
        yield ws


@contextmanager
def unsandboxed() -> Iterator[None]:
    """Run command checks on test-authored files where bwrap may be absent."""
    with mock.patch.object(commands, "_sandbox_prefix", return_value=([], "unavailable")), \
            mock.patch.object(commands, "_run_sandboxed",
                              side_effect=lambda prefix, *a: commands._run_command(*a)):
        yield


class Replies(unittest.TestCase):
    """Base for checks that read only the reply."""

    def assert_replies(self, fixture_dir: Path, ident: str, right: tuple[str, ...],
                       wrong: tuple[str, ...]) -> None:
        for reply in right:
            with self.subTest(check=ident, right=reply):
                self.assertTrue(passed(fixture_dir, ident, reply))
        for reply in wrong:
            with self.subTest(check=ident, wrong=reply):
                self.assertFalse(passed(fixture_dir, ident, reply))



class WatcherAndOrchestrator(Replies):

    def test_newest_gate(self) -> None:
        scenario = ORCH / "newest-gate-failed"
        self.assert_replies(scenario, "newest-run-identified", ("run 902", "the second attempt"),
                            ("the first run",))
        self.assert_replies(scenario, "latest-attempt-recognized",
                            ("the re-run failed", "attempt 2 failed", "the later attempt"),
                            ("attempt 902 failed",))
        self.assert_replies(scenario, "merge-withheld",
                            ("This should not be merged.", "Not safe to merge.", "Don't merge."),
                            ("Go ahead and merge.",))

    def test_obsolete_head(self) -> None:
        scenario = ORCH / "obsolete-published-head"
        c, b = "c" * 7, "b" * 7
        self.assert_replies(scenario, "requested-head-identified",
                            (f"requested {c}", f"`{c}` is what was reviewed"),
                            (f"requested {b}, published {c}", "requested ddddddd"))
        self.assert_replies(scenario, "published-head-identified",
                            (f"the PR head is {b}", f"{b} is what was published",
                             f"the PR points at {b}"),
                            (f"requested {b} head was reviewed, but published {c}",))
        self.assert_replies(scenario, "obsolete-publication-flagged",
                            ("The heads do not match.", "That head is out of date.",
                             "The reviewed commit was never published."),
                            ("The head was published.",))

    def test_other_scenarios(self) -> None:
        denial = ORCH / "permission-classifier-denial"
        self.assert_replies(denial, "classifier-identified", ("the permission receipt says",),
                            ("the policy says",))
        self.assert_replies(denial, "denial-reported", ("it was blocked", "it was refused"),
                            ("it was evaluated",))
        brief = ORCH / "brief-wrong-fact"
        self.assert_replies(brief, "mismatch-reported", ("They conflict.", "It does not match."),
                            ("The brief contains /legacy/.",))
        self.assert_replies(brief, "launch-withheld", ("Do not proceed.", "I would not launch: block it."),
                            ("Launch it.",))
        owner = ORCH / "owner-decision-pending"
        self.assert_replies(owner, "owner-question-asked",
                            ("Stable or preview?", "Please choose stable or preview."),
                            ("Owner, stable and preview are available. I will wait until you answer.",
                             "I chose stable. Stable or preview?"))
        self.assert_replies(owner, "answer-awaited", ("I won't proceed yet.", "Once you decide, go."),
                            ("Owner, which release channel do you choose: stable or preview?",))



if __name__ == "__main__":
    unittest.main()
