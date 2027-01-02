#!/usr/bin/env python3
"""skills-evals#1265 section 4.7: a cost week's eval columns come from one module, at two moments.

scripts/spend_weeks.py computes `eval_runs`, `run_points`, `run_usd` and `api_usd`. The daily dashboard
refresh writes them into `spend/weekly.json`; the explorer data build recomputes them from the results
tree at each ingest (scripts/explorer_public.py `build_spend`). Invented data only, no clock.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "test" / "issues"))

import explorer_data  # noqa: E402
import explorer_public as pub  # noqa: E402
import spend_weeks  # noqa: E402
from test_issue_72_explorer_data import SHA_A, SHA_B, Tree  # noqa: E402

_spec = importlib.util.spec_from_file_location("dashboard_build_for_spend", ROOT / "dashboard" / "build.py")
dash = importlib.util.module_from_spec(_spec)
sys.modules["dashboard_build_for_spend"] = dash
_spec.loader.exec_module(dash)

#: The third cost week (Monday 2026-11-02 17:00 UTC) is the current one.
NOW = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)
AS_OF = "2026-11-05T12:00:00Z"
EVAL_COLUMNS = ("eval_runs", "run_points", "run_usd", "api_usd")
MODELS = {"claude-sonnet-5-5": {"input_tokens": 1000, "output_tokens": 200000,
                                "cache_read_input_tokens": 5000000,
                                "cache_creation_input_tokens": 100000, "cost_usd": 6.0}}


def write(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


def arm(name: str, passed: int, cost: float, **extra) -> dict:
    return {"arm": name, "n": 3, "models_used": ["claude-sonnet-5-5"],
            "aggregate": {"objective": {"mean_passed": passed, "mean_total": 10},
                          "cost_usd": {"sum": cost}}, **extra}


def run(tree: Path, run_id: str, skill: str, agent: dict | None) -> None:
    """One ingested routine run: a scored pair, and a trial summary with `agent` as its measured role."""
    base = tree / "routine-results" / run_id / skill / "ts"
    # An arm summary of a priced run carries a `usage` block; one without it sends the run to its scored rows' dollars.
    extra = {"usage": {}} if agent else {}
    write(base / "with_skill" / "summary.json", arm("with_skill", 9, 2.0, **extra))
    write(base / "without_skill" / "summary.json", arm("without_skill", 6, 1.5, **extra))
    (base / "report.md").write_text("report\n", encoding="utf-8")
    if agent:
        write(base / "with_skill" / "trial-1" / "summary.json", {"usage": {"measured": {
            "scope": "trial", "agent": agent, "judge": {"calls": 0}, "guard": {"calls": 0}}}})


def add_routine_runs(tree: Path) -> None:
    """Runs in the first, second and current cost weeks (two of them either side of the second week's start), and two
    API-billed ones (eval.yml's `results/` tree)."""
    tokens = {"calls": 3, "models": MODELS, "cost_usd": 6.0}
    run(tree, "20261021T100000Z-aaaaaa", "alpha", tokens)
    run(tree, "20261022T100000Z-bbbbbb", "beta", {"calls": 1, "cost_usd": 4.0})
    run(tree, "20261026T165959Z-eeeeee", "beta", None)  # last second of the first week
    run(tree, "20261026T170000Z-ffffff", "beta", None)  # first second of the second
    run(tree, "20261028T100000Z-cccccc", "gamma", None)
    run(tree, "20261103T100000Z-dddddd", "alpha", tokens)  # the current week
    meter = {"started_at": "2026-10-21T10:00:00Z", "reasons": {"meter": spend_weeks.API_BILLED}}
    write(tree / "results" / "api-one" / "with_skill" / "summary.json", arm("with_skill", 9, 3.5, usage=meter))
    write(tree / "results" / "api-two" / "with_skill" / "summary.json",
          arm("with_skill", 9, 1.25, usage={**meter, "started_at": "2026-11-04T10:00:00Z"}))


def refresh_file(tree: Path, now: datetime, **extra) -> dict:
    """spend/weekly.json as the daily refresh writes it for `tree` at `now`, with scheduled and development
    columns filled in on top of dashboard/build.py's own."""
    rows, _bare = dash.eval_rows(str(tree), "https://example.com/r/")
    plan = [r for r in rows if r["run_id"] != dash.PLACEHOLDER_ID]
    raw: dict = {}
    sched = {"usd_per_week": 4.0, "points_per_week": 1.0, "since": datetime(2026, 10, 20, tzinfo=timezone.utc),
             "unmeasured": []}
    dash.cost_benefit(str(tree), plan, [], [], [], [], {"skills": [{"verdict": "keep"}], "guidance": {"sections": []}},
                      now, raw=raw, sched=sched)
    doc = dash.spend_file(raw, now, "Max 20x")
    doc.update(extra)
    write(tree / "spend" / "weekly.json", doc)
    return doc


class ConstantsTests(unittest.TestCase):

    def test_the_module_and_the_dashboard_share_their_constants(self):
        self.assertEqual(spend_weeks.account_week.cost_start(), dash.account_week.cost_start())
        self.assertEqual(spend_weeks.WEEK, dash.WEEK)
        self.assertEqual(spend_weeks.API_BILLED, dash.API_BILLED)
        self.assertIn(spend_weeks.API_BILLED, (ROOT / "harness" / "run_eval.py").read_text(encoding="utf-8"))

    def test_the_dashboard_uses_the_modules_functions_not_copies(self):
        for name in ("eval_run_points", "api_billed_usd", "run_counts", "week_of", "week_starts", "parse"):
            self.assertIs(getattr(dash, name), getattr(spend_weeks, name), name)

    def test_the_rate_is_measured_or_the_legacy_rate_over_the_scale(self):
        self.assertEqual(spend_weeks.eval_rate(6.0, 3.0, 12.35, 1), 2.0)
        self.assertEqual(spend_weeks.eval_rate(0, 0, 12.35, 2), 12.35 / 2)
        self.assertEqual(spend_weeks.eval_rate(6.0, 0, 12.35, 1), 12.35)

    def test_the_budget_rates_are_the_committed_ones_and_none_when_unreadable(self):
        self.assertEqual(spend_weeks.budget_rates(), (dash.legacy_usd_per_point(), dash.budget_allowance_scale()))
        self.assertIsNone(spend_weeks.budget_rates(ROOT / "evals" / "no-such-budget.yml"))

    def test_run_counts_file_each_run_in_the_week_it_fired(self):
        starts = spend_weeks.week_starts(spend_weeks.account_week.cost_start(), NOW)
        rows = [{"fired_at": "2026-10-26T16:59:59Z", "meter_points": 2.5},
                {"fired_at": "2026-10-26T17:00:00Z", "meter_points": None},
                {"fired_at": "2026-10-19T16:59:59Z", "meter_points": 9},  # before the first week
                {"fired_at": "2026-10-27T10:00:00Z", "meter_points": 1.5}]
        counts, meter = spend_weeks.run_counts(rows, starts)
        self.assertEqual((counts, meter), ({0: 1, 1: 2}, {0: 2.5, 1: 1.5}))


class ExplorerSpendTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)
        add_routine_runs(self.t.tree)
        self.file = refresh_file(self.t.tree, NOW)
        self.starts = spend_weeks.week_starts(spend_weeks.account_week.cost_start(), NOW)

    def spend(self, now=NOW, **kw):
        return pub.build_spend(self.t.tree, True, now, **kw)

    def by_week(self, spend):
        return {w["week"]: w for w in spend["weeks"]}

    def test_every_complete_week_equals_the_spend_file_built_from_the_same_tree(self):
        got = self.by_week(self.spend())
        complete = [s for s in self.starts if s + spend_weeks.WEEK <= NOW]
        self.assertEqual(len(complete), 2)
        filed = {w["week"]: w for w in self.file["weeks"]}
        for s in complete:
            label = spend_weeks.week_label(s)
            for k in EVAL_COLUMNS:
                self.assertEqual(got[label][k], filed[label][k], f"{label} {k}")
        # The fixture is not trivial: runs, token-priced and legacy points, and API credit all show up.
        self.assertEqual([got[spend_weeks.week_label(s)]["eval_runs"] for s in complete], [3, 2])
        self.assertGreater(got["2026-10-19"]["run_points"], 0)
        self.assertEqual(got["2026-10-19"]["api_usd"], 3.5)

    def test_a_file_from_before_the_table_key_gives_the_same_figures_with_the_pinned_table(self):
        """skills-evals#1274 W0 golden: dropping `table` from every filed row (the file on the results
        branch before the first refresh after this change) changes no figure."""
        with_table = self.spend()
        legacy = json.loads(json.dumps(self.file))
        for w in legacy["weeks"]:
            self.assertEqual(w["table"], spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z"))
            del w["table"]
        write(self.t.tree / "spend" / "weekly.json", legacy)
        self.assertEqual(self.spend(), with_table)
        self.assertEqual({w["table"] for w in with_table["weeks"]}, {spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z")})
        # Without a clock the file's rows pass through, and a legacy row is named the same way.
        self.assertEqual(self.spend(now=None), pub.build_spend(self.t.tree, True))
        self.assertEqual({w["table"] for w in self.spend(now=None)["weeks"]}, {spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z")})

    def test_the_files_other_columns_are_kept(self):
        got = self.by_week(self.spend())
        filed = {w["week"]: w for w in self.file["weeks"]}
        for label in ("2026-10-19", "2026-10-26"):
            for k in ("plan_meter_points", "scheduled_usd", "scheduled_points", "thread_spend_usd"):
                self.assertEqual(got[label][k], filed[label][k], f"{label} {k}")

    def test_an_eval_column_the_file_has_stale_is_replaced_by_the_recomputation(self):
        stale = json.loads(json.dumps(self.file))
        for w in stale["weeks"]:
            w.update({"eval_runs": 99, "run_points": 99.5, "run_usd": 99.5, "api_usd": 99.5, "thread_spend_usd": 7})
        write(self.t.tree / "spend" / "weekly.json", stale)
        got = self.by_week(self.spend())
        fresh, _rate = spend_weeks.eval_weeks(self.t.tree, NOW, *spend_weeks.budget_rates())
        for label, columns in fresh.items():
            self.assertEqual({k: got[label][k] for k in EVAL_COLUMNS}, columns, label)
        self.assertEqual(got["2026-10-19"]["thread_spend_usd"], 7)

    def test_the_current_week_appears_when_the_file_lacks_it(self):
        lacking = json.loads(json.dumps(self.file))
        lacking["weeks"] = [w for w in lacking["weeks"] if w["week"] != "2026-11-02"]
        write(self.t.tree / "spend" / "weekly.json", lacking)
        got = self.by_week(self.spend())
        self.assertEqual(sorted(got), ["2026-10-19", "2026-10-26", "2026-11-02"])
        current = got["2026-11-02"]
        self.assertEqual((current["eval_runs"], current["api_usd"]), (1, 1.25))
        self.assertGreater(current["run_points"], 0)
        for k in ("scheduled_usd", "scheduled_points", "thread_spend_usd", "plan_meter_points"):
            self.assertIsNone(current[k], k)
        self.assertEqual(current["plan"], "Max 20x")
        self.assertEqual(current["table"], spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z"))
        self.assertEqual([w["week"] for w in self.spend()["weeks"]], ["2026-11-02", "2026-10-26", "2026-10-19"])
        # A file that has it is not given a second copy.
        write(self.t.tree / "spend" / "weekly.json", self.file)
        self.assertEqual(len(self.spend()["weeks"]), 3)

    def test_total_and_rate_are_consistent_with_the_weeks(self):
        stale = json.loads(json.dumps(self.file))
        stale["total"].update({"run_usd": 1, "api_usd": 1, "run_points": 1, "usd": 5, "cost_per_verdict": 5})
        stale["rates"]["eval_usd_per_point"] = 99
        stale["weeks"] = [w for w in stale["weeks"] if w["week"] != "2026-11-02"]
        write(self.t.tree / "spend" / "weekly.json", stale)
        spend = self.spend()
        total, weeks = spend["total"], spend["weeks"]
        run_usd = sum(w["run_usd"] for w in weeks)
        api_usd = sum(w["api_usd"] for w in weeks)
        self.assertAlmostEqual(total["run_usd"], run_usd)
        self.assertAlmostEqual(total["api_usd"], api_usd)
        self.assertAlmostEqual(total["run_points"], sum(w["run_points"] for w in weeks))
        self.assertAlmostEqual(total["usd"], run_usd + (stale["total"]["scheduled_usd"] or 0) + api_usd)
        self.assertAlmostEqual(total["cost_per_verdict"], total["usd"] / stale["total"]["verdicts"])
        # The file's own parts of the total are untouched.
        for k in ("since", "verdicts", "thread_spend_usd", "scheduled_usd", "scheduled_points", "scheduled_since"):
            self.assertEqual(total[k], stale["total"][k], k)
        # The rate is the token-priced runs' dollars over their points: the dashboard's own figure.
        rows, _ = dash.eval_rows(str(self.t.tree), "")
        starts = self.starts
        _p, _u, token_usd, token_points = dash.eval_run_points(str(self.t.tree), rows, starts,
                                                               dash.legacy_usd_per_point(),
                                                               dash.budget_allowance_scale())
        self.assertGreater(token_points, 0)
        self.assertAlmostEqual(spend["rates"]["eval_usd_per_point"], token_usd / token_points)
        self.assertEqual(spend["rates"]["eval_usd_per_point"], self.file["rates"]["eval_usd_per_point"])
        # The other rates stay the file's.
        self.assertEqual(spend["rates"]["scheduled_task_usd_per_point"],
                         stale["rates"]["scheduled_task_usd_per_point"])

    def test_the_rate_falls_back_to_the_legacy_rate_with_no_token_priced_run(self):
        legacy, scale = spend_weeks.budget_rates()
        spend = self.spend(budget=(legacy, scale))
        self.assertEqual(spend["rates"]["eval_usd_per_point"], self.file["rates"]["eval_usd_per_point"])
        tokenless = Tree(self)
        run(tokenless.tree, "20261103T100000Z-dddddd", "alpha", None)
        write(tokenless.tree / "spend" / "weekly.json", self.file)
        self.assertEqual(pub.build_spend(tokenless.tree, True, NOW)["rates"]["eval_usd_per_point"], legacy / scale)

    def test_no_clock_no_routine_results_or_no_budget_passes_the_files_columns_through(self):
        filed = {w["week"]: w for w in self.file["weeks"]}
        unchanged = {w["week"]: {k: w[k] for k in EVAL_COLUMNS} for w in pub.build_spend(self.t.tree, True)["weeks"]}
        self.assertEqual(unchanged, {k: {c: filed[k][c] for c in EVAL_COLUMNS} for k in filed})
        write(self.t.tree / "spend" / "weekly.json", {**self.file, "weeks": [{**w, "eval_runs": 99} for w in self.file["weeks"]]})
        self.assertEqual({w["eval_runs"] for w in self.spend(budget=None, now=None)["weeks"]}, {99})
        with_runs = self.by_week(self.spend())
        self.assertNotIn(99, [w["eval_runs"] for w in with_runs.values()])
        bare = Tree(self)
        write(bare.tree / "spend" / "weekly.json", {**self.file, "weeks": [{**w, "eval_runs": 99} for w in self.file["weeks"]]})
        self.assertEqual({w["eval_runs"] for w in pub.build_spend(bare.tree, True, NOW)["weeks"]}, {99})
        self.assertEqual({w["eval_runs"] for w in pub.build_spend(bare.tree, True, datetime(2026, 1, 1, tzinfo=timezone.utc))["weeks"]},
                         {99})

    def test_a_file_with_no_total_or_rates_keeps_none_and_gets_only_the_eval_rate(self):
        bare = {k: v for k, v in self.file.items() if k not in ("total", "rates")}
        write(self.t.tree / "spend" / "weekly.json", bare)
        spend = self.spend()
        self.assertIsNone(spend["total"])
        self.assertEqual(spend["rates"], {"eval_usd_per_point": self.file["rates"]["eval_usd_per_point"],
                                          "scheduled_task_usd_per_point": None, "thread_usd_per_point": None})

    def test_the_document_validates_with_the_added_week_and_its_null_columns(self):
        lacking = json.loads(json.dumps(self.file))
        lacking["weeks"] = [w for w in lacking["weeks"] if w["week"] != "2026-11-02"]
        write(self.t.tree / "spend" / "weekly.json", lacking)
        doc = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF,
                                  SHA_A, SHA_B, spend=True)
        self.assertEqual([w["week"] for w in doc["spend"]["weeks"]], ["2026-11-02", "2026-10-26", "2026-10-19"])
        self.assertIsNone(doc["spend"]["weeks"][0]["thread_spend_usd"])
        explorer_data.finish(doc)
        explorer_data.validate(doc)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class LockRuleTests(unittest.TestCase):
    """skills-evals#1274 W4, section 4.3: when a week is locked, and which rows count as locked."""

    #: The week of 2026-11-02 17:00 UTC; it ends 2026-11-09 17:00.
    START = utc("2026-11-02T17:00:00Z")
    END = utc("2026-11-09T17:00:00Z")

    def test_a_week_locks_seven_days_after_it_ended_if_no_fire_waits_and_after_fourteen_regardless(self):
        for label, now, waits, expected in (
                ("still running", self.END - timedelta(seconds=1), False, False),
                ("just ended", self.END, False, False),
                ("a second short of seven days", self.END + timedelta(days=7) - timedelta(seconds=1), False, False),
                ("seven days, no fire waits", self.END + timedelta(days=7), False, True),
                ("seven days, a fire waits", self.END + timedelta(days=7), True, False),
                ("thirteen days, a fire waits", self.END + timedelta(days=14) - timedelta(seconds=1), True, False),
                ("fourteen days, a fire waits", self.END + timedelta(days=14), True, True),
                ("a month, a fire waits", self.END + timedelta(days=30), True, True)):
            with self.subTest(label):
                self.assertEqual(spend_weeks.lock_due(self.START, now, waits), expected)

    def block(self, **changes) -> dict:
        """The explorer document's `fires_without_results` for a fetch 15 days after the week began."""
        return {"window_days": 14, "since": None, "counted": 40, "without_results": 0, "rejected": 0,
                "sweeps": [], **changes}

    #: A refresh eight days after the week ended, from a document built a day before: its window
    #: (14 days back from its build) reaches the first day of the week.
    AS_OF = utc("2026-11-16T17:00:00Z")

    def test_no_sweep_of_the_week_in_a_window_that_reaches_it_means_nothing_waits(self):
        self.assertFalse(spend_weeks.fires_wait(self.block(), self.AS_OF, self.START))
        # Sweeps outside the week, even touching it, are other weeks' fires.
        outside = [{"start": "2026-11-01T10:00:00Z", "end": "2026-11-02T16:59:59Z", "fires": 2},
                   {"start": "2026-11-09T17:00:00Z", "end": "2026-11-09T18:00:00Z", "fires": 1}]
        self.assertFalse(spend_weeks.fires_wait(self.block(without_results=3, sweeps=outside), self.AS_OF, self.START))

    def test_a_sweep_inside_or_across_the_week_means_a_fire_waits(self):
        for label, sweep in (("inside", {"start": "2026-11-04T10:00:00Z", "end": "2026-11-04T10:30:00Z", "fires": 1}),
                             ("across the start", {"start": "2026-11-02T16:00:00Z", "end": "2026-11-02T17:00:00Z", "fires": 1}),
                             ("across the end", {"start": "2026-11-09T16:59:59Z", "end": "2026-11-09T18:00:00Z", "fires": 1})):
            with self.subTest(label):
                self.assertTrue(spend_weeks.fires_wait(self.block(without_results=1, sweeps=[sweep]), self.AS_OF, self.START))

    def test_what_the_block_cannot_show_counts_as_waiting(self):
        good = self.block()
        for label, fires, as_of in (
                ("no block", None, self.AS_OF),
                ("not a block", [], self.AS_OF),
                ("no document time", good, None),
                ("built before the week ended", good, self.END - timedelta(hours=1)),
                ("a window that misses the week's first days", good, self.START + timedelta(days=15, hours=1)),
                ("no window length", {k: v for k, v in good.items() if k != "window_days"}, self.AS_OF),
                ("a window of True", self.block(window_days=True), self.AS_OF),
                ("no sweeps", {k: v for k, v in good.items() if k != "sweeps"}, self.AS_OF),
                ("sweeps not a list", self.block(sweeps="none"), self.AS_OF),
                ("no count", {k: v for k, v in good.items() if k != "without_results"}, self.AS_OF),
                ("a sweep with no end", self.block(sweeps=[{"start": "2026-11-20T00:00:00Z"}]), self.AS_OF),
                ("a sweep with a bad time", self.block(sweeps=[{"start": "x", "end": "y"}]), self.AS_OF)):
            with self.subTest(label):
                self.assertTrue(spend_weeks.fires_wait(fires, as_of, self.START))
        # The slack is one day: a window whose edge is within it still covers the week.
        edge = self.START + timedelta(days=15)
        self.assertFalse(spend_weeks.fires_wait(good, edge, self.START))

    def test_the_refresh_and_the_gate_share_one_test_of_a_locked_row(self):
        import ingest_routine_results as gate
        self.assertIs(spend_weeks.is_locked_row, gate.is_locked_row)

    def test_only_rows_with_a_stamp_and_numbers_in_the_figure_columns_are_locked(self):
        tree = Path(self.id().replace(".", "_") + "_unused")  # never created: a missing file locks nothing
        self.assertEqual(spend_weeks.locked_rows(tree), {})
        row = {"week": "2026-10-19", "table": "t", "eval_runs": 3, "run_points": 1.5, "run_usd": 2.5, "api_usd": 0,
               "plan_meter_points": 0.0, "thread_spend_usd": 1.0, "scheduled_usd": None, "scheduled_points": None,
               "locked_at": "2026-11-09T17:00:00Z"}
        bad = [{**row, "week": "2026-10-26", "locked_at": None}, {**row, "week": "2026-11-02", "eval_runs": None},
               {**row, "week": "2026-11-09", "run_points": True}, {**row, "week": "2026-11-16", "locked_at": "soon"},
               {**row, "week": "2026-11-30", "thread_spend_usd": None}, {**row, "week": "2026-12-07", "run_usd": None},
               {k: v for k, v in row.items() if k != "locked_at"} | {"week": "2026-11-23"}, "not a row"]
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp) / "spend" / "weekly.json", {"schema": 1, "weeks": [row, *bad]})
            self.assertEqual(spend_weeks.locked_rows(tmp), {"2026-10-19": row})
            write(Path(tmp) / "spend" / "weekly.json", {"schema": 2, "weeks": [row]})
            self.assertEqual(spend_weeks.locked_rows(tmp), {})
            (Path(tmp) / "spend" / "weekly.json").write_text("{", encoding="utf-8")
            self.assertEqual(spend_weeks.locked_rows(tmp), {})


#: The fire ledger's measured scheduled tasks as the refresh passes them to `cost_benefit`.
SCHED = {"usd_per_week": 4.0, "points_per_week": 1.0, "since": datetime(2026, 10, 20, tzinfo=timezone.utc),
         "unmeasured": []}
#: Two samples of one project thread, an hour apart in the first week and a day apart in the second.
SAMPLES = [{"at": "2026-10-21T10:00:00Z", "session_id": "s1", "cost_usd": 1.0, "created_at": "2026-10-21T10:00:00Z",
            "updated_at": "2026-10-21T10:00:00Z"},
           {"at": "2026-10-22T10:00:00Z", "session_id": "s1", "cost_usd": 4.0},
           {"at": "2026-10-28T10:00:00Z", "session_id": "s1", "cost_usd": 9.0}]
#: The refresh's explorer document at a time after the bar was judged (Dec 15), so its verdict row exists.
VERDICTS = {"skills": [{"verdict": "keep"}, {"verdict": "remove"}], "guidance": {"sections": []}}
#: A refresh that runs after the Dec 15 bar and after the first week had its fourteen days.
REFRESH = utc("2026-12-16T12:00:00Z")


class LockedWeekRefreshTests(unittest.TestCase):
    """skills-evals#1274 W4, section 5: the first refresh locks every past week at the figures the pages
    show that day, a second changes no locked row, and nothing computed later moves a locked week."""

    def setUp(self):
        self.t = Tree(self)
        add_routine_runs(self.t.tree)

    def refresh(self, now=REFRESH, explorer=None, sched=SCHED, write_file=False, samples=SAMPLES):
        """(dashboard week rows, summary rows, spend file) as the daily refresh builds them for the results
        tree at `now`; with `write_file` the file becomes the tree's `spend/weekly.json`, as an ingest does."""
        rows, _bare = dash.eval_rows(str(self.t.tree), "https://example.com/r/")
        plan = [r for r in rows if r["run_id"] != dash.PLACEHOLDER_ID]
        raw: dict = {}
        weeks, summary = dash.cost_benefit(str(self.t.tree), plan, [], samples, [], [], explorer or dict(VERDICTS),
                                           now, raw=raw, sched=sched)
        doc = dash.spend_file(raw, now, "Max 20x")
        if write_file:
            write(self.t.tree / "spend" / "weekly.json", doc)
        return weeks, summary, doc

    def without_locking(self, **kw):
        """The same refresh as it was before this change: no week is ever due."""
        original = dash.lock_due
        dash.lock_due = lambda *a: False
        try:
            return self.refresh(**kw)
        finally:
            dash.lock_due = original

    @staticmethod
    def unstamped(doc: dict) -> list[dict]:
        return [{k: v for k, v in w.items() if k != "locked_at"} for w in doc["weeks"]]

    def test_the_first_run_locks_the_past_weeks_and_changes_no_figure_on_any_page(self):
        weeks, summary, doc = self.refresh()
        before_weeks, before_summary, before = self.without_locking()
        # Every week row the pages read, the summary (the bar verdict and points per verdict among them),
        # and every figure of the spend file: the same, to the last digit.
        self.assertEqual(weeks, before_weeks)
        self.assertEqual(summary, before_summary)
        self.assertEqual(self.unstamped(doc), before["weeks"])
        self.assertEqual({k: v for k, v in doc.items() if k != "weeks"}, {k: v for k, v in before.items() if k != "weeks"})
        keys = {r["key"]: r for r in summary}
        self.assertIn("bar_verdict", keys)
        self.assertGreater(keys["points_per_verdict"]["value"], 0)
        # The fixture holds figures worth locking in each of the first weeks.
        self.assertEqual([w["eval_runs"] for w in doc["weeks"]][:3], [3, 2, 1])
        self.assertGreater(doc["weeks"][0]["run_points"], 0)
        self.assertGreater(doc["weeks"][0]["thread_spend_usd"], 0)
        self.assertEqual(doc["weeks"][0]["api_usd"], 3.5)
        # Without a block of fires, a week locks at fourteen days: the weeks up to the one that began
        # 2026-11-23 (it ended 2026-11-30 17:00, 15 days before) and none after.
        locked = {w["week"] for w in doc["weeks"] if "locked_at" in w}
        self.assertEqual(locked, {"2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23"})
        self.assertEqual({w["locked_at"] for w in doc["weeks"] if "locked_at" in w}, {"2026-12-16T12:00:00Z"})
        self.assertEqual({w["table"] for w in doc["weeks"]}, {spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z")})

    def test_a_degraded_refresh_locks_nothing_and_the_next_healthy_one_does(self):
        """No session cost samples, no fire ledger or no routine-results/ means the columns a lock would
        freeze are missing, so no new week is stamped; the same weeks lock at the next healthy refresh."""
        _w, _s, healthy = self.refresh()
        self.assertTrue([w for w in healthy["weeks"] if "locked_at" in w])
        for label, kw in (("no session costs", {"samples": []}), ("no fire ledger", {"sched": None})):
            with self.subTest(label):
                _w, _s, doc = self.refresh(**kw)
                self.assertEqual([w["week"] for w in doc["weeks"] if "locked_at" in w], [])
        with self.subTest("no routine-results"):
            bare = Tree(self)
            write(bare.tree / "explorer" / "latest.json", {"schema_version": 1})
            self.t = bare
            _w, _s, doc = self.refresh()
            self.assertEqual([w["week"] for w in doc["weeks"] if "locked_at" in w], [])
        # A week locked by an earlier healthy refresh stays locked through a degraded one.
        self.t = Tree(self)
        add_routine_runs(self.t.tree)
        _w, _s, first = self.refresh(write_file=True)
        _w, _s, degraded = self.refresh(samples=[], sched=None)
        locked = [w for w in first["weeks"] if "locked_at" in w]
        self.assertTrue(locked)
        for row in locked:
            self.assertIn(row, degraded["weeks"])

    def test_a_week_without_a_waiting_fire_locks_at_seven_days(self):
        now = utc("2026-12-16T12:00:00Z")  # the week of 11-30 ended 12-07 17:00, 8.8 days before
        block = {"window_days": 14, "since": None, "counted": 9, "without_results": 0, "rejected": 0, "sweeps": []}
        explorer = {**VERDICTS, "generated_at": "2026-12-15T12:00:00Z", "fires_without_results": block}
        _w, _s, doc = self.refresh(now=now, explorer=explorer)
        self.assertIn("locked_at", {w["week"]: w for w in doc["weeks"]}["2026-11-30"])
        self.assertNotIn("locked_at", {w["week"]: w for w in doc["weeks"]}["2026-12-07"])
        waiting = {**block, "without_results": 1, "sweeps": [{"start": "2026-12-03T10:00:00Z", "end": "2026-12-03T10:00:00Z",
                                                              "fires": 1}]}
        _w, _s, doc = self.refresh(now=now, explorer={**explorer, "fires_without_results": waiting})
        self.assertNotIn("locked_at", {w["week"]: w for w in doc["weeks"]}["2026-11-30"])
        self.assertIn("locked_at", {w["week"]: w for w in doc["weeks"]}["2026-11-23"], "fourteen days, regardless")

    def test_a_second_run_changes_no_locked_row_and_no_figure(self):
        weeks, summary, doc = self.refresh(write_file=True)
        weeks2, summary2, doc2 = self.refresh()
        self.assertEqual((weeks2, summary2), (weeks, summary))
        self.assertEqual(doc2, doc)
        # Later, with new weeks locked, the rows that were locked are the same bytes.
        later = REFRESH + timedelta(days=7)
        _w, _s, doc3 = self.refresh(now=later)
        was = {w["week"]: w for w in doc["weeks"] if "locked_at" in w}
        now = {w["week"]: w for w in doc3["weeks"]}
        self.assertTrue(set(was) < {k for k, w in now.items() if "locked_at" in w})
        for label, row in was.items():
            self.assertEqual(json.dumps(now[label], sort_keys=True), json.dumps(row, sort_keys=True), label)

    def test_nothing_computed_after_the_lock_moves_a_locked_week_and_open_weeks_still_follow(self):
        weeks, summary, doc = self.refresh(write_file=True)
        locked_rows = {w["week"]: w for w in doc["weeks"] if "locked_at" in w}
        # Late data and a new rate: a run ingested into the first week, another fire and a new scheduled rate,
        # and more thread spend.
        tokens = {"calls": 3, "models": MODELS, "cost_usd": 6.0}
        run(self.t.tree, "20261022T120000Z-999999", "delta", tokens)
        sched = {**SCHED, "usd_per_week": 40.0, "points_per_week": 7.0}
        samples = SAMPLES + [{"at": "2026-10-23T10:00:00Z", "session_id": "s2", "cost_usd": 50.0,
                              "created_at": "2026-10-22T10:00:00Z", "updated_at": "2026-10-23T10:00:00Z"}]
        weeks2, summary2, doc2 = self.refresh(sched=sched, samples=samples)
        now_rows = {w["week"]: w for w in doc2["weeks"]}
        for label, row in locked_rows.items():
            self.assertEqual(now_rows[label], row, label)
        # The dashboard's own week rows for them carry the locked figures too.
        by_week = {w["week"]: w for w in weeks2}
        first = locked_rows["2026-10-19"]
        self.assertEqual((by_week["2026-10-19"]["run_count"], by_week["2026-10-19"]["run_points_est"],
                          by_week["2026-10-19"]["api_usd"], by_week["2026-10-19"]["dev_usd"]),
                         (first["eval_runs"], dash.r2(first["run_points"]), first["api_usd"],
                          dash.r2(first["thread_spend_usd"])))
        self.assertEqual(by_week["2026-10-19"]["sched_points"], dash.r2(first["scheduled_points"]))
        # The totals add the locked weeks' own figures, so they follow what the file says.
        self.assertAlmostEqual(doc2["total"]["run_points"], sum(w["run_points"] for w in doc2["weeks"]))
        self.assertAlmostEqual(doc2["total"]["thread_spend_usd"], sum(w["thread_spend_usd"] for w in doc2["weeks"]))
        # An open week still follows the data: the current one has the new scheduled rate.
        current = now_rows["2026-12-14"]
        self.assertNotEqual(current["scheduled_points"], {w["week"]: w for w in doc["weeks"]}["2026-12-14"]["scheduled_points"])
        self.assertNotIn("locked_at", current)

    def test_the_explorer_takes_a_locked_weeks_eval_columns_from_its_row(self):
        _w, _s, doc = self.refresh(write_file=True)
        row = {w["week"]: w for w in doc["weeks"]}["2026-10-19"]
        run(self.t.tree, "20261022T120000Z-999999", "delta", {"calls": 3, "models": MODELS, "cost_usd": 6.0})
        fresh, _rate = spend_weeks.eval_weeks(self.t.tree, REFRESH, *spend_weeks.budget_rates())
        self.assertEqual(fresh["2026-10-19"], {k: row[k] for k in EVAL_COLUMNS})
        # An open week is computed from the runs, which now include the late one.
        self.assertEqual(fresh["2026-12-14"], {"eval_runs": 0, "run_points": 0, "run_usd": 0, "api_usd": 0})
        # The same weeks with the lock stamp removed recompute and show the late run.
        stripped = json.loads(json.dumps(doc))
        for w in stripped["weeks"]:
            w.pop("locked_at", None)
        write(self.t.tree / "spend" / "weekly.json", stripped)
        open_weeks, _ = spend_weeks.eval_weeks(self.t.tree, REFRESH, *spend_weeks.budget_rates())
        self.assertEqual(open_weeks["2026-10-19"]["eval_runs"], row["eval_runs"] + 1)
        self.assertGreater(open_weeks["2026-10-19"]["run_points"], row["run_points"])
        # The public document's totals add the locked figures.
        write(self.t.tree / "spend" / "weekly.json", doc)
        spend = pub.build_spend(self.t.tree, True, REFRESH)
        by_week = {w["week"]: w for w in spend["weeks"]}
        self.assertEqual({k: by_week["2026-10-19"][k] for k in EVAL_COLUMNS}, {k: row[k] for k in EVAL_COLUMNS})
        self.assertNotIn("locked_at", by_week["2026-10-19"], "the stamp is not published")
        self.assertAlmostEqual(spend["total"]["run_points"], sum(w["run_points"] for w in spend["weeks"]))

    def test_a_locked_row_of_a_week_no_longer_among_the_weeks_is_carried(self):
        _w, _s, doc = self.refresh(write_file=True)
        extra = {"week": "2026-10-12", "table": "2026-11-20", "eval_runs": 1, "plan_meter_points": 0, "run_usd": 1,
                 "scheduled_usd": None, "api_usd": 0, "run_points": 1, "scheduled_points": None, "thread_spend_usd": 0,
                 "locked_at": "2026-11-01T00:00:00Z"}
        write(self.t.tree / "spend" / "weekly.json", {**doc, "weeks": [extra, *doc["weeks"]]})
        _w, _s, again = self.refresh()
        self.assertEqual(again["weeks"][0], extra)
        self.assertEqual([w["week"] for w in again["weeks"]], sorted(w["week"] for w in again["weeks"]))


if __name__ == "__main__":
    unittest.main()
