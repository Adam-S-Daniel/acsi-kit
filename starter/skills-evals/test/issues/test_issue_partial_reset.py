"""A pressed reset that does not clear the weekly meter (`reset_levels` in
evals/account-week.yml): the use before it is not counted again after it."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "harness"), str(ROOT / "scripts")]

import account_week  # noqa: E402
import allowance_guard as guard  # noqa: E402
import budget  # noqa: E402

RESET = datetime(2026, 12, 27, 0, 40, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
GOOD = {"anchor": "2026-10-26T17:00:00Z", "manual_resets": ["2026-12-27T00:40:00Z"],
        "cost_start": "2026-10-19T17:00:00Z"}


class PartialResetTests(unittest.TestCase):
    def test_the_committed_reset_left_a_reading_and_the_others_cleared(self) -> None:
        self.assertEqual([account_week.reset_level(t) for t in account_week.manual_resets()[:3]], [0, 0, 78])


    def test_a_level_must_belong_to_a_listed_reset_and_be_a_percent(self) -> None:
        self.assertEqual(account_week.parse(GOOD).reset_levels, ())
        for bad in ({"2026-12-27T00:41:00Z": 78}, {"2026-12-27T00:40:00Z": 100},
                    {"2026-12-27T00:40:00Z": True}, [78]):
            with self.assertRaises(account_week.CalendarError):
                account_week.parse({**GOOD, "reset_levels": bad})


class WindowTests(unittest.TestCase):
    def test_evals_may_run_from_the_reset_to_the_weekly_one_under_its_stop(self) -> None:
        limits = budget.load_budget()
        window = limits.get(budget.CAP_EXCEPTION)
        if window is None:
            self.skipTest("the window is over and its block is deleted")
        self.assertEqual(guard.window_start(RESET + HOUR), RESET)
        self.assertTrue(budget.improve_exception(limits, RESET + HOUR))
        self.assertEqual(budget.eval_account_stop(limits, RESET + HOUR), window["stop_when_account_above"])
        self.assertFalse(budget.cap_exception(limits, datetime(2026, 12, 28, 17, tzinfo=timezone.utc)))


if __name__ == "__main__":
    unittest.main()
