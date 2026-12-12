#!/usr/bin/env python3
"""The allowance guard reads through a reset the calendar lacks
(skills-evals#1265, phase 0.4; section 4.6, "An unlisted pressed reset files
nothing, waits for nobody and gives the loop nothing").

The owner can press the weekly reset. The calendar (`evals/account-week.yml`,
`manual_resets`) lists it only on his yes; until then the meter falls while
`resetsAt` keeps its Monday, and the newest reading is a few points although
the account spent the week. The guard bounds booked spend by that reading, so
its bound fell to almost nothing, the pace room grew and the pace hold and
account stop let go: the loop got a fresh budget nobody decided. Now a fall
the calendar does not list is read through (`allowance_guard.reset_carry`):
the earlier reading is added back to the later ones.

This file holds:

  * the replay of 2026-11-04 (readings from the usage-endpoint meter history
    of that week, entered as the CLI's weekly `utilization`) with the
    calendar entry removed: committed spend no lower, the pace room and the
    room below the account stop no higher after the fall than before it;
  * the same replay with the entry present, and across a Monday reset: every
    figure equals the figure without the add-back (today's);
  * a week with no fall, replayed reading by reading: no figure changes;
  * the rule's edges, and a seeded sweep that the add-back never gives the
    loop more room than without it.

Run directories are built by hand with the readings the harness writes; the
runs' own charges are one measured delta each (the figures that matter here
are the account's, not the runs').
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import random
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))
import account_week  # noqa: E402
import allowance_guard as guard  # noqa: E402
import fixture_queue  # noqa: E402
import loop_status  # noqa: E402

UTC = timezone.utc
#: evals/budget.yml's numbers at the time of the replay's tests.
LIMITS = {"weekly_cap": 0.25, "per_run_cap": 0.01, "per_run_overrun": 0.0005,
          "stop_when_account_above": 0.80}
RUN_DELTA = 0.02
NO_MANUAL = dataclasses.replace(account_week.CALENDAR, manual_resets=())
PRESS = datetime(2026, 11, 4, 18, 15, tzinfo=UTC)

# --- Readings: the weekly meter's `seven_day` percent, from the meter history
# (the usage endpoint's whole percents), as `(run id, ((MM-DD HH:MM:SS, percent),
# ...))`: each run's readings are three of the history's 5-minute rows, 5, 25
# and 45 minutes after the run's start. Nothing but times and percents.

WEEK_OF_NOV_2 = (
    ("20261102T173000Z", (("11-02 17:34:35", 0), ("11-02 17:54:35", 3), ("11-02 18:14:35", 5),)),
    ("20261102T230000Z", (("11-02 23:04:36", 23), ("11-02 23:24:35", 24), ("11-02 23:44:35", 26),)),
    ("20261103T050000Z", (("11-03 05:04:36", 34), ("11-03 05:24:35", 34), ("11-03 05:44:35", 34),)),
    ("20261103T120000Z", (("11-03 12:04:35", 39), ("11-03 12:24:35", 40), ("11-03 12:44:35", 41),)),
    ("20261103T160000Z", (("11-03 16:04:35", 55), ("11-03 16:24:35", 57), ("11-03 16:44:35", 59),)),
    ("20261103T200000Z", (("11-03 20:04:35", 69), ("11-03 20:24:35", 70), ("11-03 20:44:35", 71),)),
    ("20261104T003000Z", (("11-04 00:34:35", 83), ("11-04 00:54:35", 84), ("11-04 01:14:35", 84),)),
    ("20261104T060000Z", (("11-04 06:04:36", 95), ("11-04 06:24:36", 95), ("11-04 06:44:36", 95),)),
    ("20261104T120000Z", (("11-04 12:04:35", 99), ("11-04 12:24:35", 99), ("11-04 12:44:35", 99),)),
    ("20261104T150000Z", (("11-04 15:04:36", 100), ("11-04 15:24:36", 100), ("11-04 15:39:36", 100),)),
    ("20261104T183000Z", (("11-04 18:34:35", 0), ("11-04 18:54:35", 2), ("11-04 19:14:35", 3),)),
    ("20261104T210000Z", (("11-04 21:04:35", 7), ("11-04 21:24:35", 8), ("11-04 21:44:35", 9),)),
    ("20261105T020000Z", (("11-05 02:04:36", 12), ("11-05 02:24:36", 12), ("11-05 02:44:36", 12),)),
)

WEEK_OF_NOV_9 = (
    ("20261109T173000Z", (("11-09 17:34:35", 2), ("11-09 17:54:35", 3), ("11-09 18:14:35", 4),)),
    ("20261110T053000Z", (("11-10 05:34:35", 19), ("11-10 05:54:35", 19), ("11-10 06:14:35", 19),)),
    ("20261110T173000Z", (("11-10 17:34:35", 26), ("11-10 17:54:35", 26), ("11-10 18:14:35", 26),)),
    ("20261111T053000Z", (("11-11 05:34:36", 32), ("11-11 05:54:36", 32), ("11-11 06:14:36", 32),)),
    ("20261113T053000Z", (("11-13 05:34:35", 58), ("11-13 05:54:35", 58), ("11-13 06:14:35", 58),)),
    ("20261113T173000Z", (("11-13 17:34:36", 66), ("11-13 17:54:36", 67), ("11-13 18:14:36", 68),)),
    ("20261114T053000Z", (("11-14 05:34:36", 81), ("11-14 05:39:36", 81),)),
    ("20261115T053000Z", (("11-15 05:34:35", 84), ("11-15 05:54:35", 84), ("11-15 06:14:35", 84),)),
    ("20261115T173000Z", (("11-15 17:39:35", 94), ("11-15 17:54:35", 94), ("11-15 18:14:35", 94),)),
    ("20261116T053000Z", (("11-16 05:34:35", 96), ("11-16 05:54:35", 96), ("11-16 06:14:35", 96),)),
)

#: The last run of the week before, which ends before the 17:00 reset.
BEFORE_NOV_9_RESET = (
    ("20261109T160000Z", (("11-09 16:04:35", 95), ("11-09 16:24:35", 96), ("11-09 16:44:35", 96),)),
)


def stamp(text: str) -> datetime:
    return datetime.strptime("2026-" + text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def snapshot(at: datetime, fraction: float, resets_at: datetime, **week) -> dict:
    """One `usage.measured.meter.snapshots` entry as the harness writes it."""
    window = {"utilization": fraction, "resetsAt": int(resets_at.timestamp()), **week}
    return {"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "at_source": "cli_message",
            "info": {"status": "allowed", "resetsAt": int(resets_at.timestamp()),
                     "rateLimitType": "five_hour", "overageStatus": "rejected",
                     "isUsingOverage": False,
                     "unifiedWindows": {
                         "five_hour": {"utilization": 0.01, "resetsAt": 1791660000},
                         "seven_day": window}}}


def write_run(tree: Path, run_id: str, snapshots: list, delta: float = RUN_DELTA) -> Path:
    """One ingested run with one trial summary holding `snapshots`, charged
    `delta` (its measured weekly delta) plus the overrun."""
    run = tree / "routine-results" / f"{run_id}-a1b2c3"
    path = run / "k" / run_id / "with_skill" / "summary.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.strptime(run_id, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")
    window = {"from": 0.5, "to": 0.5 + delta, "delta": delta, "window_reset": False}
    usage = {"started_at": started,
             "meter_delta": {"confounded": True, "scope": "account-wide",
                             "windows": {"seven_day": window}},
             "measured": {"scope": "trial", "started_at": started,
                          "meter": {"snapshots": snapshots, "omitted": 0}}}
    path.write_text(json.dumps({"arm": "x", "usage": usage}), encoding="utf-8")
    return run


def week_runs(tree: Path, runs, resets_at: datetime, now: datetime) -> int:
    """Write the runs of `runs` that had finished by `now` (a run is ingested
    after it ends, so its readings are all at or before `now`); how many."""
    written = 0
    for run_id, readings in runs:
        snaps = [snapshot(stamp(text), percent / 100, resets_at) for text, percent in readings]
        if all(datetime.strptime(s["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) <= now
               for s in snaps):
            write_run(tree, run_id, snaps)
            written += 1
    return written


class Replay(unittest.TestCase):
    """A scratch results tree and the guard's state over it."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.count = 0

    def tree(self) -> Path:
        self.count += 1
        path = self.base / f"tree{self.count}"
        path.mkdir()
        return path

    def state(self, tree: Path, now: datetime, since=None, limits=None) -> dict:
        """The guard's account for the window since the calendar's start (or
        `since`), as the dashboard builds it: every ingested run counted, none
        pending."""
        since = guard.window_start(now) if since is None else since
        runs = guard.ingested_runs(tree, now, since)
        return guard.account(tree, limits or LIMITS, now, (len(runs), 0), since=since,
                             loop_reserve=False)

    @staticmethod
    def today():
        """The guard as it was: the add-back switched off."""
        return mock.patch.object(guard, "reset_carry", return_value=0.0)


class ReplayOfNovember4(Replay):
    """The week of 2026-11-02: the account at 100% by 15:39 UTC on the 4th,
    0% at 18:34 (the owner pressed the reset at 18:15; `resetsAt` stayed Monday)."""

    RESETS = datetime(2026, 11, 9, 17, 0, tzinfo=UTC)
    BEFORE = datetime(2026, 11, 4, 15, 50, tzinfo=UTC)
    AFTER = (datetime(2026, 11, 4, 19, 20, tzinfo=UTC), datetime(2026, 11, 4, 21, 50, tzinfo=UTC),
             datetime(2026, 11, 5, 2, 50, tzinfo=UTC))

    def at(self, now: datetime) -> Path:
        tree = self.tree()
        week_runs(tree, WEEK_OF_NOV_2, self.RESETS, now)
        return tree

    def states(self, calendar):
        with mock.patch.object(account_week, "CALENDAR", calendar):
            return (self.state(self.at(self.BEFORE), self.BEFORE),
                    [self.state(self.at(now), now) for now in self.AFTER])

    def test_the_fixture_is_the_week_the_calendar_pressed(self):
        # The entry the replay removes is the press the readings show.
        self.assertEqual(account_week.CALENDAR.manual_resets[0], PRESS)
        rows = [account_week.Reading(at, pct, self.RESETS) for at, pct in (
            (stamp("11-04 15:39:36"), 100.0), (stamp("11-04 18:34:35"), 0.0),
            (stamp("11-04 18:54:35"), 2.0))]
        self.assertEqual([p.listed for p in account_week.pressed_resets(rows)], [True])
        self.assertEqual([p.listed for p in account_week.pressed_resets(rows, NO_MANUAL)],
                         [False])

    def test_without_the_calendar_entry_the_fall_gives_the_loop_nothing(self):
        before, afters = self.states(NO_MANUAL)
        self.assertEqual(before["account_used"], 1.0)
        self.assertEqual(before["runs"], 10)
        self.assertTrue(before["pace_hold"])
        for after in afters:
            with self.subTest(runs=after["runs"]):
                self.assertGreaterEqual(after["committed"], before["committed"])
                self.assertLessEqual(after["pace_room"], before["pace_room"])
                self.assertLessEqual(after["stop_left"], before["stop_left"])
                self.assertLessEqual(guard.room(after), guard.room(before))
                self.assertGreaterEqual(after["bound"], before["bound"])
                self.assertTrue(after["pace_hold"])
                self.assertEqual(guard.fits(after), 0)
                self.assertIsNotNone(guard.check(after, "eval"))
                # The 100% reading is added back: the account is at 100% and
                # a little, never "a few points".
                self.assertGreater(after["account_used"], 1.0)

    def test_the_hole_was_real_without_the_add_back(self):
        # The same replay through the guard as it stood: committed spend and
        # the bound fall to a few points, the pace room opens, the hold lifts.
        with mock.patch.object(account_week, "CALENDAR", NO_MANUAL):
            with self.today():
                before = self.state(self.at(self.BEFORE), self.BEFORE)
                after = self.state(self.at(self.AFTER[0]), self.AFTER[0])
        self.assertLess(after["committed"], before["committed"])
        self.assertLess(after["bound"], 0.05)
        self.assertGreater(after["pace_room"], before["pace_room"])
        self.assertGreater(after["pace_room"], 0.19)
        self.assertGreater(after["stop_left"], before["stop_left"])
        self.assertTrue(before["pace_hold"])
        self.assertFalse(after["pace_hold"])
        self.assertGreater(guard.fits(after), 0)

    def test_the_add_back_is_the_reading_before_the_fall_at_the_top_of_its_range(self):
        _, afters = self.states(NO_MANUAL)
        # 0.03 at 19:14 plus the 100% reading's range top, 1.01.
        self.assertAlmostEqual(afters[0]["account_used"], 1.01 + 0.03, places=12)

    def test_with_the_entry_present_every_figure_is_todays(self):
        # With the press listed the window starts there; the runs before it
        # are not in the window, and the figures are the guard's as they were.
        with mock.patch.object(account_week, "CALENDAR", account_week.CALENDAR):
            for now in (self.BEFORE, *self.AFTER):
                with self.subTest(now=now.isoformat()):
                    tree = self.at(now)
                    with self.today():
                        todays = self.state(tree, now)
                    self.assertEqual(self.state(tree, now), todays)
        after = self.state(self.at(self.AFTER[0]), self.AFTER[0])
        self.assertEqual(after["runs"], 1)
        self.assertAlmostEqual(after["account_used"], 0.03, places=12)
        self.assertFalse(after["pace_hold"])

    def test_with_the_entry_present_a_window_that_holds_both_sides_reads_as_before(self):
        # Runs from before the press are still on the tree (a window longer
        # than the calendar's, as the tests and `fits` over seven days read):
        # the calendar lists the fall, so it is not read through.
        start = datetime(2026, 11, 2, 17, 0, tzinfo=UTC)
        for now in self.AFTER:
            with self.subTest(now=now.isoformat()):
                tree = self.at(now)
                ours = self.state(tree, now, since=start)
                with self.today():
                    self.assertEqual(ours, self.state(tree, now, since=start))
                self.assertGreater(ours["runs"], 10)
                self.assertEqual(guard.reset_carry(guard.ingested_runs(tree, now, start)), 0.0)

    def test_stale_ahead_holds_the_floor_through_the_fall_too(self):
        # A reading too old for `pace` (14 hours) after the fall: the floor
        # on use now is the later reading plus the one before the fall.
        now = datetime(2026, 11, 5, 11, 0, tzinfo=UTC)
        with mock.patch.object(account_week, "CALENDAR", NO_MANUAL):
            runs = guard.ingested_runs(self.at(self.AFTER[2]), now, datetime(2026, 11, 2, tzinfo=UTC))
            self.assertTrue(guard.stale_ahead(runs, LIMITS, now))
            with self.today():
                self.assertFalse(guard.stale_ahead(runs, LIMITS, now))


class ShownOnThePages(Replay):
    """skills-evals#1276: the figure that reaches the pages says how much of it
    is carried, so a weekly number above the meter is not a mystery."""

    RESETS = ReplayOfNovember4.RESETS
    AFTER = ReplayOfNovember4.AFTER[0]

    @staticmethod
    def build():
        import importlib.util
        spec = importlib.util.spec_from_file_location("dashboard_build", ROOT / "dashboard" / "build.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def tree_after(self) -> Path:
        tree = self.tree()
        week_runs(tree, WEEK_OF_NOV_2, self.RESETS, self.AFTER)
        return tree

    def test_the_dashboard_row_carries_the_guards_add_back_in_points(self):
        build = self.build()
        tree = self.tree_after()
        with mock.patch.object(account_week, "CALENDAR", NO_MANUAL):
            state = self.state(tree, self.AFTER)
            row = build.allowance(tree, self.AFTER)[0]
        self.assertGreater(state["account_carried"], 0.9)
        self.assertAlmostEqual(row["account_carried_points"], state["account_carried"] * 100)
        self.assertAlmostEqual(row["account_week_used"], state["account_used"] * 100)
        self.assertGreater(row["account_week_used"], row["account_carried_points"])

    def test_the_row_says_zero_when_the_calendar_lists_the_press_or_nothing_fell(self):
        build = self.build()
        tree = self.tree_after()
        with mock.patch.object(account_week, "CALENDAR", account_week.CALENDAR):
            self.assertEqual(build.allowance(tree, self.AFTER)[0]["account_carried_points"], 0)
        empty = self.tree()
        (empty / "routine-results").mkdir()
        self.assertEqual(build.allowance(empty, self.AFTER)[0]["account_carried_points"], 0)

    def test_the_loop_status_block_carries_it_too(self):
        tree = self.tree_after()
        with mock.patch.object(account_week, "CALENDAR", NO_MANUAL):
            state = self.state(tree, self.AFTER)
            block = loop_status.status(tree, LIMITS, self.AFTER, state)["guard_pace"]
        self.assertAlmostEqual(block["carried_pct"], state["account_carried"] * 100)
        self.assertAlmostEqual(block["used_pct"], state["account_used"] * 100)
        with mock.patch.object(account_week, "CALENDAR", account_week.CALENDAR):
            listed = loop_status.status(tree, LIMITS, self.AFTER, self.state(tree, self.AFTER))
        self.assertNotIn("carried_pct", listed["guard_pace"])


class WeekWithNoFall(Replay):
    """The week of 2026-11-09, reading by reading: no figure changes."""

    RESETS = datetime(2026, 11, 16, 17, 0, tzinfo=UTC)

    def test_no_figure_changes_at_any_reading(self):
        now, last = datetime(2026, 11, 9, 18, 30, tzinfo=UTC), datetime(2026, 11, 16, 6, 30, tzinfo=UTC)
        checked = 0
        while now <= last:
            tree = self.tree()
            week_runs(tree, WEEK_OF_NOV_9, self.RESETS, now)
            with self.subTest(now=now.isoformat()):
                self.assertEqual(guard.reset_carry(guard.ingested_runs(tree, now, guard.window_start(now))), 0.0)
                with self.today():
                    todays = self.state(tree, now)
                self.assertEqual(self.state(tree, now), todays)
            checked += 1
            now += timedelta(hours=6)
        self.assertGreater(checked, 25)

    def test_a_week_with_runs_after_the_last_reading_changes_nothing_either(self):
        now = datetime(2026, 11, 16, 6, 30, tzinfo=UTC)
        tree = self.tree()
        week_runs(tree, WEEK_OF_NOV_9, self.RESETS, now)
        state = self.state(tree, now)
        self.assertEqual(state["runs"], 10)
        self.assertAlmostEqual(state["account_used"], 0.96, places=12)

    def test_the_monday_reset_is_not_an_unlisted_one(self):
        # 96% before 17:00 on the 9th and 2% after: the reading's own reset
        # time had come, and the calendar has the Monday.
        now = datetime(2026, 11, 10, 6, 30, tzinfo=UTC)
        tree = self.tree()
        week_runs(tree, BEFORE_NOV_9_RESET, datetime(2026, 11, 9, 17, 0, tzinfo=UTC), now)
        week_runs(tree, WEEK_OF_NOV_9, self.RESETS, now)
        since = datetime(2026, 11, 9, 15, 0, tzinfo=UTC)
        runs = guard.ingested_runs(tree, now, since)
        self.assertEqual(len(runs), 3)
        self.assertEqual(guard.reset_carry(runs), 0.0)
        with mock.patch.object(account_week, "CALENDAR", NO_MANUAL):
            self.assertEqual(guard.reset_carry(runs), 0.0)  # its resetsAt had come, listed or not
        with self.today():
            todays = self.state(tree, now, since=since)
        self.assertEqual(self.state(tree, now, since=since), todays)


class ResetCarry(Replay):
    """`reset_carry` on its own: the rule's edges."""

    #: A mid-week afternoon far from the Monday reset and from the pressed one.
    T0 = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
    RESETS = datetime(2026, 11, 23, 17, 0, tzinfo=UTC)

    def carry(self, readings, high=True, calendar=None, **week) -> float:
        """The carry over `readings`, `(minutes after T0, fraction)`, one run
        each so file order says nothing."""
        tree = self.tree()
        for index, (minutes, fraction) in enumerate(readings):
            at = self.T0 + timedelta(minutes=minutes)
            write_run(tree, f"20261118T{index:02d}0000Z",
                      [snapshot(at, fraction, self.RESETS, **week)])
        runs = guard.ingested_runs(tree, self.T0 + timedelta(days=1), self.T0 - timedelta(days=1))
        with mock.patch.object(account_week, "CALENDAR", calendar or account_week.CALENDAR):
            return guard.reset_carry(runs, high=high)

    def test_a_fall_adds_the_reading_before_it_at_the_top_of_its_range(self):
        self.assertAlmostEqual(self.carry([(0, 0.40), (30, 0.02)]), 0.41, places=12)
        self.assertAlmostEqual(self.carry([(0, 0.40), (30, 0.02)], high=False), 0.40, places=12)

    def test_no_fall_adds_nothing(self):
        self.assertEqual(self.carry([]), 0.0)
        self.assertEqual(self.carry([(0, 0.40)]), 0.0)
        self.assertEqual(self.carry([(0, 0.40), (30, 0.40), (60, 0.41), (90, 0.7)]), 0.0)

    def test_a_fall_must_clear_the_readers_range(self):
        # The CLI truncates: 40 is anything in [40, 41). 39 is [39, 40): the
        # ranges touch, so a point of fall says nothing; two points does.
        self.assertEqual(self.carry([(0, 0.40), (30, 0.39)]), 0.0)
        self.assertAlmostEqual(self.carry([(0, 0.40), (30, 0.38)]), 0.41, places=12)

    def test_a_reading_whose_reset_time_had_come_is_a_weekly_reset(self):
        tree = self.tree()
        write_run(tree, "20261118T000000Z", [snapshot(self.T0, 0.80, self.T0 + timedelta(minutes=20))])
        write_run(tree, "20261118T010000Z", [snapshot(self.T0 + timedelta(minutes=30), 0.0, self.RESETS)])
        runs = guard.ingested_runs(tree, self.T0 + timedelta(days=1), self.T0 - timedelta(days=1))
        self.assertEqual(guard.reset_carry(runs), 0.0)

    def test_a_fall_the_calendar_lists_is_not_read_through(self):
        press = self.T0 + timedelta(minutes=15)
        listed = dataclasses.replace(account_week.CALENDAR, manual_resets=(press,))
        self.assertEqual(self.carry([(0, 0.40), (30, 0.01)], calendar=listed), 0.0)
        self.assertAlmostEqual(self.carry([(0, 0.40), (30, 0.01)], calendar=NO_MANUAL), 0.41, places=12)
        # Five minutes of slack either side of the two readings, no more.
        for offset, expected in ((-5, 0.0), (-6, 0.41), (35, 0.0), (36, 0.41)):
            with self.subTest(offset=offset):
                moved = dataclasses.replace(NO_MANUAL, manual_resets=(self.T0 + timedelta(minutes=offset),))
                self.assertAlmostEqual(self.carry([(0, 0.40), (30, 0.01)], calendar=moved),
                                       expected, places=12)

    def test_the_scheduled_reset_between_two_readings_lists_a_fall_too(self):
        tree = self.tree()
        monday = datetime(2026, 11, 23, 17, 0, tzinfo=UTC)
        # Its resetsAt (a stale one) says the week has not ended.
        write_run(tree, "20261123T160000Z", [snapshot(monday - timedelta(minutes=2), 0.9, monday + timedelta(hours=1))])
        write_run(tree, "20261123T170000Z", [snapshot(monday + timedelta(minutes=3), 0.0, monday + timedelta(hours=2))])
        runs = guard.ingested_runs(tree, monday + timedelta(days=1), monday - timedelta(days=1))
        self.assertEqual(guard.reset_carry(runs), 0.0)

    def test_two_falls_add_both_readings(self):
        self.assertAlmostEqual(self.carry([(0, 0.40), (30, 0.02), (60, 0.20), (90, 0.01)]),
                               0.41 + 0.21, places=12)

    def test_an_unusable_reading_is_not_a_fall(self):
        tree = self.tree()
        bad = [{"utilization": "0.0"}, {"utilization": True}, {"utilization": -0.1},
               {"utilization": 1.5}, {"utilization": float("nan")}, {"resetsAt": None},
               {"resetsAt": "soon"}]
        write_run(tree, "20261118T000000Z", [snapshot(self.T0, 0.9, self.RESETS)])
        for index, week in enumerate(bad, start=1):
            write_run(tree, f"20261118T{index:02d}0000Z",
                      [snapshot(self.T0 + timedelta(minutes=index), 0.0, self.RESETS, **week)])
        runs = guard.ingested_runs(tree, self.T0 + timedelta(days=1), self.T0 - timedelta(days=1))
        self.assertEqual(guard.reset_carry(runs), 0.0)

    def test_the_order_is_the_readings_time_not_the_files(self):
        # The same two readings, the newer in the run listed first.
        tree = self.tree()
        write_run(tree, "20261118T000000Z", [snapshot(self.T0 + timedelta(minutes=30), 0.02, self.RESETS)])
        write_run(tree, "20261118T010000Z", [snapshot(self.T0, 0.40, self.RESETS)])
        runs = guard.ingested_runs(tree, self.T0 + timedelta(days=1), self.T0 - timedelta(days=1))
        self.assertAlmostEqual(guard.reset_carry(runs), 0.41, places=12)

    def test_the_charges_are_not_touched(self):
        # The add-back moves the account's readings, never a run's charge.
        tree = self.tree()
        write_run(tree, "20261118T000000Z", [snapshot(self.T0, 0.40, self.RESETS)])
        write_run(tree, "20261118T010000Z", [snapshot(self.T0 + timedelta(minutes=30), 0.02, self.RESETS)])
        now = self.T0 + timedelta(hours=2)
        since = self.T0 - timedelta(days=1)
        ours = self.state(tree, now, since=since)
        with self.today():
            theirs = self.state(tree, now, since=since)
        for key in ("spent", "runs", "reservation", "improve_charge", "cap"):
            self.assertEqual(ours[key], theirs[key], key)
        self.assertGreater(ours["bound"], theirs["bound"])


class AcrossTheMonday(Replay):
    """The carry ends with the week. `hold` and fixture_queue's `pace_held`
    read the last seven days, not the calendar's window, so they see readings
    from before a Monday reset: an unlisted press on Saturday must not hold
    the loop through the next week."""

    MONDAY = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)
    BUDGET = ROOT / "evals" / "budget.yml"

    def tree_with_press(self) -> Path:
        tree = self.tree()
        # Saturday 85%, then 1% with the same Monday ahead (the press), then
        # 5% on Tuesday of the next week, whose reset is a week later.
        write_run(tree, "20261128T100000Z", [snapshot(datetime(2026, 11, 28, 10, 30, tzinfo=UTC), 0.85, self.MONDAY)])
        write_run(tree, "20261128T140000Z", [snapshot(datetime(2026, 11, 28, 14, 30, tzinfo=UTC), 0.01, self.MONDAY)])
        write_run(tree, "20261201T100000Z", [snapshot(datetime(2026, 12, 1, 10, 30, tzinfo=UTC), 0.05, self.MONDAY + guard.WINDOW)])
        return tree

    def hold(self, tree: Path, now: datetime) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = guard.main(["hold", "--results-tree", str(tree), "--budget", str(self.BUDGET)], now=now)
        self.assertEqual(code, 0)
        return out.getvalue().strip()

    def test_the_hold_lifts_at_the_calendar_reset(self):
        tree = self.tree_with_press()
        saturday, tuesday = datetime(2026, 11, 28, 15, 0, tzinfo=UTC), datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
        # Before the Monday the press is read through: 1% plus the 85%.
        self.assertEqual(self.hold(tree, saturday), "pace_hold=true")
        self.assertTrue(fixture_queue.pace_held(tree, self.BUDGET, saturday))
        # After it the week is new: 5% of a week 11% gone is under the pace line.
        self.assertEqual(self.hold(tree, tuesday), "pace_hold=false")
        self.assertFalse(fixture_queue.pace_held(tree, self.BUDGET, tuesday))
        self.assertEqual(guard.reset_carry(guard.ingested_runs(tree, tuesday)), 0.0)
        self.assertEqual(guard.reset_carry(guard.ingested_runs(tree, tuesday), high=False), 0.0)

    def test_the_guard_and_the_rolling_readers_agree_after_the_monday(self):
        tree = self.tree_with_press()
        now = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
        runs = guard.ingested_runs(tree, now, guard.window_start(now))
        state = guard.account(tree, LIMITS, now, (len(runs), 0), loop_reserve=False)
        self.assertFalse(state["pace_hold"])
        self.assertEqual(guard.pace(guard.ingested_runs(tree, now), LIMITS, now),
                         guard.pace(runs, LIMITS, now))

    def test_the_texts_say_the_figure_is_a_reading_plus_what_was_added_back(self):
        # `account_used` stays the figure the guard decides on; the state and
        # its texts name the part that is not a reading.
        tree = self.tree_with_press()
        shutil.rmtree(tree / "routine-results" / "20261201T100000Z-a1b2c3")  # not yet taken
        now = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
        runs = guard.ingested_runs(tree, now, guard.window_start(now))
        state = guard.account(tree, LIMITS, now, (len(runs), 0), loop_reserve=False)
        self.assertAlmostEqual(state["account_carried"], 0.86, places=12)
        self.assertAlmostEqual(state["account_used"], 0.87, places=12)
        line = guard.describe(state)
        self.assertIn("account at 87.0% (the 1.0% reading plus the 86.0% before a reset the calendar lacks, added back)", line)
        why = loop_status.verdict(state)[1]
        self.assertIn("without a reset on the calendar", why)
        self.assertIn("calendar's next weekly reset", why)
        # Without a fall the texts are the ones they were.
        clean = {**state, "account_carried": 0.0, "account_used": 0.01}
        self.assertNotIn("added back", guard.describe(clean))
        self.assertNotIn("calendar", loop_status.verdict(clean)[1])

    def test_a_pressed_reset_in_the_calendar_ends_the_carry_too(self):
        # A fall, then a listed press: the carry before the press is last
        # week's, though the later readings share its `resetsAt`.
        tree = self.tree()
        resets = datetime(2026, 12, 7, 17, 0, tzinfo=UTC)
        write_run(tree, "20261201T100000Z", [snapshot(datetime(2026, 12, 1, 10, 0, tzinfo=UTC), 0.60, resets)])
        write_run(tree, "20261201T120000Z", [snapshot(datetime(2026, 12, 1, 12, 0, tzinfo=UTC), 0.02, resets)])
        write_run(tree, "20261202T100000Z", [snapshot(datetime(2026, 12, 2, 10, 0, tzinfo=UTC), 0.10, resets)])
        runs = guard.ingested_runs(tree, datetime(2026, 12, 3, tzinfo=UTC), datetime(2026, 11, 30, tzinfo=UTC))
        self.assertAlmostEqual(guard.reset_carry(runs), 0.61, places=12)
        press = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
        listed = dataclasses.replace(account_week.CALENDAR, manual_resets=(press,))
        with mock.patch.object(account_week, "CALENDAR", listed):
            self.assertEqual(guard.reset_carry(runs), 0.0)


class NeverMoreRoom(Replay):
    """A seeded sweep over made-up weeks: whatever the readings do, the guard
    with the add-back never gives the loop more than without it."""

    def test_no_figure_loosens(self):
        rng = random.Random(1265)
        resets = datetime(2026, 11, 23, 17, 0, tzinfo=UTC)
        falls = 0
        for case in range(60):
            tree = self.tree()
            start = datetime(2026, 11, 16, 17, 30, tzinfo=UTC) + timedelta(hours=rng.randrange(0, 150))
            level, readings = rng.uniform(0, 60), []
            for index in range(rng.randrange(1, 7)):
                if rng.random() < 0.35:
                    level = rng.uniform(0, level)  # a fall: a pressed reset, or noise
                else:
                    level = min(100.0, level + rng.uniform(0, 15))
                readings.append((start + timedelta(minutes=45 * index), int(level)))
            for at, percent in readings:
                write_run(tree, f"{at:%Y%m%dT%H%M%SZ}", [snapshot(at, percent / 100, resets)],
                          delta=rng.choice((0.0, 0.01, 0.02)))
            now = readings[-1][0] + timedelta(minutes=rng.randrange(1, 90))
            ours = self.state(tree, now, since=start - timedelta(hours=1))
            with self.today():
                theirs = self.state(tree, now, since=start - timedelta(hours=1))
            falls += guard.reset_carry(guard.ingested_runs(tree, now, start - timedelta(hours=1))) > 0
            with self.subTest(case=case):
                self.assertGreaterEqual(ours["committed"], theirs["committed"] - 1e-12)
                self.assertGreaterEqual(ours["pending"], theirs["pending"] - 1e-12)
                self.assertLessEqual(ours["pace_room"], theirs["pace_room"] + 1e-12)
                self.assertLessEqual(ours["stop_left"], theirs["stop_left"] + 1e-12)
                self.assertGreaterEqual(ours["bound"], theirs["bound"] - 1e-12)
                self.assertLessEqual(guard.room(ours), guard.room(theirs) + 1e-12)
                self.assertLessEqual(guard.fits(ours), guard.fits(theirs))
                self.assertGreaterEqual(ours["pace_hold"], theirs["pace_hold"])
                for key in ("spent", "runs", "reservation"):
                    self.assertEqual(ours[key], theirs[key])
        self.assertGreater(falls, 5)  # the sweep does reach the rule


if __name__ == "__main__":
    unittest.main()
