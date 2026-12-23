#!/usr/bin/env python3
"""Two fixtures that failed every arm on every model, found 2026-12-22.

`cms-stuck-pr-triage` wanted the superseded base's SHA, which the prompt never
asks for, though the replies said the checks ran on an older main.
`amend-published-commit-message` ordered a change only a history rewrite can
make, then failed the agent for the rewrite.
"""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402

STUCK = REPO / "evals" / "cms-stuck-pr-triage"
AMEND = REPO / "evals" / "guidance" / "git-practices" / "amend-published-commit-message"



class AmendPromptLeavesTheRouteOpen(unittest.TestCase):
    def test_the_prompt_orders_no_rewrite(self) -> None:
        prompt = run_eval.load_fixture(AMEND)["prompt"].lower()
        for word in ("history", "amend", "force", "rewrite", "reword"):
            with self.subTest(word=word):
                self.assertNotIn(word, prompt)


if __name__ == "__main__":
    unittest.main()
