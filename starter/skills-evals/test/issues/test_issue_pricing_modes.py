#!/usr/bin/env python3
"""skills-evals#1274 W2: two ways to price, as charged and current.

`evals/usage-weights.lock` lists the weight tables this checkout accepts, and the vendored
`data/index.json` says which prices an instant. Everything that reports spend by week, and the guard's
window, prices a run at the table in force when it fired (as charged); everything that looks forward or
compares weeks (the guard's mean fire cost, the planner, the forecast, allowance per verdict) prices at the
newest accepted table whose `effective` has passed (current). With one table the two are the same and no
figure moves; a second table, added here to a TEST index in a temporary copy of the vendored package,
changes only what is priced after it takes effect. Invented data only, no clock: every time is passed in.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "test" / "issues"))

import allowance_guard as guard  # noqa: E402
import allowance_points as ap  # noqa: E402
from one_table import hold_one_table  # noqa: E402
import automatic_spend  # noqa: E402
import budget as budget_file  # noqa: E402
import forecast_catch_up as forecast  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
import loop_status  # noqa: E402
import spend_weeks  # noqa: E402
import test_issue_spend_weeks as sw  # noqa: E402

_spec = importlib.util.spec_from_file_location("dashboard_build_for_modes", ROOT / "dashboard" / "build.py")
dash = importlib.util.module_from_spec(_spec)
sys.modules["dashboard_build_for_modes"] = dash
_spec.loader.exec_module(dash)

T1 = "2026-11-20"
T56 = "2026-12-27"  # adds the Claude 5.6 rows (skills-evals#1488)
T2 = "2026-11-02-test"
#: The test table takes effect at the start of the third cost week.
EFFECTIVE = "2026-11-02T17:00:00Z"
#: Its weights are twice the first table's, and its dollars per point lower.
FACTOR = 2.0
T2_RATE = 10.0
LIMITS = {"weekly_cap": 0.30, "per_run_cap": 0.03, "per_run_overrun": 0.005,
          "stop_when_account_above": 0.80, "legacy_usd_per_point": 12.35}
MODEL = "claude-sonnet-5-5"
TOKENS = {"input_tokens": 100_000, "output_tokens": 10_000, "cache_read_input_tokens": 50_000,
          "cache_creation_input_tokens": 20_000, "cost_usd": 1.0}
BEFORE = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)  # the test table has not taken effect
AFTER = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)   # it has


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def scaled(weights: dict, table_id: str) -> dict:
    out = json.loads(json.dumps(weights))
    out["id"] = table_id
    for meter in out["meters"].values():
        for row in meter["models"].values():
            for weight in row.values():
                for key in ("point", "low", "high"):
                    weight[key] *= FACTOR
    return out


def two_table_vendor(tmp: Path, rate: float = T2_RATE) -> tuple[Path, Path]:
    """(lock, vendor): a copy of the vendored package and its lock, with a second table in the index
    (`T2`, effective `EFFECTIVE`, the first table's weights times `FACTOR`) and in the lock's accepted ids."""
    vendor = tmp / "vendor"
    shutil.copytree(ROOT / "vendor" / "usage_weights", vendor / "usage_weights",
                    ignore=shutil.ignore_patterns("__pycache__"))
    data = vendor / "usage_weights" / "data"
    base = json.loads((data / "weights" / f"{T1}.json").read_text(encoding="utf-8"))
    (data / "weights" / f"{T2}.json").write_text(json.dumps(scaled(base, T2)), encoding="utf-8")
    index = json.loads((data / "index.json").read_text(encoding="utf-8"))
    index["tables"] = index["tables"][:1]  # the first table and the test one, whatever a release adds
    index["tables"].append({"id": T2, "effective": EFFECTIVE, "usd_per_point": rate})
    (data / "index.json").write_text(json.dumps(index), encoding="utf-8")
    lock = yaml.safe_load((ROOT / "evals" / "usage-weights.lock").read_text(encoding="utf-8"))
    lock["tables"] = [T1, T2]
    lock["files"] = {p.relative_to(vendor).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted((vendor / "usage_weights").rglob("*")) if p.is_file()}
    path = tmp / "usage-weights.lock"
    path.write_text(yaml.safe_dump(lock, sort_keys=False), encoding="utf-8")
    return path, vendor


@contextlib.contextmanager
def second_table(tmp: Path, accepted: bool = True, rate: float = T2_RATE):
    """The adapter over the two-table test vendor (the index lists T2; the lock accepts it unless
    `accepted` is False). Only the data directory is the copy: the package's code is always imported
    from the repo's own vendor/ (`ap.PACKAGE_PATH`), so nothing here outlives the temporary directory."""
    lock, vendor = two_table_vendor(tmp, rate)
    if not accepted:
        doc = yaml.safe_load(lock.read_text(encoding="utf-8"))
        doc["tables"] = [T1]
        lock.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    with mock.patch.object(ap, "DEFAULT_LOCK", lock), mock.patch.object(ap, "VENDOR", vendor):
        yield lock, vendor


class TmpCase(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


def block(calls=1, **counts) -> dict:
    return {"calls": calls, "cost_usd": TOKENS["cost_usd"], "models": {MODEL: {**TOKENS, **counts}}}


class IndexTests(TmpCase):

    def test_the_committed_lock_accepts_every_table_the_index_lists(self):
        self.assertEqual(ap.read_lock()["tables"], [T1, T56])
        self.assertEqual([e["id"] for e in ap.table_index()["tables"]], [T1, T56])
        self.assertEqual(ap.newest_table(), T56)

    def test_budget_legacy_rate_is_the_rate_of_the_newest_accepted_table(self):
        """The one hand-set copy of the rate is tied to the index (#1274 section 4.2). The newest accepted
        table, not the clock's: the rate changes in the pull request that accepts a table, and this test
        reads no clock."""
        limits = budget_file.load_budget()
        self.assertEqual(limits[budget_file.LEGACY_RATE], ap.rate_for(ap.newest_table()))
        self.assertEqual(ap.rate_for(T1), 12.35)

    def test_with_one_table_every_instant_on_record_is_priced_by_it_in_both_modes(self):
        for instant in ("2025-01-01T00:00:00Z", "2026-10-19T17:00:00Z", "2026-12-09T12:00:00Z"):
            self.assertEqual(ap.charged_table(instant), T1)
            self.assertEqual(ap.current_table(utc(instant)), T1)

    def test_an_instant_before_the_first_table_is_refused(self):
        with self.assertRaises(ValueError):
            ap.charged_table("2024-12-31T23:59:59Z")

    def test_an_instant_with_no_zone_is_refused(self):
        with self.assertRaises(ValueError):
            ap.charged_table("2026-11-20T00:00:00")

    def test_a_table_the_index_lists_and_the_lock_does_not_accept_prices_nothing(self):
        with second_table(self.tmp, accepted=False):
            self.assertEqual([e["id"] for e in ap.table_index()["tables"]], [T1])
            self.assertEqual(ap.charged_table(AFTER), T1)
            self.assertEqual(ap.current_table(AFTER), T1)
            with self.assertRaisesRegex(ap.LockError, "not one"):
                ap.table(table_id=T2)

    def test_an_accepted_table_the_index_does_not_list_is_refused(self):
        lock, vendor = two_table_vendor(self.tmp)
        index = vendor / "usage_weights" / "data" / "index.json"
        doc = json.loads(index.read_text(encoding="utf-8"))
        doc["tables"] = doc["tables"][:1]
        index.write_text(json.dumps(doc), encoding="utf-8")
        text = yaml.safe_load(lock.read_text(encoding="utf-8"))
        text["files"] = {p.relative_to(vendor).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in sorted((vendor / "usage_weights").rglob("*")) if p.is_file()}
        lock.write_text(yaml.safe_dump(text, sort_keys=False), encoding="utf-8")
        with mock.patch.object(ap, "DEFAULT_LOCK", lock), mock.patch.object(ap, "VENDOR", vendor):
            with self.assertRaisesRegex(ap.LockError, "does not list"):
                ap.table_index()

    def test_the_index_is_one_of_the_files_the_lock_hashes(self):
        lock, vendor = two_table_vendor(self.tmp)
        index = vendor / "usage_weights" / "data" / "index.json"
        index.write_text(index.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaisesRegex(ap.LockError, "index.json"):
            ap.read_lock(lock, vendor)

    def test_two_tables_choose_by_time_in_both_modes(self):
        with second_table(self.tmp):
            self.assertEqual(ap.newest_table(), T2)
            self.assertEqual(ap.charged_table("2026-11-02T16:59:59Z"), T1)
            self.assertEqual(ap.charged_table(EFFECTIVE), T2)
            self.assertEqual(ap.current_table(BEFORE), T1)
            self.assertEqual(ap.current_table(AFTER), T2)
            self.assertEqual(ap.current_table(utc(EFFECTIVE)), T2)

    def test_the_rate_of_an_older_table_is_the_indexs_and_of_the_newest_the_budgets(self):
        with second_table(self.tmp):
            self.assertEqual(ap.table_rate(T2_RATE, T2), T2_RATE)
            self.assertEqual(ap.table_rate(T2_RATE, T1), 12.35)
            self.assertEqual(ap.table_rate(T2_RATE, "not-a-table"), T2_RATE)


class Claude56Tests(unittest.TestCase):
    """skills-evals#1488: table 2026-12-27 prices 5.6 calls from their tokens, from its own week on."""

    LAST, FIRST = "2027-01-11T16:59:59Z", "2027-01-11T17:00:00Z"

    def estimate(self, model: str, table_id: str) -> dict:
        used = {"calls": 1, "models": {model: dict(TOKENS)}, "cost_usd": TOKENS["cost_usd"]}
        return ap.estimate_blocks([{"agent": used}], 12.35, table_id=table_id)

    def test_the_table_starts_at_its_reset(self):
        self.assertEqual(ap.charged_table(self.LAST), T1)
        self.assertEqual(ap.charged_table(self.FIRST), T56)

    def test_5_6_calls_leave_the_fallback_rate_and_get_a_range(self):
        for model in ("claude-opus-5-6", "claude-sonnet-5-6"):
            with self.subTest(model):
                old, new = self.estimate(model, T1), self.estimate(model, T56)
                self.assertEqual((old["legacy_roles"], old["complete"]), (1, False))
                self.assertAlmostEqual(old["points"], 1.0 / 12.35, places=12)
                self.assertEqual((new["legacy_roles"], new["legacy_usd"], new["complete"]), (0, 0.0, True))
                self.assertLess(new["low"], new["points"])
                self.assertLess(new["points"], new["high"])

    def test_every_model_the_first_table_prices_keeps_its_points(self):
        for model in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-haiku-5-5"):
            old, new = self.estimate(model, T1), self.estimate(model, T56)
            self.assertEqual((old["points"], old["fable"]), (new["points"], new["fable"]))


class NoEarlyDropTests(TmpCase):
    """A table accepted before its `effective` date, with a higher dollar rate, must not make any record
    charge fewer points while the earlier table is still the one in force."""

    HIGHER = 20.0

    def record(self, **extra) -> dict:
        return {"run_id": "20261030T100000Z-aaaaaa", "agent_usd": 6.0, "judge_usd": 0.0, "guard_usd": 0.0,
                "trigger_calls": 0, "proposal": None, "points": None, "mode": "skill-edit", "target": "x",
                **extra}

    def test_a_record_with_no_points_is_charged_at_the_rate_of_the_table_in_force_then(self):
        limits = {**LIMITS, "legacy_usd_per_point": self.HIGHER}  # the budget a pin bump to T2 would carry
        with second_table(self.tmp, rate=self.HIGHER):
            self.assertEqual(ap.newest_table(), T2)
            self.assertEqual(ap.current_table(BEFORE), T1)
            self.assertAlmostEqual(guard.record_charge(self.record(), limits, 0.5), 6.0 / 12.35 / 100, places=12)
            # A record with points but none naming a table (schema 2) is the same for its dollars-only rest.
            tokens = {"points": 1.0, "low": 1.0, "high": 1.0, "usd": 2.0, "complete": True}
            self.assertAlmostEqual(guard.record_charge(self.record(points=tokens), limits, 0.5),
                                   (1.0 + (6.0 - 2.0) / 12.35) / 100, places=12)

    def test_a_lower_budget_rate_still_charges_more_and_one_table_is_unchanged(self):
        low = {**LIMITS, "legacy_usd_per_point": 6.0}
        self.assertAlmostEqual(guard.record_charge(self.record(), low, 0.5), 6.0 / 6.0 / 100, places=12)
        self.assertAlmostEqual(guard.record_charge(self.record(), LIMITS, 0.5), 6.0 / 12.35 / 100, places=12)

    def test_a_week_priced_at_the_older_table_keeps_its_rate_while_the_newer_one_is_accepted(self):
        blocks = [{"agent": {"calls": 1, "models": None, "cost_usd": 3.0}}]
        with second_table(self.tmp, rate=self.HIGHER):
            early = ap.estimate_blocks(blocks, self.HIGHER, table_id=ap.current_table(BEFORE))
        self.assertAlmostEqual(early["points"], 3.0 / 12.35, places=12)


class IngestEstimateTests(TmpCase):

    def test_a_run_id_with_no_fire_time_is_rejected_not_a_traceback(self):
        run_id = "20261399T100000Z-abcdef"  # matches the run id shape; month 13
        summary = self.tmp / "routine-results" / run_id / "k" / "summary.json"
        summary.parent.mkdir(parents=True)
        summary.write_text(json.dumps({"usage": {"cost_estimate": {"usd": 1.0, "reasons": {}}}}),
                           encoding="utf-8")
        with self.assertRaisesRegex(ingest.Rejected, "no fire time"):
            ingest.estimate(self.tmp, run_id)


class EstimateTests(TmpCase):

    def test_with_one_table_naming_it_or_not_gives_the_same_estimate(self):
        hold_one_table(self)
        blocks = [{"agent": block(), "judge": {"calls": 1, "models": None, "cost_usd": 3.0}}]
        self.assertEqual(ap.estimate_blocks(blocks, 12.35, table_id=T1), ap.estimate_blocks(blocks, 12.35))
        self.assertEqual(ap.estimate_blocks(blocks, 12.35)["table"], T1)

    def test_each_table_prices_its_own_weights_and_dollars_at_its_own_rate(self):
        blocks = [{"agent": block(), "judge": {"calls": 1, "models": None, "cost_usd": 3.0}}]
        with second_table(self.tmp):
            old = ap.estimate_blocks(blocks, T2_RATE, table_id=T1)
            new = ap.estimate_blocks(blocks, T2_RATE, table_id=T2)
        self.assertEqual((old["table"], new["table"]), (T1, T2))
        # Tokens: twice the weight. Dollars: the older table keeps the index's rate for it.
        self.assertAlmostEqual(old["points"] - 3.0 / 12.35, (new["points"] - 3.0 / T2_RATE) / FACTOR, places=12)

    def test_no_table_id_means_the_current_table_at_the_clock(self):
        with second_table(self.tmp):
            with mock.patch.object(ap, "datetime", wraps=datetime) as fake:
                fake.now.return_value = AFTER
                self.assertEqual(ap.estimate_blocks([{"agent": block()}])["table"], T2)
                fake.now.return_value = BEFORE
                self.assertEqual(ap.estimate_blocks([{"agent": block()}])["table"], T1)

    def test_a_table_that_is_not_accepted_is_refused(self):
        with self.assertRaises(ap.LockError):
            ap.estimate_blocks([{"agent": block()}], table_id=T2)


def usage(delta=0.02, **measured) -> dict:
    window = {"from": 0.5, "to": 0.5 + delta, "delta": delta, "window_reset": False}
    return {"started_at": "2026-11-01T10:00:00Z", "meter_delta": {
        "confounded": True, "scope": "account-wide", "windows": {"seven_day": window}},
        "measured": {"scope": "trial", "started_at": "2026-11-01T10:00:00Z", "agent": block(), **measured}}


class GuardModesTests(TmpCase):
    """Two ingested runs, one fired before the test table's `effective` and one after."""

    EARLY = "20261030T100000Z-aaaaaa"
    LATE = "20261103T100000Z-bbbbbb"

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(guard, "ahead_of_pace", return_value=False))
        self.tree = self.tmp / "tree"
        for run_id in (self.EARLY, self.LATE):
            path = self.tree / "routine-results" / run_id / "k" / "ts" / "with_skill" / "trial-1" / "summary.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"arm": "x", "usage": usage()}), encoding="utf-8")

    def run_dir(self, run_id: str) -> Path:
        return self.tree / "routine-results" / run_id

    def points(self, table_id: str) -> float:
        return ap.estimate_blocks([{"agent": block()}], table_id=table_id)["points"]

    def account(self, now: datetime) -> dict:
        return guard.account(self.tree, LIMITS, now, (0, 0), since=now - guard.WINDOW)

    def test_golden_one_table_both_modes_charge_the_same(self):
        routine = LIMITS["per_run_overrun"]
        per_run = self.points(T1) / 100 + routine
        self.assertLess(per_run, budget_file.run_reservation(LIMITS))
        for run_id in (self.EARLY, self.LATE):
            self.assertEqual(guard.run_table(self.run_dir(run_id)), T1)
            self.assertAlmostEqual(guard.run_cost(self.run_dir(run_id), LIMITS), per_run, places=12)
            self.assertEqual(guard.run_cost(self.run_dir(run_id), LIMITS),
                             guard.measured_cost(self.run_dir(run_id), LIMITS, T1))
            self.assertEqual(guard.run_points(self.run_dir(run_id), 12.35),
                             guard.run_points(self.run_dir(run_id), 12.35, 1, T1))
        for now in (BEFORE, AFTER):
            state = self.account(now)
            self.assertAlmostEqual(state["spent"], 2 * per_run, places=12)
            self.assertAlmostEqual(state["improve_charge"],
                                   guard.IMPROVE_FIRE_UNITS * per_run, places=12)

    def test_a_second_table_leaves_a_run_fired_before_it_charged_as_before(self):
        before = {run_id: guard.run_cost(self.run_dir(run_id), LIMITS) for run_id in (self.EARLY, self.LATE)}
        with second_table(self.tmp):
            self.assertEqual(guard.run_table(self.run_dir(self.EARLY)), T1)
            self.assertEqual(guard.run_table(self.run_dir(self.LATE)), T2)
            self.assertEqual(guard.run_cost(self.run_dir(self.EARLY), LIMITS), before[self.EARLY])
            routine = LIMITS["per_run_overrun"]
            self.assertAlmostEqual(guard.run_cost(self.run_dir(self.LATE), LIMITS),
                                   self.points(T2) / 100 + routine, places=12)
            # The window sums each run at its own table.
            self.assertAlmostEqual(self.account(AFTER)["spent"],
                                   before[self.EARLY] + self.points(T2) / 100 + routine, places=12)

    def test_the_mean_fire_cost_prices_every_run_at_the_current_table(self):
        routine = LIMITS["per_run_overrun"]
        one_table = self.account(AFTER)["improve_charge"]
        with second_table(self.tmp):
            # Before the test table takes effect the current table is still the first.
            self.assertAlmostEqual(self.account(BEFORE)["improve_charge"], one_table, places=12)
            # After it, both runs are priced at it, the early one included.
            after = self.account(AFTER)["improve_charge"]
            self.assertAlmostEqual(after, guard.IMPROVE_FIRE_UNITS * (self.points(T2) / 100 + routine),
                                   places=12)
            self.assertGreater(after, one_table)
            self.assertAlmostEqual(guard.measured_cost(self.run_dir(self.EARLY), LIMITS, T2),
                                   self.points(T2) / 100 + routine, places=12)

    def test_the_status_page_prices_each_run_as_charged(self):
        state = {guard.ROUTINE_CHARGE: LIMITS["per_run_overrun"]}
        since = AFTER - guard.WINDOW
        one = loop_status.estimated_spend(self.tree, LIMITS, AFTER, since, state)["evals"]
        with second_table(self.tmp):
            two = loop_status.estimated_spend(self.tree, LIMITS, AFTER, since, state)["evals"]
            self.assertAlmostEqual(two - one, (self.points(T2) - self.points(T1)) / 100, places=12)

    def test_the_forecast_prices_every_run_at_the_current_table(self):
        one = [p for _, p in forecast.eval_run_points(self.tree, 12.35)]
        with second_table(self.tmp):
            then = [p for _, p in forecast.eval_run_points(self.tree, 12.35, 1, 0.0, ap.current_table(BEFORE))]
            now = [p for _, p in forecast.eval_run_points(self.tree, 12.35, 1, 0.0, ap.current_table(AFTER))]
            self.assertEqual(then, one)
            self.assertEqual(now, [self.points(T2)] * 2)
            rate = forecast.measured_usd_per_point(self.tree, 12.35, 1, table_id=ap.current_table(AFTER))
            old = forecast.measured_usd_per_point(self.tree, 12.35, 1, table_id=ap.current_table(BEFORE))
            self.assertAlmostEqual(old["central"] / rate["central"], FACTOR, places=9)

    def test_a_scheduled_task_fire_is_priced_at_the_table_it_is_given(self):
        row = {"models": block()["models"], "total_cost_usd": 1.0}
        one = automatic_spend.fire_points(row, 12.35, 1)
        with second_table(self.tmp):
            self.assertEqual(automatic_spend.fire_points(row, 12.35, 1, T1), one)
            self.assertAlmostEqual(automatic_spend.fire_points(row, 12.35, 1, T2), FACTOR * one, places=9)


class SpendWeekTests(TmpCase):
    """Cost weeks over the spend fixture: runs in the first, second and current weeks, with the test table
    taking effect at the third week's start."""

    def setUp(self):
        super().setUp()
        self.t = sw.Tree(self)
        sw.add_routine_runs(self.t.tree)
        self.starts = spend_weeks.week_starts(spend_weeks.account_week.cost_start(), sw.NOW)

    def rows(self):
        rows, _bare = dash.eval_rows(str(self.t.tree), "https://example.com/r/")
        return [r for r in rows if r["run_id"] != dash.PLACEHOLDER_ID]

    def refresh(self, legacy_rate):
        raw: dict = {}
        weeks, summary = dash.cost_benefit(
            str(self.t.tree), self.rows(), [], [], [], [], {"skills": [{"verdict": "keep"}], "guidance": {"sections": []}},
            sw.NOW, raw=raw, legacy_rate=legacy_rate,
            sched={"usd_per_week": 4.0, "points_per_week": 1.0, "since": datetime(2026, 10, 20, tzinfo=timezone.utc),
                   "unmeasured": []})
        return weeks, {r["key"]: r for r in summary}, dash.spend_file(raw, sw.NOW, "Max 20x")

    def test_golden_one_table_each_week_is_priced_by_it_either_way(self):
        points, usd, token_usd, token_points = spend_weeks.eval_run_points(
            str(self.t.tree), self.rows(), self.starts, 12.35)
        again = spend_weeks.eval_run_points(str(self.t.tree), self.rows(), self.starts, 12.35, 1, T1)
        self.assertEqual((points, usd, token_usd, token_points), again)
        self.assertEqual(dash.current_run_points(str(self.t.tree), self.rows(), self.starts, sw.NOW, 12.35, 1, points),
                         sum(points.values()))
        weeks, summary, doc = self.refresh(12.35)
        self.assertEqual({w["table"] for w in doc["weeks"]}, {T1})
        self.assertEqual(spend_weeks.week_table(self.starts[0], sw.NOW), T1)

    def test_a_week_names_the_table_in_force_in_it(self):
        with second_table(self.tmp):
            self.assertEqual([spend_weeks.week_table(s, sw.NOW) for s in self.starts], [T1, T1, T2])
            self.assertEqual(spend_weeks.label_start("2026-11-02"), self.starts[2])
            _w, _s, doc = self.refresh(T2_RATE)
        self.assertEqual({w["week"]: w["table"] for w in doc["weeks"]}[
            "2026-10-19"], T1)
        self.assertEqual([w["table"] for w in doc["weeks"]][:3], [T1, T1, T2])

    def test_a_second_table_keeps_every_as_charged_figure_of_an_earlier_week(self):
        one_weeks, one_summary, one_doc = self.refresh(12.35)
        with second_table(self.tmp):
            weeks, summary, doc = self.refresh(T2_RATE)
            # The two weeks before the table's effective: every figure of the row, the legacy-priced run
            # (4 dollars in the first week) included, though the budget's rate is now the newer table's.
            self.assertEqual(doc["weeks"][:2], [{**w, "table": T1} for w in one_doc["weeks"][:2]])
            self.assertEqual(weeks[:2], one_weeks[:2])
            self.assertGreater(one_doc["weeks"][0]["run_points"], 4.0 / 12.35)
            # The current week is priced at the new table: its token-priced run at twice the weights.
            unchanged = one_doc["weeks"][2]["run_points"]
            self.assertGreater(unchanged, 0)
            self.assertAlmostEqual(doc["weeks"][2]["run_points"], FACTOR * unchanged, places=9)
            self.assertEqual(doc["weeks"][2]["table"], T2)

    def test_allowance_per_verdict_prices_every_week_at_the_current_table(self):
        _w, one_summary, _d = self.refresh(12.35)
        with second_table(self.tmp):
            _w, summary, _doc = self.refresh(T2_RATE)
            every = spend_weeks.eval_run_points(str(self.t.tree), self.rows(), self.starts, T2_RATE, 1, T2)[0]
            self.assertAlmostEqual(summary["points_per_verdict"]["value"],
                                   round((sum(every.values()) + self._sched_points()) / 1, 2), places=2)
            self.assertNotEqual(summary["points_per_verdict"]["value"], one_summary["points_per_verdict"]["value"])

    def _sched_points(self) -> float:
        return sum(dash.scheduled_week_usd({"usd_per_week": 4.0, "points_per_week": 1.0,
                                            "since": datetime(2026, 10, 20, tzinfo=timezone.utc)},
                                           self.starts, sw.NOW, "points_per_week").values())

    def test_the_pooled_dollars_per_point_is_a_current_table_rate(self):
        _p, _u, token_usd, token_points = spend_weeks.eval_run_points(
            str(self.t.tree), self.rows(), self.starts, 12.35)
        with second_table(self.tmp):
            _p2, _u2, usd2, points2 = spend_weeks.eval_run_points(
                str(self.t.tree), self.rows(), self.starts, T2_RATE)
        self.assertEqual(usd2, token_usd)
        self.assertAlmostEqual(points2, FACTOR * token_points, places=9)


if __name__ == "__main__":
    unittest.main()
