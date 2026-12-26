"""The plan's limits can count use at a share of the usual rate for a while
(`rate_periods` in evals/account-week.yml; the first is the holiday 2026 offer).
Points come from tokens at the usual rate, so what is charged to a time in such a
period takes the share, and what looks forward or calibrates stays at the usual rate."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for folder in ("harness", "scripts", "dashboard"):
    sys.path.insert(0, str(ROOT / folder))

import account_checks  # noqa: E402
import account_week  # noqa: E402
import allowance_guard as guard  # noqa: E402
import build as dashboard_build  # noqa: E402
import forecast_catch_up as forecast  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
import plan_week  # noqa: E402

HOUR = timedelta(hours=1)
WEEK = timedelta(days=7)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


START, STOP = utc("2026-12-21T19:00"), utc("2027-01-04T00:00")
BASE = {"anchor": "2026-11-02T17:00:00Z", "manual_resets": [], "cost_start": "2026-10-19T17:00:00Z"}


def row(start: str, until: str, share: object = 0.5) -> dict:
    return {"from": start, "until": until, "share": share}


class CalendarTests(unittest.TestCase):
    def test_the_offer_is_half_from_its_start_to_just_before_its_end(self) -> None:
        for at, share in ((START - HOUR, 1), (START, 0.5), (STOP - HOUR, 0.5), (STOP, 1)):
            self.assertEqual(account_week.rate_share(at), share, at)

    def test_the_mean_over_a_week_weighs_the_hours_in_the_period(self) -> None:
        last = utc("2026-12-28T17:00")
        self.assertAlmostEqual(account_week.mean_rate_share(last, last + WEEK), 1 - 0.5 * 151 / 168)
        self.assertEqual(account_week.mean_rate_share(START - WEEK, START), 1)
        self.assertEqual(account_week.mean_rate_share(START, START), 0.5)

    def test_a_file_without_periods_still_loads(self) -> None:
        self.assertEqual(account_week.parse(dict(BASE)).rate_periods, ())

    def test_malformed_periods_are_refused(self) -> None:
        good = row("2026-12-21T19:00:00Z", "2027-01-04T00:00:00Z")
        for bad in ({}, [{"from": good["from"]}], [row(good["until"], good["from"])],
                    [good, row("2027-01-01T00:00:00Z", "2027-02-01T00:00:00Z")],
                    *([{**good, "share": s}] for s in (0, -1, 1.5, True, "0.5", None, float("nan")))):
            with self.subTest(bad=bad), self.assertRaises(account_week.CalendarError):
                account_week.parse({**BASE, "rate_periods": bad})


class GuardTests(unittest.TestCase):
    def test_a_run_takes_the_share_of_its_fire_time(self) -> None:
        self.assertEqual(guard.run_share(Path("20261224T030000Z-abcdef")), 0.5)
        self.assertEqual(guard.run_share(Path("20261220T030000Z-abcdef")), 1)
        self.assertEqual(guard.run_share(Path("not-a-run")), 1)

    def test_only_token_priced_charges_take_the_share(self) -> None:
        limits = {"per_run_overrun": 0.0005, guard.ROUTINE_CHARGE: 0.002}
        charges = {"a": (0.01, True), "b": (0.03, False)}
        one = {"x": ("a", [])}
        with mock.patch.object(guard, "_invocation_charge", side_effect=lambda usage, *a, **k: charges[usage]):
            blocks = {"x": ("a", []), "y": ("b", [])}
            full = guard._with_routine(blocks, limits)
            half = guard._with_routine(blocks, limits, None, 0.5)
            own = guard._with_routine(one, limits, None, 0.5)
        self.assertAlmostEqual(full, 0.04)
        self.assertAlmostEqual(half, 0.005 + 0.03)
        self.assertAlmostEqual(own, 0.005 + 0.001)

    def test_a_measured_cost_is_at_the_usual_rate_whenever_the_run_was(self) -> None:
        with mock.patch.object(guard, "_invocation_charge", return_value=(0.01, False)):
            cost = guard._with_routine({"x": ("a", [])}, {"per_run_overrun": 0.0005}, meter_share=0.5)
        self.assertAlmostEqual(cost, 0.02)

    def test_a_record_charge_brings_its_meter_delta_to_the_usual_rate(self) -> None:
        record = {"trigger_calls": 0, "delta": 0.01, "first": {"utilization": 0.40},
                  "last": {"utilization": 0.41},
                  "points": {"points": 1.0, "usd": 2.0, "table": None, "complete": False}}
        limits = {"legacy_usd_per_point": 12.0}
        with mock.patch.object(guard, "record_dollars", return_value=(2.0, True)), \
                mock.patch.object(guard, "bracket_clean", return_value=True):
            usual = guard.record_charge({**record, "run_id": "20261215T030000Z-abcdef"}, limits, 0.05)
            half = guard.record_charge({**record, "run_id": "20261224T030000Z-abcdef"}, limits, 0.05)
        self.assertAlmostEqual(half, usual * 2)


class ForecastTests(unittest.TestCase):
    def test_readings_are_brought_to_the_usual_rate(self) -> None:
        t = utc("2026-12-23T00:00")
        found = forecast.at_usual_rate([(t, 40.0), (t + HOUR, 43.0), (t + 2 * HOUR, 42.0)])
        self.assertAlmostEqual(found[1][1] - found[0][1], 6.0)
        self.assertAlmostEqual(found[2][1] - found[1][1], -2.0)

    def test_a_reset_starts_again(self) -> None:
        reset = utc("2026-12-28T17:00")
        found = forecast.at_usual_rate([(reset - HOUR, 97.0), (reset + HOUR, 1.0)])
        self.assertAlmostEqual(found[1][1], 2.0)

    def test_readings_outside_a_period_are_unchanged(self) -> None:
        t = utc("2026-12-01T00:00")
        rows = [(t, 10.0), (t + HOUR, 12.0), (t + WEEK, 3.0), (t + WEEK + HOUR, 5.0)]
        for (_, want), (_, got) in zip(rows, forecast.at_usual_rate(rows), strict=True):
            self.assertAlmostEqual(want, got)


class OtherFigureTests(unittest.TestCase):
    def test_logged_hours_take_the_share_before_a_ratio(self) -> None:
        self.assertEqual(account_checks.counted({START - HOUR: 2.0, START: 2.0}), {START - HOUR: 2.0, START: 1.0})

    def test_planned_costs_match_what_the_guard_will_charge(self) -> None:
        self.assertEqual(plan_week.at_rate_share(0.2, START), 0.1)
        self.assertEqual(plan_week.at_rate_share(0.2, STOP), 0.2)
        self.assertIsNone(plan_week.at_rate_share(None, START))

    def test_ingest_reads_the_share_from_the_run_id(self) -> None:
        self.assertEqual(ingest._rate_share("20261224T030000Z-abcdef"), 0.5)
        self.assertEqual(ingest._rate_share("20270105T030000Z-abcdef"), 1)
        self.assertEqual(ingest._rate_share("local"), 1)

    def test_the_dashboard_weighs_a_week_by_its_hours_so_far(self) -> None:
        week = utc("2026-12-28T17:00")
        self.assertEqual(dashboard_build.week_share(week, week + timedelta(days=2)), 0.5)
        self.assertAlmostEqual(dashboard_build.week_share(week, week + 3 * WEEK), 1 - 0.5 * 151 / 168)

    def test_scheduled_task_points_are_as_charged_and_dollars_are_not(self) -> None:
        week = utc("2026-12-28T17:00")
        sched = {"points_per_week": 6.0, "usd_per_week": 60.0, "since": week}
        with mock.patch.object(dashboard_build, "week_share", return_value=0.5):
            points = dashboard_build.scheduled_week_usd(sched, [week], week + WEEK, "points_per_week")
            usd = dashboard_build.scheduled_week_usd(sched, [week], week + WEEK)
        self.assertEqual((points[0], usd[0]), (3.0, 60.0))


if __name__ == "__main__":
    unittest.main()
