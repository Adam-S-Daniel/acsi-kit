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
from datetime import datetime, timezone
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
            self.assertEqual(w["table"], spend_weeks.points_table())
            del w["table"]
        write(self.t.tree / "spend" / "weekly.json", legacy)
        self.assertEqual(self.spend(), with_table)
        self.assertEqual({w["table"] for w in with_table["weeks"]}, {spend_weeks.points_table()})
        # Without a clock the file's rows pass through, and a legacy row is named the same way.
        self.assertEqual(self.spend(now=None), pub.build_spend(self.t.tree, True))
        self.assertEqual({w["table"] for w in self.spend(now=None)["weeks"]}, {spend_weeks.points_table()})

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
        self.assertEqual(current["table"], spend_weeks.points_table())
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
                                                               dash.legacy_usd_per_point())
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


if __name__ == "__main__":
    unittest.main()
