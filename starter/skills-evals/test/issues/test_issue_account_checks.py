#!/usr/bin/env python3
"""The account checks (skills-evals#1265 phase 4 step 2, #1274 W5):
scripts/account_checks.py and the file it writes, `checks/account.json`.

Pinned here:

  * the account export port's schema and fixtures are the copy named in
    test/fixtures/ports/account-export/SOURCE, every `valid-*` file reads, and
    the file's own keys the script relies on are refused when broken;
  * the loop side's sharing rule gives the hourly points the usage feed port's
    own fixtures expect (test/fixtures/ports/usage-feed/), for every case the
    port counts;
  * `loop` is worked out afresh from `usage.measured` (a subscription trial
    summary), never from a stored block, and an API-billed run adds nothing;
  * the two ratios have the hand-computed range, a window that crosses a
    weekly reset and one that crosses a listed or an unlisted pressed reset
    give the ratio the same use gives with no reset, and too little rise or
    nothing logged reads null;
  * `eval_points` names the newest cost week the export covers in full;
  * an unlisted pressed reset counts 1 and a listed one 0;
  * the validator holds the file to exactly its keys;
  * a stale export, a missing feed and a missing results tree stop the step
    with one named line and write nothing;
  * the census step: skipped by name unset, run and published when set, left
    unchanged for six days when only `generated_at` moved.

Hermetic: synthetic data (example.com only), a fixed `now`, no network.
"""

from __future__ import annotations

import copy
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema

TEST_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TEST_DIR.parent
EXPORT_FIXTURES = TEST_DIR / "fixtures" / "ports" / "account-export"
FEED_FIXTURES = TEST_DIR / "fixtures" / "ports" / "usage-feed"
SUMMARY_FIXTURES = TEST_DIR / "fixtures" / "account-checks"
sys.path.insert(0, str(REPO_ROOT / "harness"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import account_checks as ac  # noqa: E402
import account_week  # noqa: E402
import allowance_points  # noqa: E402
from one_table import hold_one_table  # noqa: E402

UTC = timezone.utc
T = lambda text: datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)  # noqa: E731
ANCHOR = "2026-11-30T17:00:00Z"
NEXT_RESET = "2026-12-14T17:00:00Z"


def calendar(manual=()):
    return account_week.parse({"anchor": ANCHOR, "manual_resets": list(manual), "cost_start": ANCHOR})


class WithCalendar(unittest.TestCase):
    """Tests that read the account calendar patch `CALENDAR`, never a reader's copy."""

    manual: tuple = ()

    def setUp(self):
        self.saved = account_week.CALENDAR
        account_week.CALENDAR = calendar(self.manual)
        self.addCleanup(setattr, account_week, "CALENDAR", self.saved)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


def export_doc(now: str, logged: dict, feeds: dict | None = None, *, frm="2026-11-30T00:00:00Z",
               complete=True, generated=None):
    return {"schema": 1, "generated_at": generated or now,
            "tables": [{"id": "2026-11-20", "usd_per_point": 12.35, "from": frm}],
            "from": frm, "to": now, "complete": complete, "logged": logged,
            "feeds": {name: {"files": 1, "mismatched": 0, "not_compared": 0, "sealed_weeks": 0,
                             "by_hour": hours} for name, hours in (feeds or {}).items()},
            "readings": {"compared": 0, "disagree": 0}}


def write_export(folder: Path, doc: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "usage-hourly.json").write_text(json.dumps(doc), encoding="utf-8")
    return folder


class PinTests(unittest.TestCase):

    def test_the_pin_names_a_commit_and_holds_every_case(self):
        source = (EXPORT_FIXTURES / "SOURCE").read_text(encoding="utf-8")
        self.assertRegex(source, r"commit:\s+[0-9a-f]{40}\b")
        names = sorted(p.name for p in EXPORT_FIXTURES.glob("*.json"))
        self.assertIn("schema.json", names)
        self.assertGreaterEqual(len([n for n in names if n.startswith("valid-")]), 5)
        self.assertGreaterEqual(len([n for n in names if n.startswith("invalid-")]), 10)

    def test_the_pinned_files_are_checked_by_the_pinned_schema_as_their_names_say(self):
        schema = json.loads((EXPORT_FIXTURES / "schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for path in sorted(EXPORT_FIXTURES.glob("valid-*.json")) + [
                EXPORT_FIXTURES / "open-weeks.usage-hourly.json"]:
            with self.subTest(case=path.name):
                self.assertEqual(list(validator.iter_errors(json.loads(path.read_text()))), [])
        for path in sorted(EXPORT_FIXTURES.glob("invalid-*.json")):
            with self.subTest(case=path.name):
                self.assertNotEqual(list(validator.iter_errors(json.loads(path.read_text()))), [])

    def test_every_valid_file_reads(self):
        for path in sorted(EXPORT_FIXTURES.glob("valid-*.json")) \
                + [EXPORT_FIXTURES / "open-weeks.usage-hourly.json"]:
            with self.subTest(case=path.name):
                folder = self.tmp_folder(path)
                doc = json.loads(path.read_text())
                export = ac.read_export(folder, T(doc["generated_at"]))
                self.assertEqual(export.complete, doc["complete"])
                self.assertEqual(len(export.logged), len(doc["logged"]))
                self.assertEqual(sorted(export.feeds), sorted(doc["feeds"]))

    def tmp_folder(self, path: Path) -> Path:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        shutil.copy(path, folder / "usage-hourly.json")
        return folder

    def test_the_keys_the_script_reads_are_refused_when_broken(self):
        for name in ("invalid-unknown-version", "invalid-missing-complete", "invalid-hour-as-epoch",
                     "invalid-hour-not-on-the-hour", "invalid-negative-points",
                     "invalid-points-as-text", "invalid-time-without-zone",
                     "invalid-feed-name-uppercase"):
            with self.subTest(case=name):
                doc = json.loads((EXPORT_FIXTURES / f"{name}.json").read_text())
                with self.assertRaises(ac.AccountError):
                    ac.read_export(self.tmp_folder(EXPORT_FIXTURES / f"{name}.json"),
                                   T("2026-10-04T12:00:00Z") if "generated_at" in doc
                                   and isinstance(doc["generated_at"], str)
                                   and doc["generated_at"].endswith("Z")
                                   else T("2026-10-04T12:00:00Z"))


class SharingTests(unittest.TestCase):
    """The loop's own sharing rule against the usage feed port's fixtures."""


    def test_each_hour_is_priced_at_the_exports_table_else_the_one_charged_then(self):
        """skills-evals#1488: a 5.6 call has no token price before table 2026-12-27 starts, and one after."""
        price, tokens = ac.table_pricer(), {"output": 1_000_000}
        start = int(datetime(2027, 1, 11, 17, tzinfo=timezone.utc).timestamp())
        self.assertIsNone(price("claude-opus-5-6", tokens, start - 3600))
        self.assertGreater(price("claude-opus-5-6", tokens, start), 1)
        early = datetime(2026, 12, 21, tzinfo=timezone.utc)
        named = ac.table_pricer(((early, "2026-12-27"),))
        self.assertEqual(named("claude-opus-5-6", tokens, start - 3600), price("claude-opus-5-6", tokens, start))
        self.assertIsNone(named("claude-opus-5-6", tokens, int(early.timestamp()) - 3600))
        unknown = ac.table_pricer(((early, "2099-01-01"),))
        self.assertIsNone(unknown("claude-opus-5-6", tokens, start - 3600))

    def test_the_export_names_its_tables_oldest_first(self):
        raw = json.loads((EXPORT_FIXTURES / "valid-two-tables.json").read_text(encoding="utf-8"))
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / ac.EXPORT_FILE).write_text(json.dumps(raw), encoding="utf-8")
        got = ac.read_export(folder, ac._parse(raw["generated_at"]))
        self.assertEqual([name for _, name in got.tables], [t["id"] for t in raw["tables"]])
        for bad in ("x", [1], [{"id": 5}], [{"id": "a"}]):
            (folder / ac.EXPORT_FILE).write_text(json.dumps({**raw, "tables": bad}), encoding="utf-8")
            with self.assertRaises(ac.AccountError):
                ac.read_export(folder, ac._parse(raw["generated_at"]))


def trial_summary(run_id: str, billing: str, calls: list, *, scope="trial", model="claude-opus-5-5",
                  cost=0.5) -> dict:
    """A trial summary with one `agent` role whose calls are `(ended_at, duration_ms)`.

    Starts from a committed summary (the billing mode picks the file) and changes
    only the run, the calls, the scope, the model and its dollars.
    """
    summary = json.loads((SUMMARY_FIXTURES / f"trial-summary-{billing}.json").read_text(encoding="utf-8"))
    summary["run"]["id"] = run_id
    measured = summary["usage"]["measured"]
    measured["scope"] = scope
    measured["ended_at"] = calls[-1][0]
    measured["calls"] = [
        {"role": "agent", "index": i, "started_at": None, "ended_at": ended,
         "duration_ms": length, "outcome": "ok"} for i, (ended, length) in enumerate(calls)]
    agent = measured["agent"]
    agent["calls"] = agent["num_turns"] = len(calls)
    agent["cost_usd"] = cost
    models = agent["models"]
    models[model] = models.pop(next(iter(models)))
    models[model]["cost_usd"] = cost
    return summary


def write_summary(tree: Path, run_id: str, name: str, summary: dict) -> None:
    folder = tree / "routine-results" / run_id / name
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")


def split(total, weights):
    whole, run, given, out = sum(weights), 0, 0, []
    for index, weight in enumerate(weights):
        run += weight
        upto = total if index == len(weights) - 1 else total * run // whole
        out.append(upto - given)
        given = upto
    return out


class LoopSideTests(WithCalendar):
    RUN = "20261202T125000Z-aaaaaa"
    CALLS = (("2026-12-02T12:59:50Z", 10000), ("2026-12-02T13:00:40Z", 20000))

    def points(self, counts, model="claude-opus-5-5"):
        return allowance_points.entry_points(model, {
            "input": counts[0], "output": counts[1], "cache_read": counts[2], "cache_write_5m": counts[3]})

    def test_a_trial_is_shared_among_its_spans_by_duration_and_filed_at_each_span_end(self):
        tree = self.tmp / "results"
        write_summary(tree, self.RUN, "t1", trial_summary(self.RUN, "subscription", list(self.CALLS)))
        got = ac.loop_hours(tree, 12.35)
        counts = (1000, 500, 20000, 4000)
        first = [split(n, [10000, 20000])[0] for n in counts]
        second = [split(n, [10000, 20000])[1] for n in counts]
        self.assertEqual(sorted(got), [T("2026-12-02T12:00:00Z"), T("2026-12-02T13:00:00Z")])
        self.assertAlmostEqual(got[T("2026-12-02T12:00:00Z")], self.points(first), places=12)
        self.assertAlmostEqual(got[T("2026-12-02T13:00:00Z")], self.points(second), places=12)

    def test_an_api_billed_run_and_an_arm_aggregate_add_nothing(self):
        tree = self.tmp / "results"
        write_summary(tree, self.RUN, "api", trial_summary(self.RUN, "api", list(self.CALLS)))
        write_summary(tree, self.RUN, "arm", trial_summary(self.RUN, "subscription", list(self.CALLS),
                                                           scope="arm"))
        self.assertEqual(ac.loop_hours(tree, 12.35), {})

    def test_a_model_the_table_lacks_is_priced_from_its_dollars_at_the_legacy_rate(self):
        tree = self.tmp / "results"
        write_summary(tree, self.RUN, "t1", trial_summary(
            self.RUN, "subscription", [self.CALLS[0]], model="example-unpriced-model", cost=1.235))
        got = ac.loop_hours(tree, 12.35)
        self.assertEqual(list(got), [T("2026-12-02T12:00:00Z")])
        self.assertAlmostEqual(got[T("2026-12-02T12:00:00Z")], 0.1, places=12)

    def test_the_stored_block_is_never_read(self):
        tree = self.tmp / "results"
        summary = trial_summary(self.RUN, "subscription", list(self.CALLS))
        summary["usage_feed"] = {"v": 1, "group": self.RUN, "billing": "subscription", "records": []}
        write_summary(tree, self.RUN, "t1", summary)
        plain = self.tmp / "plain"
        write_summary(plain, self.RUN, "t1", trial_summary(self.RUN, "subscription", list(self.CALLS)))
        self.assertEqual(ac.loop_hours(tree, 12.35), ac.loop_hours(plain, 12.35))

    def test_no_routine_results_is_a_named_stop(self):
        with self.assertRaises(ac.AccountError):
            ac.loop_hours(self.tmp, 12.35)


def hourly(start: str, count: int, value: float) -> dict:
    first = T(start)
    return {(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00:00Z"): value for i in range(count)}


def readings(points: list) -> list:
    """`(time, percent)` as meter readings, every one naming the next weekly reset."""
    return [account_week.Reading(T(at), float(pct), T(NEXT_RESET)) for at, pct in points]


def export_of(now: str, logged: dict, feed: dict | None = None):
    return ac.Export(T(now), T("2026-11-30T00:00:00Z"), T(now), True,
                     {T(h): v for h, v in logged.items()},
                     {"example-feed": {T(h): v for h, v in (feed if feed is not None else logged).items()}})


NOW = "2026-12-08T10:00:00Z"
SIGMA = math.sqrt(1 / 6)


class RatioTests(WithCalendar):
    """Hourly readings from 2026-12-07 10:00 for a day, a point an hour, one point
    logged an hour. The weekly reset is at 2026-12-07 17:00."""

    def run_ratio(self, points, logged=None, feed=None):
        export = export_of(NOW, hourly("2026-12-07T10:00:00Z", 24, 1.0) if logged is None else logged, feed)
        return ac.account_ratio(readings(points), export, T(NOW)), export

    def test_a_window_with_no_reset_has_the_hand_computed_range(self):
        points = [[f"2026-12-{7 + (10 + h) // 24:02d}T{(10 + h) % 24:02d}:00:00Z", 10 + h] for h in range(25)]
        got, _ = self.run_ratio(points)
        # 24 points of rise over 24 logged; one stretch, variance 1/6.
        self.assertAlmostEqual(got["low"], (24 - 2 * SIGMA) / 24, places=12)
        self.assertAlmostEqual(got["high"], (24 + 2 * SIGMA) / 24, places=12)
        self.assertEqual(got["days"], 7)

    def test_a_window_across_the_weekly_reset_gives_the_same_ratio(self):
        # The meter reads 16 at 16:00, resets at 17:00, and reads 1 at 18:00 (the 17:00 reading is missing):
        # the hour before the reset is unobserved, the rest is the same use.
        before = [[f"2026-12-07T{h}:00:00Z", h] for h in range(10, 17)]
        after = [[f"2026-12-{7 + h // 24:02d}T{h % 24:02d}:00:00Z", h - 17] for h in range(18, 35)]
        got, _ = self.run_ratio(before + after)
        # Pre stretch 6 points over 6 hours, post stretch (zero at the reset, 17 points over 17 hours): 23 over 23.
        spread = 2 * math.sqrt(2 / 6)
        self.assertAlmostEqual(got["low"], (23 - spread) / 23, places=12)
        self.assertAlmostEqual(got["high"], (23 + spread) / 23, places=12)
        self.assertAlmostEqual((got["low"] + got["high"]) / 2, 1.0, places=12)

    def pressed_series(self):
        # 20:00 reads 50, the meter is pressed to 0 by 21:00, and rises a point an hour to 13 at 10:00.
        before = [[f"2026-12-07T{h}:00:00Z", 40 + h - 10] for h in range(10, 21)]
        after = [[f"2026-12-{7 + (21 + k) // 24:02d}T{(21 + k) % 24:02d}:00:00Z", k] for k in range(0, 14)]
        return before + after

    def test_a_window_across_an_unlisted_pressed_reset_gives_the_same_ratio(self):
        got, _ = self.run_ratio(self.pressed_series())
        spread = 2 * math.sqrt(2 / 6)
        self.assertAlmostEqual((got["low"] + got["high"]) / 2, 1.0, places=12)
        self.assertAlmostEqual(got["high"] - got["low"], 2 * spread / 23, places=12)

    def test_a_window_across_a_listed_pressed_reset_gives_the_same_ratio(self):
        account_week.CALENDAR = calendar(["2026-12-07T20:30:00Z"])
        got, _ = self.run_ratio(self.pressed_series())
        # The reset is at 20:30: the zero reading starts the next stretch there, so half of the 20:00
        # hour's point is logged against it: 23 points of rise over 23.5 logged.
        self.assertAlmostEqual((got["low"] + got["high"]) / 2, 23 / 23.5, places=12)

    def test_too_little_rise_reads_null(self):
        points = [[f"2026-12-07T{h}:00:00Z", 10 + (h - 10)] for h in range(10, 20)]
        got, _ = self.run_ratio(points)
        self.assertEqual((got["low"], got["high"]), (None, None))

    def test_nothing_logged_reads_null(self):
        points = [[f"2026-12-{7 + (10 + h) // 24:02d}T{(10 + h) % 24:02d}:00:00Z", 10 + h] for h in range(25)]
        got, _ = self.run_ratio(points, logged={})
        self.assertEqual((got["low"], got["high"]), (None, None))

    def test_a_window_holds_only_the_last_seven_days_of_readings(self):
        old = [["2026-11-30T00:00:00Z", 10.0], ["2026-12-01T00:00:00Z", 80.0]]
        points = old + [[f"2026-12-{7 + (10 + h) // 24:02d}T{(10 + h) % 24:02d}:00:00Z", 10 + h] for h in range(25)]
        got, _ = self.run_ratio(points)
        self.assertAlmostEqual((got["low"] + got["high"]) / 2, 1.0, places=12)


class LoopRatioTests(WithCalendar):

    def readings(self):
        return readings([[f"2026-12-{7 + (10 + h) // 24:02d}T{(10 + h) % 24:02d}:00:00Z", 10 + h]
                         for h in range(25)])

    def test_only_hours_where_the_feed_holds_80_percent_count(self):
        logged = hourly("2026-12-07T10:00:00Z", 24, 1.0)
        feed = dict(logged)
        feed["2026-12-07T14:00:00Z"] = 0.79       # one hour just under the line
        feed["2026-12-07T20:00:00Z"] = 0.8        # exactly on it: counts
        export = export_of(NOW, logged, feed)
        runs = ac.loop_runs(export, "example-feed", T(NOW))
        self.assertEqual(runs, [(T("2026-12-07T10:00:00Z"), T("2026-12-07T14:00:00Z")),
                                (T("2026-12-07T15:00:00Z"), T("2026-12-08T10:00:00Z"))])
        got = ac.loop_ratio(self.readings(), export, "example-feed", T(NOW))
        # 4 points over 4 hours, then 19 over 19: 23 points, two stretches.
        spread = 2 * math.sqrt(2 / 6)
        self.assertEqual(got["days"], 28)
        self.assertAlmostEqual(got["points"], 23.0, places=12)
        self.assertAlmostEqual(got["low"], (23 - spread) / 23, places=12)
        self.assertAlmostEqual(got["high"], (23 + spread) / 23, places=12)

    def test_readings_off_the_hour_do_not_inflate_short_stretches(self):
        # Eight separate two-hour runs, a reading every five minutes from two past the hour, the meter
        # rising exactly the 2 points an hour that are logged. The part hours at each end count too.
        starts = [T("2026-12-07T18:00:00Z") + timedelta(hours=4 * k) for k in range(8)]
        logged = {(s + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00:00Z"): 2.0 for s in starts for h in range(2)}
        rows, level = [], 0.0
        for start in starts:
            for step in range(24):
                rows.append([(start + timedelta(minutes=2 + 5 * step)).strftime("%Y-%m-%dT%H:%M:%SZ"), level + step / 6])
            level += 23 / 6
        now = "2026-12-09T10:00:00Z"
        got = ac.loop_ratio(readings(rows), export_of(now, logged), "example-feed", T(now))
        self.assertAlmostEqual((got["low"] + got["high"]) / 2, 1.0, places=6)

    def test_a_loop_with_under_the_minimum_rise_has_its_points_and_no_range(self):
        logged = hourly("2026-12-07T10:00:00Z", 24, 1.0)
        feed = {h: (v if h < "2026-12-07T18:00:00Z" else 0.0) for h, v in logged.items()}
        got = ac.loop_ratio(self.readings(), export_of(NOW, logged, feed), "example-feed", T(NOW))
        self.assertAlmostEqual(got["points"], 8.0, places=12)
        self.assertEqual((got["low"], got["high"]), (None, None))

    def test_the_window_is_28_days(self):
        logged = hourly("2026-11-30T00:00:00Z", 24, 1.0)
        export = export_of(NOW, logged)
        self.assertEqual(ac.loop_runs(export, "example-feed", T("2026-12-30T00:00:00Z")), [])


def write_meter(path: Path, rows: list) -> Path:
    lines = ["ts_utc,meter_name,percent,resets_at"]
    lines += [f"{at},{name},{pct},{resets}" for at, name, pct, resets in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class UnlistedResetTests(WithCalendar):

    def rows(self):
        return [(f"2026-12-07T{h}:00:00Z", "seven_day", p, NEXT_RESET)
                for h, p in ((18, 30), (19, 40), (20, 50), (21, 0), (22, 1), (23, 2))] + [
            ("2026-12-07T21:00:00Z", "seven_day_fable", 77, NEXT_RESET)]

    def test_an_unlisted_pressed_reset_counts_one_and_a_listed_one_none(self):
        readings_ = ac.read_meter(write_meter(self.tmp / "meter.csv", self.rows()))
        self.assertEqual(ac.unlisted_count(readings_, T(NOW)), 1)
        account_week.CALENDAR = calendar(["2026-12-07T20:30:00Z"])
        self.assertEqual(ac.unlisted_count(readings_, T(NOW)), 0)

    def test_only_the_last_four_weeks_count(self):
        readings_ = ac.read_meter(write_meter(self.tmp / "meter.csv", self.rows()))
        self.assertEqual(ac.unlisted_count(readings_, T("2027-01-20T00:00:00Z")), 0)

    def test_the_meter_history_needs_its_columns(self):
        (self.tmp / "bad.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        with self.assertRaises(ac.AccountError):
            ac.read_meter(self.tmp / "bad.csv")


class BuildTests(WithCalendar):
    """The whole document, from an export folder, a results tree and a meter history."""

    NOW = T("2026-12-08T13:00:00Z")
    RUN = "20261202T125000Z-aaaaaa"
    CALLS = LoopSideTests.CALLS

    def tree(self) -> Path:
        tree = self.tmp / "results"
        write_summary(tree, self.RUN, "t1", trial_summary(self.RUN, "subscription", list(self.CALLS)))
        return tree

    def feed_hours(self, tree: Path, extra=0.0) -> dict:
        got = ac.loop_hours(tree, 12.35)
        out = {h.strftime("%Y-%m-%dT%H:00:00Z"): p for h, p in got.items()}
        first = sorted(out)[0]
        out[first] += extra
        return out

    def make(self, extra=0.0, **kw):
        tree = self.tree()
        feed = self.feed_hours(tree, extra)
        logged = {h: p + 1.0 for h, p in feed.items()}
        doc = export_doc("2026-12-08T12:00:00Z", logged, {"example-feed": feed}, **kw)
        folder = write_export(self.tmp / "export", doc)
        return folder, tree

    def test_the_week_is_the_newest_the_export_covers_and_the_two_sides_agree(self):
        folder, tree = self.make()
        doc = ac.build(folder, "example-feed", tree, None, self.NOW)
        self.assertEqual(doc["eval_points"]["week"], "2026-11-30")
        self.assertAlmostEqual(doc["eval_points"]["loop"], doc["eval_points"]["ai_usage"], places=12)
        self.assertGreater(doc["eval_points"]["loop"], 0)
        self.assertEqual(ac.problems(doc), [])
        # Without a meter history the calendar count and both ratios are unknown, not zero.
        self.assertIsNone(doc["calendar"]["unlisted_resets"])
        self.assertEqual(doc["account_ratio"], {"days": 7, "low": None, "high": None})

    def test_a_seeded_gap_of_a_point_shows_in_the_two_figures(self):
        folder, tree = self.make(extra=1.0)
        doc = ac.build(folder, "example-feed", tree, None, self.NOW)
        self.assertAlmostEqual(doc["eval_points"]["ai_usage"] - doc["eval_points"]["loop"], 1.0, places=9)

    def test_a_week_the_export_does_not_cover_is_not_chosen(self):
        folder, tree = self.make(frm="2026-12-01T00:00:00Z")
        doc = ac.build(folder, "example-feed", tree, None, self.NOW)
        self.assertIsNone(doc["eval_points"])

    def test_an_export_that_is_not_complete_gives_no_week_and_no_ratio(self):
        folder, tree = self.make(complete=False)
        doc = ac.build(folder, "example-feed", tree, write_meter(self.tmp / "m.csv", []), self.NOW)
        self.assertIsNone(doc["eval_points"])
        self.assertEqual(doc["loop_ratio"]["points"], None)
        self.assertEqual(doc["calendar"]["unlisted_resets"], 0)

    def test_the_seeded_unlisted_reset_is_counted_in_the_file(self):
        folder, tree = self.make()
        meter = write_meter(self.tmp / "m.csv", UnlistedResetTests.rows(self))
        doc = ac.build(folder, "example-feed", tree, meter, self.NOW)
        self.assertEqual(doc["calendar"]["unlisted_resets"], 1)

    def test_a_stale_export_stops_the_step(self):
        tree = self.tree()
        folder = write_export(self.tmp / "export", export_doc(
            "2026-12-08T12:00:00Z", {}, {"example-feed": {}}, generated="2026-12-06T12:00:00Z"))
        with self.assertRaises(ac.AccountError):
            ac.build(folder, "example-feed", tree, None, self.NOW)

    def test_a_missing_feed_stops_the_step_with_a_named_message(self):
        folder, tree = self.make()
        with self.assertRaises(ac.AccountError) as raised:
            ac.build(folder, "other-feed", tree, None, self.NOW)
        self.assertIn("ACCOUNT_FEED_NAME", str(raised.exception))

    def test_the_command_writes_the_file_or_one_line_and_nothing(self):
        folder, tree = self.make()
        out = self.tmp / "checks" / "account.json"
        code = ac.main(["--export-dir", str(folder), "--feed-name", "example-feed", "--results",
                        str(tree), "--out", str(out), "--now", "2026-12-08T13:00:00Z"])
        self.assertEqual(code, 0)
        self.assertEqual(ac.problems(json.loads(out.read_text())), [])
        bad = self.tmp / "bad.json"
        code = ac.main(["--export-dir", str(folder), "--feed-name", "nobody", "--results",
                        str(tree), "--out", str(bad), "--now", "2026-12-08T13:00:00Z"])
        self.assertEqual(code, 1)
        self.assertFalse(bad.exists())


GOOD = {"schema": 1, "generated_at": "2026-12-08T13:00:00Z",
        "eval_points": {"week": "2026-11-30", "loop": 8.45, "ai_usage": 8.44},
        "calendar": {"unlisted_resets": 0},
        "account_ratio": {"days": 7, "low": 0.8, "high": 0.9},
        "loop_ratio": {"days": 28, "points": 31.5, "low": 0.8, "high": 0.9}}


class ValidatorTests(unittest.TestCase):

    def test_the_example_passes(self):
        self.assertEqual(ac.problems(GOOD), [])

    def test_exact_keys_everywhere(self):
        for edit in (lambda d: d.update(extra=1), lambda d: d.pop("calendar"),
                     lambda d: d["eval_points"].update(session="x"),
                     lambda d: d["calendar"].update(extra=1),
                     lambda d: d["account_ratio"].pop("days"),
                     lambda d: d["loop_ratio"].pop("points"),
                     lambda d: d["loop_ratio"].update(extra=1)):
            doc = copy.deepcopy(GOOD)
            edit(doc)
            with self.subTest(doc=json.dumps(doc)[:60]):
                self.assertNotEqual(ac.problems(doc), [])

    def test_only_numbers_counts_and_labels(self):
        for edit in (lambda d: d["eval_points"].update(week="2026-11-30T00:00:00Z"),
                     lambda d: d["eval_points"].update(loop="8.45"),
                     lambda d: d["eval_points"].update(loop=-1),
                     lambda d: d["eval_points"].update(loop=True),
                     lambda d: d["eval_points"].update(ai_usage=float("nan")),
                     lambda d: d["calendar"].update(unlisted_resets=1.5),
                     lambda d: d["account_ratio"].update(days=8),
                     lambda d: d["account_ratio"].update(low="0.8"),
                     lambda d: d["account_ratio"].update(low=None),
                     lambda d: d["loop_ratio"].update(low=1.0, high=0.5),
                     lambda d: d.update(generated_at="yesterday"),
                     lambda d: d.update(schema=2)):
            doc = copy.deepcopy(GOOD)
            edit(doc)
            with self.subTest(doc=json.dumps(doc)[:80]):
                self.assertNotEqual(ac.problems(doc), [])

    def test_unknown_values_are_null_not_zero(self):
        doc = copy.deepcopy(GOOD)
        doc["eval_points"] = None
        doc["calendar"]["unlisted_resets"] = None
        doc["account_ratio"].update(low=None, high=None)
        doc["loop_ratio"].update(points=None, low=None, high=None)
        self.assertEqual(ac.problems(doc), [])


class CensusStepTests(unittest.TestCase):
    """scripts/publish_usage_census.sh's account step, against a local bare repo.

    Not the census suite (test/run_tests.py TestPublishUsageCensus covers the rest): this seeds the same
    kind of origin, runs the script on an empty transcript root and reads only what the account step does.
    """

    SCRIPT = REPO_ROOT / "scripts" / "publish_usage_census.sh"
    NOW = "2026-12-08T13:00:00Z"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.origin = self.tmp / "origin.git"
        self.url = self.origin.as_uri()
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.home),
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TERMINAL_PROMPT": "0", "SKILLS_EVALS_URL": self.url,
                    "CENSUS_NOW": self.NOW, "USAGE_EVENTS_URL": (self.tmp / "events.git").as_uri(),
                    "USAGE_HOOK_LOGS": "", "CENSUS_PROJECTS": str(self.tmp / "projects")}
        (self.tmp / "projects").mkdir()
        self.git("init", "--bare", "--quiet", str(self.tmp / "events.git"))
        self.git("config", "maintenance.auto", "false", cwd=self.tmp / "events.git")
        self.seed()
        self.export = write_export(self.tmp / "export", self.export_doc())

    def git(self, *args, cwd=None):
        env = dict(self.env, GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                   GIT_AUTHOR_EMAIL="fixture@example.com", GIT_COMMITTER_EMAIL="fixture@example.com")
        return subprocess.run(["git", *args], cwd=cwd, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def seed(self):
        self.git("init", "--bare", "--quiet", "-b", "main", str(self.origin))
        self.git("config", "maintenance.auto", "false", cwd=self.origin)
        seed = self.tmp / "seed"
        seed.mkdir()
        self.git("init", "--quiet", "-b", "main", cwd=seed)
        shutil.copytree(REPO_ROOT / "scripts", seed / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(REPO_ROOT / "harness", seed / "harness",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(REPO_ROOT / "vendor", seed / "vendor", ignore=shutil.ignore_patterns("__pycache__"))
        (seed / "evals").mkdir()
        for name in ("roster-policy.yml", "non-coverage.yml", "account-week.yml", "budget.yml",
                     "usage-weights.lock"):
            shutil.copy(REPO_ROOT / "evals" / name, seed / "evals")
        (seed / "evals" / "workflow-path-audit").mkdir()
        (seed / "evals" / "workflow-path-audit" / "fixture.yaml").write_text(
            "skill: workflow-path-audit\nregistry: https://github.com/example-adopter/acsi-agentskills\n",
            encoding="utf-8")
        self.git("add", ".", cwd=seed)
        self.git("commit", "--quiet", "-m", "seed", cwd=seed)
        self.git("remote", "add", "origin", self.url, cwd=seed)
        self.git("push", "--quiet", "origin", "main", cwd=seed)
        self.git("checkout", "--quiet", "--orphan", "persistent/eval-results", cwd=seed)
        self.git("rm", "-rfq", ".", cwd=seed)
        (seed / "roster.txt").write_text("unrelated\n", encoding="utf-8")
        run = "20261202T125000Z-aaaaaa"
        write_summary(seed, run, "t1", trial_summary(run, "subscription", list(LoopSideTests.CALLS)))
        self.git("add", ".", cwd=seed)
        self.git("commit", "--quiet", "-m", "results seed", cwd=seed)
        self.git("push", "--quiet", "origin", "persistent/eval-results", cwd=seed)

    def export_doc(self, now="2026-12-08T12:00:00Z", generated=None):
        return export_doc(now, {"2026-12-01T10:00:00Z": 1.0}, {"example-feed": {"2026-12-01T10:00:00Z": 1.0}},
                          generated=generated)

    def run_script(self, *args, extra=None):
        env = dict(self.env, **(extra or {}))
        return subprocess.run(["bash", str(self.SCRIPT), *args], env=env, capture_output=True,
                              text=True, timeout=180, check=False)

    def results_file(self, path="checks/account.json"):
        return self.git("show", f"persistent/eval-results:{path}", cwd=self.origin)

    def head(self):
        return self.git("rev-parse", "persistent/eval-results", cwd=self.origin)

    def test_unset_the_step_is_skipped_by_name_and_nothing_is_written(self):
        proc = self.run_script()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("account checks: skipped", proc.stdout)
        self.assertIn("ACCOUNT_EXPORT_DIR", proc.stdout)
        self.assertNotIn("checks/", self.git("ls-tree", "-r", "--name-only",
                                              "persistent/eval-results", cwd=self.origin))

    def test_one_setting_alone_skips_by_name_too(self):
        proc = self.run_script(extra={"ACCOUNT_EXPORT_DIR": str(self.export)})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("account checks: skipped", proc.stdout)
        self.assertIn("ACCOUNT_FEED_NAME", proc.stdout)

    def test_set_the_file_is_published_beside_the_census_and_unchanged_is_not_republished(self):
        settings = {"ACCOUNT_EXPORT_DIR": str(self.export), "ACCOUNT_FEED_NAME": "example-feed"}
        proc = self.run_script(extra=settings)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        doc = json.loads(self.results_file())
        self.assertEqual(ac.problems(doc), [])
        self.assertEqual(doc["generated_at"], self.NOW)
        # The first run created the private branch, so the second is the first that reads it (the census
        # adds its cloud source); the third changes nothing of the census.
        self.assertEqual(self.run_script(extra=settings).returncode, 0)
        first = self.head()
        # Only generated_at moves (a later clock, the same figures): nothing is committed.
        proc = self.run_script(extra={**settings, "CENSUS_NOW": "2026-12-08T14:00:00Z"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.head(), first)
        self.assertEqual(json.loads(self.results_file())["generated_at"], self.NOW)

    def test_an_unchanged_file_is_still_refreshed_after_six_days(self):
        settings = {"ACCOUNT_EXPORT_DIR": str(self.export), "ACCOUNT_FEED_NAME": "example-feed"}
        self.assertEqual(self.run_script(extra=settings).returncode, 0)
        first = self.head()
        later = {**settings, "CENSUS_NOW": "2026-12-14T13:00:00Z"}
        write_export(self.tmp / "export", self.export_doc("2026-12-14T12:00:00Z"))
        proc = self.run_script(extra=later)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotEqual(self.head(), first)
        self.assertEqual(json.loads(self.results_file())["generated_at"], "2026-12-14T13:00:00Z")

    def test_a_failing_step_names_itself_publishes_nothing_of_its_own_and_exits_1(self):
        proc = self.run_script(extra={"ACCOUNT_EXPORT_DIR": str(self.export),
                                      "ACCOUNT_FEED_NAME": "nobody"})
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("account checks:", proc.stderr)
        self.assertNotIn("checks/", self.git("ls-tree", "-r", "--name-only",
                                              "persistent/eval-results", cwd=self.origin))
        # The public census itself still went out.
        self.assertIn("usage/latest.json", self.git("ls-tree", "-r", "--name-only",
                                                    "persistent/eval-results", cwd=self.origin))

    def test_the_commit_holds_only_the_three_paths(self):
        before = self.head()
        self.assertEqual(self.run_script(extra={
            "ACCOUNT_EXPORT_DIR": str(self.export), "ACCOUNT_FEED_NAME": "example-feed"}).returncode, 0)
        self.assertEqual(self.git("rev-list", "--count", f"{before}..{self.head()}", cwd=self.origin), "1")
        self.assertEqual(self.git("diff", "--name-only", before, self.head(), cwd=self.origin),
                         "checks/account.json\nusage/latest.json\nusage/weekly-local.json")


if __name__ == "__main__":
    unittest.main()
