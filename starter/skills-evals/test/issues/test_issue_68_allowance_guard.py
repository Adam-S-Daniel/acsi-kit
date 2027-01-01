#!/usr/bin/env python3
"""Issue #68: the weekly allowance guard.

The owner's standing decision (2026-10-10,
https://github.com/Adam-S-Daniel/skills-evals/issues/68#issuecomment-6097945979):
all automated evals stay within a share of the weekly subscription allowance
(30% then; 25% since 2026-11-02).
Three layers enforce it, all reading `evals/budget.yml`:

  * the budget file itself: exactly four keys, each above 0 and at most 1,
    `per_run_cap` no larger than `weekly_cap` (harness/budget.py);
  * the in-run stop: harness/run_eval.py starts no trial and no judge call
    once the weekly meter has moved `per_run_cap` since the run's first
    reading, or reads `stop_when_account_above`; a run with no reading, or an
    API-billed one, is never stopped; the stop is recorded as
    `usage.budget_stop`, which the ingester accepts and checks;
  * the pre-fire check (scripts/allowance_guard.py): spent (ingested runs of
    the last seven days, each its measured delta plus the overrun, or the full
    reservation when unmeasured, counted once per run_eval invocation) plus
    pending (successful fires without results: reserved in full under PENDING_FULL_HOLD
    old, the overrun alone after that) plus
    this run's reservation must stay within the cap; an API error refuses;
    routine-eval-fire.yml runs it before the fire in every mode, and the
    weekly planner plans only the fires that fit, skipping its dispatch job
    when none does.

Hermetic: the CLI is test/fake-claude, the one GitHub API call is replaced by
a stand-in, and `now` is passed in. Workflows are parsed with PyYAML.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

TEST_DIR = Path(__file__).resolve().parent.parent
ROOT = TEST_DIR.parent
HARNESS_DIR = ROOT / "harness"
FAKE_CLAUDE = TEST_DIR / "fake-claude"
WORKFLOWS = ROOT / ".github" / "workflows"
sys.path.insert(0, str(HARNESS_DIR))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(TEST_DIR))

import allowance_guard as guard  # noqa: E402
from lockfile_pins import lock_problem  # noqa: E402
import allowance_points  # noqa: E402
import budget  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
import run_eval  # noqa: E402
from arm_test_env import install_arm_test_environment  # noqa: E402
from one_table import hold_one_table  # noqa: E402

REGISTRY_URL = "https://github.com/example-adopter/acsi-agentskills"
LIMITS = {"weekly_cap": 0.30, "per_run_cap": 0.03, "per_run_overrun": 0.005,
          "stop_when_account_above": 0.80}
RESERVE = 0.035
NOW = datetime(2026, 10, 20, 15, 30, 0, tzinfo=timezone.utc)
#: The hold window in hours, read from the guard so the tests follow it.
HOLD_H = guard.PENDING_FULL_HOLD.total_seconds() / 3600
#: The hold window's `created` bound for NOW, as the runs API query carries it.
HOLD_QUERY = "%3E%3D" + (NOW - guard.PENDING_FULL_HOLD).strftime("%Y-%m-%dT%H%%3A%M%%3A%SZ")
VALID_BUDGET = ("weekly_cap: 0.30\nper_run_cap: 0.03\nper_run_overrun: 0.005\n"
                "stop_when_account_above: 0.80\nclaude_plan: ultra\n")


def meter(week: float, resets: int = 1791824400) -> dict:
    """One `rate_limit_info` as CLI 2.1.296 printed it (test_issue_370)."""
    return {"status": "allowed", "resetsAt": 1791660000,
            "rateLimitType": "five_hour", "overageStatus": "rejected",
            "isUsingOverage": False,
            "unifiedWindows": {
                "five_hour": {"utilization": 0.01, "resetsAt": 1791660000},
                "seven_day": {"utilization": week, "resetsAt": resets}}}


def flags(**given):
    import argparse
    return argparse.Namespace(**{"run_billing": "subscription", "run_runner": None,
                                 "run_location": None, "run_id": None,
                                 "asserted_quiet": None, **given})


@install_arm_test_environment
def setUpModule() -> None:
    pass


def tearDownModule() -> None:
    unittest.doModuleCleanups()


# ---------------------------------------------------------------------------
# evals/budget.yml

class BudgetFileTests(unittest.TestCase):

    def test_the_committed_budget_is_the_standing_cap(self):
        # C6: the kit ships the standing weekly cap and account stop, the
        # values LIMITS uses; the per-run values are the source's measurements.
        loaded = budget.load_budget()
        self.assertEqual(loaded["weekly_cap"], LIMITS["weekly_cap"])
        self.assertEqual(loaded["stop_when_account_above"],
                         LIMITS["stop_when_account_above"])
        self.assertEqual(budget.DEFAULT_BUDGET, ROOT / "evals" / "budget.yml")
        self.assertAlmostEqual(budget.run_reservation(LIMITS), RESERVE, places=12)

    def test_the_committed_file_explains_its_unit(self):
        text = (ROOT / "evals" / "budget.yml").read_text(encoding="utf-8")
        self.assertIn("points = percent of the weekly allowance", text)

    def test_bad_budgets_are_refused_without_echoing_a_value(self):
        cases = {
            "unknown key": VALID_BUDGET + "extra_cap: 0.1\n",
            "missing key": "weekly_cap: 0.3\nper_run_cap: 0.03\nper_run_overrun: 0.005\n",
            "duplicate key": VALID_BUDGET + "weekly_cap: 0.31\n",
            "zero": VALID_BUDGET.replace("per_run_overrun: 0.005", "per_run_overrun: 0"),
            "negative": VALID_BUDGET.replace("0.03\n", "-0.0377\n"),
            "above one": VALID_BUDGET.replace("0.80", "1.0377"),
            "bool": VALID_BUDGET.replace("0.80", "true"),
            "string": VALID_BUDGET.replace("0.80", "'0.8'"),
            "nan": VALID_BUDGET.replace("0.80", ".nan"),
            "infinite": VALID_BUDGET.replace("0.80", ".inf"),
            "per run above weekly": VALID_BUDGET.replace("per_run_cap: 0.03",
                                                         "per_run_cap: 0.3377"),
            "not a mapping": "- 0.3\n",
            "not yaml": "weekly_cap: [0.3\n",
            "empty": "",
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(budget.BudgetError) as caught:
                    budget.parse_budget(text)
                self.assertNotIn("377", str(caught.exception))

    def test_one_and_integers_are_numbers_in_range(self):
        loaded = budget.parse_budget("weekly_cap: 1\nper_run_cap: 1\n"
                                     "per_run_overrun: 0.5\nstop_when_account_above: 1\nclaude_plan: ultra\n")
        self.assertEqual(loaded["weekly_cap"], 1.0)

    def test_a_missing_file_is_a_budget_error(self):
        with self.assertRaises(budget.BudgetError):
            budget.load_budget(ROOT / "evals" / "no-such-budget.yml")


# ---------------------------------------------------------------------------
# The in-run stop

class StopReadingTests(unittest.TestCase):

    def test_the_per_run_cap_stops_at_the_cap_not_a_float_below_it(self):
        # 0.73 - 0.70 is 0.0299999... in floats; rounded as _meter_delta
        # rounds a delta, it is the cap.
        self.assertEqual(
            run_eval.budget_stop_reading([(0.70, 1), (0.73, 1)], LIMITS),
            {"reason": "per_run_cap", "utilization": 0.73, "moved": 0.03,
             "limit": 0.03})

    def test_below_both_limits_nothing_stops(self):
        self.assertIsNone(run_eval.budget_stop_reading([(0.70, 1), (0.72, 1)], LIMITS))
        self.assertIsNone(run_eval.budget_stop_reading([(0.79, 1)], LIMITS))
        self.assertIsNone(run_eval.budget_stop_reading([], LIMITS))

    def test_the_account_limit_stops_and_wins_over_the_run_cap(self):
        self.assertEqual(
            run_eval.budget_stop_reading([(0.70, 1), (0.80, 1)], LIMITS),
            {"reason": "account_above", "utilization": 0.80, "moved": 0.1,
             "limit": 0.80})

    def test_after_a_window_reset_the_new_reading_is_all_moved(self):
        self.assertEqual(
            run_eval.budget_stop_reading([(0.70, 1), (0.04, 2)], LIMITS),
            {"reason": "per_run_cap", "utilization": 0.04, "moved": 0.04,
             "limit": 0.03})
        self.assertIsNone(run_eval.budget_stop_reading([(0.70, 1), (0.02, 2)], LIMITS))


class OwnCostStopTests(unittest.TestCase):
    """per_run_cap charges the run's own estimated points (a fraction of the
    week), not the account meter (2026-11-03: a whole-point tick from the owner's
    own use stranded one run's second arm in six)."""

    COSTED = {**LIMITS, "per_run_cap": 0.01, "legacy_usd_per_point": 1.0}

    def test_a_meter_tick_mid_pair_does_not_stop_a_cheap_run(self):
        # The meter moves a whole point while the run itself spent 0.028
        # points: the second arm still runs.
        self.assertIsNone(run_eval.budget_stop_reading(
            [(0.28, 1), (0.29, 1)], self.COSTED, own=0.00028))

    def test_the_run_stops_once_its_own_cost_reaches_the_cap(self):
        self.assertEqual(
            run_eval.budget_stop_reading([(0.28, 1), (0.28, 1)], self.COSTED,
                                         own=0.0107),
            {"reason": "per_run_cap", "utilization": 0.28, "moved": 0.0107,
             "limit": 0.01})
        self.assertIsNone(run_eval.budget_stop_reading(
            [(0.28, 1)], self.COSTED, own=0.0098))

    def test_an_unknown_cost_falls_back_to_the_meter(self):
        tick = [(0.28, 1), (0.29, 1)]
        self.assertEqual(
            run_eval.budget_stop_reading(tick, self.COSTED, own=None)["reason"],
            "per_run_cap")

    def test_the_account_limit_still_reads_the_meter(self):
        self.assertEqual(
            run_eval.budget_stop_reading([(0.79, 1), (0.80, 1)], self.COSTED,
                                         own=0.0001)["reason"],
            "account_above")

    def test_telemetry_sums_the_run_s_recorded_and_queued_call_costs(self):
        hold_one_table(self)
        # A role with no token counts is priced from its dollars at the
        # legacy rate ($1 a point here): $0.10 + $0.03 is 0.13 points.
        run_eval._TELEMETRY.begin(flags())
        self.addCleanup(run_eval._TELEMETRY.begin)
        run_eval._TELEMETRY.budget = dict(self.COSTED)
        run_eval._TELEMETRY.role_blocks = [
            {"agent": {"calls": 1, "models": None, "cost_usd": 0.10}}]
        now = datetime(2026, 10, 12, 17, 0, tzinfo=timezone.utc)
        run_eval._TELEMETRY.record("judge", [{
            "started": now, "ended": now, "outcome": "ok",
            "events": [{"at": None, "info": meter(week)} for week in (0.28, 0.29)]}],
            [{"total_cost_usd": 0.03}])
        self.assertIsNone(run_eval._TELEMETRY.budget_stop())
        run_eval._TELEMETRY.role_blocks = [
            {"agent": {"calls": 1, "models": None, "cost_usd": 1.50}}]
        self.assertEqual(run_eval._TELEMETRY.budget_stop()["reason"], "per_run_cap")


class TelemetryStopTests(unittest.TestCase):

    def setUp(self):
        self.addCleanup(run_eval._TELEMETRY.begin)

    def begin(self, **given):
        run_eval._TELEMETRY.begin(flags(**given))
        run_eval._TELEMETRY.budget = dict(LIMITS)

    def queue(self, *weeks):
        now = datetime(2026, 10, 12, 17, 0, tzinfo=timezone.utc)
        run_eval._TELEMETRY.record("agent", [{
            "started": now, "ended": now, "outcome": "ok",
            "events": [{"at": None, "info": meter(week)} for week in weeks]}])

    def test_no_reading_no_stop(self):
        self.begin()
        self.assertIsNone(run_eval._TELEMETRY.budget_stop())

    def test_readings_still_queued_for_a_summary_count_and_the_stop_sticks(self):
        self.begin()
        self.queue(0.70)
        self.assertIsNone(run_eval._TELEMETRY.budget_stop())
        self.queue(0.74)
        stop = run_eval._TELEMETRY.budget_stop()
        self.assertEqual(stop["reason"], "per_run_cap")
        # A later, lower reading does not undo it.
        run_eval._TELEMETRY.pending = []
        self.assertIs(run_eval._TELEMETRY.budget_stop(), stop)

    def test_an_unreadable_or_windowless_reading_is_ignored(self):
        self.begin()
        now = datetime(2026, 10, 12, 17, 0, tzinfo=timezone.utc)
        run_eval._TELEMETRY.record("agent", [{
            "started": now, "ended": now, "outcome": "ok",
            "events": [{"at": None, "info": None},
                       {"at": None, "info": {"unifiedWindows": {"five_hour": {}}}},
                       {"at": None, "info": {"unifiedWindows": {
                           "seven_day": {"utilization": True}}}}]}])
        self.assertIsNone(run_eval._TELEMETRY.budget_stop())

    def test_an_api_billed_run_is_never_stopped(self):
        self.begin(run_billing="api")
        self.queue(0.95)
        self.assertIsNone(run_eval._TELEMETRY.budget_stop())

    def test_no_budget_set_stops_nothing(self):
        run_eval._TELEMETRY.begin(flags())
        self.queue(0.95)
        self.assertIsNone(run_eval._TELEMETRY.budget_stop())

    def test_a_stopped_guidance_arm_is_not_started(self):
        self.begin()
        self.queue(0.95)
        run_eval._TELEMETRY.budget_stop()
        with self.assertRaises(run_eval.BudgetStopped) as caught:
            run_eval._run_guidance_arm({"name": "treatment", "mode": "section"},
                                       {}, Path("/nonexistent"), {}, flags(), "T")
        self.assertIn("account_above", str(caught.exception))
        self.assertNotIn("0.95", str(caught.exception))


class EndToEndStopTests(unittest.TestCase):
    """run_eval.py against test/fake-claude, with the committed budget."""

    TS = "20261012T170000Z"
    SKILL = "budget-probe"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.log = self.tmp / "argv.log"
        self.batches = self.tmp / "meter.json"
        self.eval_dir = self.tmp / "evals" / self.SKILL
        (self.eval_dir / "seed").mkdir(parents=True)
        (self.eval_dir / "seed" / "README.md").write_text("x\n", encoding="utf-8")
        self.registry = self.tmp / "registry"
        skill_dir = self.registry / "plugins" / "b" / "skills" / self.SKILL
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {self.SKILL}\ndescription: stand-in.\n---\n", encoding="utf-8")
        self.results = self.tmp / "results"

    def fixture(self, batches=None) -> None:
        env = {"FAKE_CLAUDE_MODE": "agent_and_judge",
               "FAKE_CLAUDE_ARGV_LOG": str(self.log)}
        if batches is not None:
            self.batches.write_text(json.dumps(batches), encoding="utf-8")
            env["FAKE_CLAUDE_RATE_LIMIT_FILE"] = str(self.batches)
        (self.eval_dir / "fixture.yaml").write_text(yaml.safe_dump({
            "skill": self.SKILL, "registry": REGISTRY_URL, "prompt": "do it",
            "model": "claude-sonnet-5", "judge_rubric": "r",
            "judge": {"model": "fake-judge"}, "env": env,
            "objective_checks": [{"id": "seed-kept", "description": "d",
                                  "type": "files_unchanged",
                                  "paths": ["README.md"]}]}), encoding="utf-8")

    def run_eval(self, *args):
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_ACTIONS", "GITHUB_RUN_ID",
                            "CLAUDE_CODE_REMOTE_SESSION_ID")}
        home = self.tmp / "home"
        home.mkdir(exist_ok=True)
        env.update({"CLAUDE_BIN": str(FAKE_CLAUDE), "HOME": str(home),
                    "XDG_STATE_HOME": str(home / "state"),
                    "FAKE_CLAUDE_MODE": "agent_and_judge",
                    "FAKE_CLAUDE_ARGV_LOG": str(self.log)})
        return subprocess.run(
            [sys.executable, str(HARNESS_DIR / "run_eval.py"), str(self.eval_dir),
             "--arm", "both", "--registry", f"acsi-agentskills={self.registry}",
             "--results-dir", str(self.results), "--timeout", "30",
             "--timestamp", self.TS, *args],
            capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=300)

    def summaries(self) -> dict:
        return {path.relative_to(self.results).as_posix():
                json.loads(path.read_text(encoding="utf-8"))
                for path in sorted(self.results.rglob("summary.json"))}

    def calls(self) -> list[str]:
        if not self.log.exists():
            return []
        return ["judge" if "fake-judge" in argv else "agent"
                for argv in (json.loads(line)["argv"] for line in
                             self.log.read_text(encoding="utf-8").splitlines())
                if "--version" not in argv]

    def assert_ingests(self, found: dict) -> None:
        for rel, summary in found.items():
            with self.subTest(summary=rel):
                ingest.check_summary(summary, rel, ingest.parse_result_path(rel))

    def test_a_meter_tick_from_other_use_leaves_the_second_arm_running(self):
        # 2026-11-03: the account meter moved past the cap mid-pair while the
        # run's own calls cost cents. The cap charges the run's own estimated
        # points, so both arms and judges run.
        self.fixture(batches=[[meter(0.28)], [meter(0.30)], [meter(0.31)],
                              [meter(0.31)]])
        proc = self.run_eval("--judge", "always", "--run-billing", "subscription")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), ["agent", "judge", "agent", "judge"])
        for summary in self.summaries().values():
            self.assertNotIn("budget_stop", summary["usage"])

    def test_the_per_run_cap_stops_new_trials_and_judge_calls(self):
        # A call that cannot be priced (no tokens, no dollars, and no legacy
        # rate) makes the cap fall back to the meter's movement.
        meter_only = self.tmp / "budget.yml"
        meter_only.write_text(VALID_BUDGET, encoding="utf-8")
        self.fixture(batches=[[meter(0.70)], [meter(0.74)], [meter(0.74)],
                              [meter(0.74)]])
        proc = self.run_eval("--trials", "2", "--judge", "always",
                             "--run-billing", "subscription",
                             "--budget", str(meter_only))
        said = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 2, said)
        self.assertIn("Budget stop: per_run_cap", proc.stdout)
        # Trial 1's agent and judge; trial 2's agent, whose reading reached
        # the cap, so its judge and every later trial never started.
        self.assertEqual(self.calls(), ["agent", "judge", "agent"])
        found = self.summaries()
        self.assertEqual(len(found), 6, sorted(found))
        self.assert_ingests(found)
        stop = {"reason": "per_run_cap", "utilization": 0.74, "moved": 0.04,
                "limit": budget.load_budget(meter_only)["per_run_cap"]}
        for rel, summary in found.items():
            with self.subTest(summary=rel):
                self.assertEqual(summary["usage"]["budget_stop"], stop)
        base = f"{self.SKILL}/{self.TS}"
        self.assertIsNone(found[f"{base}/with_skill/trial-1/summary.json"]["error"])
        second = found[f"{base}/with_skill/trial-2/summary.json"]
        self.assertIsNone(second["error"])
        self.assertIn("judge call not started", second["judge"]["error"])
        self.assertEqual(second["usage"]["measured"]["judge"]["calls"], 0)
        for trial in (1, 2):
            skipped = found[f"{base}/without_skill/trial-{trial}/summary.json"]
            self.assertEqual(skipped["error"]["type"], run_eval.BUDGET_STOP_ERROR)
            self.assertEqual(skipped["usage"]["measured"]["agent"]["calls"], 0)
        report = (self.results / self.SKILL / self.TS / "report.md").read_text(
            encoding="utf-8")
        self.assertIn("Budget stop: per_run_cap", report)

    def test_the_account_limit_stops_the_next_trial_and_a_held_judge(self):
        # A full meter: over every stop the committed budget may hold.
        self.fixture(batches=[[meter(1.0)], [meter(1.0)]])
        proc = self.run_eval("--run-billing", "subscription")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), ["agent"])
        found = self.summaries()
        self.assert_ingests(found)
        for summary in found.values():
            self.assertEqual(summary["usage"]["budget_stop"]["reason"], "account_above")
        base = f"{self.SKILL}/{self.TS}"
        self.assertIn("judge call not started",
                      found[f"{base}/with_skill/summary.json"]["judge"]["error"])
        self.assertEqual(found[f"{base}/without_skill/summary.json"]["error"]["type"],
                         "budget_stop")

    def test_an_api_billed_run_is_not_stopped(self):
        self.fixture(batches=[[meter(0.95)], [meter(0.99)]])
        proc = self.run_eval("--judge", "always", "--run-billing", "api")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), ["agent", "judge", "agent", "judge"])
        for summary in self.summaries().values():
            self.assertNotIn("budget_stop", summary["usage"])

    def test_a_run_whose_cli_prints_no_reading_is_not_stopped(self):
        self.fixture()
        proc = self.run_eval("--judge", "always", "--run-billing", "subscription")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.calls(), ["agent", "judge", "agent", "judge"])
        for summary in self.summaries().values():
            self.assertNotIn("budget_stop", summary["usage"])

    def test_an_invalid_budget_is_a_configuration_error_before_any_call(self):
        self.fixture()
        bad = self.tmp / "budget.yml"
        bad.write_text(VALID_BUDGET + "surprise: 1\n", encoding="utf-8")
        proc = self.run_eval("--budget", str(bad))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("configuration error: budget has unknown keys", proc.stdout)
        self.assertEqual(self.calls(), [])


# ---------------------------------------------------------------------------
# The ingester accepts `usage.budget_stop` and checks it

class IngestBudgetStopTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(run_eval._TELEMETRY.begin)
        now = datetime(2026, 10, 12, 17, 0, tzinfo=timezone.utc)
        # The run block reads what the environment observes; a hosted
        # session's own id would otherwise land in it.
        quiet = {k: v for k, v in os.environ.items()
                 if k not in ("GITHUB_ACTIONS", "GITHUB_RUN_ID",
                              "CLAUDE_CODE_REMOTE_SESSION_ID")}
        with mock.patch.object(run_eval, "_now", return_value=now), \
             mock.patch.dict(os.environ, quiet, clear=True):
            run_eval._TELEMETRY.begin(flags(run_runner="routine", run_location="cloud",
                                            run_id="20261012T170500Z-ab12cd"))
            run_eval._TELEMETRY.budget = dict(LIMITS)
            for week in (0.70, 0.74):
                run_eval._TELEMETRY.record("agent", [{
                    "started": now, "ended": now, "outcome": "ok",
                    "events": [{"at": None, "info": meter(week)}]}])
            self.assertIsNotNone(run_eval._TELEMETRY.budget_stop())
            run_eval._write_summary(self.tmp, "s", "with_skill", "20261012T170000Z",
                                    None, None, None, None, None, extra={"n": 1},
                                    harness_version="2.1.296 (Claude Code)")
            run_eval._TELEMETRY.finish()
        self.rel = "s/20261012T170000Z/with_skill/summary.json"
        self.good = json.loads((self.tmp / self.rel).read_text(encoding="utf-8"))

    def check(self, summary):
        ingest.check_summary(summary, self.rel, ingest.parse_result_path(self.rel))

    def changed(self, **stop):
        summary = json.loads(json.dumps(self.good))
        summary["usage"]["budget_stop"].update(stop)
        return summary

    def test_the_harness_record_is_accepted(self):
        self.assertEqual(self.good["usage"]["budget_stop"],
                         {"reason": "per_run_cap", "utilization": 0.74,
                          "moved": 0.04, "limit": 0.03})
        self.check(self.good)

    def test_a_summary_without_one_still_ingests(self):
        summary = json.loads(json.dumps(self.good))
        del summary["usage"]["budget_stop"]
        self.check(summary)

    def test_records_the_harness_never_writes_are_rejected(self):
        bad = {
            "unknown reason": self.changed(reason="weekly_cap"),
            "extra key": self.changed(note="x"),
            "zero limit": self.changed(limit=0),
            "limit above one": self.changed(limit=1.5),
            "not reached": self.changed(moved=0.01),
            "account not reached": self.changed(reason="account_above", limit=0.8),
            "string number": self.changed(moved="0.04"),
            "bool": self.changed(utilization=True),
        }
        missing = json.loads(json.dumps(self.good))
        del missing["usage"]["budget_stop"]["limit"]
        bad["missing key"] = missing
        not_object = json.loads(json.dumps(self.good))
        not_object["usage"]["budget_stop"] = "stopped"
        bad["not an object"] = not_object
        api = json.loads(json.dumps(self.good))
        api["run"]["billing"] = "api"
        bad["api billed"] = api
        for name, summary in bad.items():
            with self.subTest(case=name):
                with self.assertRaises(ingest.Rejected):
                    self.check(summary)

    def test_the_ingesters_reasons_are_the_harness_reasons(self):
        found = {run_eval.budget_stop_reading(readings, LIMITS)["reason"]
                 for readings in ([(0.1, 1), (0.2, 1)], [(0.9, 1)])}
        # The optional 5-hour stop (#921) is the third reason.
        found.add(run_eval.budget_stop_reading(
            [(0.1, 1)], {**LIMITS, "stop_when_session_above": 0.9},
            session=0.95)["reason"])
        self.assertEqual(found, set(ingest.BUDGET_STOP_REASONS))
        self.assertEqual(set(run_eval.budget_stop_reading([(0.9, 1)], LIMITS)),
                         set(ingest.BUDGET_STOP_KEYS))


# ---------------------------------------------------------------------------
# The pre-fire check

def usage_block(delta=0.02, *, reset=False, started="2026-10-19T10:00:00Z"):
    window = {"from": 0.5, "to": 0.5 + (delta or 0),
              "delta": None if reset else delta, "window_reset": reset}
    return {"started_at": started, "meter_delta": None if delta is None else {
        "confounded": True, "scope": "account-wide", "windows": {"seven_day": window}},
        "measured": {"scope": "trial", "started_at": started}}


class GuardTests(unittest.TestCase):

    def setUp(self):
        # Pins the cap, stop and improve math, not the pace hold (PaceHoldTests).
        self.enterContext(mock.patch.object(guard, "ahead_of_pace", return_value=False))
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    def run_dir(self, stamp: str, suffix: str = "a1b2c3") -> Path:
        path = self.tree / "routine-results" / f"{stamp}-{suffix}"
        path.mkdir(parents=True)
        return path

    def summary(self, run_dir: Path, rel: str, usage) -> None:
        path = run_dir / rel / "summary.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {"arm": "with_skill"} if usage is None else {"arm": "x", "usage": usage}
        path.write_text(json.dumps(doc), encoding="utf-8")

    def spent(self, fires=(0, 0)) -> dict:
        # The matching rules, over a full seven days; WeekWindowTests covers
        # where the window starts.
        return guard.account(self.tree, LIMITS, NOW, fires, since=NOW - guard.WINDOW)

    def test_a_measured_run_is_its_delta_plus_the_overrun(self):
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill/trial-1", usage_block(0.02))
        self.assertAlmostEqual(self.spent()["spent"], 0.025, places=12)

    def test_an_unmeasured_run_is_charged_the_full_reservation(self):
        cases = {"null delta": usage_block(None),
                 "window reset": usage_block(0.02, reset=True),
                 "no usage (before #370)": None}
        for name, block in cases.items():
            with self.subTest(case=name):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                run = self.run_dir("20261019T100000Z")
                self.summary(run, "k/20261019T100000Z/with_skill", block)
                self.assertAlmostEqual(self.spent()["spent"], RESERVE, places=12)

    def test_an_unreadable_or_empty_run_is_charged_the_full_reservation(self):
        run = self.run_dir("20261019T100000Z")
        (run / "summary.json").write_text("{not json", encoding="utf-8")
        self.run_dir("20261019T110000Z", "d4e5f6")  # report only, no summary
        self.assertAlmostEqual(self.spent()["spent"], 2 * RESERVE, places=12)

    def test_a_falling_meter_is_charged_the_overrun_only(self):
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill", usage_block(-0.01))
        self.assertAlmostEqual(self.spent()["spent"], 0.005, places=12)

    def test_every_summary_of_one_invocation_is_counted_once(self):
        run = self.run_dir("20261019T100000Z")
        block = usage_block(0.02)
        for arm in ("with_skill", "without_skill"):
            for rel in (arm, f"{arm}/trial-1", f"{arm}/trial-2"):
                trial_block = json.loads(json.dumps(block))
                trial_block["measured"]["started_at"] = rel  # differs per summary
                self.summary(run, f"k/20261019T100000Z/{rel}", trial_block)
        state = self.spent()
        self.assertEqual(state["runs"], 1)
        self.assertAlmostEqual(state["spent"], 0.025, places=12)

    # A run is charged its own estimated points when its trial summaries have
    # token counts: the meter delta is the whole account's movement while the
    # run went (2026-11-04).
    TOKENS = {"input_tokens": 1_000_000, "output_tokens": 100_000,
              "cache_read_input_tokens": 500_000,
              "cache_creation_input_tokens": 200_000, "cost_usd": 1.0}

    def token_block(self, **counts):
        return {"calls": 1, "models": {"claude-sonnet-5-5": {**self.TOKENS, **counts}}}

    def priced_usage(self, role_blocks=None, delta=0.30):
        block = usage_block(delta)
        block["measured"]["agent"] = role_blocks or self.token_block()
        return block

    def points(self, block, rate=None):
        return allowance_points.estimate_blocks([{"agent": block}], rate)["points"]

    def spent_of(self, limits=None):
        return guard.account(self.tree, limits or LIMITS, NOW, (0, 0),
                             since=NOW - guard.WINDOW)

    def test_a_run_with_tokens_is_charged_their_points_not_the_meter_delta(self):
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill/trial-1",
                     self.priced_usage(delta=0.30))
        # Measured cost (the owner, 2026-11-25) plus the routine session, here at
        # its per_run_overrun fallback: the tree has no eval_routine block.
        expected = self.points(self.token_block()) / 100 + 0.005
        self.assertGreater(expected, 0.005)
        self.assertLess(expected, 0.30)
        self.assertAlmostEqual(self.spent_of()["spent"], expected, places=12)

    def test_an_arm_aggregate_s_measured_block_is_not_counted_again(self):
        run = self.run_dir("20261019T100000Z")
        for rel, scope in (("with_skill", "arm"), ("with_skill/trial-1", "trial")):
            block = self.priced_usage(delta=0.30)
            block["measured"]["scope"] = scope
            block["measured"]["started_at"] = rel
            self.summary(run, f"k/20261019T100000Z/{rel}", block)
        expected = self.points(self.token_block()) / 100 + 0.005
        self.assertAlmostEqual(self.spent_of()["spent"], expected, places=12)

    def test_a_role_without_tokens_is_charged_its_dollars_at_the_legacy_rate(self):
        hold_one_table(self)
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill/trial-1", self.priced_usage(
            {"calls": 1, "models": None, "cost_usd": 10.0}, delta=0.30))
        limits = {**LIMITS, "legacy_usd_per_point": 12.5}
        self.assertAlmostEqual(self.spent_of(limits)["spent"],
                               10.0 / 12.5 / 100 + 0.005, places=12)

    def test_a_run_that_cannot_be_priced_keeps_the_meter_charge(self):
        cases = {
            "no measured block": (lambda b: b.pop("measured"), None),
            "no calls recorded": (lambda b: b["measured"].update(
                agent={"calls": 0}), None),
            "no tokens, no dollars": (lambda b: b["measured"].update(
                agent={"calls": 1, "models": None, "cost_usd": None}),
                {**LIMITS, "legacy_usd_per_point": 12.35}),
            "dollars but no legacy rate": (lambda b: b["measured"].update(
                agent={"calls": 1, "models": None, "cost_usd": 4.0}), None),
            "a null token count": (lambda b: b["measured"].update(
                agent=self.token_block(output_tokens=None, cost_usd=None)),
                {**LIMITS, "legacy_usd_per_point": 12.35}),
        }
        for name, (edit, limits) in cases.items():
            with self.subTest(case=name):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                run = self.run_dir("20261019T100000Z")
                block = usage_block(0.02)
                block["measured"]["agent"] = self.token_block()
                edit(block)
                self.summary(run, "k/20261019T100000Z/with_skill/trial-1", block)
                self.assertAlmostEqual(self.spent_of(limits)["spent"], 0.025, places=12)

    def test_priced_summaries_of_one_invocation_are_counted_once(self):
        run = self.run_dir("20261019T100000Z")
        for rel in ("with_skill", "with_skill/trial-1", "without_skill/trial-2"):
            block = self.priced_usage()
            block["measured"]["started_at"] = rel  # differs per summary
            if rel == "with_skill":
                block["measured"]["scope"] = "arm"
            if rel.endswith("trial-2"):
                block["measured"]["agent"] = self.token_block(output_tokens=200_000)
            self.summary(run, f"k/20261019T100000Z/{rel}", block)
        state = self.spent_of()
        self.assertEqual(state["runs"], 1)
        # The arm aggregate adds nothing; the two trials are each priced once.
        expected = (self.points(self.token_block())
                    + self.points(self.token_block(output_tokens=200_000))) / 100 + 0.005
        self.assertAlmostEqual(state["spent"], expected, places=12)

    def test_two_invocations_in_one_run_are_each_charged(self):
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "a/20261019T100000Z/with_skill", usage_block(0.02))
        self.summary(run, "b/20261019T101000Z/with_skill",
                     usage_block(0.01, started="2026-10-19T10:10:00Z"))
        self.assertAlmostEqual(self.spent()["spent"], 0.025 + 0.015, places=12)

    def test_the_window_is_the_seven_days_up_to_now(self):
        edge = NOW - timedelta(days=7)
        inside = self.run_dir(edge.strftime("%Y%m%dT%H%M%SZ"))
        outside = self.run_dir((edge - timedelta(seconds=1)).strftime("%Y%m%dT%H%M%SZ"),
                               "d4e5f6")
        ahead = self.run_dir((NOW + timedelta(hours=1)).strftime("%Y%m%dT%H%M%SZ"),
                             "0a0b0c")
        for run in (inside, outside, ahead):
            self.summary(run, "k/20261013T000000Z/with_skill", usage_block(0.02))
        self.assertEqual(guard.ingested_runs(self.tree, NOW), sorted([inside, ahead]))
        self.assertAlmostEqual(self.spent()["spent"], 0.05, places=12)

    def test_other_directories_are_not_runs(self):
        (self.tree / "routine-results" / "notes").mkdir(parents=True)
        (self.tree / "routine-results" / "20261019T100000Z-XYZ123").mkdir()
        (self.tree / "routine-results" / "20261399T100000Z-a1b2c3").mkdir()
        self.assertEqual(self.spent()["runs"], 0)
        self.assertEqual(guard.account(self.tree / "absent", LIMITS, NOW, (0, 0))["spent"], 0)

    def test_fires_without_results_are_reserved_and_never_negative(self):
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill", usage_block(0.02))
        self.assertAlmostEqual(self.spent(fires=(3, 3))["pending"], 2 * RESERVE, places=12)
        self.assertEqual(self.spent(fires=(0, 0))["pending"], 0)

    def test_old_fires_without_results_are_charged_the_overrun_only(self):
        for index in range(6):
            run = self.run_dir("20261019T100000Z", suffix=f"a1b2c{index}")
            self.summary(run, "k/20261019T100000Z/with_skill", usage_block(0.0))
        state = self.spent(fires=(16, 0))
        self.assertAlmostEqual(state["pending"], 10 * 0.005, places=12)
        self.assertEqual(state["recent"], 0)
        self.assertIsNone(guard.check(state))

    def test_fires_inside_the_day_stay_reserved_in_full(self):
        state = self.spent(fires=(3, 3))
        self.assertAlmostEqual(state["pending"], 3 * RESERVE, places=12)
        self.assertEqual(state["recent"], 3)

    def test_old_and_recent_fires_are_charged_apart(self):
        # 5 fires, 2 of them recent, 1 ingested run whose id is a day old (an
        # old fire's): 4 unresulted = 2 recent in full + 2 old at the overrun.
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill", usage_block(0.02))
        state = self.spent(fires=(5, 2))
        self.assertAlmostEqual(state["pending"], 2 * 0.035 + 2 * 0.005, places=12)
        self.assertEqual(state["recent"], 2)

    def test_an_old_ingested_run_frees_an_old_fire_not_a_recent_one(self):
        run = self.run_dir("20261019T100000Z")
        self.summary(run, "k/20261019T100000Z/with_skill", usage_block(0.02))
        # Two fires, both recent, one ingested run stamped a day before now:
        # one unresulted, held in full.
        self.assertAlmostEqual(self.spent(fires=(2, 2))["pending"], RESERVE, places=12)
        # A 24h count above the 7d count (a fire landed between the two API
        # calls) cannot hold more than the unresulted fires.
        self.assertAlmostEqual(self.spent(fires=(1, 3))["pending"], 0, places=12)

    def recent_run(self, hours_ago: float, suffix: str) -> Path:
        stamp = (NOW - timedelta(hours=hours_ago)).strftime("%Y%m%dT%H%M%SZ")
        run = self.run_dir(stamp, suffix)
        self.summary(run, f"k/{stamp}/with_skill", usage_block(0.02))
        return run

    def test_recent_ingested_runs_free_the_recent_fires(self):
        # The run id is stamped at fire time, so a run from the hold window
        # is one of its fires: three fired, three ingested, none held.
        for index, hours in enumerate((HOLD_H * 0.05, HOLD_H * 0.5, HOLD_H * 0.95)):
            self.recent_run(hours, f"a1b2c{index}")
        state = self.spent(fires=(3, 3))
        self.assertEqual(state["recent"], 0)
        self.assertEqual(state["pending"], 0)
        # With one old fire too, the unresulted fire is that old one: charged
        # the overrun, not held in full.
        state = self.spent(fires=(4, 3))
        self.assertEqual(state["recent"], 0)
        self.assertAlmostEqual(state["pending"], 0.005, places=12)

    def test_old_ingested_runs_leave_the_recent_fires_held(self):
        # 3 recent fires and 2 old ones; the 2 ingested runs are old ones, so
        # the 3 recent fires are still held in full.
        for index in range(2):
            run = self.run_dir("20261018T100000Z", f"a1b2c{index}")
            self.summary(run, "k/20261018T100000Z/with_skill", usage_block(0.02))
        state = self.spent(fires=(5, 3))
        self.assertEqual(state["recent"], 3)
        self.assertAlmostEqual(state["pending"], 3 * RESERVE, places=12)

    def test_more_recent_runs_than_recent_fires_hold_nothing(self):
        # A manual run, or one stamped ahead of this clock, can leave more
        # recent results than recent fires: no recent fire is held, and the
        # count is never negative.
        self.recent_run(HOLD_H * 0.25, "a1b2c0")
        self.recent_run(HOLD_H * 0.5, "a1b2c1")
        ahead = (NOW + timedelta(hours=1)).strftime("%Y%m%dT%H%M%SZ")
        self.summary(self.run_dir(ahead, "a1b2c2"), f"k/{ahead}/with_skill",
                     usage_block(0.02))
        state = self.spent(fires=(4, 1))
        self.assertEqual(state["recent"], 0)
        # 4 fires, 3 runs: the one unresulted fire is an old one, at the overrun.
        self.assertAlmostEqual(state["pending"], 0.005, places=12)

    def test_recent_and_old_runs_are_matched_to_their_own_fires(self):
        # 8 fires, 4 of them recent; 2 recent runs and 1 old run ingested.
        # 5 unresulted: 4 - 2 = 2 recent in full, 3 old at the overrun.
        self.recent_run(HOLD_H * 0.5, "a1b2c0")
        self.recent_run(HOLD_H, "a1b2c1")  # exactly PENDING_FULL_HOLD old: recent
        old = self.run_dir("20261019T100000Z", "a1b2c2")
        self.summary(old, "k/20261019T100000Z/with_skill", usage_block(0.02))
        state = self.spent(fires=(8, 4))
        self.assertEqual(state["runs"], 3)
        self.assertEqual(state["recent"], 2)
        self.assertAlmostEqual(state["pending"], 2 * RESERVE + 3 * 0.005, places=12)

    def test_the_check_is_spent_plus_pending_plus_one_reservation(self):
        # Seven fires reserved (0.245) leave room for one more (0.28 <= 0.30);
        # eight (0.28) do not (0.315).
        self.assertIsNone(guard.check(self.spent(fires=(7, 7))))
        self.assertEqual(guard.fits(self.spent(fires=(7, 7))), 1)
        self.assertIsNotNone(guard.check(self.spent(fires=(8, 8))))
        self.assertEqual(guard.fits(self.spent(fires=(8, 8))), 0)
        self.assertEqual(guard.fits(self.spent(fires=(0, 0))), 8)
        state = self.spent()
        state["spent"] = 0.31
        self.assertEqual(guard.fits(state), 0)

    def test_an_exact_fit_is_allowed_despite_float_noise(self):
        # 0.3 - 0.2 is 0.0999... in floats: an exact fit, not a refusal.
        state = {"spent": 0.2, "pending": 0.0, "reservation": 0.1, "cap": 0.3,
                 "runs": 0, "fires": 0}
        self.assertEqual(guard.fits(state), 1)
        state["spent"] = 0.2001
        self.assertEqual(guard.fits(state), 0)

    def test_a_bad_fire_count_is_refused(self):
        for fires in ((-1, 0), (True, 0), (1.5, 0), (None, 0), (0, -1), (0, None),
                      5, None, (1,), (1, 2, 3)):
            with self.subTest(fires=fires):
                with self.assertRaises(guard.GuardError):
                    self.spent(fires=fires)

    def budget_file(self):
        # The guard's own numbers are tested against LIMITS, not whatever
        # evals/budget.yml holds this week.
        path = self.tree / "budget.yml"
        path.write_text(VALID_BUDGET, encoding="utf-8")
        return path

    def main(self, command, fires):
        out = io.StringIO()
        summary = self.tree / "step-summary.md"
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), \
             contextlib.redirect_stdout(out):
            code = guard.main([command, "--results-tree", str(self.tree),
                               "--budget", str(self.budget_file())], now=NOW,
                              fire_count=fires, improve_count=lambda now: (0, 0))
        return code, out.getvalue(), summary.read_text(encoding="utf-8") \
            if summary.exists() else ""

    def test_check_passes_and_reports_numbers_only(self):
        run = self.run_dir("20261020T100000Z")
        self.summary(run, "k/20261020T100000Z/with_skill", usage_block(0.02))
        code, out, summary = self.main("check", lambda now: (1, 1))
        self.assertEqual(code, 0, out)
        self.assertIn("spent 2.5 points over 1 ingested run(s)", out)
        self.assertIn("pending 0.0 points", out)
        self.assertIn(f"(0 from the last {HOLD_H:g}h held in full)", out)
        self.assertIn("cap 30.0", out)
        self.assertIn("### Weekly allowance guard", summary)
        self.assertNotIn("20261020T100000Z", out + summary)
        self.assertNotIn(str(self.tree), out + summary)

    def test_a_run_before_the_accounts_weekly_reset_is_not_charged(self):
        # NOW is Tuesday 15:30 UTC; the account's week began Monday 17:00.
        before = self.run_dir("20261019T165900Z", "aa11bb")
        self.summary(before, "k/20261019T165900Z/with_skill", usage_block(0.2))
        after = self.run_dir("20261019T170000Z", "cc22dd")
        self.summary(after, "k/20261019T170000Z/with_skill", usage_block(0.02))
        code, out, _ = self.main("check", lambda now: (1, 0))
        self.assertEqual(code, 0, out)
        self.assertIn("spent 2.5 points over 1 ingested run(s)", out)

    def test_check_refuses_over_the_cap(self):
        code, out, _ = self.main("check", lambda now: (8, 8))
        # A refusal is the planned outcome for a surplus fire (#524), apart
        # from an error's exit 1; the fire workflow ends it cancelled.
        self.assertEqual(code, guard.REFUSED_EXIT)
        self.assertEqual(guard.REFUSED_EXIT, 3)
        self.assertIn(guard.REFUSAL, out)

    def test_fits_prints_the_count(self):
        code, out, _ = self.main("fits", lambda now: (6, 6))
        self.assertEqual(code, 0)
        self.assertIn("fires=2", out)

    def test_an_api_error_refuses_the_fire(self):
        def failing(now):
            raise guard.GuardError("the GitHub API answered 502")
        code, out, _ = self.main("check", failing)
        self.assertEqual(code, 1)
        self.assertIn("answered 502; refusing", out)

    def test_a_bad_budget_refuses_the_fire(self):
        bad = self.tree / "budget.yml"
        bad.write_text("weekly_cap: 2\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = guard.main(["check", "--results-tree", str(self.tree),
                               "--budget", str(bad)], now=NOW, fire_count=lambda now: (0, 0),
                              improve_count=lambda now: (0, 0))
        self.assertEqual(code, 1)
        self.assertIn("refusing", out.getvalue())


class LiveFiresTests(unittest.TestCase):
    """_live_fires makes the same call twice, at the 7-day and 24-hour bounds."""

    def live(self, opener):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "example-adopter/skills-evals",
                                          "GH_TOKEN": "tok"}), \
             self.use(opener):
            return guard._live_fires(NOW)

    def use(self, opener):
        # The opener is a default argument, bound at definition: wrap the call.
        real = guard.count_successful_fires
        return mock.patch.object(
            guard, "count_successful_fires",
            lambda *args, **kwargs: real(*args, opener=opener, sleep=lambda s: None,
                                         **kwargs))

    def test_it_counts_the_week_and_the_last_day(self):
        seen = []

        def opener(request, timeout):
            seen.append(request.full_url)
            total = 5 if "2026-10-13T15" in request.full_url else 2
            return FireCountTests.Response(json.dumps({"total_count": total}).encode())
        self.assertEqual(self.live(opener), (5, 2))
        self.assertEqual(len(seen), 2)
        self.assertIn("created=%3E%3D2026-10-13T15%3A30%3A00Z", seen[0])
        self.assertIn("created=" + HOLD_QUERY, seen[1])
        self.assertTrue(all("per_page=1" in url and "status=success" in url for url in seen))

    def test_a_failed_hold_window_count_fails_closed(self):
        def opener(request, timeout):
            if HOLD_QUERY in request.full_url:
                raise urllib.error.HTTPError(request.full_url, 502, "Bad", {},
                                             io.BytesIO(b"private-body-marker"))
            return FireCountTests.Response(b'{"total_count": 5}')
        with self.assertRaises(guard.GuardError) as caught:
            self.live(opener)
        self.assertEqual(str(caught.exception), "the GitHub API answered 502")
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "example-adopter/skills-evals",
                                          "GH_TOKEN": "tok"}), \
             self.use(opener), contextlib.redirect_stdout(out):
            code = guard.main(["check", "--results-tree", tempfile.gettempdir()], now=NOW)
        self.assertEqual(code, 1)
        self.assertIn("answered 502; refusing", out.getvalue())
        self.assertNotIn("private-body-marker", out.getvalue())


class FireCountTests(unittest.TestCase):
    """count_successful_fires, against a stand-in opener: no network."""

    class Response:
        def __init__(self, body: bytes, status: int = 200):
            self.body, self.status = body, status

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, limit=-1):
            return self.body

    def count(self, opener, repo="example-adopter/skills-evals"):
        return guard.count_successful_fires(repo, NOW - timedelta(days=7), "tok",
                                            opener=opener, sleep=lambda s: None)

    def test_it_asks_for_successful_fires_since_the_window_start(self):
        seen = []

        def opener(request, timeout):
            seen.append(request)
            return self.Response(b'{"total_count": 4, "workflow_runs": []}')
        self.assertEqual(self.count(opener), 4)
        [request] = seen
        self.assertTrue(request.full_url.startswith(
            "https://api.github.com/repos/example-adopter/skills-evals/actions/"
            "workflows/routine-eval-fire.yml/runs?"))
        self.assertIn("created=%3E%3D2026-10-13T15%3A30%3A00Z", request.full_url)
        self.assertIn("status=success", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer tok")

    def test_an_http_error_names_only_its_status(self):
        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {},
                                         io.BytesIO(b"private-body-marker"))
        with self.assertRaises(guard.GuardError) as caught:
            self.count(opener)
        self.assertEqual(str(caught.exception), "the GitHub API answered 403")

    def test_unreachable_and_unreadable_answers_fail_closed(self):
        def unreachable(request, timeout):
            raise urllib.error.URLError("down")
        bodies = (b"not json", b'{"total_count": -1}', b'{"total_count": true}',
                  b'["private-body-marker"]', b"{}")
        openers = [unreachable] + [
            (lambda body: lambda request, timeout: self.Response(body))(body)
            for body in bodies]
        openers.append(lambda request, timeout: self.Response(b"{}", status=204))
        for opener in openers:
            with self.subTest(opener=opener):
                with self.assertRaises(guard.GuardError) as caught:
                    self.count(opener)
                self.assertNotIn("private-body-marker", str(caught.exception))

    def test_one_unreadable_answer_is_read_again(self):
        """2026-12-28: one 200 with a bad body refused an eval fire."""
        answers = [b'{"total_count": 4, "workfl', b'{"total_count": 4}']
        self.assertEqual(self.count(lambda request, timeout: self.Response(answers.pop(0))), 4)
        self.assertEqual(answers, [])

    def test_a_missing_workflow_fails_closed(self):
        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 404, "No", {}, io.BytesIO(b""))
        with self.assertRaises(guard.GuardError) as caught:
            self.count(opener)
        self.assertEqual(str(caught.exception), "the GitHub API answered 404")

    def test_a_malformed_repository_is_refused_before_any_call(self):
        def opener(request, timeout):
            raise AssertionError("no call expected")
        for repo in ("", "no-slash", "a/b/c", "a b/c"):
            with self.subTest(repo=repo):
                with self.assertRaises(guard.GuardError):
                    self.count(opener, repo=repo)


# ---------------------------------------------------------------------------
# The weekly planner plans only what fits

def snapshot(week, *, at=NOW - timedelta(hours=1), resets_in=timedelta(days=1)):
    """One `usage.measured.meter.snapshots` entry, `at` as the harness writes it."""
    resets = int((NOW + resets_in).timestamp())
    return {"at": at.strftime("%Y-%m-%dT%H:%M:%S.123Z"), "at_source": "cli_message",
            "info": meter(week, resets)}


class UnderPaceTests(unittest.TestCase):
    """The cap has no late-week exception (the owner, 2026-12-31): an account far
    behind its pace, late in its week, gets the cap less what is committed and
    nothing past it. From 2026-10-25 until then how far it was behind was
    released as room, and the week of 2026-12-07 reached about 37% against a
    25% cap. Also how the newest meter snapshot is read."""

    MODES = (None, "eval", "scaffold", "draft", *guard.IMPROVE_MODES)

    def setUp(self):
        # Pins the cap, stop and improve math, not the pace hold (PaceHoldTests).
        self.enterContext(mock.patch.object(guard, "ahead_of_pace", return_value=False))
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    def metered(self, snapshots, stamp="20261020T100000Z", suffix="a1b2c3") -> Path:
        run = self.tree / "routine-results" / f"{stamp}-{suffix}"
        path = run / "k" / stamp / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        block = usage_block(0.02)
        block["measured"]["meter"] = {"snapshots": snapshots, "omitted": 0}
        path.write_text(json.dumps({"arm": "x", "usage": block}), encoding="utf-8")
        return path

    def state(self, fires=(8, 8), limits=None) -> dict:
        return guard.account(self.tree, limits or LIMITS, NOW, fires)

    def test_no_snapshot_leaves_the_fixed_cap_alone(self):
        run = self.tree / "routine-results" / "20261020T100000Z-a1b2c3" / "summary.json"
        run.parent.mkdir(parents=True)
        run.write_text(json.dumps({"arm": "x", "usage": usage_block(0.02)}),
                       encoding="utf-8")
        state = self.state()
        self.assertEqual((state["account_used"], state["week_elapsed"]), (None, None))
        self.assertEqual(guard.fits(state), 0)
        self.assertEqual(guard.fits(self.state((0, 0))), 7)

    def test_under_pace_late_in_the_week_the_cap_still_rules(self):
        self.metered([snapshot(0.36)])
        state = self.state((1, 1))
        # Spent 0.025, nothing pending: the cap leaves 0.275, 7 fires. The
        # account is 0.80 * 6/7 - 0.37 = 0.316 behind its pace line, which
        # until 2026-12-31 was 9 fires.
        self.assertEqual(state["pending"], 0)
        self.assertAlmostEqual(state["account_used"], 0.36, places=12)
        self.assertAlmostEqual(state["week_elapsed"], 6 / 7, places=12)
        self.assertEqual(guard.fits(state), 7)
        self.assertIsNone(guard.check(state))

    def test_at_the_cap_or_past_it_under_pace_no_mode_gets_room(self):
        self.metered([snapshot(0.10)])  # 58 points behind the pace line
        spent = self.state((1, 1))["spent"]
        for name, cap in (("at the cap", spent), ("past the cap", spent - 0.01)):
            state = self.state((1, 1), {**LIMITS, "weekly_cap": cap})
            self.assertEqual(state["spent"], spent)
            for mode in self.MODES:
                with self.subTest(case=name, mode=mode):
                    self.assertAlmostEqual(guard.room(state, mode), cap - spent, places=12)
                    self.assertLessEqual(guard.room(state, mode), 0)
                    self.assertEqual(guard.fits(state, mode), 0)
                    if mode is not None:
                        self.assertEqual(guard.check(state, mode), guard.REFUSAL)
            self.assertFalse(guard.refresh(state))

    def test_a_low_reading_changes_nothing_as_fires_pend(self):
        # The cap's count holds as fires pend, however low the account reads.
        for used in (0.05, 0.36, 0.50):
            shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
            self.metered([snapshot(used)])
            for extra in range(12):
                state = self.state((1 + extra, 1 + extra))
                self.assertAlmostEqual(state["pending"], extra * RESERVE, places=12)
                for mode in self.MODES:
                    with self.subTest(used=used, pending_fires=extra, mode=mode):
                        self.assertAlmostEqual(
                            guard.room(state, mode),
                            state["cap"] - state["spent"] - state["pending"], places=12)
                        self.assertEqual(guard.fits(state, mode), max(0, 7 - extra))

    def test_early_in_the_week_the_fixed_cap_rules(self):
        self.metered([snapshot(0.05, resets_in=timedelta(days=7, hours=-1))])
        state = self.state()
        self.assertAlmostEqual(state["week_elapsed"], 1 / 168, places=12)
        self.assertEqual(guard.fits(state), 0)
        self.assertEqual(guard.fits(self.state((0, 0))), 7)

    def test_mid_week_a_reading_gives_no_room_on_either_side_of_pace(self):
        # Regression, 2026-11-12: 38% with a third of the week gone is ahead
        # of the 0.80 * 1/3 = 26.7% pace, yet the rule of the time released
        # 14 points and the sweep fired past the cap. 20% and 26% are under it.
        for used in (0.20, 0.26, 0.38):
            with self.subTest(utilization=used):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                self.metered([snapshot(used, resets_in=timedelta(days=7) * 2 / 3)])
                state = self.state()
                self.assertAlmostEqual(state["week_elapsed"], 1 / 3, places=9)
                self.assertEqual(guard.fits(state), 0)
                self.assertEqual(guard.fits(self.state((0, 0))), 7)

    def test_at_or_over_the_stop_nothing_fits(self):
        for week in (0.80, 0.95, 1.0):
            with self.subTest(utilization=week):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                self.metered([snapshot(week)])
                state = self.state((0, 0))
                self.assertAlmostEqual(state["account_used"], week, places=12)
                self.assertEqual(guard.fits(state), 0)

    def test_an_unusable_snapshot_gives_no_reading(self):
        def week(**window):
            snap = snapshot(0.36)
            snap["info"]["unifiedWindows"]["seven_day"].update(window)
            return [snap]
        resets = int((NOW + timedelta(days=1)).timestamp())
        cases = {
            "stale": [snapshot(0.36, at=NOW - timedelta(hours=12, seconds=1))],
            "ahead of the clock": [snapshot(0.36, at=NOW + timedelta(minutes=6))],
            "reset past": [snapshot(0.36, resets_in=timedelta(seconds=-1))],
            "reset now": [snapshot(0.36, resets_in=timedelta(0))],
            "reset over a week after the reading": [
                snapshot(0.36, resets_in=timedelta(days=7))],
            "above one": week(utilization=1.5),
            "negative": week(utilization=-0.1),
            "bool utilization": week(utilization=True),
            "string utilization": week(utilization="0.36"),
            "nan utilization": week(utilization=float("nan")),
            "missing utilization": week(utilization=None),
            "bool reset": week(resetsAt=True),
            "string reset": week(resetsAt=str(resets)),
            "infinite reset": week(resetsAt=float("inf")),
            "no seven-day window": [{**snapshot(0.36), "info": {"unifiedWindows": {}}}],
            "info not an object": [{**snapshot(0.36), "info": "x"}],
            "malformed entries only": ["x", 5, None, {"at": 5}, {"at": "yesterday"},
                                       {"at": "2026-10-20T14:30:00"}],
            "snapshots not a list": {"at": "2026-10-20T14:30:00Z"},
        }
        for name, snapshots in cases.items():
            with self.subTest(case=name):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                self.metered(snapshots)
                state = self.state()
                self.assertIsNone(state["account_used"])
                self.assertEqual(guard.fits(state), 0)

    def test_an_untrusted_summary_gives_no_reading(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        for name in ("symlink", "oversize", "unparseable"):
            with self.subTest(case=name):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                path = self.metered([snapshot(0.36)])
                if name == "symlink":
                    target = outside / "summary.json"
                    shutil.move(path, target)
                    path.symlink_to(target)
                elif name == "oversize":
                    doc = json.loads(path.read_text(encoding="utf-8"))
                    doc["pad"] = "x" * guard.SUMMARY_MAX_BYTES
                    path.write_text(json.dumps(doc), encoding="utf-8")
                else:
                    path.write_text(path.read_text(encoding="utf-8")[:-1],
                                    encoding="utf-8")
                state = self.state()
                self.assertIsNone(state["account_used"])

    def test_the_newest_snapshot_wins(self):
        # The newest sits in the earlier run directory and between two older
        # readings, so neither file nor list order decides. The week's meter
        # only rises, so the older readings are below it (a lower one would be
        # a reset the calendar lacks: UnlistedResetTests).
        self.metered([snapshot(0.10, at=NOW - timedelta(hours=3)),
                      snapshot(0.50, at=NOW - timedelta(minutes=30)),
                      snapshot(0.20, at=NOW - timedelta(hours=2))])
        self.metered([snapshot(0.30, at=NOW - timedelta(hours=1))],
                     stamp="20261020T120000Z", suffix="d4e5f6")
        state = self.state()
        self.assertAlmostEqual(state["account_used"], 0.50, places=12)

    def test_a_newest_snapshot_that_is_unusable_is_not_passed_over(self):
        # A fresh reading that cannot be read never falls back to an older,
        # lower one: the safe direction.
        bad = snapshot(0.50)
        bad["info"]["unifiedWindows"]["seven_day"]["utilization"] = "0.5"
        self.metered([snapshot(0.10, at=NOW - timedelta(hours=3)), bad])
        self.assertIsNone(self.state()["account_used"])

    def test_describe_names_the_reading_only(self):
        self.metered([snapshot(0.36)])
        line = guard.describe(self.state())
        self.assertIn("; account at 36.0% with 85.7% of its week gone; the account "
                      "reading bounds committed use", line)
        self.assertNotIn("pace", line)
        shutil.rmtree(self.tree / "routine-results")
        self.assertTrue(guard.describe(self.state()).endswith(
            "; no recent account reading"))


class PaceHoldTests(unittest.TestCase):
    """the owner, 2026-11-20: "I am far ahead of usage pace", so put "the kibosh
    on such runs". The loop got its cap whatever the account's pace: at
    74% with 57.5% of the week gone the guard still let two fires go. Now a
    reading above the pace line (stop times the share of the week gone,
    from the top of the reading's range) refuses every fire, and no usable
    reading refuses too (fail safe), but for one pace probe that brings one."""

    #: The account's reset after NOW (Monday 2026-10-26 17:00 UTC).
    RESET = datetime(2026, 10, 26, 17, 0, tzinfo=timezone.utc)

    def setUp(self):
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    def metered(self, week, *, at=NOW - timedelta(hours=1), reset=None):
        stamp = "20261020T100000Z"
        path = (self.tree / "routine-results" / f"{stamp}-a1b2c3" / "k" / stamp
                / "with_skill" / "summary.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        block = usage_block(0.02)
        snap = snapshot(week, at=at, resets_in=(reset or self.RESET) - NOW)
        block["measured"]["meter"] = {"snapshots": [snap], "omitted": 0}
        path.write_text(json.dumps({"arm": "x", "usage": block}), encoding="utf-8")

    def state(self, fires=(1, 1), eval_started=()):
        started = None if eval_started is None else list(eval_started)
        return guard.account(self.tree, LIMITS, NOW, fires, eval_started=started)

    def elapsed(self):
        return 1 - (self.RESET - NOW) / guard.WINDOW

    def test_the_line_is_the_stop_times_the_week_gone_from_the_top_of_the_reading(self):
        # 0.45 truncated may be up to 0.46: at a 0.46 line it is on pace.
        self.assertFalse(guard.ahead_of_pace(0.45, 0.46 / 0.80, LIMITS))
        self.assertTrue(guard.ahead_of_pace(0.46, 0.46 / 0.80, LIMITS))
        # The 2026-11-20 shape: 74% with 57.5% of the week gone.
        self.assertTrue(guard.ahead_of_pace(0.74, 0.575, LIMITS))
        self.assertFalse(guard.ahead_of_pace(0.30, 0.575, LIMITS))
        # No reading is ahead: fail safe.
        self.assertTrue(guard.ahead_of_pace(None, None, LIMITS))

    def test_ahead_of_pace_refuses_every_mode_with_the_cap_left(self):
        # About 13% of the week gone (a 10.7% line); 20% used is ahead, while
        # the 30-point cap is nearly untouched.
        self.metered(0.20)
        state = self.state()
        self.assertTrue(state["pace_hold"])
        self.assertFalse(state["pace_probe"])
        self.assertGreater(state["cap"] - state["spent"], 7 * RESERVE)
        self.assertLessEqual(guard.room(state), 0)
        self.assertEqual(guard.fits(state), 0)
        self.assertFalse(guard.refresh(state))
        for mode in ("eval", "scaffold", "draft", *guard.IMPROVE_MODES):
            with self.subTest(mode=mode):
                self.assertEqual(guard.check(state, mode), guard.PACE_REFUSAL)
        self.assertIn("PACE HOLD: no fire goes;", guard.describe(state))
        self.assertNotIn("probe", guard.describe(state))

    EXCEPTION = {**LIMITS, "evals_ahead_of_pace_until": NOW + timedelta(minutes=1)}

    def excepted(self, limits=None, fires=(1, 1), eval_started=()):
        return guard.account(self.tree, limits or self.EXCEPTION, NOW, fires,
                             eval_started=list(eval_started))

    def test_the_pace_exception_lets_only_eval_fires_go(self):
        self.metered(0.20)
        state = self.excepted()
        self.assertTrue(state["pace_hold"])
        self.assertIsNone(guard.check(state, "eval"))
        self.assertGreater(guard.fits(state, "eval"), 0)
        self.assertIn("only eval fires go", guard.describe(state))
        for mode in ("scaffold", "draft", *guard.IMPROVE_MODES):
            with self.subTest(mode=mode):
                self.assertEqual(guard.check(state, mode), guard.PACE_REFUSAL)
        for mode in guard.IMPROVE_MODES:
            self.assertFalse(guard.improve_cap(state, mode))
        # The draft and scaffold lanes ask `fits` with no mode.
        self.assertEqual(guard.fits(state), 0)
        self.assertLessEqual(guard.room(state), 0)

    def test_the_pace_exception_ends_at_its_instant(self):
        self.metered(0.20)
        state = self.excepted({**LIMITS, "evals_ahead_of_pace_until": NOW})
        self.assertEqual(guard.check(state, "eval"), guard.PACE_REFUSAL)
        self.assertEqual(guard.fits(state, "eval"), 0)

    def test_the_pace_exception_keeps_the_cap_and_the_account_stop(self):
        self.metered(LIMITS["weekly_cap"])  # the reading bounds what is charged
        full = guard.math.ceil(LIMITS["weekly_cap"] / RESERVE)
        self.assertEqual(guard.fits(self.excepted(fires=(full + 1, full + 1)), "eval"), 0)
        self.metered(LIMITS["stop_when_account_above"])
        state = self.excepted()
        self.assertEqual(guard.fits(state, "eval"), 0)
        self.assertEqual(guard.check(state, "eval"), guard.REFUSAL)

    def test_neither_the_pace_exception_nor_a_low_meter_gives_room_above_the_cap(self):
        # A pressed reset: a low meter with most of the week gone.
        reset = NOW + timedelta(days=1)
        self.metered(0.02, reset=reset)
        plain, state = self.state(), self.excepted()
        self.assertFalse(state["pace_hold"])
        for given in (plain, state):
            self.assertAlmostEqual(guard.room(given, "eval"),
                                   given["cap"] - given["committed"], places=12)
            self.assertLess(guard.room(given, "eval"), LIMITS["weekly_cap"])

    def test_the_pace_exception_still_needs_a_reading(self):
        # None at all: held, but for the probe.
        state = self.excepted(fires=(0, 0))
        self.assertTrue(guard.pace_held(state, "eval"))
        self.assertTrue(state["pace_probe"])
        # One too old, above the line and below the stop: the probe goes only
        # under the exception. At the stop or above it never
        # goes.
        old = NOW - guard.PACE_MAX_AGE - timedelta(minutes=5)
        for used, plain, excepted in ((0.40, False, True), (0.80, False, False),
                                      (0.90, False, False)):
            with self.subTest(used=used), \
                 mock.patch.object(guard, "window_start", return_value=old - timedelta(hours=1)):
                self.metered(used, at=old)
                self.assertEqual(self.state(fires=(0, 0))["pace_probe"], plain)
                self.assertEqual(self.excepted(fires=(0, 0))["pace_probe"], excepted)

    def test_the_probe_under_the_exception_fits_the_cap(self):
        old = NOW - guard.PACE_MAX_AGE - timedelta(minutes=5)
        with mock.patch.object(guard, "window_start", return_value=old - timedelta(hours=1)):
            self.metered(0.40, at=old)
            self.assertTrue(self.excepted(fires=(0, 0))["pace_probe"])
            # One reservation is left short by what this week's run spent.
            state = self.excepted({**self.EXCEPTION, "weekly_cap": RESERVE}, fires=(0, 0))
        self.assertGreater(state["spent"], 0)
        self.assertFalse(state["pace_probe"])
        self.assertFalse(guard.refresh(state))
        self.assertEqual(guard.check(state, "eval"), guard.PACE_REFUSAL)

    #: The cap exception (the owner, 2026-12-23), open at NOW, beside the pace one.
    PAST_CAP = {**EXCEPTION, "weekly_cap": RESERVE / 2, "evals_past_weekly_cap": {
        "from": NOW - timedelta(minutes=30), "until": NOW + timedelta(minutes=1),
        "stop_when_account_above": 0.90}}

    def closed(self, **window):
        return {**self.PAST_CAP, "evals_past_weekly_cap": {
            **self.PAST_CAP["evals_past_weekly_cap"], **window}}

    def test_the_cap_exception_lets_only_eval_fires_pass_the_cap(self):
        self.metered(0.20)
        self.assertEqual(guard.check(self.excepted({**self.EXCEPTION, "weekly_cap": RESERVE / 2}),
                                     "eval"), guard.REFUSAL)
        state = self.excepted(self.PAST_CAP)
        self.assertIsNone(guard.check(state, "eval"))
        # The room is what the account has below the block's own stop.
        self.assertAlmostEqual(guard.room(state, "eval"), 0.90 - state["bound"], places=12)
        self.assertIn("CAP EXCEPTION", guard.describe(state))
        for mode in ("scaffold", "draft", *guard.IMPROVE_MODES):
            with self.subTest(mode=mode):
                self.assertIsNotNone(guard.check(state, mode))
        self.assertLessEqual(guard.room(state), 0)
        # Under the pace line too, the others keep the cap.
        self.metered(0.01)
        state = self.excepted(self.PAST_CAP)
        self.assertFalse(state["pace_hold"])
        self.assertLess(guard.room(state), RESERVE)

    def test_improve_fires_pass_the_cap_only_when_the_block_says_so(self):
        self.metered(0.20)
        limits = self.closed(improve_fires=True)
        state = self.excepted(limits)
        self.assertTrue(state["improve_exception"])
        self.assertIn("eval and improve fires", guard.describe(state))
        for mode in guard.IMPROVE_MODES:
            with self.subTest(mode=mode):
                self.assertTrue(guard.improve_cap(state, mode))
                self.assertFalse(guard.pace_held(state, mode))
                self.assertAlmostEqual(guard.room(state, mode), 0.90 - state["bound"], places=12)
                self.assertIsNone(guard.check(state, mode))
        for mode in ("scaffold", "draft"):
            with self.subTest(mode=mode):
                self.assertIsNotNone(guard.check(state, mode))
        # The account's own stop still holds them, and so does the window.
        self.metered(0.895)
        self.assertEqual(guard.check(self.excepted(limits), "improve"), guard.REFUSAL)
        self.metered(0.20)
        for closed in (self.closed(improve_fires=True, until=NOW), self.PAST_CAP,
                       self.closed(improve_fires=False)):
            state = self.excepted(closed)
            self.assertFalse(state["improve_exception"])
            self.assertIsNotNone(guard.check(state, "improve"))
        with mock.patch.object(guard, "reset_carry", return_value=0.30):
            self.assertFalse(self.excepted(limits)["improve_exception"])

    def test_the_cap_exception_stops_at_its_own_account_stop(self):
        for used, goes in ((0.85, True), (0.89, False), (0.90, False), (0.95, False)):
            with self.subTest(used=used):
                self.metered(used)
                refusal = guard.check(self.excepted(self.PAST_CAP), "eval")
                self.assertEqual(refusal, None if goes else guard.REFUSAL)

    def test_fires_not_in_the_reading_yet_count_toward_that_stop(self):
        self.metered(0.80)
        self.assertGreater(guard.fits(self.excepted(self.PAST_CAP), "eval"), 0)
        started = [NOW - timedelta(minutes=5)] * 3
        state = self.excepted(self.PAST_CAP, fires=(4, 3), eval_started=started)
        self.assertEqual(guard.check(state, "eval"), guard.REFUSAL)

    def test_the_cap_exception_is_shut_outside_its_window(self):
        self.metered(0.20)
        for name, limits in (("at its end", self.closed(until=NOW)),
                             ("before it", self.closed(**{"from": NOW + timedelta(seconds=1)}))):
            with self.subTest(name):
                state = self.excepted(limits)
                self.assertFalse(state["cap_exception"])
                self.assertEqual(guard.check(state, "eval"), guard.REFUSAL)

    def test_a_reset_ends_the_cap_exception(self):
        self.metered(0.20)
        # Listed: the account's week began after the window opened.
        calendar = guard.account_week.CALENDAR
        pressed = dataclasses.replace(calendar, manual_resets=(NOW - timedelta(minutes=5),))
        with mock.patch.object(guard.account_week, "CALENDAR", pressed):
            self.assertFalse(guard.budget_file.cap_exception(self.PAST_CAP, NOW))
            self.assertEqual(guard.budget_file.eval_account_stop(self.PAST_CAP, NOW), 0.80)
        # Unlisted: only the meter shows it, by a fall.
        with mock.patch.object(guard, "reset_carry", return_value=0.30):
            state = self.excepted(self.PAST_CAP)
        self.assertFalse(state["cap_exception"])
        self.assertEqual(state["eval_stop"], 0.80)
        self.assertEqual(guard.check(state, "eval"), guard.REFUSAL)

    def test_the_cap_exception_needs_a_reading_and_its_probe_may_pass_the_cap(self):
        old = NOW - guard.PACE_MAX_AGE - timedelta(minutes=5)
        with mock.patch.object(guard, "window_start", return_value=old - timedelta(hours=1)):
            for used, probe in ((0.40, True), (0.85, True), (0.90, False)):
                with self.subTest(used=used):
                    self.metered(used, at=old)
                    state = self.excepted(self.PAST_CAP, fires=(0, 0))
                    self.assertFalse(state["cap_exception"])
                    self.assertTrue(state["cap_window"])  # the planner's batch stays aside
                    self.assertEqual(guard.fits(state, "eval"), 0)
                    self.assertEqual(state["pace_probe"], probe)

    def test_the_budget_refuses_a_bad_cap_exception(self):
        text = (ROOT / "evals" / "budget.yml").read_text(encoding="utf-8")
        base = yaml.safe_load(text)
        good = {"from": "2026-12-23T12:12:00Z", "until": "2026-12-25T07:59:00Z",
                "stop_when_account_above": 0.90}

        def parse(block):
            return guard.budget_file.parse_budget(
                yaml.safe_dump({**base, "evals_past_weekly_cap": block}))
        self.assertEqual(parse(good)["evals_past_weekly_cap"]["stop_when_account_above"], 0.90)
        for block, expected in ((good, False), ({**good, "improve_fires": True}, True)):
            self.assertIs(parse(block)["evals_past_weekly_cap"]["improve_fires"], expected)
        for name, block in {
                "not a mapping": True, "a missing key": {"from": good["from"]},
                "an extra key": {**good, "weekly_cap": 1},
                "a date that is not one": {**good, "until": "Friday"},
                "ends before it starts": {**good, "until": "2026-12-23T12:12:00Z"},
                "more than a week": {**good, "until": "2026-12-31T12:12:00Z"},
                "a stop below the plain one": {**good, "stop_when_account_above": 0.5},
                "a stop above 1": {**good, "stop_when_account_above": 1.1},
                "improve_fires no bool": {**good, "improve_fires": 1},
                "a bool": {**good, "stop_when_account_above": True}}.items():
            with self.subTest(name), self.assertRaises(guard.budget_file.BudgetError):
                parse(block)

    def test_the_in_run_stop_follows_the_cap_exception(self):
        readings = [(0.84, 1), (0.85, 1)]
        limits = {**self.PAST_CAP, "per_run_cap": 0.03}
        self.assertIsNone(run_eval.budget_stop_reading(readings, limits, own=0.0, now=NOW))
        self.assertEqual(run_eval.budget_stop_reading(
            [(0.90, 1)], limits, own=0.0, now=NOW)["reason"], "account_above")
        after = NOW + timedelta(minutes=2)
        self.assertEqual(run_eval.budget_stop_reading(
            readings, limits, own=0.0, now=after)["reason"], "account_above")

    def test_the_pace_exception_opens_no_refresh_fire(self):
        # Finished improve fires fill the cap: the refresh fire would pass it.
        self.metered(0.20)
        finished = NOW - guard.IMPROVE_MAX_RUN - timedelta(minutes=1)
        state = guard.account(self.tree, {**self.EXCEPTION, "weekly_cap": RESERVE + 0.03}, NOW,
                              (2, 0), (1, 0), improve_started=[finished], eval_started=[])
        self.assertTrue(state["pace_hold"])
        self.assertFalse(guard.pace_held(state, "eval"))
        self.assertTrue(state["improve_finished"])
        self.assertEqual(guard.fits(state, "eval"), 0)
        self.assertFalse(guard.refresh(state))
        self.assertEqual(guard.check(state, "eval"), guard.REFUSAL)
        # With no line to be ahead of, the same week still gets one.
        self.assertTrue(guard.refresh({**state, "pace_hold": False}))

    def test_a_malformed_exception_is_refused(self):
        for value in ("true", "2027-01-04", '"2027-01-04T00:00:00"', "2027-01-04T00:00:00Z", "5"):
            with self.subTest(value=value), self.assertRaises(guard.budget_file.BudgetError):
                guard.budget_file.parse_budget(
                    VALID_BUDGET + f"\nevals_ahead_of_pace_until: {value}\n")

    def test_ahead_of_pace_overrides_the_refresh_fire(self):
        self.metered(0.20)
        finished = NOW - guard.IMPROVE_MAX_RUN - timedelta(minutes=1)
        state = guard.account(self.tree, LIMITS, NOW, (2, 0), (1, 0),
                              improve_started=[finished])
        self.assertTrue(state["improve_finished"])
        self.assertFalse(guard.refresh(state))
        self.assertEqual(guard.check(state, "eval"), guard.PACE_REFUSAL)

    def test_under_pace_leaves_the_cap_as_it_was(self):
        self.metered(0.05)
        state = self.state()
        self.assertFalse(state["pace_hold"])
        self.assertFalse(state["pace_probe"])
        self.assertEqual(guard.fits(state), 7)
        self.assertIsNone(guard.check(state, "eval"))
        self.assertNotIn("PACE HOLD", guard.describe(state))

    def test_the_hold_lifts_as_the_week_goes_on(self):
        # The same 20% reading, taken late in the week: under the line.
        late = self.RESET - timedelta(days=1)
        self.metered(0.20, at=late - timedelta(hours=1))
        state = guard.account(self.tree, LIMITS, late, (0, 0))
        self.assertFalse(state["pace_hold"])
        self.assertGreater(guard.fits(state), 0)

    def test_no_reading_holds_but_allows_one_pace_probe(self):
        self.metered(0.05, at=NOW + timedelta(hours=1))  # ahead of the clock: not read
        state = self.state(fires=(0, 0), eval_started=[])
        self.assertIsNone(state["account_used"])
        self.assertTrue(state["pace_hold"])
        self.assertTrue(state["pace_probe"])
        self.assertEqual(guard.fits(state), 0)
        self.assertTrue(guard.refresh(state))
        self.assertIsNone(guard.check(state, "eval"))
        for mode in ("scaffold", "draft", *guard.IMPROVE_MODES):
            with self.subTest(mode=mode):
                self.assertEqual(guard.check(state, mode), guard.PACE_REFUSAL)
        self.assertIn("but one pace probe", guard.describe(state))

    def test_a_reading_from_before_the_reset_is_no_reading(self):
        # Last week's snapshot (its window reset at the week's start) is not
        # read, so the new week starts held, with a probe.
        self.metered(0.10, at=NOW - timedelta(hours=2),
                     reset=self.RESET - guard.WINDOW)
        state = self.state(fires=(0, 0), eval_started=[])
        self.assertIsNone(state["account_used"])
        self.assertTrue(state["pace_hold"])
        self.assertTrue(state["pace_probe"])

    def test_an_old_reading_from_this_week_above_the_line_holds_without_a_probe(self):
        # 2026-11-21: the probe fired with the account at 83% and spent an
        # Opus arm to learn it. The meter only rises inside a week, so a
        # reading too old for `pace` is still a floor on use now.
        old = NOW - guard.PACE_MAX_AGE - timedelta(hours=1)
        self.assertGreaterEqual(old, guard.window_start(NOW))
        self.metered(0.83, at=old)
        state = self.state(fires=(0, 0), eval_started=[])
        self.assertIsNone(state["account_used"])
        self.assertTrue(state["pace_hold"])
        self.assertFalse(state["pace_probe"])
        self.assertFalse(guard.refresh(state))
        self.assertEqual(guard.check(state, "eval"), guard.PACE_REFUSAL)
        self.assertNotIn("probe", guard.describe(state))

    def test_an_old_reading_that_could_now_be_under_the_line_still_probes(self):
        # 5% is under the 10.7% line at NOW: use may have stayed there.
        self.metered(0.05, at=NOW - guard.PACE_MAX_AGE - timedelta(hours=1))
        state = self.state(fires=(0, 0), eval_started=[])
        self.assertTrue(state["pace_hold"])
        self.assertTrue(state["pace_probe"])
        # The floor is the reading itself, not the top of its range: 10% is
        # under the line, though 10.99% would not be.
        self.metered(0.10, at=NOW - guard.PACE_MAX_AGE - timedelta(hours=1))
        self.assertTrue(self.state(fires=(0, 0), eval_started=[])["pace_probe"])

    def test_an_old_reading_from_before_the_week_or_a_reset_is_no_floor(self):
        cases = {
            "last week's window": dict(at=guard.window_start(NOW) - timedelta(hours=1),
                                       reset=self.RESET - guard.WINDOW),
            "before this week's start": dict(at=guard.window_start(NOW) - timedelta(minutes=1)),
            "ahead of the clock": dict(at=NOW + timedelta(hours=1)),
        }
        for name, given in cases.items():
            with self.subTest(name):
                self.metered(0.95, **given)
                runs = sorted((self.tree / "routine-results").iterdir())
                self.assertFalse(guard.stale_ahead(runs, LIMITS, NOW))
                self.assertTrue(self.state(fires=(0, 0), eval_started=[])["pace_probe"])

    def test_the_probe_waits_for_the_interval_and_for_pending_results(self):
        self.metered(0.05, at=NOW + timedelta(hours=1))
        just_inside = NOW - guard.PACE_PROBE_INTERVAL + timedelta(minutes=1)
        just_outside = NOW - guard.PACE_PROBE_INTERVAL
        cases = {
            "an eval fire inside the interval": dict(fires=(1, 0), eval_started=[just_inside]),
            "start times unknown": dict(fires=(0, 0), eval_started=None),
            "a recent fire without results": dict(fires=(1, 1),
                                                  eval_started=[NOW - timedelta(minutes=5)]),
        }
        for name, given in cases.items():
            with self.subTest(name):
                state = self.state(**given)
                self.assertTrue(state["pace_hold"])
                self.assertFalse(state["pace_probe"])
                self.assertFalse(guard.refresh(state))
                self.assertEqual(guard.check(state, "eval"), guard.PACE_REFUSAL)
        state = self.state(fires=(1, 0), eval_started=[just_outside])
        self.assertTrue(state["pace_probe"])

    def main(self, eval_starts):
        budget_path = self.tree / "budget.yml"
        budget_path.write_text(VALID_BUDGET, encoding="utf-8")
        out = io.StringIO()
        quiet = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
        with mock.patch.dict(os.environ, quiet, clear=True), \
             contextlib.redirect_stdout(out):
            code = guard.main(["check", "--results-tree", str(self.tree),
                               "--budget", str(budget_path)], now=NOW,
                              fire_count=lambda now: (0, 0),
                              improve_count=lambda now: (0, 0),
                              eval_starts=lambda now: eval_starts)
        return code, out.getvalue()

    def test_main_refuses_ahead_of_pace_with_exit_3(self):
        self.metered(0.20)
        code, out = self.main([])
        self.assertEqual(code, guard.REFUSED_EXIT, out)
        self.assertIn(guard.PACE_REFUSAL, out)

    def hold(self):
        budget_path = self.tree / "budget.yml"
        budget_path.write_text(VALID_BUDGET, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = guard.main(["hold", "--results-tree", str(self.tree),
                               "--budget", str(budget_path)], now=NOW)
        return code, out.getvalue().strip()

    def test_hold_prints_the_pace_hold_with_no_api_call(self):
        # The Loop worker's gate (_agent-guidance fleet-worker-fire.yml):
        # main gets no fire counters here, so any API call would fail.
        self.metered(0.20)
        self.assertEqual(self.hold(), (0, "pace_hold=true"))
        self.metered(0.05)
        self.assertEqual(self.hold(), (0, "pace_hold=false"))
        # No usable reading holds: fail safe.
        self.metered(0.05, at=NOW + timedelta(hours=1))
        self.assertEqual(self.hold(), (0, "pace_hold=true"))

    def test_hold_lets_the_loop_worker_go_under_the_improve_exception(self):
        limits = guard.budget_file.parse_budget(VALID_BUDGET)
        block = {"from": NOW - timedelta(minutes=30), "until": NOW + timedelta(minutes=1),
                 "stop_when_account_above": 0.90, "improve_fires": True}
        cases = (("open", 0.20, block, 0.0, "false"),
                 ("no improve_fires", 0.20, {**block, "improve_fires": False}, 0.0, "true"),
                 ("over", 0.20, {**block, "until": NOW}, 0.0, "true"),
                 ("at the plain stop", 0.80, block, 0.0, "true"),
                 ("an unlisted reset", 0.20, block, 0.30, "true"))
        for name, used, window, carry, expected in cases:
            self.metered(used)
            with self.subTest(name), \
                    mock.patch.object(guard.budget_file, "load_budget", return_value={
                        **limits, "evals_past_weekly_cap": window}), \
                    mock.patch.object(guard, "reset_carry", return_value=carry):
                self.assertEqual(self.hold(), (0, f"pace_hold={expected}"))
        # No reading in hand still holds.
        self.metered(0.20, at=NOW + timedelta(hours=1))
        with mock.patch.object(guard.budget_file, "load_budget", return_value={
                **limits, "evals_past_weekly_cap": block}):
            self.assertEqual(self.hold(), (0, "pace_hold=true"))

    def test_main_lets_the_pace_probe_go(self):
        code, out = self.main([])
        self.assertEqual(code, 0, out)
        self.assertIn("allowed as the pace probe", out)


class ImproveCoverageTests(unittest.TestCase):
    """2026-10-27: two improve fires were held at 21 points against a 30-point
    cap while the account meter read 5%, and every fire was refused for the
    week. An improve fire that finished before the newest snapshot is already
    in its account-wide utilization, so it is held at no more than that."""

    SNAP = NOW - timedelta(hours=1)

    def setUp(self):
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    def metered(self, week=0.05):
        run = self.tree / "routine-results" / "20261020T100000Z-a1b2c3"
        path = run / "k" / "20261020T100000Z" / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True)
        block = usage_block(0.02)
        block["measured"]["meter"] = {"snapshots": [snapshot(week, at=self.SNAP)],
                                      "omitted": 0}
        path.write_text(json.dumps({"arm": "x", "usage": block}), encoding="utf-8")

    def state(self, started, count=None):
        return guard.account(self.tree, LIMITS, NOW, (len(started),) * 2,
                             (len(started) if count is None else count,) * 2,
                             since=NOW - guard.WINDOW, improve_started=started)

    def test_a_covered_improve_fire_is_held_at_the_meter_reading(self):
        self.metered(0.05)
        charge = guard.improve_charge(self.tree, LIMITS)
        self.assertGreater(charge, 0.05)
        started = [self.SNAP - guard.IMPROVE_MAX_RUN,  # exactly covered
                   self.SNAP - timedelta(days=2)]
        state = self.state(started)
        self.assertEqual(state["improve_covered"], 2)
        # The reading less the metered run's own 2-point delta, already in spent.
        self.assertAlmostEqual(state["pending"], 0.03, places=12)
        self.assertIn("2 of them finished before the account reading, so held "
                      "at most at its 5.0 points less 2.0 already charged to "
                      "eval runs inside it", guard.describe(state))

    def test_covered_fires_are_still_charged_when_the_reading_is_larger(self):
        self.metered(0.9)
        charge = guard.improve_charge(self.tree, LIMITS)
        state = self.state([self.SNAP - timedelta(hours=5)])
        self.assertAlmostEqual(state["pending"], charge, places=12)

    def test_an_improve_fire_newer_than_the_snapshot_keeps_the_full_charge(self):
        self.metered(0.05)
        charge = guard.improve_charge(self.tree, LIMITS)
        newer = self.SNAP - guard.IMPROVE_MAX_RUN + timedelta(seconds=1)
        state = self.state([newer, self.SNAP - timedelta(days=1)])
        self.assertEqual(state["improve_covered"], 1)
        self.assertAlmostEqual(state["pending"], charge + 0.03, places=12)

    def add_run(self, stamp, delta, snapshot_at):
        run = self.tree / "routine-results" / f"{stamp}-d4e5f6"
        path = run / "k" / stamp / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True)
        block = usage_block(delta)
        block["measured"]["meter"] = {"snapshots": [snapshot(0.01, at=snapshot_at)],
                                      "omitted": 0}
        path.write_text(json.dumps({"arm": "x", "usage": block}), encoding="utf-8")

    def test_eval_spend_inside_the_reading_is_not_counted_twice(self):
        """2026-10-28: the reading held every eval run's use, and spent
        charged it again, so a guidance-improve fire was refused at 28%
        account use against a 55-point cap."""
        self.metered(0.28)
        self.add_run("20261020T110000Z", 0.06, self.SNAP - timedelta(hours=2))
        state = self.state([self.SNAP - timedelta(days=1)] * 6)
        self.assertAlmostEqual(state["eval_inside"], 0.08, places=12)
        self.assertAlmostEqual(state["pending"], 0.20, places=12)
        # Safe: spent plus the hold still covers the whole reading.
        self.assertGreaterEqual(state["spent"] + state["pending"] + 1e-12, 0.28)

    def test_an_unread_run_is_not_subtracted(self):
        self.metered(0.28)
        run = self.tree / "routine-results" / "20261020T110000Z-d4e5f6"
        path = run / "k" / "20261020T110000Z" / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        state = self.state([self.SNAP - timedelta(days=1)])
        self.assertAlmostEqual(state["eval_inside"], 0.02, places=12)

    def test_a_run_without_any_snapshot_is_not_subtracted(self):
        self.metered(0.28)
        run = self.tree / "routine-results" / "20261020T110000Z-d4e5f6"
        path = run / "k" / "20261020T110000Z" / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"arm": "x", "usage": usage_block(0.06)}),
                        encoding="utf-8")
        state = self.state([self.SNAP - timedelta(days=1)])
        self.assertAlmostEqual(state["eval_inside"], 0.02, places=12)

    def test_the_hold_never_goes_below_zero(self):
        self.metered(0.01)
        self.add_run("20261020T110000Z", 0.06, self.SNAP - timedelta(hours=2))
        state = self.state([self.SNAP - timedelta(days=1)])
        self.assertEqual(state["pending"], 0.0)

    def test_no_usable_snapshot_keeps_the_full_charge(self):
        charge = guard.improve_charge(self.tree, LIMITS)
        state = self.state([NOW - timedelta(days=2)] * 2)
        self.assertEqual((state["improve_covered"], state["account_used"]), (0, None))
        self.assertAlmostEqual(state["pending"], 2 * charge, places=12)
        self.assertNotIn("finished before", guard.describe(state))

    def test_without_start_times_nothing_changes(self):
        self.metered(0.05)
        charge = guard.improve_charge(self.tree, LIMITS)
        state = guard.account(self.tree, LIMITS, NOW, (2, 2), (2, 2),
                              since=NOW - guard.WINDOW)
        self.assertAlmostEqual(state["pending"], 2 * charge, places=12)

    def test_covered_never_exceeds_the_improve_count(self):
        self.metered(0.05)
        state = self.state([self.SNAP - timedelta(days=1)] * 3, count=1)
        self.assertEqual(state["improve_covered"], 1)

    def test_start_times_that_are_not_aware_datetimes_fail_closed(self):
        self.metered(0.05)
        for bad in (["2026-10-19T00:00:00Z"], [datetime(2026, 10, 19)], [None], "x"):
            with self.subTest(bad=bad):
                with self.assertRaises(guard.GuardError):
                    self.state(bad, count=1)
        budget = self.tree / "budget.yml"
        budget.write_text(VALID_BUDGET, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = guard.main(["check", "--results-tree", str(self.tree),
                               "--budget", str(budget)], now=NOW,
                              fire_count=lambda now: (1, 1),
                              improve_count=lambda now: (1, 1),
                              improve_starts=lambda now: ["not a datetime"])
        self.assertEqual(code, 1)
        self.assertIn("refusing", out.getvalue())

    def test_main_releases_room_a_covered_improve_fire_would_have_held(self):
        self.metered(0.05)
        budget = self.tree / "budget.yml"
        # One charge here is 30.5 points, so the cap is set to hold one.
        budget.write_text(VALID_BUDGET.replace("weekly_cap: 0.30", "weekly_cap: 0.60"),
                          encoding="utf-8")

        def run(starts):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                # Three skill improve fires, so a guidance-improve fire is
                # still under its kind's floor of the improve cap (#572) and
                # only the room decides.
                code = guard.main(["check", "--results-tree", str(self.tree),
                                   "--budget", str(budget), "--mode", "guidance-improve"],
                                  now=NOW, fire_count=lambda now: (3, 0),
                                  improve_count=lambda now: (3, 0),
                                  improve_starts=starts,
                                  improve_kinds=lambda now: ({"improve": 3}, {}))
            return code, out.getvalue().splitlines()[-1]
        # 2026-11-02: three charges are over the 60-point cap; covered, they
        # are 3 points.
        self.assertEqual(run(lambda now: [self.SNAP - timedelta(days=1)] * 3)[0], 0)
        self.assertEqual(run(None), (guard.REFUSED_EXIT, guard.REFUSAL))

    def test_improve_starts_reads_successful_improve_fires_in_the_window(self):
        def row(n, title, when, conclusion="success"):
            stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            return {"id": n, "display_title": title, "status": "completed",
                    "conclusion": conclusion, "created_at": stamp,
                    "run_started_at": stamp, "updated_at": stamp}
        t = NOW - timedelta(hours=3)
        runs = [row(1, "Fire eval routine: improve a ", t),
                row(2, "Fire eval routine: improve a ", t, "failure"),
                row(3, "Fire eval routine: eval evals/x m", t),
                row(4, "Fire eval routine: improve a ", NOW - timedelta(days=9))]
        starts = guard.improve_starts(runs, NOW)
        self.assertEqual(starts, [t.replace(microsecond=0)])


class RefreshFireTests(unittest.TestCase):
    """2026-10-27: two refused improve fires that finished after the newest
    snapshot held 21 points in full; with 3.1 points of room against a
    3.5-point reservation no eval fire could go, so no newer snapshot could
    come. One eval fire may go to bring it."""

    SNAP = NOW - timedelta(hours=6)

    def setUp(self):
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)
        run = self.tree / "routine-results" / "20261020T100000Z-a1b2c3"
        path = run / "k" / "20261020T100000Z" / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True)
        block = usage_block(0.02)
        block["measured"]["meter"] = {"snapshots": [snapshot(0.05, at=self.SNAP)],
                                      "omitted": 0}
        path.write_text(json.dumps({"arm": "x", "usage": block}), encoding="utf-8")
        self.charge = guard.improve_charge(self.tree, LIMITS)

    def state(self, started, fires=None, recent=0):
        n = len(started)
        return guard.account(self.tree, LIMITS, NOW,
                             (n + (fires or 0), recent), (n, 0),
                             since=NOW - guard.WINDOW, improve_started=started)

    def blocked(self):
        # Enough finished-but-uncovered fires that no eval fire fits.
        count = int(guard.room(self.state([])) // self.charge) + 1
        return [NOW - guard.IMPROVE_MAX_RUN] * count

    def test_finished_uncovered_fires_allow_one_refresh_eval_fire(self):
        state = self.state(self.blocked())
        self.assertEqual(guard.fits(state), 0)
        self.assertEqual(state["improve_finished"], len(self.blocked()))
        self.assertTrue(guard.refresh(state))
        self.assertIsNone(guard.check(state, "eval"))
        self.assertIn("finished after it, held in full", guard.describe(state))

    def test_the_refresh_never_admits_an_improve_scaffold_or_draft_fire(self):
        state = self.state(self.blocked())
        for mode in ("improve", "guidance-improve", "scaffold", "draft"):
            with self.subTest(mode=mode):
                self.assertIsNotNone(guard.check(state, mode))

    def test_a_recent_eval_fire_without_results_stops_another_refresh(self):
        state = self.state(self.blocked(), fires=2, recent=1)  # one is the ingested run
        self.assertEqual(state["recent"], 1)
        self.assertIsNotNone(guard.check(state, "eval"))

    def test_improve_fires_still_running_give_no_refresh(self):
        running = [NOW - guard.IMPROVE_MAX_RUN + timedelta(seconds=1)] * len(self.blocked())
        state = self.state(running)
        self.assertEqual(state["improve_finished"], 0)
        self.assertIsNotNone(guard.check(state, "eval"))

    def test_covered_fires_are_not_counted_as_finished(self):
        state = self.state([self.SNAP - guard.IMPROVE_MAX_RUN] * 3)
        self.assertEqual((state["improve_covered"], state["improve_finished"]), (3, 0))

    def test_no_refresh_when_spend_alone_leaves_no_room(self):
        state = self.state(self.blocked())
        state["spent"] = state["cap"]
        # Spend the reading does not hold (from runs after it), so it gives
        # no bound below spent plus pending.
        state["bound"] = None
        self.assertIsNotNone(guard.check(state, "eval"))

    def test_main_names_the_refresh_fire(self):
        budget = self.tree / "budget.yml"
        budget.write_text(VALID_BUDGET, encoding="utf-8")
        starts = self.blocked()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = guard.main(["check", "--results-tree", str(self.tree),
                               "--budget", str(budget)], now=NOW,
                              fire_count=lambda now: (len(starts), 0),
                              improve_count=lambda now: (len(starts), 0),
                              improve_starts=lambda now: starts)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("allowed as the one refresh fire", out.getvalue())


class ReadingBoundTests(unittest.TestCase):
    """2026-11-01: the guard counted 29.5 points spent over 41 ingested runs
    plus 67.5 pending while the account meter read 72% of the week, and
    refused every fire. Unmeasured eval runs inside the reading were charged
    in full in `spent` and again inside the reading that held the covered
    improve fires. The reading bounds what is committed: it plus the full
    charge of everything not inside it (the owner: "Seems like there is room for
    more runs now; the week is almost over")."""

    SNAP = NOW - timedelta(hours=1)
    # evals/budget.yml that week, with the stop out of the way: StopLimitTests
    # covers the stop as a fire limit.
    WIDE = {**LIMITS, "weekly_cap": 1.0, "stop_when_account_above": 1.0}

    def setUp(self):
        # Pins the cap, stop and improve math, not the pace hold (PaceHoldTests).
        self.enterContext(mock.patch.object(guard, "ahead_of_pace", return_value=False))
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    def add_run(self, stamp, snapshots, delta=None):
        """One ingested run: unmeasured (`delta` None) unless given."""
        run = self.tree / "routine-results" / f"{stamp}-a1b2c3"
        path = run / "k" / stamp / "with_skill" / "summary.json"
        path.parent.mkdir(parents=True)
        block = usage_block(delta)
        if snapshots is not None:
            block["measured"]["meter"] = {"snapshots": snapshots, "omitted": 0}
        path.write_text(json.dumps({"arm": "x", "usage": block}), encoding="utf-8")
        return run

    def week(self, used=0.72, runs=10):
        """`runs` unmeasured eval runs, all finished inside the reading; the
        first carries the newest snapshot, at `used`."""
        self.add_run("20261020T100000Z", [snapshot(used, at=self.SNAP)])
        # Stamped after the week's reset (Monday 2026-10-19 17:00 UTC), so
        # `main`'s window counts them too.
        for hour in range(runs - 1):
            stamp = datetime(2026, 10, 20, hour, tzinfo=timezone.utc)
            self.add_run(stamp.strftime("%Y%m%dT%H%M%SZ"),
                         [snapshot(0.5, at=stamp + timedelta(minutes=10))])

    def state(self, limits=None, fires=10, improve_started=()):
        started = list(improve_started)
        return guard.account(self.tree, limits or self.WIDE, NOW,
                             (fires + len(started), 0), (len(started), 0),
                             since=NOW - guard.WINDOW, improve_started=started)

    @staticmethod
    def old_room(state):
        """`room` as it was before 2026-11-01."""
        return state["cap"] - state["spent"] - state["pending"]

    def test_the_2026_11_01_shape_is_no_longer_refused(self):
        self.week()
        state = self.state(improve_started=[self.SNAP - timedelta(days=1)] * 8)
        self.assertEqual(state["improve_covered"], 8)
        self.assertAlmostEqual(state["spent"], 10 * RESERVE, places=12)
        # The eight covered fires are held at the whole 72-point reading.
        self.assertAlmostEqual(state["pending"], 0.72, places=12)
        self.assertLess(self.old_room(state), RESERVE)  # the old math refused
        # Everything here is inside the reading: it bounds the whole spend.
        self.assertAlmostEqual(state["bound"], 0.72, places=12)
        self.assertAlmostEqual(state["committed"], 0.72, places=12)
        self.assertAlmostEqual(guard.room(state), 1.0 - 0.72, places=12)
        self.assertEqual(guard.fits(state), 8)
        self.assertIsNone(guard.check(state, "eval"))
        self.assertIn("; the account reading bounds committed use at 72.0 points",
                      guard.describe(state))

    def test_main_allows_the_fire_the_old_math_refused(self):
        self.week()
        path = self.tree / "budget.yml"
        path.write_text(VALID_BUDGET.replace("weekly_cap: 0.30", "weekly_cap: 1.0")
                        .replace("stop_when_account_above: 0.80",
                                 "stop_when_account_above: 1.0"),
                        encoding="utf-8")
        starts = [self.SNAP - timedelta(days=1)] * 8
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = guard.main(["fits", "--results-tree", str(self.tree),
                               "--budget", str(path)], now=NOW,
                              fire_count=lambda now: (18, 0),
                              improve_count=lambda now: (8, 0),
                              improve_starts=lambda now: starts)
        self.assertEqual(code, 0)
        self.assertIn("\nfires=8\n", out.getvalue())

    def test_inside_reading_needs_every_snapshot_readable_and_not_after_it(self):
        at = self.SNAP
        cases = {
            "all before": ([snapshot(0.1, at=at - timedelta(hours=2)),
                            snapshot(0.1, at=at - timedelta(seconds=1))], True),
            "one after": ([snapshot(0.1, at=at - timedelta(hours=2)),
                           snapshot(0.1, at=at + timedelta(seconds=1))], False),
            "unreadable time": ([{"at": "yesterday"}], False),
            "no snapshot": ([], False),
            "no meter": (None, False),
        }
        for index, (name, (snaps, inside)) in enumerate(cases.items()):
            with self.subTest(case=name):
                run = self.add_run(f"20261019T0{index}0000Z", snaps)
                self.assertIs(guard.inside_reading(run, at), inside)
        bad = self.tree / "routine-results" / "20261019T090000Z-a1b2c3" / "summary.json"
        bad.parent.mkdir(parents=True)
        bad.write_text("{not json", encoding="utf-8")
        self.assertFalse(guard.inside_reading(bad.parent, at))

    def test_runs_outside_the_reading_are_charged_in_full_in_the_bound(self):
        self.week(runs=1)
        # No snapshot: its use may be after the reading, its cost in full.
        self.add_run("20261020T120000Z", None, delta=0.04)
        # Inside, but started under PENDING_FULL_HOLD before the reading: its
        # last call can end after it, so the overrun.
        self.add_run("20261020T140000Z", [snapshot(0.5, at=self.SNAP - timedelta(minutes=5))],
                     delta=0.02)
        state = self.state(fires=3)
        self.assertAlmostEqual(state["bound"], 0.72 + (0.04 + 0.005) + 0.005, places=12)
        # Above spent plus pending here, so it changes nothing.
        self.assertAlmostEqual(state["committed"], state["spent"] + state["pending"],
                               places=12)

    def test_uncovered_improve_fires_and_eval_pending_keep_their_full_charge(self):
        self.week()
        newer = self.SNAP - guard.IMPROVE_MAX_RUN + timedelta(seconds=1)
        # Two eval fires without results (old: the overrun each), one improve
        # fire the reading does not cover.
        state = self.state(fires=12, improve_started=[newer])
        self.assertEqual(state["improve_covered"], 0)
        self.assertAlmostEqual(
            state["bound"], 0.72 + 2 * 0.005 + state["improve_charge"], places=12)

    def test_no_usable_snapshot_leaves_the_accounting_unchanged(self):
        self.week()
        stale = NOW + timedelta(hours=1)  # ahead of the clock: not read
        self.add_run("20261020T150000Z", [snapshot(0.01, at=stale)], delta=0.02)
        state = self.state(improve_started=[NOW - timedelta(days=1)])
        self.assertIsNone(state["account_used"])
        self.assertIsNone(state["bound"])
        self.assertEqual(state["committed"], state["spent"] + state["pending"])
        self.assertAlmostEqual(guard.room(state), self.old_room(state), places=12)
        self.assertNotIn("bounds committed use", guard.describe(state))

    def test_heavy_owner_use_leaves_the_cap_as_it_was(self):
        # A normal week: the reading holds much more than the evals spent.
        self.add_run("20261020T100000Z", [snapshot(0.40, at=self.SNAP)], delta=0.02)
        state = self.state(limits=LIMITS, fires=3)
        self.assertGreater(state["bound"], state["spent"] + state["pending"])
        self.assertEqual(state["committed"], state["spent"] + state["pending"])
        self.assertAlmostEqual(guard.room(state), self.old_room(state), places=12)
        # Well under the stop, so the stop does not bind either.
        self.assertGreater(state["stop_left"], guard.room(state))
        self.assertEqual(guard.fits(state),
                         int((self.old_room(state) + guard.EPSILON) // RESERVE))


# ---------------------------------------------------------------------------
# The workflows run it

def load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


class WorkflowTests(unittest.TestCase):

    RESULTS_CHECKOUT = {"ref": "persistent/eval-results", "path": "eval-results-branch",
                        "persist-credentials": False, "sparse-checkout": "routine-results\nspend\n"}

    def assert_results_checkout(self, step, workflow: str) -> None:
        self.assertTrue(step["uses"].startswith("actions/checkout@"))
        self.assertIsNone(lock_problem(step["uses"], workflow))
        self.assertEqual(step["with"], self.RESULTS_CHECKOUT)

    def test_the_fire_workflow_checks_the_allowance_before_it_fires(self):
        doc = load("routine-eval-fire.yml")
        self.assertEqual(doc["permissions"], {"contents": "read", "actions": "read"})
        steps = doc["jobs"]["fire"]["steps"]
        names = [s.get("name") for s in steps]
        ids = [s.get("id") for s in steps]
        at = ids.index("allowance")
        step = steps[at]
        # Every mode: no `if:`; the job token only, never the bearer.
        self.assertNotIn("if", step)
        self.assertEqual(step["env"], {"GH_TOKEN": "${{ github.token }}",
                                       "MODE": "${{ steps.validate.outputs.mode }}",
                                       "OWNER_OVERRIDE":
                                           "${{ steps.validate.outputs.owner_override }}"})
        # The owner's one-fire override (#1255) skips the guard only after the
        # eval pause has been asked.
        run = step["run"]
        self.assertLess(run.index("eval-pause"), run.index('"${OWNER_OVERRIDE:-false}" = true'))
        self.assertLess(run.index('"${OWNER_OVERRIDE:-false}" = true'),
                        run.index("allowance_guard.py check"))
        self.assertIn("python3 scripts/allowance_guard.py check "
                      "--results-tree eval-results-branch --mode \"$MODE\"", step["run"])
        self.assertLess(ids.index("validate"), at)
        self.assertLess(at, ids.index("snapshot"))
        self.assertLess(at, names.index("Fire the eval routine"))
        checkout = names.index("Check out persistent/eval-results (the ingested runs)")
        self.assertLess(checkout, at)
        self.assert_results_checkout(steps[checkout], "routine-eval-fire.yml")
        # The SHA this file already pins for its default-branch checkout.
        self.assertEqual(steps[checkout]["uses"], steps[0]["uses"])

    def test_the_weekly_plan_reads_the_results_and_skips_an_empty_dispatch(self):
        jobs = load("routine-eval-weekly.yml")["jobs"]
        self.assertEqual(jobs["plan"]["permissions"]["actions"], "read")
        steps = jobs["plan"]["steps"]
        ids = [s.get("id") for s in steps]
        names = [s.get("name") for s in steps]
        checkout = names.index("Check out persistent/eval-results (the ingested runs)")
        self.assertLess(checkout, ids.index("plan"))
        # The whole branch: the planner reads the usage census beside the runs.
        self.assertEqual(steps[checkout]["with"],
                         {"ref": "persistent/eval-results", "path": "eval-results-branch",
                          "persist-credentials": False})
        self.assertEqual(steps[checkout]["uses"], steps[0]["uses"])
        plan = steps[ids.index("plan")]
        self.assertIn("--results-tree eval-results-branch", plan["run"])
        self.assertEqual(plan["env"]["GH_TOKEN"], "${{ github.token }}")
        self.assertEqual(jobs["plan"]["outputs"]["count"], "${{ steps.plan.outputs.count }}")
        self.assertTrue(jobs["dispatch"]["if"].endswith(
            "&& needs.plan.outputs.count != '0'"))

    def test_the_docs_describe_the_three_layers(self):
        text = (ROOT / "docs" / "how-it-works.md").read_text(encoding="utf-8")
        self.assertIn("\n### The weekly allowance guard\n", text)
        for name in ("evals/budget.yml", "scripts/allowance_guard.py",
                     "scripts/local_eval.py"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()


class WeekWindowTests(unittest.TestCase):
    """The cap's window is the account's allowance week (the owner, 2026-10-26),
    a fixed instant every seven days, so daylight saving does not move it."""

    def at(self, *args):
        return datetime(*args, tzinfo=timezone.utc)

    def test_the_window_starts_at_the_last_reset(self):
        cases = {
            self.at(2026, 10, 26, 17, 0): self.at(2026, 10, 26, 17, 0),
            self.at(2026, 10, 26, 16, 59, 59): self.at(2026, 10, 19, 17, 0),
            self.at(2026, 10, 20, 15, 30): self.at(2026, 10, 19, 17, 0),
            # After US clocks fall back on 2026-11-01 the reset reads 12 PM
            # Eastern, and is the same UTC instant.
            self.at(2026, 11, 3, 9, 0): self.at(2026, 11, 2, 17, 0),
            # Before the anchor, whole weeks back from it.
            self.at(2026, 9, 1, 0, 0): self.at(2026, 8, 31, 17, 0),
        }
        for now, start in cases.items():
            with self.subTest(now=now.isoformat()):
                self.assertEqual(guard.window_start(now), start)

    def test_a_manual_reset_restarts_the_window_until_the_next_monday(self):
        reset = self.at(2026, 11, 4, 18, 15)
        self.assertIn(reset, guard.account_week.manual_resets())
        cases = {
            self.at(2026, 11, 4, 18, 14, 59): self.at(2026, 11, 2, 17, 0),
            reset: reset,
            self.at(2026, 11, 7, 0, 0): reset,
            self.at(2026, 11, 9, 16, 59, 59): reset,
            self.at(2026, 11, 9, 17, 0): self.at(2026, 11, 9, 17, 0),
        }
        for now, start in cases.items():
            with self.subTest(now=now.isoformat()):
                self.assertEqual(guard.window_start(now), start)

    def test_the_window_is_never_longer_than_seven_days(self):
        now = self.at(2026, 10, 26, 16, 59, 59)
        self.assertLessEqual(now - guard.window_start(now), guard.WINDOW)
        self.assertEqual(guard.window_start(now).weekday(), 0)

    def test_the_default_window_is_the_accounts_week(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            for stamp in ("20261019T165900Z", "20261019T170000Z"):
                (tree / "routine-results" / f"{stamp}-ab12cd").mkdir(parents=True)
            runs = guard.ingested_runs(tree, NOW, guard.window_start(NOW))
            self.assertEqual([r.name for r in runs], ["20261019T170000Z-ab12cd"])


class ImproveCapTests(unittest.TestCase):
    """#572, 2026-11-02: eight improve and guidance-improve fires in the week
    of 2026-10-26, every one dispatched by hand or by an agent, each passed
    the room test alone and together held more than the whole cap. The guard
    now caps them at the owner's 0.20 share of weekly_cap, with a floor of one per
    kind per account week."""

    def setUp(self):
        # Pins the cap, stop and improve math, not the pace hold (PaceHoldTests).
        self.enterContext(mock.patch.object(guard, "ahead_of_pace", return_value=False))
        self.tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)

    @staticmethod
    def state(charge, by_kind=None, in_flight=None, cap=0.30):
        return {"cap": cap, "spent": 0.0, "pending": 0.0,
                "reservation": RESERVE, "improve_charge": charge, "runs": 0,
                "improve_by_kind": by_kind or {}, "improve_in_flight": in_flight or {}}

    def test_a_share_of_none_still_allows_one_fire_of_each_kind(self):
        # 0.20 x 0.30 = 0.06 < 0.20: the share allows no fire at all.
        self.assertEqual(guard.improve_numbers(self.state(0.20), "improve"), (0, 0, 0))
        for mode in guard.IMPROVE_MODES:
            with self.subTest(mode=mode):
                self.assertTrue(guard.improve_cap(self.state(0.20), mode))
        skill_used = self.state(0.20, {"improve": 1})
        self.assertFalse(guard.improve_cap(skill_used, "improve"))
        self.assertTrue(guard.improve_cap(skill_used, "guidance-improve"))
        both = self.state(0.20, {"improve": 1}, {"guidance-improve": 1})
        self.assertFalse(guard.improve_cap(both, "guidance-improve"))

    def test_the_share_sets_how_many_go_together(self):
        # 0.20 x 0.30 / 0.02 = 3 fires of both kinds together.
        self.assertEqual(guard.improve_numbers(self.state(0.02, {"improve": 2}), "improve"),
                         (3, 2, 2))
        self.assertTrue(guard.improve_cap(self.state(0.02, {"improve": 2}), "improve"))
        full = self.state(0.02, {"improve": 2}, {"improve": 1})
        self.assertFalse(guard.improve_cap(full, "improve"))
        # Its kind's floor still lets the first guidance-improve fire go.
        self.assertTrue(guard.improve_cap(full, "guidance-improve"))
        # The cap follows weekly_cap as configured: a raise loosens it.
        self.assertTrue(guard.improve_cap({**full, "cap": 0.40}, "improve"))

    def test_a_charge_of_zero_sets_no_limit(self):
        state = self.state(0.0, {"improve": 50, "guidance-improve": 50})
        self.assertEqual(guard.improve_numbers(state, "improve"), (None, 100, 50))
        self.assertTrue(guard.improve_cap(state, "improve"))
        self.assertIsNone(guard.check(state, "improve"))

    def test_a_hand_built_state_without_counts_has_none_used(self):
        state = self.state(0.20)
        del state["improve_by_kind"], state["improve_in_flight"]
        self.assertEqual(guard.improve_numbers(state, "guidance-improve"), (0, 0, 0))

    def test_not_completed_fires_count_below_the_own_run_id_only(self):
        since = NOW - timedelta(days=1)
        t = NOW - timedelta(hours=1)

        def row(n, title, when, status="completed", conclusion="success"):
            stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            return {"id": n, "display_title": title, "status": status,
                    "conclusion": conclusion, "created_at": stamp,
                    "run_started_at": stamp, "updated_at": stamp}
        runs = [row(2, "Fire eval routine: improve a ", t),
                row(3, "Fire eval routine: guidance-improve sec ", t, "in_progress", None),
                row(4, "Fire eval routine: improve a ", t, "completed", "failure"),
                row(5, "Fire eval routine: improve b ", t, "queued", None),
                row(10, "Fire eval routine: improve c ", t, "in_progress", None),
                row(15, "Fire eval routine: improve d ", t, "queued", None),
                row(6, "Fire eval routine: eval evals/x m", t, "in_progress", None),
                # Before the window: neither a success nor one in flight counts.
                row(1, "Fire eval routine: improve a ", since - timedelta(minutes=1)),
                row(7, "Fire eval routine: guidance-improve sec ",
                    since - timedelta(minutes=1), "in_progress", None)]
        # Run 10 is this run: it and the later-dispatched 15 do not count.
        self.assertEqual(guard.improve_kind_counts(runs, NOW, since, own_id=10),
                         ({"improve": 1, "guidance-improve": 0},
                          {"improve": 1, "guidance-improve": 1}))
        # The planner has no own run: every not-completed fire counts.
        self.assertEqual(guard.improve_kind_counts(runs, NOW, since)[1],
                         {"improve": 3, "guidance-improve": 1})

    def test_the_live_fetch_passes_the_own_run_id(self):
        t = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        runs = [{"id": n, "display_title": "Fire eval routine: improve a ",
                 "status": "in_progress", "conclusion": None, "created_at": t,
                 "run_started_at": t, "updated_at": t} for n in (9, 10)]
        with mock.patch.object(guard, "_live_improve_runs", return_value=runs), \
                mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "10"}):
            got = guard._live_improve_both(NOW, NOW - timedelta(days=1))
        self.assertEqual(got[3][1], {"improve": 1, "guidance-improve": 0})

    def test_account_stores_the_counts_and_refuses_bad_ones(self):
        state = guard.account(self.tree, LIMITS, NOW, (2, 0), (2, 0),
                              improve_by_kind={"improve": 2},
                              improve_in_flight={"guidance-improve": 1})
        self.assertEqual((state["improve_by_kind"], state["improve_in_flight"]),
                         ({"improve": 2, "guidance-improve": 0},
                          {"improve": 0, "guidance-improve": 1}))
        self.assertIn("; improve cap 0, used 3", guard.describe(state))
        for bad in ({"improve": -1}, {"improve": True}, {"eval": 1}, [1]):
            with self.subTest(bad=bad):
                with self.assertRaises(guard.GuardError):
                    guard.account(self.tree, LIMITS, NOW, (0, 0), improve_by_kind=bad)

    def run_main(self, mode, kinds, improve=(1, 0)):
        budget = self.tree / "budget.yml"
        budget.write_text(VALID_BUDGET, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = guard.main(["check", "--results-tree", str(self.tree),
                               "--budget", str(budget), "--mode", mode],
                              now=NOW, fire_count=lambda now: improve,
                              improve_count=lambda now: improve,
                              improve_kinds=lambda now: kinds)
        return code, out.getvalue().splitlines()

    def test_a_capped_fire_exits_3_with_one_numbers_only_line(self):
        # Nothing measured: the charge is 8 x 0.035 = 0.28, so the share
        # (0.06) allows none, and this kind's floor is used. The room is not
        # what refuses it: no improve fire is held here.
        code, lines = self.run_main("improve", ({"improve": 1}, {}), improve=(0, 0))
        self.assertEqual(code, guard.REFUSED_EXIT)
        refusal = guard.IMPROVE_CAP_REFUSAL.format(allowed=0, used=1, mine=1)
        self.assertEqual(lines[-1], refusal)
        self.assertEqual(sum(1 for line in lines if line.startswith("::error::")), 1)
        self.assertNotIn(guard.REFUSAL, lines)
        self.assertNotRegex(refusal, r"improve a|sec")

    def test_eval_scaffold_and_draft_fires_are_not_capped(self):
        state = self.state(0.20, {"improve": 5, "guidance-improve": 5})
        for mode in ("eval", "scaffold", "draft"):
            with self.subTest(mode=mode):
                self.assertIsNone(guard.check(state, mode))
        for mode in ("eval", "scaffold", "draft"):
            with self.subTest(main=mode):
                self.assertEqual(self.run_main(mode, ({"improve": 5}, {}),
                                               improve=(0, 0))[0], 0)


class StopLimitTests(unittest.TestCase):
    """the owner, 2026-11-01, "Unify the limit": the guard found 22.5 points of
    room under a 100-point cap while the account was past the 80% in-run
    stop, so every fire it allowed stopped on its first reading. The stop is
    now a fire limit too."""

    SNAP = ReadingBoundTests.SNAP
    CAPPED = {**LIMITS, "weekly_cap": 1.0}  # stop 0.80

    setUp = ReadingBoundTests.setUp
    add_run = ReadingBoundTests.add_run
    week = ReadingBoundTests.week
    state = ReadingBoundTests.state

    def test_past_the_stop_no_fire_fits(self):
        self.week(used=0.82)
        state = self.state(limits=self.CAPPED)
        self.assertLess(state["stop_left"], 0)
        self.assertLessEqual(guard.room(state), 0)
        self.assertEqual(guard.fits(state), 0)
        self.assertIsNotNone(guard.check(state, "eval"))
        # Refused by the stop, not the improve cap (#572): nothing is counted.
        self.assertEqual(guard.check(state, "improve"), guard.REFUSAL)
        self.assertIn("0.0 below the 80.0% stop", guard.describe(state))

    def test_below_the_stop_room_is_what_is_left_under_it(self):
        self.week(used=0.72)
        state = self.state(limits=self.CAPPED)
        self.assertAlmostEqual(state["stop_left"], 0.80 - state["bound"], places=12)
        self.assertAlmostEqual(guard.room(state), state["stop_left"], places=12)
        self.assertEqual(guard.fits(state), 2)

    def test_raising_the_stop_raises_the_room(self):
        self.week(used=0.82)
        state = self.state(limits={**self.CAPPED, "stop_when_account_above": 0.95})
        self.assertAlmostEqual(guard.room(state), 0.95 - state["bound"], places=12)
        self.assertEqual(guard.fits(state), 3)

    def test_no_refresh_fire_past_the_stop(self):
        self.week(used=0.82)
        finished = NOW - guard.IMPROVE_MAX_RUN - timedelta(minutes=1)
        state = self.state(limits=self.CAPPED, improve_started=[finished])
        self.assertTrue(state["improve_finished"])
        self.assertFalse(guard.refresh(state))
        # The same shape under the stop may still refresh.
        under = self.state(limits={**self.CAPPED, "stop_when_account_above": 1.0},
                           improve_started=[finished])
        self.assertTrue(guard.refresh(under))

    def test_no_usable_reading_leaves_only_the_in_run_stop(self):
        self.week()
        stale = NOW + timedelta(hours=1)
        self.add_run("20261020T150000Z", [snapshot(0.99, at=stale)], delta=0.02)
        state = self.state(limits=self.CAPPED)
        self.assertIsNone(state["stop_left"])
        self.assertAlmostEqual(guard.room(state),
                               state["cap"] - state["spent"] - state["pending"], places=12)



class FiresWithoutResultsTests(unittest.TestCase):
    """2026-11-01 10:40 UTC: the account read 84% and the stop was 95%, but
    the bound charged 15 fires without results that had stopped hours before
    the reading (7.5 points it already held), so three fires were refused 3
    points under the stop. With the fires' start times, the bound charges
    only the fires the reading cannot hold."""

    SNAP = ReadingBoundTests.SNAP
    LIMITS = {**LIMITS, "weekly_cap": 1.0, "stop_when_account_above": 0.95}

    setUp = ReadingBoundTests.setUp
    add_run = ReadingBoundTests.add_run
    week = ReadingBoundTests.week

    def state(self, eval_started, fires=None, recent=0):
        fires = len(eval_started) if fires is None else fires
        return guard.account(self.tree, self.LIMITS, NOW, (fires, recent), (0, 0),
                             since=NOW - guard.WINDOW, eval_started=eval_started)

    def test_old_fires_without_results_are_inside_the_reading(self):
        self.week(used=0.84, runs=10)
        old = [self.SNAP - timedelta(hours=4)] * 16
        without = self.state(None, fires=26)
        self.assertAlmostEqual(without["bound"], 0.84 + 16 * 0.005, places=12)
        self.assertEqual(guard.fits(without), 0)  # the refusal
        state = self.state([datetime(2026, 10, 20, h, tzinfo=timezone.utc)
                            for h in range(10)] + old)
        self.assertAlmostEqual(state["bound"], 0.84, places=12)
        self.assertAlmostEqual(state["stop_left"], 0.11, places=12)
        self.assertEqual(guard.fits(state), 3)

    def test_fires_after_the_cut_without_results_keep_their_charge(self):
        self.week(used=0.84, runs=10)
        late = self.SNAP - guard.PENDING_FULL_HOLD + timedelta(minutes=1)
        recent = NOW - timedelta(minutes=5)
        starts = [datetime(2026, 10, 20, h, tzinfo=timezone.utc) for h in range(10)]
        state = self.state(starts + [late, recent], recent=1)
        # The late one stopped or finished: the overrun; the recent one: in full.
        self.assertAlmostEqual(state["bound"], 0.84 + 0.005 + RESERVE, places=12)

    def test_a_late_ingested_run_accounts_for_its_fire(self):
        self.week(used=0.84, runs=10)
        stamp = self.SNAP - timedelta(minutes=10)
        self.add_run(stamp.strftime("%Y%m%dT%H%M%SZ"),
                     [snapshot(0.84, at=self.SNAP - timedelta(minutes=1))], delta=0.01)
        starts = [datetime(2026, 10, 20, h, tzinfo=timezone.utc) for h in range(10)]
        state = self.state(starts + [stamp])
        # Inside the reading but maybe running at it: the overrun, once.
        self.assertAlmostEqual(state["bound"], 0.84 + 0.005, places=12)

    def test_eval_fire_starts_leave_out_improve_and_failed_fires(self):
        def row(i, title, conclusion="success"):
            return {"id": i, "display_title": title, "conclusion": conclusion,
                    "status": "completed", "run_started_at": "2026-10-20T10:00:00Z",
                    "created_at": "2026-10-20T10:00:00Z", "updated_at": "2026-10-20T10:20:00Z"}
        runs = [row(1, "Fire eval routine: eval evals/a claude-sonnet-5-5"),
                row(2, "Fire eval routine: improve writing-adrs"),
                row(3, "Fire eval routine: eval evals/b claude-sonnet-5-5", "failure")]
        starts = guard.eval_fire_starts(runs, NOW)
        self.assertEqual(starts, [datetime(2026, 10, 20, 10, tzinfo=timezone.utc)])

    def test_naive_start_times_are_refused(self):
        with self.assertRaises(guard.GuardError):
            self.state([datetime(2026, 10, 20, 10)])


class EndedRunTests(unittest.TestCase):
    """2026-11-01 13:54 UTC: seven one-minute runs inside the 85% reading,
    all ended before it, were each charged the overrun as if still running,
    3.5 points that kept the next fire out."""

    SNAP = ReadingBoundTests.SNAP

    setUp = ReadingBoundTests.setUp
    add_run = ReadingBoundTests.add_run
    week = ReadingBoundTests.week
    state = FiresWithoutResultsTests.state
    LIMITS = FiresWithoutResultsTests.LIMITS

    def late_run(self, ended):
        stamp = self.SNAP - timedelta(minutes=10)
        run = self.tree / "routine-results" / f"{stamp.strftime('%Y%m%dT%H%M%SZ')}-a1b2c3"
        for arm in ("with_skill", "without_skill"):
            path = run / "k" / "t" / arm / "summary.json"
            path.parent.mkdir(parents=True)
            block = usage_block(0.0)
            block["measured"]["meter"] = {
                "snapshots": [snapshot(0.84, at=self.SNAP - timedelta(minutes=9))],
                "omitted": 0}
            if ended is not None:
                block["ended_at"] = ended.strftime("%Y-%m-%dT%H:%M:%SZ")
            path.write_text(json.dumps({"arm": arm, "usage": block}), encoding="utf-8")
        return run, stamp

    def starts(self, stamp):
        return [datetime(2026, 10, 20, h, tzinfo=timezone.utc) for h in range(10)] + [stamp]

    def test_a_run_that_ended_before_the_reading_has_no_overrun(self):
        self.week(used=0.84, runs=10)
        run, stamp = self.late_run(self.SNAP - timedelta(minutes=8))
        self.assertTrue(guard.ended_before(run, self.SNAP))
        self.assertAlmostEqual(self.state(self.starts(stamp))["bound"], 0.84, places=12)

    def test_a_run_that_ended_after_or_says_nothing_keeps_it(self):
        for ended in (self.SNAP + timedelta(seconds=1), None):
            with self.subTest(ended=ended):
                shutil.rmtree(self.tree / "routine-results", ignore_errors=True)
                self.week(used=0.84, runs=10)
                run, stamp = self.late_run(ended)
                self.assertFalse(guard.ended_before(run, self.SNAP))
                self.assertAlmostEqual(self.state(self.starts(stamp))["bound"],
                                       0.84 + 0.005, places=12)
