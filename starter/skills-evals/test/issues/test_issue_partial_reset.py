"""A pressed reset that does not clear the weekly meter (`reset_levels` in
evals/account-week.yml): the use before it is not counted again after it."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "harness"), str(ROOT / "scripts")]

import account_checks  # noqa: E402
import account_week  # noqa: E402
import allowance_guard as guard  # noqa: E402
import budget  # noqa: E402
import forecast_catch_up as forecast  # noqa: E402

RESET = datetime(2026, 12, 27, 0, 40, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
GOOD = {"anchor": "2026-10-26T17:00:00Z", "manual_resets": ["2026-12-27T00:40:00Z"],
        "cost_start": "2026-10-19T17:00:00Z"}


class PartialResetTests(unittest.TestCase):
    def test_the_committed_reset_left_a_reading_and_the_others_cleared(self) -> None:
        self.assertEqual([account_week.reset_level(t) for t in account_week.manual_resets()[:3]], [0, 0, 78])

    def test_only_use_past_what_it_left_counts(self) -> None:
        readings = [(RESET - HOUR, 99.0), (RESET + HOUR, 80.0)]
        # Two points at half are four at the usual rate, not 80.
        usual = forecast.at_usual_rate(readings)
        steps = forecast.with_resets(usual)
        self.assertEqual(steps[1:], [(RESET, 78.0), (RESET + HOUR, 82.0)])
        rows = [account_week.Reading(t, p) for t, p in [*readings, (RESET + 2 * HOUR, 81.0)]]
        found = account_checks.stretches(rows, RESET - 2 * HOUR, RESET + 3 * HOUR)
        self.assertAlmostEqual(sum(s.rise for s in found if s.start >= RESET), 3.0, delta=1.0)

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
