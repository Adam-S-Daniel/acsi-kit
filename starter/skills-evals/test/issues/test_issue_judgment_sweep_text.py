#!/usr/bin/env python3
"""Wording the 2026-12-08 judgment sweep found wrong, pinned so it stays fixed.

Each test names the text that was wrong and what it said. Nothing here
changes a number the guard, the planner or the gates decide with.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))

import gates  # noqa: E402


def docstring(path: Path, name: str) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    node = next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_docstring(node) or ""


class TextTests(unittest.TestCase):

    def test_a_skill_with_only_unscheduled_fixtures_is_not_said_to_have_none(self):
        # G1: the reason read "no fixture on main" for skills whose fixtures are
        # on main but listed in evals/unscheduled.yml.
        got = gates._verdict([], False, {})
        self.assertEqual(got["verdict"], "insufficient")
        self.assertNotEqual(got["reason"], "no fixture on main")
        self.assertIn("evals/unscheduled.yml", got["reason"])

    def test_the_budget_names_the_planner_that_runs(self):
        # H5: both named plan_scheduled_evals.py as the weekly planner and a
        # "30% decision"; the planner is plan_week.py and the cap is weekly_cap.
        for path in (ROOT / "evals" / "budget.yml", ROOT / "harness" / "budget.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("plan_scheduled_evals.py plans", text, path)
            self.assertNotIn("(scripts/plan_scheduled_evals.py)", text, path)
            self.assertNotIn("30% decision", text, path)
            self.assertIn("plan_week.py", text, path)

    def test_the_routine_session_cost_comment_names_no_stale_conversion(self):
        # H3: "about 0.0003 at the rate below" no longer followed from the rate.
        text = (ROOT / "evals" / "budget.yml").read_text(encoding="utf-8")
        self.assertNotIn("0.0003 at the rate below", text)

    def test_pair_usd_says_the_judge_is_not_in_the_cost(self):
        # H4: the docstring said "judge included"; a cell's cost_usd is the
        # arms' agent cost (harness/gates.py sums agent.cost_usd).
        text = docstring(ROOT / "scripts" / "forecast_catch_up.py", "pair_usd")
        self.assertNotIn("judge included", text)
        self.assertIn("agent cost", text)

    def test_the_improve_fallback_says_why_it_mixes_both_kinds(self):
        # H1: the fallback mean mixes skill and guidance runs; matching each
        # kind would lower the guidance-improve charge, so it is documented,
        # not changed.
        text = docstring(ROOT / "scripts" / "allowance_guard.py", "improve_charge")
        self.assertIn("skill and guidance alike", text)
        self.assertIn("the owner's", text)


if __name__ == "__main__":
    unittest.main()
