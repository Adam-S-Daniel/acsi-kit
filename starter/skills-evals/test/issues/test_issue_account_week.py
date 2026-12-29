"""harness/account_week.py and evals/account-week.yml (skills-evals#1265, 4.7).

The account week was defined four times (the guard, the forecast, the
dashboard's cost weeks, the explorer's impact view). This file holds:

  * the golden replay: every week from the anchor to well past today, hour by
    hour and at each edge, through the OLD code (frozen below as it stood at
    b3d16de, with the constants as literals) and the new module, for every
    site that read the constants, asserted identical, around the 2026-11-04
    manual reset included;
  * the file's strict shape;
  * the pressed-reset detector (4.6, "Pressed reset, defined once");
  * that no reader of the old constants remains.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
import math
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))
import account_week as aw  # noqa: E402
import allowance_guard as guard  # noqa: E402
import forecast_catch_up as fc  # noqa: E402
import loop_status  # noqa: E402

UTC = timezone.utc
_spec = importlib.util.spec_from_file_location("dashboard_build", ROOT / "dashboard" / "build.py")
build = importlib.util.module_from_spec(_spec)
sys.modules["dashboard_build"] = build
_spec.loader.exec_module(build)
WEEK = timedelta(days=7)


def at(*parts, second=0):
    return datetime(*parts, second, tzinfo=UTC)


# --- The old definitions, frozen with their constants as literals ---------------

OLD_ACCOUNT_WEEK_RESET = datetime(2026, 10, 26, 17, 0, tzinfo=UTC)  # allowance_guard.py
OLD_MANUAL_RESETS = (datetime(2026, 11, 4, 18, 15, tzinfo=UTC),)    # allowance_guard.py
# The old code took each press from its constant; a press listed in the YAML
# since is one the old code would have had added there, so the replay uses all.
LISTED = aw.CALENDAR.manual_resets
OLD_RESET_ANCHOR = datetime(2026, 10, 26, 17, tzinfo=UTC)           # forecast_catch_up.py
OLD_COST_START = datetime(2026, 10, 19, 17, 0, tzinfo=UTC)          # dashboard/build.py
OLD_REPLAY_EDGE = timedelta(hours=6)
OLD_REPLAY_STEP = timedelta(minutes=5)


def old_window_start(now):
    """allowance_guard.window_start."""
    weeks = (now - OLD_ACCOUNT_WEEK_RESET) // WEEK
    start = OLD_ACCOUNT_WEEK_RESET + weeks * WEEK
    return max([start] + [reset for reset in LISTED if start <= reset <= now])


def old_next_reset(now):
    """loop_status.next_reset, and the expression in dashboard/build.py allowance()."""
    weeks = (now - OLD_ACCOUNT_WEEK_RESET) // WEEK + 1
    return OLD_ACCOUNT_WEEK_RESET + weeks * WEEK


def old_week_starts(start, now):
    """dashboard/build.py week_starts."""
    out = [start]
    while out[-1] + WEEK <= now:
        out.append(out[-1] + WEEK)
    return out if now >= start else []


def old_with_resets(span):
    """forecast_catch_up.with_resets."""
    out = [span[0]]
    for (t0, _), (t1, p1) in zip(span, span[1:]):
        weekly = OLD_RESET_ANCHOR + WEEK * math.floor((t1 - OLD_RESET_ANCHOR) / WEEK)
        resets = [r for r in (weekly, *LISTED) if t0 < r < t1]
        if resets:
            out.append((max(resets), 0.0))
        out.append((t1, p1))
    return out


def old_non_eval_week_curves(readings, eval_runs, end, weeks, fade=0):
    """forecast_catch_up.non_eval_week_curves."""
    out = []
    current = OLD_RESET_ANCHOR + WEEK * math.floor((end - OLD_RESET_ANCHOR) / WEEK)
    for back in range(weeks + math.ceil(fade / 7) + 2, 0, -1):
        start = current - WEEK * back
        if start < OLD_RESET_ANCHOR:
            continue
        stop = start + WEEK
        weight = fc.replay_week_weight((end - stop) / timedelta(days=1), weeks, fade)
        if weight <= 0:
            continue
        span = sorted((t, p) for t, p in readings if start <= t < stop)
        manual = any(start < r < stop for r in LISTED)
        if (len(span) >= 2 and not manual and span[0][0] - start <= OLD_REPLAY_EDGE
                and stop - span[-1][0] <= OLD_REPLAY_EDGE):
            runs = sorted((t, p) for t, p in eval_runs if start <= t < stop)
            curve, spent, j, i, level = [], 0.0, 0, 0, 0.0
            t = start
            while t < stop:
                while j < len(runs) and runs[j][0] <= t:
                    spent += runs[j][1]
                    j += 1
                while i + 1 < len(span) and span[i + 1][0] <= t:
                    i += 1
                (t0, p0) = span[i]
                if t <= t0 or i + 1 == len(span):
                    meter = p0
                else:
                    (t1, p1) = span[i + 1]
                    meter = p0 + (p1 - p0) * ((t - t0) / (t1 - t0))
                level = max(level, meter - spent)
                curve.append(((t - start).total_seconds() / 3600, level))
                t += OLD_REPLAY_STEP
            out.append({"week_start": start.isoformat(), "total": level, "weight": weight,
                        "curve": curve})
    return out


def old_eval_pace(runs, cap_points, now, since=None):
    """forecast_catch_up.eval_pace."""
    paces = []
    start = OLD_RESET_ANCHOR
    if since is not None and since > start:
        start += WEEK * math.ceil((since - start) / WEEK)
    while start < now:
        total = 0.0
        for t, points in sorted(runs):
            if start <= t < start + timedelta(days=7):
                total += points
                if total >= cap_points:
                    hours = (t - start).total_seconds() / 3600
                    if hours > 0:
                        paces.append(cap_points / hours)
                    break
        start += timedelta(days=7)
    if not paces:
        return None
    paces.sort()
    return {"points_per_hour": paces[len(paces) // 2], "weeks": len(paces)}


# --- The replay -----------------------------------------------------------------

FIRST = OLD_COST_START - 2 * WEEK          # two weeks before the first cost week
LAST = at(2027, 6, 30, 0, 0)                # well past today (2026-12-08)
MICRO = timedelta(microseconds=1)


def boundaries():
    """Every weekly reset and the manual one, from before the anchor to LAST."""
    out, t = [], OLD_ACCOUNT_WEEK_RESET - 3 * WEEK
    while t <= LAST:
        out.append(t)
        t += WEEK
    return out + list(LISTED)


def instants():
    """Each hour from FIRST to LAST, and each edge with a microsecond and a
    second either side."""
    out, t = [], FIRST
    while t <= LAST:
        out.append(t)
        t += timedelta(hours=1)
    for b in boundaries():
        for d in (MICRO, timedelta(seconds=1), timedelta(minutes=1)):
            out += [b - d, b + d]
        out.append(b)
    return sorted(set(out))


class GoldenReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.times = instants()

    def test_the_committed_values_are_the_constants_the_code_had(self):
        cal = aw.CALENDAR
        # Presses listed since the move to the YAML come after the old ones.
        self.assertEqual((cal.anchor, cal.manual_resets[:len(OLD_MANUAL_RESETS)], cal.cost_start),
                         (OLD_ACCOUNT_WEEK_RESET, OLD_MANUAL_RESETS, OLD_COST_START))
        self.assertEqual(OLD_ACCOUNT_WEEK_RESET, OLD_RESET_ANCHOR)

    def test_the_guards_window_start(self):
        for now in self.times:
            self.assertEqual(guard.window_start(now), old_window_start(now), now)

    def test_the_guards_window_around_the_manual_reset(self):
        pressed = OLD_MANUAL_RESETS[0]
        self.assertEqual(guard.window_start(pressed - MICRO), at(2026, 11, 2, 17, 0))
        self.assertEqual(guard.window_start(pressed), pressed)
        self.assertEqual(guard.window_start(at(2026, 11, 9, 17, 0)), at(2026, 11, 9, 17, 0))

    def test_the_next_scheduled_reset_ignores_the_manual_one(self):
        for now in self.times:
            self.assertEqual(loop_status.next_reset(now), old_next_reset(now), now)
            self.assertEqual(aw.next_reset(now), old_next_reset(now), now)
        self.assertEqual(aw.next_reset(OLD_MANUAL_RESETS[0] + timedelta(hours=1)),
                         at(2026, 11, 9, 17, 0))

    def test_the_dashboards_cost_weeks(self):
        for now in self.times:
            self.assertEqual(build.week_starts(OLD_COST_START, now),
                             old_week_starts(OLD_COST_START, now), now)
            self.assertEqual(aw.cost_weeks(now), old_week_starts(OLD_COST_START, now), now)
        self.assertEqual(build.week_starts(OLD_COST_START, OLD_COST_START - MICRO), [])
        # Spend weeks keep their Monday labels (check_spend requires them).
        for start in aw.cost_weeks(LAST):
            self.assertEqual(start.weekday(), 0)
            self.assertEqual((start.hour, start.minute), (17, 0))

    def test_with_resets_over_every_gap_the_readings_can_have(self):
        # The old code read every reset as a fall to zero; a partial one is
        # in test_issue_partial_reset.py.
        self.enterContext(mock.patch.object(
            aw, "CALENDAR", dataclasses.replace(aw.CALENDAR, reset_levels=())))
        for step in (timedelta(minutes=7), timedelta(hours=5), timedelta(hours=53),
                     timedelta(days=8)):
            span, t = [], FIRST
            while t <= LAST:
                span.append((t, float(len(span) % 100)))
                t += step
            self.assertEqual(fc.with_resets(span), old_with_resets(span), step)
        # Readings placed exactly on and around each reset.
        edge = []
        for b in boundaries():
            edge += [(b - MICRO, 50.0), (b, 3.0), (b + MICRO, 4.0)]
        edge.sort()
        self.assertEqual(fc.with_resets(edge), old_with_resets(edge))
        around = [(at(2026, 11, 4, 18, 14), 60.0), (at(2026, 11, 4, 18, 16), 61.0)]
        self.assertEqual(fc.with_resets(around)[1], (OLD_MANUAL_RESETS[0], 0.0))

    def readings(self, first, last, hours=6):
        """A meter that climbs through each allowance week and resets on the
        Monday (and at the manual reset)."""
        out, t = [], first
        while t <= last:
            week = old_window_start(t)
            out.append((t, min(99.0, (t - week).total_seconds() / 3600 * 0.5)))
            t += timedelta(hours=hours)
        return out

    def test_the_pace_hold_replay_for_every_end_instant(self):
        readings = self.readings(OLD_RESET_ANCHOR - timedelta(hours=3), at(2027, 1, 20, 0, 0))
        runs = [(OLD_RESET_ANCHOR + timedelta(hours=9 + 40 * k), 0.7) for k in range(30)]
        ends = [at(2026, 11, 20, 3, 0), at(2026, 12, 8, 0, 0), at(2026, 12, 14, 17, 0),
                OLD_MANUAL_RESETS[0], at(2026, 11, 16, 17, 0, second=0) - MICRO,
                at(2027, 1, 18, 5, 0)]
        for end in ends:
            for weeks, fade in ((2, 0), (4, 0), (6, 14), (8, 21)):
                self.assertEqual(fc.non_eval_week_curves(readings, runs, end, weeks, fade),
                                 old_non_eval_week_curves(readings, runs, end, weeks, fade),
                                 (end, weeks, fade))

    def test_a_manual_reset_week_is_left_out_of_the_replay_in_both(self):
        readings = self.readings(at(2026, 10, 26, 16, 0), at(2026, 11, 9, 18, 0), hours=3)
        new = fc.non_eval_week_curves(readings, [], at(2026, 11, 10, 0, 0), 2)
        old = old_non_eval_week_curves(readings, [], at(2026, 11, 10, 0, 0), 2)
        self.assertEqual(new, old)
        self.assertEqual([c["week_start"] for c in new], ["2026-10-26T17:00:00+00:00"])

    def test_the_first_eval_pace_week(self):
        runs = [(OLD_RESET_ANCHOR + WEEK * k + timedelta(hours=5 + k), 3.0) for k in range(-1, 40)]
        sinces = [None, FIRST, OLD_RESET_ANCHOR - MICRO, OLD_RESET_ANCHOR, OLD_RESET_ANCHOR + MICRO,
                  at(2026, 11, 4, 18, 15), at(2026, 11, 9, 17, 0), at(2026, 11, 9, 17, 0) + MICRO,
                  at(2026, 12, 1, 0, 0)]
        for since in sinces:
            for now in (at(2026, 11, 20, 0, 0), at(2026, 12, 8, 0, 0), at(2027, 3, 1, 0, 0)):
                self.assertEqual(fc.eval_pace(runs, 10.0, now, since),
                                 old_eval_pace(runs, 10.0, now, since), (since, now))

    def test_every_week_since_the_anchor_through_each_function(self):
        for week in range(0, 40):
            start = OLD_ACCOUNT_WEEK_RESET + WEEK * week
            self.assertEqual(aw.scheduled_week_start(start), start)
            self.assertEqual(aw.scheduled_week_start(start - MICRO), start - WEEK)
            self.assertEqual(aw.first_reset_at_or_after(start), start)
            self.assertEqual(aw.next_reset(start), start + WEEK)


# --- The calendar file ------------------------------------------------------------

GOOD = {"anchor": "2026-10-26T17:00:00Z", "manual_resets": ["2026-11-04T18:15:00Z", "2026-12-10T19:46:00Z",
                                                            "2026-12-27T00:40:00Z"],
        "cost_start": "2026-10-19T17:00:00Z"}


class CalendarFile(unittest.TestCase):
    def test_the_committed_file_loads(self):
        cal = aw.load()
        self.assertEqual(cal, aw.CALENDAR)
        self.assertEqual(cal.document(), GOOD)

    def test_a_shape_the_file_may_not_have_is_refused_by_key_and_rule(self):
        cases = {
            "extra key": {**GOOD, "other": 1},
            "missing key": {k: v for k, v in GOOD.items() if k != "cost_start"},
            "not a mapping": ["2026-10-26T17:00:00Z"],
            "bare timestamp": {**GOOD, "anchor": 1793034000},
            "not UTC": {**GOOD, "anchor": "2026-10-26T13:00:00-04:00"},
            "no Z": {**GOOD, "anchor": "2026-10-26T17:00:00"},
            "not a date": {**GOOD, "anchor": "2026-13-26T17:00:00Z"},
            "manual not a list": {**GOOD, "manual_resets": "2026-11-04T18:15:00Z"},
            "manual not sorted": {**GOOD, "manual_resets": ["2026-11-05T18:15:00Z", "2026-11-04T18:15:00Z"]},
            "manual repeated": {**GOOD, "manual_resets": ["2026-11-04T18:15:00Z"] * 2},
            "cost start off the weekly grid": {**GOOD, "cost_start": "2026-10-19T16:00:00Z"},
        }
        for name, raw in cases.items():
            with self.subTest(name), self.assertRaises(aw.CalendarError) as caught:
                aw.parse(raw)
            self.assertNotIn("2026-1", str(caught.exception), "the message names no value")

    def test_a_missing_or_broken_file_is_a_calendar_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertRaises(aw.CalendarError, aw.load, Path(tmp) / "none.yml")
            bad = Path(tmp) / "bad.yml"
            bad.write_text("anchor: [", encoding="utf-8")
            self.assertRaises(aw.CalendarError, aw.load, bad)
            ok = Path(tmp) / "ok.yml"
            ok.write_text('anchor: "2026-10-26T17:00:00Z"\nmanual_resets: []\n'
                          'cost_start: "2026-10-26T17:00:00Z"\n', encoding="utf-8")
            self.assertEqual(aw.load(ok).manual_resets, ())

    def test_week_start_with_and_without_the_pressed_reset(self):
        after = at(2026, 11, 5, 0, 0)
        self.assertEqual(aw.week_start(after), OLD_MANUAL_RESETS[0])
        self.assertEqual(aw.week_start(after, manual=False), at(2026, 11, 2, 17, 0))

    def test_a_patched_calendar_reaches_every_function(self):
        moved = dataclasses.replace(aw.CALENDAR, manual_resets=(at(2026, 12, 2, 3, 0),))
        from unittest import mock
        with mock.patch.object(aw, "CALENDAR", moved):
            self.assertEqual(guard.window_start(at(2026, 12, 3, 0, 0)), at(2026, 12, 2, 3, 0))
            self.assertTrue(aw.manual_reset_within(at(2026, 12, 1, 0, 0), at(2026, 12, 3, 0, 0)))
        self.assertEqual(guard.window_start(at(2026, 12, 3, 0, 0)), at(2026, 11, 30, 17, 0))


class DataDocument(unittest.TestCase):
    """The explorer's data document carries the calendar (`calendar`), so the
    page takes the week's boundary from it."""

    def schema(self):
        import json
        schema = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        return schema, {"$schema": schema["$schema"], "$defs": schema["$defs"],
                        "$ref": "#/$defs/calendar"}

    def test_the_schema_holds_the_calendar_to_its_three_keys(self):
        import jsonschema
        schema, sub = self.schema()
        self.assertIn("calendar", schema["required"])
        jsonschema.validate(aw.document(), sub)
        for bad in ({**GOOD, "extra": 1}, {**GOOD, "anchor": "2026-10-26"},
                    {"anchor": GOOD["anchor"], "manual_resets": []}):
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(bad, sub)


# --- The pressed reset --------------------------------------------------------------

RESETS_AT = at(2026, 11, 9, 17, 0)
NO_MANUAL = dataclasses.replace(aw.CALENDAR, manual_resets=())


def reading(minute, percent, resets_at=RESETS_AT, day=11, hour=18, second=0):
    return aw.Reading(at(2026, 11, day, hour, minute, second=second), percent, resets_at)


class PressedReset(unittest.TestCase):
    def fall(self, **over):
        rows = [reading(0, 40.0), reading(5, 0.0), reading(10, 1.0)]
        return rows

    def test_a_fall_to_zero_with_the_same_resets_at_is_a_pressed_reset(self):
        found = aw.pressed_resets(self.fall(), NO_MANUAL)
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].before.percent, found[0].after.percent, found[0].listed),
                         (40.0, 0.0, False))
        self.assertEqual(aw.unlisted_resets(self.fall(), NO_MANUAL), found)

    def test_the_boundaries_of_the_fall(self):
        def one(before, after, nxt):
            return aw.pressed_resets([reading(0, before), reading(5, after), reading(10, nxt)],
                                     NO_MANUAL)
        self.assertEqual(len(one(6.0, 1.0, 2.0)), 1, "to at most 1%, from at least 5 points higher")
        self.assertEqual(len(one(5.0, 0.0, 1.0)), 1)
        self.assertEqual(one(5.9, 1.01, 2.0), [], "above 1% after the fall")
        self.assertEqual(one(5.9, 1.0, 2.0), [], "a 4.9-point fall")
        self.assertEqual(one(40.0, 0.0, 40.0), [], "the next reading is not below the one before")
        self.assertEqual(one(40.0, 0.0, 41.0), [])
        self.assertEqual(len(one(40.0, 0.0, 39.9)), 1)

    def test_a_weekly_reset_moves_resets_at_and_is_not_a_pressed_one(self):
        rows = [reading(0, 80.0), reading(5, 0.0, RESETS_AT + WEEK), reading(10, 1.0, RESETS_AT + WEEK)]
        self.assertEqual(aw.pressed_resets(rows, NO_MANUAL), [])

    def test_resets_at_is_compared_to_the_minute(self):
        jitter = RESETS_AT + timedelta(milliseconds=400)
        rows = [reading(0, 40.0, RESETS_AT - timedelta(milliseconds=200)),
                reading(5, 0.0, jitter), reading(10, 1.0, jitter)]
        self.assertEqual(len(aw.pressed_resets(rows, NO_MANUAL)), 1)
        moved = [reading(0, 40.0), reading(5, 0.0, RESETS_AT + timedelta(minutes=1)),
                 reading(10, 1.0)]
        self.assertEqual(aw.pressed_resets(moved, NO_MANUAL), [])

    def test_a_reading_without_resets_at_is_not_enough(self):
        rows = [reading(0, 40.0, None), reading(5, 0.0, None), reading(10, 1.0, None)]
        self.assertEqual(aw.pressed_resets(rows, NO_MANUAL), [])

    def test_the_last_reading_cannot_confirm_a_fall(self):
        self.assertEqual(aw.pressed_resets(self.fall()[:2], NO_MANUAL), [])

    def test_readings_are_taken_in_time_order(self):
        rows = self.fall()
        self.assertEqual(len(aw.pressed_resets(rows[::-1], NO_MANUAL)), 1)

    def test_listed_when_a_calendar_reset_lies_between_with_five_minutes_of_slack(self):
        rows = [reading(0, 40.0), reading(10, 0.0), reading(15, 1.0)]  # fall from 18:00 to 18:10
        slack = timedelta(minutes=5)
        cases = ((rows[0].at - slack, True), (rows[0].at - slack - timedelta(seconds=1), False),
                 (rows[1].at + slack, True), (rows[1].at + slack + timedelta(seconds=1), False),
                 (at(2026, 11, 11, 18, 4), True))
        for reset, listed in cases:
            cal = dataclasses.replace(NO_MANUAL, manual_resets=(reset,))
            self.assertEqual([p.listed for p in aw.pressed_resets(rows, cal)], [listed], reset)

    def test_the_2026_11_04_reset_is_listed_and_would_have_been_missed_without_it(self):
        rows = [aw.Reading(at(2026, 11, 4, 18, 10), 62.0, RESETS_AT),
                aw.Reading(at(2026, 11, 4, 18, 20), 0.0, RESETS_AT),
                aw.Reading(at(2026, 11, 4, 18, 25), 1.0, RESETS_AT)]
        self.assertEqual([p.listed for p in aw.pressed_resets(rows)], [True])
        self.assertEqual(aw.unlisted_resets(rows), [])
        missed = aw.unlisted_resets(rows, NO_MANUAL)
        self.assertEqual(len(missed), 1)
        self.assertEqual(missed[0].after.at, at(2026, 11, 4, 18, 20))

    def test_a_weekly_reset_between_two_readings_lists_a_fall_the_scheduled_way(self):
        # A fall across the Monday 17:00 UTC reset whose resets_at did not move (a
        # stale endpoint) is the weekly reset, which the calendar has.
        rows = [aw.Reading(at(2026, 11, 9, 16, 58), 80.0, RESETS_AT),
                aw.Reading(at(2026, 11, 9, 17, 3), 0.0, RESETS_AT),
                aw.Reading(at(2026, 11, 9, 17, 8), 1.0, RESETS_AT)]
        self.assertEqual([p.listed for p in aw.pressed_resets(rows, NO_MANUAL)], [True])


# --- No reader of the old constants remains --------------------------------------------

OLD_NAMES = {"ACCOUNT_WEEK_RESET", "MANUAL_RESETS", "RESET_ANCHOR", "COST_START"}
CODE_DIRS = ("scripts", "harness", "dashboard", "collector", "test", "tool", "explorer")


class NoOldReader(unittest.TestCase):
    def test_no_python_name_or_attribute_is_one_of_the_old_constants(self):
        found = []
        for directory in CODE_DIRS:
            for path in (ROOT / directory).rglob("*.py"):
                if "node_modules" in path.parts:
                    continue
                if path.name == Path(__file__).name:
                    continue  # this file freezes the literals under other names
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    name = node.id if isinstance(node, ast.Name) else \
                        node.attr if isinstance(node, ast.Attribute) else None
                    if name in OLD_NAMES:
                        found.append(f"{path.relative_to(ROOT)}:{node.lineno} {name}")
                    if isinstance(node, ast.Constant) and node.value in OLD_NAMES:
                        found.append(f"{path.relative_to(ROOT)}:{node.lineno} {node.value!r}")
        self.assertEqual(found, [])

    def test_the_explorer_source_names_no_hour_for_the_week(self):
        # Lexical: a string literal that spells the week's boundary instant.
        hits = [str(p.relative_to(ROOT)) for p in (ROOT / "explorer" / "src").rglob("*.js")
                if re.search(r"T17:00:00Z", p.read_text(encoding="utf-8"))]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
