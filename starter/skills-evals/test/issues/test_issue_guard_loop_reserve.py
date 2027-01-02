"""The allowance guard reserves the loop's own automatic jobs out of the cap
(the owner, 2026-11-15): the producer (dashboard/build.py `loop_jobs`), the schema
and ingest gate, and the guard's reduced cap and refusals. The planner's use
of the reduced cap is tested in test_issue_batch_fit_budget.py. Invented data
only; `now` is passed in everywhere."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "harness"))
import allowance_guard as guard  # noqa: E402
import budget  # noqa: E402
import explorer_public  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
from ultra_plan import hold_ultra_plan  # noqa: E402

spec = importlib.util.spec_from_file_location("dashboard_build_reserve", ROOT / "dashboard" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

NOW = datetime(2026, 11, 16, 12, 0, 0, tzinfo=timezone.utc)
LIMITS = {"weekly_cap": 0.25, "per_run_cap": 0.01, "per_run_overrun": 0.005,
          "stop_when_account_above": 0.80, "legacy_usd_per_point": 12.35}
SCHEMA = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))


def iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


def spend_doc(points=2.1, as_of=NOW - timedelta(hours=2), **extra) -> dict:
    doc = {"schema": 1, "generated_at": iso(NOW), "weeks": [],
           "loop_jobs": {"as_of": iso(as_of), "points_per_week": points, "usd_per_week": 14.0}}
    doc.update(extra)
    return doc


class ProducerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.inputs, self.config = self.tmp / "inputs", self.tmp / "config"
        write_json(self.inputs / "triggers.json",
                   {"t1": {"enabled": True, "cron_expression": "0 9 * * *"}})
        write_json(self.config / "routines.json",
                   [{"name": "Dashboard refresh", "source": {"kind": "trigger", "id": "t1"}}])
        self.workflows = self.tmp / "workflows"
        self.workflows.mkdir()
        self.ledger = self.tmp / "routine-fires.jsonl"
        row = {"trigger_id": "t1", "name": "Dashboard refresh", "fired_at": "2026-11-15T09:00:00Z",
               "finished_at": "2026-11-15T09:30:00Z", "status": "success",
               "session_id": "cse_a", "total_cost_usd": 2.0, "last_served_model": "model-a"}
        self.ledger.write_text(json.dumps(row) + "\n", encoding="utf-8")

    def test_loop_jobs_is_the_measured_meter_use_in_points(self):
        hold_ultra_plan(self)
        got = build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, str(self.ledger))
        # One daily fire at $2 is $14 a week; at $12.35 a point that is 14 / 12.35 points.
        self.assertEqual(got["as_of"], iso(NOW))
        self.assertAlmostEqual(got["usd_per_week"], 14.0)
        self.assertAlmostEqual(got["points_per_week"], 14.0 / 12.35)

    def test_loop_jobs_points_scale_to_the_accounts_plan(self):
        # On Max 5x (scale 2) the same fires are twice the points of the account's own week, so the guard's
        # loop reserve, a fraction of that week, is not understated.
        from unittest import mock
        with mock.patch.object(build, "budget_allowance_scale", return_value=2):
            got = build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, str(self.ledger))
        self.assertAlmostEqual(got["points_per_week"], 2 * 14.0 / 12.35)

    def test_big_parts_names_each_part_over_the_line_and_no_figure(self):
        hold_ultra_plan(self)
        # t1 is 14 / 12.35 points a week (just over 1) and t2 half that, in another part; t3 has no fire yet and is
        # priced like the dearest one, so its part passes the line too.
        write_json(self.inputs / "triggers.json",
                   {"t1": {"enabled": True, "cron_expression": "0 9 * * *"},
                    "t2": {"enabled": True, "cron_expression": "0 9 * * *", "name": "Changelog watcher"}})
        row = json.loads(self.ledger.read_text(encoding="utf-8"))
        half = {**row, "trigger_id": "t2", "name": "Changelog watcher", "session_id": "cse_b", "total_cost_usd": 1.0}
        self.ledger.write_text(json.dumps(row) + "\n" + json.dumps(half) + "\n", encoding="utf-8")

        def parts(weeks: tuple = ()) -> list:
            return build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, str(self.ledger),
                                   weeks=weeks)["big_parts"]
        self.assertEqual(parts(), ["dashboard_and_explorer"])
        # Evals count by their runs' points in the newest two weeks (the first week on record, Oct 19, read 20.4).
        big, small = {"week": "2026-10-19", "run_points": 20.4}, {"week": "2026-10-26", "run_points": None}
        self.assertEqual(parts((big, small)), ["dashboard_and_explorer", "evals"])
        self.assertEqual(parts((big, small, small)), ["dashboard_and_explorer"])
        triggers = json.loads((self.inputs / "triggers.json").read_text(encoding="utf-8"))
        write_json(self.inputs / "triggers.json",
                   {**triggers, "t3": {"enabled": True, "cron_expression": "0 9 * * *", "name": "Memory curation"}})
        self.assertEqual(parts(), ["centralizing_targets_and_memories", "dashboard_and_explorer"])

    def test_every_answered_part_is_a_category_with_a_date_and_a_link(self):
        import yaml
        cfg = yaml.safe_load((ROOT / "evals" / "automatic-spend.yml").read_text(encoding="utf-8"))
        for row in cfg["simplest_version"]["asked"]:
            self.assertEqual(set(row), {"part", "date", "answer"})
            self.assertIn(row["part"], {c["id"] for c in cfg["categories"]})
            self.assertRegex(str(row["date"]), r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(row["answer"].startswith("https://"))

    def test_without_a_ledger_there_is_no_block(self):
        self.assertIsNone(build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, None))
        self.assertIsNone(build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW,
                                          str(self.tmp / "missing.jsonl")))

    def test_without_the_workflows_there_is_no_block(self):
        # A job fired by a workflow would have no rate and read as $0: omit, never undercount.
        self.assertIsNone(build.loop_jobs(self.inputs, self.config, None, NOW, str(self.ledger)))

    def test_a_model_change_prices_the_job_at_its_dearest_fire(self):
        # The task now runs model-b with no fire on it yet: price it at the $2 model-a fire, not $0.
        write_json(self.inputs / "triggers.json",
                   {"t1": {"enabled": True, "cron_expression": "0 9 * * *", "model": "model-b",
                           "updated_at": "2026-11-15T10:00:00Z"}})
        got = build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, str(self.ledger))
        self.assertAlmostEqual(got["usd_per_week"], 14.0)

    def test_a_never_costed_task_is_priced_at_the_dearest_loop_fire(self):
        # t2 (in the loop, daily) has no fire yet: $2 a fire like t1, so $28 a week in all.
        write_json(self.inputs / "triggers.json",
                   {"t1": {"enabled": True, "cron_expression": "0 9 * * *"},
                    "t2": {"enabled": True, "cron_expression": "0 10 * * *", "name": "Eval scope review"}})
        got = build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, str(self.ledger))
        self.assertAlmostEqual(got["usd_per_week"], 28.0)

    def test_an_unreadable_rate_omits_the_block(self):
        # A task fired by a workflow that was not scanned has no rate: omit, never undercount.
        write_json(self.inputs / "triggers.json",
                   {"t1": {"enabled": True, "cron_expression": "0 9 * * *"},
                    "t2": {"enabled": True, "name": "Loop worker", "last_run": "2026-11-15T00:00:00Z"}})
        self.assertIsNone(build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW,
                                          str(self.ledger)))

    def test_the_block_passes_the_schema_and_the_ingest_gate(self):
        import jsonschema
        doc = spend_doc()
        doc["loop_jobs"] = build.loop_jobs(self.inputs, self.config, str(self.workflows), NOW, str(self.ledger))
        jsonschema.validate(doc, SCHEMA["$defs"]["spend_file"],
                            cls=jsonschema.validators.validator_for(SCHEMA))
        ingest.check_spend(doc, json.dumps(doc), "built")


class SchemaAndIngestTests(unittest.TestCase):
    def validator(self):
        import jsonschema
        return jsonschema.validators.validator_for(SCHEMA)(SCHEMA["$defs"]["spend_file"])

    def test_schema_accepts_the_block_and_the_file_without_it(self):
        v = self.validator()
        self.assertEqual(list(v.iter_errors(spend_doc())), [])
        doc = spend_doc()
        del doc["loop_jobs"]
        self.assertEqual(list(v.iter_errors(doc)), [])

    def test_schema_refuses_a_bad_block(self):
        v = self.validator()
        for bad in ({"as_of": "yesterday", "points_per_week": 1, "usd_per_week": 1},
                    {"as_of": iso(NOW), "points_per_week": -1, "usd_per_week": 1},
                    {"as_of": iso(NOW), "points_per_week": 1},
                    {"as_of": iso(NOW), "points_per_week": 1, "usd_per_week": 1, "task": "x"},
                    {"as_of": iso(NOW), "points_per_week": 1, "usd_per_week": 1, "big_parts": ["Task name"]},
                    {"as_of": iso(NOW), "points_per_week": 1, "usd_per_week": 1, "big_parts": "evals"}):
            self.assertTrue(list(v.iter_errors(spend_doc(loop_jobs=bad))), bad)

    def test_ingest_accepts_the_block_and_refuses_another_key_in_it(self):
        doc = spend_doc()
        ingest.check_spend(doc, json.dumps(doc), "ok")
        doc["loop_jobs"]["extra"] = 1
        with self.assertRaises(ingest.Rejected):
            ingest.check_spend(doc, json.dumps(doc), "bad")

    def test_the_public_export_never_copies_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = spend_doc(weeks=[{"week": "2026-11-09", "eval_runs": 1}])
            write_json(Path(tmp) / "spend" / "weekly.json", doc)
            got = explorer_public.build_spend(Path(tmp), True)
        self.assertIsNotNone(got)
        self.assertNotIn("loop_jobs", json.dumps(got))


@pytest.mark.real_loop_reserve
class GuardReserveTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tree = Path(self._tmp.name)

    def state(self, **limits):
        return guard.account(self.tree, {**LIMITS, **limits}, NOW, (0, 0), since=NOW - guard.WINDOW)

    def put(self, doc):
        write_json(self.tree / "spend" / "weekly.json", doc)

    def test_the_cap_is_the_configured_cap_less_the_reserve(self):
        self.put(spend_doc(points=2.1))
        st = self.state()
        self.assertAlmostEqual(st["cap"], 0.25 - 0.021)
        self.assertEqual(st["cap_configured"], 0.25)
        self.assertAlmostEqual(st["loop_reserve"], 0.021)
        self.assertIn("25.0 configured less 2.1 reserved", guard.describe(st))
        self.assertIn("cap 22.9", guard.describe(st))

    def test_a_reserve_above_the_cap_floors_it_at_zero(self):
        self.put(spend_doc(points=40))
        self.assertEqual(self.state()["cap"], 0.0)

    def test_the_improve_share_follows_the_reduced_cap(self):
        self.put(spend_doc(points=5))
        st = self.state()
        st["improve_charge"] = 0.01
        allowed, _, _ = guard.improve_numbers(st, "improve")
        self.assertEqual(allowed, 4)  # floor(0.20 * 0.20 / 0.01), not 5 of the full cap

    def assertRefused(self, *words):
        with self.assertRaises(guard.GuardError) as caught:
            self.state()
        text = str(caught.exception)
        for word in ("spend/weekly.json", "dashboard/README.md", *words):
            self.assertIn(word, text)

    def test_a_missing_file_refuses_and_says_how_to_fix_it(self):
        self.assertRefused("missing")

    def test_a_file_without_the_block_refuses(self):
        doc = spend_doc()
        del doc["loop_jobs"]
        self.put(doc)
        self.assertRefused("no loop_jobs")

    def test_a_stale_block_refuses(self):
        self.put(spend_doc(as_of=NOW - timedelta(days=3, seconds=1)))
        self.assertRefused("stale")
        self.put(spend_doc(as_of=NOW - timedelta(days=3)))
        self.assertAlmostEqual(self.state()["loop_reserve"], 0.021)

    def test_an_unreadable_or_malformed_block_refuses(self):
        (self.tree / "spend").mkdir()
        (self.tree / "spend" / "weekly.json").write_text("{", encoding="utf-8")
        self.assertRefused("not readable")
        for points in (-1, "2", None, True):
            self.put(spend_doc(points=points))
            self.assertRefused("points_per_week")

    def test_the_estimate_stands_in_only_while_nothing_was_ever_measured(self):
        unmeasured = spend_doc()
        del unmeasured["loop_jobs"]
        for doc in (None, unmeasured):
            if doc is not None:
                self.put(doc)
            st = self.state(loop_jobs_estimate=0.067)
            self.assertAlmostEqual(st["loop_reserve"], 0.067)
            self.assertAlmostEqual(st["cap"], 0.25 - 0.067)
            self.assertIn("6.7 reserved for the loop's automatic jobs, the budget's estimate",
                          guard.describe(st))

    def test_a_measured_figure_replaces_the_estimate(self):
        self.put(spend_doc(points=2.1))
        st = self.state(loop_jobs_estimate=0.067)
        self.assertAlmostEqual(st["loop_reserve"], 0.021)
        self.assertEqual(st["loop_reserve_note"], "")
        self.assertNotIn("estimate", guard.describe(st))

    def test_a_stale_figure_reserves_the_larger_of_it_and_the_estimate(self):
        # A weekly refresh: evals go on between two refreshes, and never with
        # less set aside than an account that runs no refresh.
        for age in (timedelta(days=3, seconds=1), timedelta(days=90)):
            for points, want in ((2.1, 0.053), (8.4, 0.084)):
                self.put(spend_doc(points=points, as_of=NOW - age))
                st = self.state(loop_jobs_estimate=0.053)
                self.assertAlmostEqual(st["loop_reserve"], want)
                self.assertAlmostEqual(st["cap"], 0.25 - want)
                self.assertIn("the larger of the budget's estimate and a figure measured over 3 days ago",
                              guard.describe(st))

    def test_the_estimate_never_covers_a_broken_figure(self):
        ahead = spend_doc(as_of=NOW + timedelta(hours=2))
        for doc in (ahead, spend_doc(points=-1), spend_doc(loop_jobs=None), []):
            self.put(doc)
            with self.assertRaises(guard.GuardError):
                self.state(loop_jobs_estimate=0.067)
        (self.tree / "spend" / "weekly.json").write_text("{", encoding="utf-8")
        with self.assertRaises(guard.GuardError):
            self.state(loop_jobs_estimate=0.067)

    def test_the_budget_reads_the_estimate_as_a_fraction(self):
        text = ("weekly_cap: 0.25\nper_run_cap: 0.01\nper_run_overrun: 0.0005\n"
                "stop_when_account_above: 0.8\nclaude_plan: ultra")
        self.assertNotIn(budget.LOOP_JOBS_ESTIMATE, budget.parse_budget(text))
        line = f"\n{budget.LOOP_JOBS_ESTIMATE}: "
        self.assertEqual(budget.parse_budget(text + line + "0.067\n")[budget.LOOP_JOBS_ESTIMATE], 0.067)
        for bad in ("0", "-0.1", "6.7", "true", "'0.067'"):
            with self.assertRaises(budget.BudgetError):
                budget.parse_budget(text + line + bad + "\n")



class WorkflowsCheckOutTheReserve(unittest.TestCase):
    """Every workflow whose steps reach allowance_guard.account() must check
    out spend/ with this repo's persistent/eval-results, or the guard reads
    no reserve and refuses every fire (review of #1063)."""

    # routine-fixture-supply.yml's checkout feeds only `promote`, which never
    # calls the guard; `pick` runs in routine-eval-fire.yml's scaffold mode.
    GUARDED = ("routine-eval-fire.yml", "routine-draft-skill.yml", "routine-eval-weekly.yml")

    def test_own_results_checkouts_include_spend(self):
        import yaml
        root = Path(__file__).resolve().parents[2] / ".github" / "workflows"
        for name in self.GUARDED:
            doc = yaml.safe_load((root / name).read_text(encoding="utf-8"))
            seen = 0
            for job in doc["jobs"].values():
                for step in job.get("steps", []):
                    w = step.get("with") or {}
                    if w.get("ref") != "persistent/eval-results" or w.get("repository"):
                        continue
                    seen += 1
                    sparse = w.get("sparse-checkout")
                    if sparse:
                        self.assertIn("spend", str(sparse).split(), f"{name}: {step.get('name')}")
            self.assertGreater(seen, 0, name)


if __name__ == "__main__":
    unittest.main()
