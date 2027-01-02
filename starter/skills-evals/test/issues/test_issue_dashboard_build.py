"""dashboard/build.py: every snapshot dataset comes from a read or the owner's config.

Invented data only (example-owner, thread-000N). Deterministic: every build
passes --now.
"""
import dataclasses
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "dashboard"
spec = importlib.util.spec_from_file_location("dashboard_build", DASH / "build.py")
build = importlib.util.module_from_spec(spec)
sys.modules["dashboard_build"] = build
spec.loader.exec_module(build)
import allowance_points  # noqa: E402 - harness/, put on sys.path by the dashboard build's imports

NOW = datetime(2026, 1, 6, 13, 0, tzinfo=timezone.utc)
SITE = {"thread_url": "https://claude.ai/code/project/p?thread=", "thread_titles": {}}


def summary(arm, passed, total, **extra):
    return {"arm": arm, "n": 3, "models_used": ["claude-sonnet-9-9"],
            "aggregate": {"objective": {"mean_passed": passed, "mean_total": total}, "cost_usd": {"sum": 1.0}},
            **extra}


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def make_results(tmp_path):
    """A results branch with one paired run, one bare run, one guidance run and one usage file."""
    er = tmp_path / "results"
    paired = er / "routine-results" / "20260105T120000Z-aaaaaa" / "writing-adrs" / "ts"
    write(paired / "with_skill" / "summary.json", summary("with_skill", 9, 10))
    write(paired / "without_skill" / "summary.json", summary("without_skill", 6, 10))
    (paired / "report.md").write_text("report")
    bare = er / "routine-results" / "20260105T130000Z-bbbbbb" / "writing-adrs" / "ts"
    write(bare / "without_skill" / "summary.json", summary("without_skill", 5, 10))
    (bare / "report.md").write_text("report")
    guide = er / "routine-results" / "20260105T140000Z-cccccc" / "guidance" / "links" / "ts"
    one = {"objective_checks": [{"passed": True}, {"passed": False}], "models_used": ["claude-opus-9-9"],
           "section": "links", "fixture_name": "handoff"}
    write(guide / "with_guidance_full" / "summary.json", {"arm": "with_guidance_full", **one})
    write(guide / "with_guidance_full_minus_section" / "summary.json",
          {"arm": "with_guidance_full_minus_section", **one,
           "objective_checks": [{"passed": False}, {"passed": False}]})
    (guide / "report.md").write_text("report")
    write(er / "usage" / "weekly-local.json", {
        "schema": 1, "generated_at": "2026-01-05T00:00:00Z",
        "sources": [{"surface": "local", "scope": "transcripts", "from": "a", "to": "b", "sessions_scanned": 4},
                    {"surface": "local", "scope": "hooks", "from": "a", "to": "b", "runs_scanned": 9},
                    {"surface": "cloud", "scope": "guidance-records", "from": "a", "to": "b", "records_scanned": 3}],
        "rows": [{"week": "2026-01-05", "kind": "hook", "name": "all", "invocations": 7},
                 {"week": "2026-01-05", "kind": "skill", "name": "writing-adrs", "invocations": 2}]})
    write(er / "explorer" / "latest.json", {"schema_version": 1, "generated_at": "2026-01-05T00:00:00Z",
                                           "skills": [], "guidance": {"sections": []}})
    return er




def routine(**kw):
    return {"name": "R", "what": "w", "schedule": "s", "note": "", "link": None, **kw}


class DashboardBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.results = make_results(self.tmp)

    def test_eval_rows_pairs_bare_and_guidance(self):
        rows, bare = build.eval_rows(str(self.results), "https://example.com/r/")
        by_skill = {r["skill"]: r for r in rows}
        self.assertEqual((by_skill["writing-adrs"]["with_skill"], by_skill["writing-adrs"]["gain"]), (9, 3))
        self.assertEqual((by_skill["guidance/links"]["with_skill"], by_skill["guidance/links"]["without_skill"]), (1, 0))
        self.assertEqual(by_skill["guidance/links"]["fixture"], "guidance/links/handoff")
        self.assertEqual([b["bare"] for b in bare], [5])
        # The bare run sits beside the newest paired run of the same test and model.
        self.assertEqual((bare[0]["with_share"], bare[0]["without_share"]), (0.9, 0.6))
        self.assertTrue(by_skill["writing-adrs"]["report_url"].startswith("https://example.com/r/routine-results/"))

    def test_guidance_runs_under_results_are_read_once_and_only_when_asked(self):
        # 2026-12-08: a section's "every scored run" table read routine-results/
        # only, so 702 guidance rows were listed where the gate counted 1,207.
        import eval_facts
        one = {"objective_checks": [{"passed": True}, {"passed": True}], "models_used": ["claude-opus-9-9"],
               "section": "links", "fixture_name": "handoff"}
        def guidance_run(base):
            write(base / "with_guidance_full" / "summary.json", {"arm": "with_guidance_full", **one})
            write(base / "with_guidance_full_minus_section" / "summary.json",
                  {"arm": "with_guidance_full_minus_section", **one,
                   "objective_checks": [{"passed": True}, {"passed": False}]})
            (base / "report.md").write_text("report")
        guidance_run(self.results / "results" / "guidance" / "links" / "20260104T090000Z")
        # A folder under results/ that is not a bare stamp is not a run.
        guidance_run(self.results / "results" / "guidance" / "links" / "ts")
        # A skill run under results/ is not read: only a guidance section's pair.
        write(self.results / "results" / "writing-adrs" / "20260104T080000Z" / "with_skill" / "summary.json",
              summary("with_skill", 9, 10))
        def guided(on):
            rows, _ = eval_facts.scored_runs(str(self.results), "https://example.com/r/", guidance_results=on)
            return [r for r in rows if r["skill"] == "guidance/links"]
        self.assertEqual(len(guided(False)), 1, "off by default: the dashboard's spend panel")
        both = guided(True)
        self.assertEqual([r["run_id"] for r in both], ["20260105T140000Z-cccccc", "20260104T090000Z"])
        extra = both[1]
        self.assertEqual((extra["fired_at"], extra["with_skill"], extra["without_skill"]),
                         ("2026-01-04T09:00:00Z", 2, 1))
        self.assertEqual(extra["report_url"],
                         "https://example.com/r/results/guidance/links/20260104T090000Z/report.md")
        rows, _ = eval_facts.scored_runs(str(self.results), "https://example.com/r/", guidance_results=True)
        self.assertEqual(sorted(r["skill"] for r in rows), ["guidance/links", "guidance/links", "writing-adrs"])
        # And a copy of a stamped results run inside routine-results is read once.
        copy = self.results / "routine-results" / "20260104T090000Z-dddddd" / "guidance" / "links" / "20260104T090000Z"
        guidance_run(copy)
        self.assertEqual([r["run_id"] for r in guided(True)],
                         ["20260105T140000Z-cccccc", "20260104T090000Z-dddddd"])

    def test_empty_results_get_placeholder_rows(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        rows, bare = build.eval_rows(str(empty), "x/")
        self.assertEqual(([r["run_id"] for r in rows], [r["run_id"] for r in bare]), (["none"], ["none"]))
        rows, sources, digests = build.usage(str(empty))
        self.assertEqual((rows[0]["kind"], sources[0]["file"], digests[0]["digest"]),
                         ("none", "none", "none"))

    def test_usage_keeps_the_weekly_total_apart(self):
        rows, sources, _digests = build.usage(str(self.results))
        self.assertEqual({r["kind"] for r in rows}, {"hook_all", "skill"})

    def test_usage_rows_carry_no_ci_repo_outcomes(self):
        """The pull request outcomes by repo had no panel left (every repo, loop or not), so no row or key carries them."""
        path = self.results / "usage" / "weekly-ci.json"
        doc = json.loads(path.read_text()) if path.exists() else {"schema": 1, "sources": [], "rows": []}
        doc["rows"].append({"week": "2026-01-05", "kind": "repo", "name": "example-owner/r", "repo": "example-owner/r",
                            "outcome": {"prs_opened": 3, "prs_merged": 2}})
        write(path, doc)
        rows, _, _ = build.usage(str(self.results))
        self.assertNotIn("repo", {r["kind"] for r in rows})
        self.assertFalse({"prs_opened", "prs_merged", "ci_red_after"} & set().union(*(r.keys() for r in rows)))
        self.assertFalse(hasattr(build, "OUTCOME_KEYS"))

    def test_usage_sources_carry_each_producers_read_count_and_unit(self):
        _, sources, _ = build.usage(str(self.results))
        self.assertEqual([(s["scanned"], s["scanned_unit"]) for s in sources], [(4, "sessions"), (9, "git hook runs"), (3, "cloud sessions")])
        self.assertEqual(len({s["key"] for s in sources}), 3)

    def test_skill_digest_rows_go_to_their_own_dataset_and_leave_the_totals_alone(self):
        """#562: a skill-digest row is a second view of the same uses."""
        before, _, _ = build.usage(str(self.results))
        path = self.results / "usage" / "weekly-local.json"
        doc = json.loads(path.read_text())
        doc["rows"].append({"week": "2026-01-05", "kind": "skill-digest", "name": "writing-adrs",
                            "repo": "example-owner/r", "surface": "local", "invocations": 2,
                            "sessions": 1, "digest": "abcdef012345"})
        doc["sources"].append({"surface": "local", "scope": "skill-records", "from": "a", "to": "b",
                               "events_scanned": 2})
        write(path, doc)
        rows, sources, digests = build.usage(str(self.results))
        self.assertEqual(rows, before)
        self.assertEqual([(d["name"], d["digest"], d["invocations"]) for d in digests],
                         [("writing-adrs", "abcdef012345", 2)])
        self.assertEqual((sources[-1]["scanned"], sources[-1]["scanned_unit"]), (2, "skill uses"))
        self.assertEqual(len({s["key"] for s in sources}), len(sources))

    def test_usage_refuses_an_unknown_schema(self):
        write(self.tmp / "u" / "usage" / "weekly-x.json", {"schema": 2})
        with self.assertRaises(SystemExit):
            build.usage(str(self.tmp / "u"))

    def test_threads_say_waiting_on_you_and_take_title_overrides(self):
        site = {**SITE, "thread_titles": {"t2": "Renamed"}}
        rows = build.threads([
            {"thread_id": "t1", "title": "A", "state": "blocked", "last_activity_at": "2026-01-05T00:00:00Z"},
            {"thread_id": "t2", "title": "B", "state": "done", "last_activity_at": "2026-01-06T00:00:00Z"}], site)
        self.assertEqual([r["title"] for r in rows], ["Renamed", "A"])
        self.assertEqual(rows[1]["state"], "Waiting on you")
        self.assertEqual(rows[1]["link"], SITE["thread_url"] + "t1")

    def test_a_resolved_thread_is_done_and_an_unresolved_review_ready_one_waits_on_the_owner(self):
        rows = build.threads([
            {"thread_id": "a", "title": "Resolved blocked", "state": "blocked", "resolved": True},
            {"thread_id": "b", "title": "Resolved ready", "state": "review_ready", "resolved": True},
            {"thread_id": "c", "title": "Ready", "state": "review_ready"}], SITE)
        self.assertEqual({r["title"]: r["state"] for r in rows},
                         {"Resolved blocked": "Done", "Resolved ready": "Done", "Ready": "Ready for your review"})

    def test_threads_carry_their_session_and_branch_so_prs_can_name_them(self):
        rows = build.threads([
            {"thread_id": "t1", "title": "A", "state": "working", "session_id": "cse_01Abc"},
            {"thread_id": "t2", "title": "B", "state": "done"}], SITE, {"01Abc": "claude/project-thread-abc123"})
        by = {r["title"]: r for r in rows}
        self.assertEqual((by["A"]["session"], by["A"]["branch"]), ("01Abc", "claude/project-thread-abc123"))
        self.assertEqual((by["B"]["session"], by["B"]["branch"]), ("", ""))

    def test_routine_health_comes_from_the_last_run(self):
        trig = {"kind": "trigger", "id": "t"}
        cases = [
            (routine(source=trig), {"t": {"last_run": {"status": "ROUTINE_RUN_STATUS_FAILED", "fired_at": "2026-01-06T12:00:00Z"}}}, {}, "Failing", "Failed"),
            (routine(source=trig, expect_every_hours=1), {"t": {"last_run": {"status": "ROUTINE_RUN_STATUS_SUCCEEDED", "fired_at": "2026-01-06T09:00:00Z"}}}, {}, "Late", "Succeeded"),
            (routine(source=trig, expect_every_hours=1), {"t": {"last_run": {"status": "ROUTINE_RUN_STATUS_SUCCEEDED", "fired_at": "2026-01-06T12:30:00Z"}}}, {}, "OK", "Succeeded"),
            (routine(source=trig), {"t": {"enabled": False}}, {}, "Paused", None),
            (routine(source=trig, expect_every_hours=168), {"t": {"next_run_at": "2026-01-13T18:00:00Z"}}, {}, "Not run yet", None),
            (routine(source=trig, expect_every_hours=1), {"t": {"next_run_at": "2026-01-06T00:00:00Z"}}, {}, "Late", None),
            (routine(source=trig, expect_every_hours=1), {}, {}, "Late", None),
            (routine(source={"kind": "none"}), {}, {}, "Not run yet", None),
            (routine(source={"kind": "workflow", "repo": "o/r", "workflow": "w.yml"}), {},
             {"o/r:w.yml": [{"created_at": "2026-01-05T00:00:00Z", "status": "completed", "conclusion": "success"},
                            {"created_at": "2026-01-06T00:00:00Z", "status": "completed", "conclusion": "cancelled"}]},
             "Check", "Cancelled"),
            (routine(source=trig), {"t": {"last_run": {"status": "ROUTINE_RUN_STATUS_ABANDONED", "fired_at": "2026-01-06T12:00:00Z"}}}, {}, "Check", "Abandoned"),
        ]
        for cfg, triggers, runs, health, result in cases:
            with self.subTest(health=health):
                row = build.routines([cfg], triggers, runs, NOW)[0]
                self.assertEqual((row["health"], row["last_result"]), (health, result))

    def test_repo_drift_counts_attached_repos_against_the_spec_list(self):
        trig = {"kind": "trigger", "id": "t"}
        ok = {"enabled": True, "last_run": {"fired_at": "2026-01-06T12:00:00Z", "status": "ROUTINE_RUN_STATUS_SUCCEEDED"}}

        def row(repos=None, attached="absent", **over):
            t = {**ok, **over}
            if attached != "absent":
                t["attached_repos"] = attached
            cfg = routine(source=trig, expect_every_hours=24) if repos is None else routine(source=trig, expect_every_hours=24, repos=repos)
            return build.routines([cfg], {"t": t}, {}, NOW)[0]

        r = row(["o/a", "o/b", "o/c"], ["o/a", "o/x", "o/y"])
        self.assertEqual(r["repo_drift"], {"missing": 2, "extra": 2})
        self.assertEqual(r["health"], "Check", "drift turns an OK row to Check")
        self.assertNotIn("o/x", str(r), "no repo names go on the row")
        r = row(["O/Alpha"], ["o/alpha"])
        self.assertEqual((r["repo_drift"], r["health"]), ({"missing": 0, "extra": 0}, "OK"), "case-insensitive")
        self.assertIsNone(row(None, ["o/a"])["repo_drift"], "no `repos` in config")
        self.assertIsNone(row(["o/a"])["repo_drift"], "no `attached_repos` read")
        self.assertEqual(row(["o/a", "o/b"], [])["repo_drift"], {"missing": 2, "extra": 0}, "empty list: all missing")
        failed = row(["o/a"], ["o/b"], last_run={"fired_at": "2026-01-06T12:00:00Z", "status": "ROUTINE_RUN_STATUS_FAILED"})
        self.assertEqual((failed["health"], failed["repo_drift"]), ("Failing", {"missing": 1, "extra": 1}))

    def test_a_workflow_that_never_ran_goes_late_once_twice_its_interval_has_passed_since_it_was_added(self):
        wf = {"kind": "workflow", "repo": "o/r", "workflow": "w.yml", "cron": "0 7 * * 2"}  # next slot is always ahead
        health = lambda **kw: build.routines([routine(source=wf, expect_every_hours=168, **kw)], {}, {}, NOW)[0]["health"]
        # NOW is 2026-01-06 13:00 UTC; twice 168 hours is 14 days.
        self.assertEqual(health(added="2025-12-24"), "Not run yet")  # 13 days: still inside the window
        self.assertEqual(health(added="2025-12-23"), "Late")  # 14 days and 13 hours: past it
        self.assertEqual(health(added="2025-12-23T12:00:00Z"), "Late")
        self.assertEqual(health(added="2025-12-23T13:00:00Z"), "Not run yet", "exactly twice the interval is not past it")
        self.assertEqual(health(), "Not run yet", "no added date keeps the old reading")
        self.assertEqual(build.routines([routine(source=wf, added="2020-01-01")], {}, {}, NOW)[0]["health"], "Not run yet",
                         "a routine that expects no runs is never late for not running")
        ran = {"o/r:w.yml": [{"created_at": "2026-01-05T00:00:00Z", "status": "completed", "conclusion": "success"}]}
        self.assertEqual(build.routines([routine(source=wf, expect_every_hours=168, added="2020-01-01")], {}, ran, NOW)[0]["health"], "OK",
                         "a routine that has run is judged by its last run")

    def test_class_a_resolved_thread_never_waits_and_waiting_is_unresolved_blocked_plus_review_ready(self):
        states = ["done", "working", "review_ready", "blocked", "failed", "stopped", None]
        dump = [{"thread_id": f"{st}-{res}", "title": "T", "state": st, "resolved": res}
                for st in states for res in (False, True)]
        for t in dump:
            label = build.thread_state(t)
            if t["resolved"]:
                self.assertEqual(label, "Done", t["thread_id"])
        rows = build.waiting({"cleanup": []}, [], [], {}, dump, {}, SITE)
        want = {SITE["thread_url"] + t["thread_id"] for t in dump
                if t["state"] in ("blocked", "review_ready") and not t["resolved"]}
        self.assertEqual({r["link"] for r in rows}, want)

    def test_class_health_is_never_ok_without_a_recorded_run_and_the_table_is_the_count(self):
        trig = {"kind": "trigger", "id": "t"}
        cfgs = [routine(source=src, expect_every_hours=h, retired=ret)
                for src in ({"kind": "none"}, trig, {"kind": "workflow", "repo": "o/r", "workflow": "w.yml"})
                for h in (None, 1, 168) for ret in (False, True)]
        for triggers in ({}, {"t": {"next_run_at": "2026-01-13T18:00:00Z"}}, {"t": {"enabled": False}}):
            rows = build.routines(cfgs, triggers, {}, NOW)
            self.assertEqual(len(rows), len([c for c in cfgs if not c.get("retired")]), "retired rows leave the table")
            for r in rows:
                self.assertFalse(r["health"] == "OK" and not r["last_run"], r)
                self.assertNotEqual(r["health"], "Retired")

    def test_allowance_leaves_out_a_run_from_before_the_reset_even_inside_seven_days(self):
        now = datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc)
        usage = {"cost_estimate": {"usd": 10.0}}
        er = self.tmp / "er"
        for run in ("20261105T120000Z-aaaaaa", "20261110T120000Z-bbbbbb"):
            write(er / "routine-results" / run / "x" / "with_skill" / "summary.json", {"usage": usage})
        sys.path.insert(0, str(REPO / "scripts"))
        import allowance_guard as g
        limits = g.budget_file.load_budget(REPO / "evals" / "budget.yml")
        one = g.run_cost(er / "routine-results" / "20261110T120000Z-bbbbbb", limits) * 100
        row = build.allowance(er, now)[0]
        self.assertEqual(row["runs"], 1)
        self.assertAlmostEqual(row["points"], one)

    def test_every_snapshot_dataset_is_rebuilt_and_stamped_on_every_refresh(self):
        """No dataset is hand-kept any more: the dashboard header's "Updated <age>" is
        the OLDEST `updated.at` of all file datasets, so one left unstamped (budget,
        2026-11-13) made the page read four days old right after a refresh."""
        interval = build.REFRESH_INTERVAL_HOURS
        floor = 2 * interval + 2
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        checked = 0
        for name, d in defined.items():
            if d.get("staleAfterHours") is None:
                continue  # live datasets
            checked += 1
            self.assertEqual(d["staleAfterHours"], floor, name)
            self.assertNotRegex(d["schedule"], r"every (\d+ )?hours?\b", name)
            self.assertIn("Rebuilt on every refresh", d["schedule"], name)
            # No clock time: the refresh moved from twice a day to once (2026-11-15) and
            # seventeen copies of "7:29 AM and 7:29 PM ET" went stale.
            self.assertNotRegex(d["schedule"], r"\d{1,2}:\d\d", name)
        self.assertGreater(checked, 10)
        readme = " ".join((DASH / "README.md").read_text().split())
        self.assertNotIn("hand-kept ones", readme, "the Compare step stamps every file dataset")
        self.assertIn("OLDEST `updated.at`", readme, "the Compare step says why every dataset is stamped")

    def test_the_docs_state_the_refresh_interval_build_py_defines(self):
        for rel in ("README.md", "tasks/refresh.md"):
            text = " ".join((DASH / rel).read_text().split())
            self.assertIn(f"every {build.REFRESH_INTERVAL_HOURS} hours", text, rel)
            self.assertNotRegex(text, r"every (?!%d hours)\d+ hours" % build.REFRESH_INTERVAL_HOURS, rel)
        # The page's own words never write a number of hours: they read it from the refresh dataset.
        strings = (REPO / "explorer" / "src" / "private" / "strings.js").read_text()
        self.assertNotRegex(strings, r"every \d+ hours", "private/strings.js derives the interval")

    def test_the_refresh_dataset_carries_the_clock_and_the_one_interval(self):
        out = self.tmp / "ds-refresh"
        build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                    "--config", str(DASH / "config.example"), "--out", str(out), "--now", NOW.isoformat()])
        row = json.loads((out / "refresh.json").read_text())
        self.assertEqual(row, [{"refreshed_at": "2026-01-06T13:00:00Z", "refresh_every_hours": build.REFRESH_INTERVAL_HOURS,
                                "explorer_url": None}])
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        self.assertIn("refresh", defined)
        self.assertIn("Never skip `refresh`", (DASH / "README.md").read_text(), "the refresh step uploads it every run")

    def test_allowance_row_carries_the_guards_own_room_and_the_next_scheduled_reset(self):
        sys.path.insert(0, str(REPO / "scripts"))
        import allowance_guard as g
        limits = g.budget_file.load_budget(REPO / "evals" / "budget.yml")
        er = self.tmp / "er2"
        now = datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc)
        write(er / "routine-results" / "20261110T120000Z-bbbbbb" / "x" / "with_skill" / "summary.json",
              {"usage": {"cost_estimate": {"usd": 10.0}}})
        # A run whose summary cannot be read is charged the full reservation.
        bad = er / "routine-results" / "20261111T120000Z-cccccc" / "x" / "with_skill"
        bad.mkdir(parents=True)
        (bad / "summary.json").write_text("{")
        runs = g.ingested_runs(er, now, g.window_start(now))
        state = g.account(er, limits, now, (len(runs), 0), since=g.window_start(now),
                          loop_reserve=False)
        row = build.allowance(er, now)[0]
        self.assertAlmostEqual(row["points"], state["spent"] * 100)
        self.assertAlmostEqual(row["room_points"], g.room(state, "eval") * 100)
        self.assertAlmostEqual(row["committed_points"], state["committed"] * 100)
        self.assertAlmostEqual(row["pending_points"], state["pending"] * 100)
        self.assertGreaterEqual(row["points"], (limits["per_run_cap"] + limits["per_run_overrun"]) * 100, "the unreadable run is charged in full")

    def test_allowance_row_carries_the_on_demand_limit_and_use_and_neither_in_continuous_mode(self):
        """The page's meter: `eval_limit_points` and `eval_used_points` are the guard's
        on-demand limit and what counts against it, and null when evals run continuously."""
        sys.path.insert(0, str(REPO / "scripts"))
        import allowance_guard as g
        import on_demand
        er = self.tmp / "er4"
        now = datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc)
        write(er / "routine-results" / "20261110T120000Z-bbbbbb" / "x" / "with_skill" / "summary.json",
              {"usage": {"cost_estimate": {"usd": 10.0}}})
        limits = g.budget_file.load_budget(REPO / "evals" / "budget.yml")
        real = on_demand.load_policy(REPO)
        for mode in ("on-demand", "continuous"):
            policy = dataclasses.replace(real, mode=mode)
            with mock.patch.object(on_demand, "load_policy", return_value=policy), \
                    mock.patch.object(on_demand, "new_models", return_value=[]):
                row = build.allowance(er, now)[0]
            if mode == "continuous":
                self.assertIsNone(row["eval_limit_points"])
                self.assertIsNone(row["eval_used_points"])
                continue
            self.assertAlmostEqual(row["eval_limit_points"], on_demand.weekly_limit(policy, [], now))
            used = g.on_demand_used(er, limits, now, []) * 100
            self.assertGreater(used, 0)
            self.assertAlmostEqual(row["eval_used_points"], used)

    def test_week_resets_at_is_the_next_scheduled_reset_even_in_a_manual_reset_week(self):
        sys.path.insert(0, str(REPO / "scripts"))
        import allowance_guard as g
        er = self.tmp / "er3"
        (er / "routine-results").mkdir(parents=True)
        for now in [g.account_week.manual_resets()[0] + timedelta(hours=1), datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc),
                    datetime(2026, 11, 9, 17, 0, tzinfo=timezone.utc)]:
            row = build.allowance(er, now)[0]
            reset = datetime.strptime(row["week_resets_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            self.assertGreater(reset, now)
            self.assertLessEqual(reset - now, g.WINDOW)
            self.assertEqual((reset - g.account_week.anchor()) % g.WINDOW, timedelta(0), "a scheduled Monday 17:00 UTC")

    def test_class_the_spend_file_survives_the_ingest_gate_the_schema_and_the_public_export(self):
        """Every key build.py's spend output emits passes check_spend and $defs.spend_file and
        is copied by explorer_public.build_spend (needs the spend lane's changes, batch A)."""
        import jsonschema
        sys.path.insert(0, str(REPO / "scripts"))
        sys.path.insert(0, str(REPO / "harness"))
        import explorer_public
        import ingest_routine_results as ingest
        now = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
        spend = self.tmp / "weekly.json"
        build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                    "--config", str(DASH / "config.example"), "--out", str(self.tmp / "ds"),
                    "--now", now.isoformat(), "--spend", str(spend)])
        text = spend.read_text()
        doc = json.loads(text)
        schema = json.loads((REPO / "explorer" / "schema.json").read_text())
        jsonschema.validate(doc, schema["$defs"]["spend_file"], cls=jsonschema.validators.validator_for(schema))
        ingest.check_spend(doc, text, "built spend file")
        tree = self.tmp / "tree2"
        write(tree / "spend" / "weekly.json", doc)
        got = explorer_public.build_spend(tree, True)
        for week in doc["weeks"]:
            out = next(w for w in got["weeks"] if w["week"] == week["week"])
            for key, value in week.items():
                self.assertEqual(out.get(key), value, key)
        for key, value in doc["total"].items():
            self.assertEqual(got["total"].get(key), value, key)
        # The measured rates travel from the build to the public document unchanged.
        self.assertGreater(doc["rates"]["eval_usd_per_point"], 0)
        self.assertEqual(got["rates"], doc["rates"])
        bad = dict(doc, rates=dict(doc["rates"], session_count=1))
        with self.assertRaisesRegex(ingest.Rejected, "not a display rate"):
            ingest.check_spend(bad, json.dumps(bad), "built spend file")

    def test_retired_routines_are_left_out_of_the_table(self):
        rows = build.routines([routine(source={"kind": "none"}, retired=True), routine(source={"kind": "none"})], {}, {}, NOW)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("Retired", [r["health"] for r in rows])

    def test_a_workflow_turned_off_in_github_reads_as_paused(self):
        wf = routine(source={"kind": "workflow", "repo": "o/r", "workflow": "w.yml"})
        runs = {"o/r:w.yml": [{"created_at": "2026-01-06T00:00:00Z", "status": "completed", "conclusion": "success"}]}
        for state, health in [("disabled_manually", "Paused"), ("disabled_inactivity", "Paused"), ("active", "OK")]:
            with self.subTest(state=state):
                row = build.routines([wf], {}, runs, NOW, {"o/r:w.yml": state})[0]
                self.assertEqual(row["health"], health)
        self.assertEqual(build.routines([wf], {}, runs, NOW)[0]["health"], "OK")

    def test_get_trigger_output_is_accepted_whole(self):
        full = {"t": {"trigger": {"enabled": True, "next_run_at": "2026-01-06T14:00:00.5Z",
                                  "last_run": {"status": "ROUTINE_RUN_STATUS_PENDING", "fired_at": "2026-01-06T12:59:00.1Z"}}}}
        row = build.routines([routine(source={"kind": "trigger", "id": "t"})], full, {}, NOW)[0]
        self.assertEqual((row["last_result"], row["last_run"], row["next_run"]),
                         ("Running", "2026-01-06T12:59:00Z", "2026-01-06T14:00:00Z"))

    def test_next_cron(self):
        for expr, want in [("0 7 * * 2", "2026-01-13T07:00:00Z"),  # NOW is Tuesday 13:00, so next Tuesday
                           ("53 6 * * *", "2026-01-07T06:53:00Z"),
                           ("20 * * * *", "2026-01-06T13:20:00Z"),
                           ("0 7 1 * *", None)]:  # day-of-month schedules are not computed
            with self.subTest(expr=expr):
                self.assertEqual(build.next_cron(expr, NOW), want)

    def test_checkins_keep_this_projects_pending_one_shots(self):
        rows = build.checkins([
            {"id": "a", "name": "Later", "run_once_at": "2026-01-07T00:00:00Z", "hearth_channel_id": "c1"},
            {"id": "b", "name": "Past", "run_once_at": "2026-01-05T00:00:00Z", "hearth_channel_id": "c1"},
            {"id": "c", "name": "Other project", "run_once_at": "2026-01-07T00:00:00Z", "hearth_channel_id": "c2"},
        ], "c1", NOW)
        self.assertEqual([r["id"] for r in rows], ["a"])
        self.assertEqual(build.checkins([], "c1", NOW)[0]["id"], "none")

    def test_waiting_collects_every_source_and_drops_what_is_done(self):
        snap = {"cleanup": [
            {"id": "C1", "status": "Not started", "waiting_on_you": "Needs the laptop", "waiting_since": "2026-01-02T00:00:00Z"},
            {"id": "C2", "status": "Done", "waiting_on_you": "Needs the laptop"},
            {"id": "C3", "status": "Not started", "waiting_on_you": "Needs the laptop", "waiting_since": "2026-01-01T00:00:00Z"}],
            "waiting_manual": [{"item": "Merged already", "link": "https://github.com/example-owner/r/pull/1"},
                               {"item": "Still open", "link": "https://github.com/example-owner/r/pull/2"}]}
        needs = [{"title": "Decide", "html_url": "https://github.com/example-owner/r/pull/3", "state": "open",
                  "repository_url": "https://api.github.com/repos/example-owner/r", "labels": [{"name": "needs-owner"}]},
                 {"title": "Held", "html_url": "https://github.com/example-owner/r/issues/4", "state": "open",
                  "repository_url": "https://api.github.com/repos/example-owner/r", "labels": [{"name": "on-hold"}]}]
        reviews = [{"repo": "example-owner/r", "name": "PR", "environment": "env", "head_sha": "new", "job_url": "https://example.com/new"},
                   {"repo": "example-owner/r", "name": "PR", "environment": "env", "head_sha": "old", "job_url": "https://example.com/old"}]
        threads = [{"thread_id": "t1", "title": "Blocked one", "state": "blocked"},
                   {"thread_id": "t2", "title": "Resolved", "state": "blocked", "resolved": True},
                   {"thread_id": "t3", "title": "Ready one", "state": "review_ready"},
                   {"thread_id": "t4", "title": "Ready resolved", "state": "review_ready", "resolved": True}]
        rows = build.waiting(snap, needs, reviews, {"example-owner/r": ["new"]}, threads,
                             {"https://github.com/example-owner/r/pull/1": "merged"}, SITE)
        self.assertEqual([r["item"] for r in rows],
                         ["Decide", "Approve the env review for PR", "Blocked one", "Ready one", "Cleanup items C1, C3", "Still open"])
        self.assertEqual(rows[0]["where"], "example-owner/r")
        self.assertEqual(rows[1]["link"], "https://example.com/new")
        self.assertEqual(rows[3]["why"], "Ready for your review")
        self.assertEqual(rows[4]["since"], "2026-01-01T00:00:00Z")
        self.assertTrue(all(r["id"] for r in rows))

    def test_waiting_has_a_placeholder_when_nothing_waits(self):
        rows = build.waiting({"cleanup": []}, [], [], {}, [], {}, SITE)
        self.assertEqual([(r["id"], r["item"]) for r in rows], [("none", "Nothing waiting on you")])

    def test_datasets_json_and_build_name_the_same_datasets(self):
        """A class guard (R11): every `out[<name>] = ...` in build() is a dataset in
        page/datasets.json and every file dataset there is built, whatever config
        is present. Read from build.py's AST, so a dataset behind an `if` (the old
        loop_* ones, which needed loop.json) cannot hide from it."""
        import ast
        tree = ast.parse((DASH / "build.py").read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build")
        written = set()
        for node in ast.walk(fn):
            targets = node.targets if isinstance(node, ast.Assign) else []
            for t in targets:
                for sub in ast.walk(t):
                    if (isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name)
                            and sub.value.id == "out" and isinstance(sub.slice, ast.Constant)):
                        written.add(sub.slice.value)
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        files = {k for k, v in defined.items() if v["source"]["kind"] == "file"}
        self.assertEqual(written, files - build.OPTIONAL_DATASETS)
        for gone in ("cleanup", "decisions", "gate", "loop_stages", "loop_grid", "loop_lanes", "loop_gaps"):
            self.assertNotIn(gone, defined)

    def test_roster_and_budget_are_read_from_the_repo(self):
        rows = build.roster({"why": {}, "dropped": [
            {"id": "claude-gone-1", "model": "Gone 1", "role": "Tested", "status": "Dropped"}]})
        roles = [r["role"] for r in rows]
        self.assertEqual((roles.count("Judge"), roles.count("Quick check")), (1, 1))
        self.assertIn("Tested", roles)
        self.assertEqual(rows[-1]["id"], "claude-gone-1")
        self.assertEqual(build.model_name("claude-sonnet-5-5"), "Sonnet 5.5")
        self.assertEqual([r["setting"] for r in build.budget()], build.BUDGET_KEYS)

    def test_example_config_builds_every_dataset_the_page_defines(self):
        out = self.tmp / "ds"
        build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                    "--config", str(DASH / "config.example"), "--out", str(out), "--now", NOW.isoformat()])
        built = {p.stem for p in out.glob("*.json")}
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        files = {k for k, v in defined.items() if v["source"]["kind"] == "file"}
        self.assertEqual(built, files - build.OPTIONAL_DATASETS)
        self.assertLessEqual(build.OPTIONAL_DATASETS, files)
        self.assertEqual(json.loads((out / "explorer.json").read_text()),
                         json.loads((self.results / "explorer" / "latest.json").read_text()),
                         "the explorer dataset is the results document, unchanged")
        for name in built:
            self.assertTrue(json.loads((out / f"{name}.json").read_text()), name)
        waiting = json.loads((out / "waiting.json").read_text())
        self.assertNotIn("Paused idea", [r["item"] for r in waiting])  # labeled on-hold

    def test_run_stream_maps_states_windows_dedupes_and_sorts(self):
        def wf(url, at, status="completed", conclusion="success", end=None):
            return {"repo": "o/skills-evals", "workflow": "PR #4 a run title", "path": ".github/workflows/eval.yml",
                    "event": "push", "status": status,
                    "conclusion": conclusion, "created_at": at, "updated_at": end or at, "html_url": url,
                    "display_title": "T " + url}
        cases = [("queued", None, "Queued"), ("waiting", None, "Queued"), ("in_progress", None, "Running"),
                 ("completed", "success", "Succeeded"), ("completed", "failure", "Failed"),
                 ("completed", "timed_out", "Failed"), ("completed", "cancelled", "Cancelled"),
                 ("completed", "skipped", "Skipped"), ("completed", "action_required", "Needs approval"),
                 ("completed", "stale", "Stale")]
        for status, conclusion, want in cases:
            with self.subTest(status=status, conclusion=conclusion):
                row = build.run_stream({"workflow_runs": [wf("u", "2026-01-06T12:00:00Z", status, conclusion)]}, NOW)[0]
                self.assertEqual(row["key"], "u")
                self.assertEqual(row["state"], want)
        # A cancellation the loop expects is named and is no problem; the rest stay Cancelled.
        ended = wf("a", "2026-01-06T12:00:00Z", conclusion="cancelled", end="2026-01-06T12:10:00Z")
        newer = wf("b", "2026-01-06T12:09:58Z", conclusion="cancelled", end="2026-01-06T12:20:00Z")
        fire = {**wf("f", "2026-01-06T12:00:00Z", conclusion="cancelled"), "refused": True,
                "repo": "example-adopter/skills-evals", "path": ".github/workflows/routine-eval-fire.yml"}
        states = {r["key"]: r["state"] for r in build.run_stream({"workflow_runs": [ended, newer, fire]}, NOW)}
        self.assertEqual(states, {"a": build.CANCEL_STATE["replaced"], "b": "Cancelled",
                                  "f": build.CANCEL_STATE["refused"]})
        self.assertFalse(set(build.CANCEL_STATE.values()) & set(build.PROBLEM_STATES))
        dump = {
            "workflow_names": {"o/skills-evals:.github/workflows/eval.yml": "Real eval"},
            "workflow_runs": [
                wf("old", "2025-12-30T12:59:59Z"),  # just outside 7 days
                wf("edge", "2025-12-30T13:00:00Z"),
                wf("new", "2026-01-06T12:00:00Z", end="2026-01-06T12:02:05Z"),
                wf("new", "2026-01-06T12:00:00Z"),  # duplicate
                wf("live", "2026-01-06T12:30:00Z", "in_progress", None),
            ],
            "routine_runs": [
                {"trigger_id": "t1", "name": "Eval runner", "fired_at": "2026-01-06T09:00:00Z",
                 "finished_at": "2026-01-06T09:10:30Z", "status": "ROUTINE_RUN_STATUS_FAILED"},
                {"trigger_id": "t1", "name": "Eval runner", "fired_at": "2026-01-06T09:00:00Z",
                 "finished_at": None, "status": "ROUTINE_RUN_STATUS_RUNNING"},
                {"trigger_id": "t2", "name": "Hook block review", "fired_at": "2026-01-06T12:45:00Z",
                 "finished_at": "2026-01-06T12:50:00Z", "status": "ROUTINE_RUN_STATUS_PENDING"},
                {"trigger_id": "t3", "name": "Memory curation", "fired_at": "2026-01-06T08:00:00Z",
                 "finished_at": None, "status": "ROUTINE_RUN_STATUS_SUCCEEDED"},
            ],
        }
        rows = build.run_stream(dump, NOW)
        self.assertEqual([r["key"] for r in rows],
                         ["t2@2026-01-06T12:45:00Z", "live", "new", "t1@2026-01-06T09:00:00Z",
                          "t3@2026-01-06T08:00:00Z", "edge"])
        by = {r["key"]: r for r in rows}
        self.assertEqual(by["new"]["duration_s"], 125)
        self.assertEqual((by["new"]["source"], by["new"]["name"], by["new"]["kind"]),
                         ("skills-evals", "Real eval", "workflow"))
        self.assertIsNone(by["live"]["duration_s"])
        r = by["t1@2026-01-06T09:00:00Z"]
        self.assertEqual((r["state"], r["duration_s"], r["kind"], r["source"], r["title"]),
                         ("Failed", 630, "routine", "scheduled task", "Eval runner"))
        self.assertEqual(r["link"], "https://claude.ai/scheduled-task/t1")
        pending = by["t2@2026-01-06T12:45:00Z"]
        self.assertEqual((pending["state"], pending["duration_s"]), ("Running", None))

    def test_run_stream_keeps_only_the_loops_runs(self):
        # The owner, 2026-11-18: the Activity log shows the ACSI loop's runs only,
        # judged by evals/automatic-spend.yml's in_loop marks on the workflow's own
        # name and file, never on a run's title.
        def wf(url, repo, path, title):
            return {"repo": repo, "workflow": title, "path": path, "status": "queued",
                    "created_at": "2026-01-06T12:00:00Z", "html_url": url}
        dump = {"workflow_names": {"o/_agent-guidance:.github/workflows/sync.yml": "Sync AGENTS.md",
                                   "o/_agent-guidance:.github/workflows/ci.yml": "CI"},
                "workflow_runs": [wf("sync", "o/_agent-guidance", ".github/workflows/sync.yml", "push"),
                                  wf("ci", "o/_agent-guidance", ".github/workflows/ci.yml", "Fleet improve eval"),
                                  wf("site", "o/example-site-a", ".github/workflows/deploy.yml", "Deploy"),
                                  wf("bot", "o/skills-evals", "dynamic/dependabot/dependabot-updates", "npm")],
                "routine_runs": [{"trigger_id": "t1", "name": "Eval runner", "fired_at": "2026-01-06T09:00:00Z",
                                  "status": "ROUTINE_RUN_STATUS_RUNNING"},
                                 {"trigger_id": "t2", "name": "Morning brief", "fired_at": "2026-01-06T09:00:00Z",
                                  "status": "ROUTINE_RUN_STATUS_RUNNING"},
                                 {"trigger_id": "t3", "name": "Fleet worker", "fired_at": "2026-01-06T09:00:00Z",
                                  "status": "ROUTINE_RUN_STATUS_RUNNING"},
                                 # Outside the loop since 2026-12-12 (the owner): its issues are the fleet worker's.
                                 {"trigger_id": "t4", "name": "Prompt-audit sweep", "fired_at": "2026-01-06T09:00:00Z",
                                  "status": "ROUTINE_RUN_STATUS_RUNNING"}]}
        rows = build.run_stream(dump, NOW)
        self.assertEqual([(r["key"], r["name"]) for r in rows],
                         [("sync", "Sync AGENTS.md"), ("t1@2026-01-06T09:00:00Z", "Eval runner")])

    def test_run_stream_caps_rows_and_has_a_placeholder(self):
        runs = [{"repo": "o/skills-evals", "workflow": "w", "path": ".github/workflows/eval.yml", "status": "queued",
                 "created_at": "2026-01-06T12:00:00Z", "html_url": f"u{i}"} for i in range(600)]
        self.assertEqual(len(build.run_stream({"workflow_runs": runs}, NOW)), 500)
        # An older failure past the cap is still listed: the cap trims only runs that went fine.
        failed = {"repo": "o/skills-evals", "workflow": "w", "path": ".github/workflows/eval.yml",
                  "status": "completed", "conclusion": "failure",
                  "created_at": "2026-01-01T12:00:00Z", "updated_at": "2026-01-01T12:01:00Z", "html_url": "old-fail"}
        rows = build.run_stream({"workflow_runs": runs + [failed]}, NOW)
        self.assertEqual(len(rows), 501)
        self.assertEqual(rows[-1]["key"], "old-fail")
        for dump in ({}, {"workflow_runs": [dict(runs[0], created_at="2025-01-01T00:00:00Z")]}):
            rows = build.run_stream(dump, NOW)
            self.assertEqual([r["key"] for r in rows], ["none"])

    # --- Cost and benefit ---------------------------------------------------------

    def cb_now(self):
        return datetime(2026, 11, 5, 13, 0, tzinfo=timezone.utc)  # a Thursday, in the week of 2026-11-02

    def cb_starts(self):
        return build.week_starts(build.account_week.cost_start(), self.cb_now())

    def sample(self, at, cost, session="cse_s1", created="2026-10-25T17:00:00Z", updated=None, **kw):
        return {"v": 1, "at": at, "source": "refresh", "thread_id": "cmsg_thread0001", "session_id": session,
                "created_at": created, "updated_at": updated or at, "cost_usd": cost, "output_tokens": 1,
                "error": None, **kw}

    def test_weeks_start_monday_17_utc_and_run_through_the_week_holding_now(self):
        starts = self.cb_starts()
        self.assertEqual([s.date().isoformat() for s in starts], ["2026-10-19", "2026-10-26", "2026-11-02"])
        self.assertEqual(build.week_of(datetime(2026, 10, 26, 16, 59, tzinfo=timezone.utc), starts), 0)
        self.assertEqual(build.week_of(datetime(2026, 10, 26, 17, 0, tzinfo=timezone.utc), starts), 1)
        self.assertEqual(build.week_starts(build.account_week.cost_start(), datetime(2026, 10, 1, tzinfo=timezone.utc)), [])

    def test_session_spend_between_two_samples_splits_at_the_week_boundary(self):
        # $10 rose over 48 hours; 24 of them fall before Monday 2026-10-26 17:00.
        samples = [self.sample("2026-10-25T17:00:00Z", 0), self.sample("2026-10-27T17:00:00Z", 10),
                   self.sample("2026-10-28T00:00:00Z", None)]
        usd, estimated = build.session_spend(samples, self.cb_starts())
        self.assertEqual((usd[0], usd[1]), (5, 5))
        self.assertEqual(estimated, set())
        # A cost that falls back between samples adds nothing.
        usd, _ = build.session_spend([self.sample("2026-10-27T00:00:00Z", 0), self.sample("2026-10-28T00:00:00Z", 0)],
                                     self.cb_starts())
        self.assertEqual(usd, {})

    def test_a_single_backfill_sample_is_spread_from_creation_and_marked_estimated(self):
        s = self.sample("2026-10-28T00:00:00Z", 8, created="2026-10-25T17:00:00Z", updated="2026-10-27T17:00:00Z",
                        source="backfill")
        usd, estimated = build.session_spend([s], self.cb_starts())
        self.assertEqual((usd[0], usd[1], estimated), (4, 4, {0, 1}))
        # An empty span puts it all at that instant.
        s = self.sample("2026-10-28T00:00:00Z", 3, created="2026-10-27T00:00:00Z", updated="2026-10-27T00:00:00Z")
        self.assertEqual(build.session_spend([s], self.cb_starts())[0], {1: 3})

    def plan_row(self, at, cost, after=None, points=None):
        return {"run_id": "r" + at, "fired_at": at, "cost_usd": cost, "meter_points": points, "account_week_after": after}

    def test_thread_rate_is_thread_dollars_over_the_meter_reading_less_eval_points(self):
        starts = self.cb_starts()
        rows = [self.plan_row("2026-10-20T10:00:00Z", 5, after=20), self.plan_row("2026-10-22T10:00:00Z", 5, after=30),
                self.plan_row("2026-11-03T10:00:00Z", 50, after=90)]  # the current week is not complete
        rate, basis, weeks = build.thread_usd_per_point(rows, {0: 20, 2: 999}, starts, self.cb_now(), {0: 20, 2: 100})
        # The week's largest reading, 30, less its eval points (20): 10 points for $20 of threads.
        self.assertEqual((rate, weeks), (2.0, 1))
        self.assertIn("upper bound", basis)
        # No reading in a complete week, or readings the eval runs alone explain: no rate, and no default.
        rate, basis, weeks = build.thread_usd_per_point([self.plan_row("2026-10-27T10:00:00Z", 5)], {}, starts,
                                                        self.cb_now(), {1: 10})
        self.assertEqual((rate, weeks), (None, 0))
        self.assertIn("no complete week", basis)
        rate, basis, _ = build.thread_usd_per_point(rows, {0: 20}, starts, self.cb_now(), {0: 100})
        self.assertIsNone(rate)
        self.assertIn("leave no points", basis)
        self.assertFalse(hasattr(build, "DEFAULT_POINTS_PER_USD"), "no hard-coded rate fallback")

    def test_no_display_rate_is_typed_in_only_the_legacy_rate_for_calls_without_tokens(self):
        self.assertFalse((REPO / "evals" / "points.yml").exists(), "the typed-in display rates are gone")
        for gone in ("eval_usd_per_point", "scheduled_usd_per_point", "usd_per_point", "POINTS_CONFIG"):
            self.assertFalse(hasattr(build, gone), gone)
        self.assertEqual(build.legacy_usd_per_point(), 12.35)
        path = self.tmp / "budget.yml"
        path.write_text((REPO / "evals" / "budget.yml").read_text().replace("legacy_usd_per_point: 12.35", ""))
        with self.assertRaises(SystemExit) as caught:
            build.legacy_usd_per_point(path)
        self.assertIn("legacy_usd_per_point is missing", str(caught.exception))
        with self.assertRaises(SystemExit) as caught:
            build.legacy_usd_per_point(self.tmp / "missing.yml")
        self.assertIn("cannot read the budget", str(caught.exception))

    def run_folder(self, er, run_id, agent):
        """One ingested routine run with one trial summary whose agent role is `agent`."""
        write(Path(er) / "routine-results" / run_id / "skill" / "ts" / "trial-1" / "summary.json",
              {"usage": {"measured": {"scope": "trial", "agent": agent, "judge": {"calls": 0},
                                      "guard": {"calls": 0}}}})

    def test_eval_runs_are_their_estimated_points_from_token_counts(self):
        sys.path.insert(0, str(REPO / "harness"))
        import allowance_points
        from one_table import hold_one_table
        from ultra_plan import hold_ultra_plan
        hold_one_table(self)
        hold_ultra_plan(self)
        er = self.tmp / "res"
        models = {"claude-sonnet-5-5": {"input_tokens": 1000, "output_tokens": 200000,
                                        "cache_read_input_tokens": 5000000,
                                        "cache_creation_input_tokens": 100000, "cost_usd": 6.0}}
        tokens = {"calls": 3, "models": models, "cost_usd": 6.0}
        self.run_folder(er, "20261021T100000Z-aaaaaa", tokens)
        # A run recorded before token counts were kept is its dollars at the legacy rate.
        self.run_folder(er, "20261022T100000Z-bbbbbb", {"calls": 1, "cost_usd": 4.0})
        # A run whose summary says nothing of its spend is its scored rows' dollars at the legacy rate.
        write(er / "routine-results" / "20261028T100000Z-cccccc" / "s" / "summary.json", {"arm": "with_skill"})
        plan = [{"run_id": "20261028T100000Z-cccccc", "fired_at": "2026-10-28T10:00:00Z", "cost_usd": 3.0,
                 "meter_points": None, "account_week_after": None}]
        points, usd, token_usd, token_points = build.eval_run_points(er, plan, self.cb_starts(), 2.0)
        expected = allowance_points.estimate_blocks([{"agent": tokens}], 2.0)["points"]
        self.assertGreater(expected, 0)
        self.assertAlmostEqual(points[0], expected + 4.0 / 2.0)
        self.assertAlmostEqual(points[1], 3.0 / 2.0)
        self.assertEqual((usd, token_usd), ({0: 10.0, 1: 3.0}, 6.0))
        self.assertAlmostEqual(token_points, expected)
        # The measured eval rate is the token-priced runs' dollars over their points, not a typed-in number.
        raw = {}
        self.cb(er=str(er), plan_rows=plan, raw=raw, legacy_rate=2.0)
        self.assertAlmostEqual(raw["rates"]["eval_usd_per_point"], 6.0 / expected)
        self.assertAlmostEqual(raw["total"]["run_points"], expected + 2.0 + 1.5)

    def test_eval_run_points_scale_to_the_accounts_plan(self):
        """A Max 5x budget (scale 2) shows every run at twice its Ultra-table points, token-priced or legacy."""
        sys.path.insert(0, str(REPO / "harness"))
        import allowance_points
        from one_table import hold_one_table
        hold_one_table(self)
        er = self.tmp / "res"
        models = {"claude-sonnet-5-5": {"input_tokens": 1000, "output_tokens": 200000, "cost_usd": 6.0}}
        tokens = {"calls": 3, "models": models, "cost_usd": 6.0}
        self.run_folder(er, "20261021T100000Z-aaaaaa", tokens)
        self.run_folder(er, "20261022T100000Z-bbbbbb", {"calls": 1, "cost_usd": 4.0})
        write(er / "routine-results" / "20261028T100000Z-cccccc" / "s" / "summary.json", {"arm": "with_skill"})
        plan = [{"run_id": "20261028T100000Z-cccccc", "fired_at": "2026-10-28T10:00:00Z", "cost_usd": 3.0,
                 "meter_points": None, "account_week_after": None}]
        one = build.eval_run_points(er, plan, self.cb_starts(), 2.0)[0]
        two = build.eval_run_points(er, plan, self.cb_starts(), 2.0, 2)[0]
        self.assertGreater(allowance_points.estimate_blocks([{"agent": tokens}], 2.0)["points"], 0)
        self.assertAlmostEqual(two[0], 2 * one[0])
        self.assertAlmostEqual(two[1], 2 * one[1])

    def test_budget_allowance_scale_reads_the_committed_plan(self):
        sys.path.insert(0, str(REPO / "harness"))
        import budget
        import yaml
        plan = yaml.safe_load(build.BUDGET_CONFIG.read_text(encoding="utf-8"))["claude_plan"]
        self.assertEqual(build.budget_allowance_scale(), budget.ALLOWANCE_SCALE[plan])

    def test_loop_changes_parse_each_prefix_and_ignore_unmerged_prs(self):
        def pr(n, ref, merged="2026-10-27T10:00:00Z"):
            return {"repo": "example-owner/r", "number": n, "url": "https://example.com/" + str(n), "head_ref": ref,
                    "title": "t", "state": "closed", "merged_at": merged}
        got = build.loop_changes([
            pr(1, "eval-improve/writing-adrs"), pr(2, "draft-skill/new-one"), pr(3, "retire-skill/old-one"),
            pr(4, "eval-guidance-improve/links/extra"), pr(5, "retire-guidance/handoff"),
            pr(6, "eval-improve/unmerged", merged=None), pr(7, "feature/other"), pr(1, "eval-improve/writing-adrs")])
        self.assertEqual([(c["kind"], c["subject"]) for c in got],
                         [("edit", "writing-adrs"), ("new skill", "new-one"), ("removal", "old-one"),
                          ("guidance edit", "links"), ("guidance removal", "handoff")])

    def cb(self, **kw):
        args = dict(er=str(self.tmp / "no-results"), plan_rows=[], usage_rows=[], samples=[],
                    owner_msgs=[], prs=[], explorer={}, now=self.cb_now())
        args.update(kw)
        return build.cost_benefit(**args)

    def test_real_work_reach_counts_uses_in_weeks_after_a_change_merged(self):
        pr = {"repo": "example-owner/r", "number": 1, "url": "u", "head_ref": "eval-improve/writing-adrs",
              "title": "t", "state": "closed", "merged_at": "2026-10-27T10:00:00Z"}
        gpr = dict(pr, number=2, head_ref="eval-guidance-improve/links", merged_at="2026-10-20T10:00:00Z")
        usage = [{"week": "2026-10-19", "kind": "skill", "name": "writing-adrs", "invocations": 4},
                 {"week": "2026-10-26", "kind": "skill", "name": "writing-adrs", "invocations": 3},
                 {"week": "2026-11-02", "kind": "skill", "name": "writing-adrs", "invocations": 2},
                 {"week": "2026-10-26", "kind": "guidance", "name": "full", "invocations": 0, "sessions": 5},
                 {"week": "2026-11-02", "kind": "skill", "name": "other-skill", "invocations": 9}]
        weeks, summary = self.cb(prs=[pr, gpr], usage_rows=usage)
        by = {w["week"]: w for w in weeks}
        # The skill change merged in week 2 does not count week 1's uses; the guidance change counts its sessions.
        self.assertEqual([by[k]["real_work_reach"] for k in ("2026-10-19", "2026-10-26", "2026-11-02")], [0, 8, 2])
        self.assertEqual([by[k]["changes"] for k in ("2026-10-19", "2026-10-26", "2026-11-02")], [1, 1, 0])
        sm = {r["key"]: r for r in summary}
        self.assertEqual(sm["bar_changes"]["value"], 2)
        self.assertEqual(sm["real_work_reach"]["value"], 8)  # the latest complete week is 2026-10-26
        self.assertEqual(sm["decision_yield"]["value"], "2 of 0")

    def test_real_work_reach_counts_sessions_not_a_sessions_repeat_calls(self):
        # skills-evals#1491: one session's subagents called the skill 16 times.
        pr = {"repo": "example-owner/r", "number": 1, "url": "u", "head_ref": "eval-improve/writing-adrs",
              "title": "t", "state": "closed", "merged_at": "2026-10-20T10:00:00Z"}
        usage = [{"week": "2026-10-26", "kind": "skill", "name": "writing-adrs", "invocations": 16, "sessions": 1}]
        weeks, _ = self.cb(prs=[pr], usage_rows=usage)
        self.assertEqual({w["week"]: w["real_work_reach"] for w in weeks}["2026-10-26"], 1)

    def test_owner_messages_dedupe_and_fall_in_their_week(self):
        msgs = [{"message_id": "cmsg_m1", "sent_at": "2026-10-26T16:59:00Z"},
                {"message_id": "cmsg_m1", "sent_at": "2026-10-26T16:59:00Z"},
                {"message_id": "cmsg_m2", "sent_at": "2026-10-26T17:00:00Z"}]
        weeks, _ = self.cb(owner_msgs=msgs)
        self.assertEqual([w["owner_messages"] for w in weeks], [1, 1, 0])
        self.assertTrue(all("decisions" not in w for w in weeks), "the hand-kept decisions column is gone")
        path = self.tmp / "m.jsonl"
        path.write_text(json.dumps(msgs[0]) + "\nnot json\n\n" + json.dumps(dict(msgs[2], v=2)) + "\n")
        self.assertEqual(len(build.load_jsonl(str(path))), 1)
        self.assertEqual(build.load_jsonl(str(self.tmp / "missing.jsonl")), [])

    def test_build_cost_points_api_dollars_and_verdicts_reach_the_week_rows(self):
        sys.path.insert(0, str(REPO / "harness"))
        from one_table import hold_one_table
        from ultra_plan import hold_ultra_plan
        hold_one_table(self)
        hold_ultra_plan(self)
        write(self.tmp / "res" / "results" / "run" / "with_skill" / "summary.json",
              summary("with_skill", 9, 10, usage={"started_at": "2026-10-21T10:00:00Z",
                                                  "reasons": {"meter": build.API_BILLED}}))
        write(self.tmp / "res" / "results" / "run" / "other" / "summary.json",
              summary("with_skill", 9, 10, usage={"started_at": "2026-10-21T10:00:00Z", "reasons": {}}))
        self.assertIn(build.API_BILLED, (REPO / "harness" / "run_eval.py").read_text())
        explorer = {"skills": [{"verdict": "keep"}, {"verdict": "insufficient"}, {"verdict": None}],
                    "guidance": {"sections": [{"verdict": "retire"}]}}
        plan = [dict(self.plan_row("2026-10-21T10:00:00Z", 10, after=12, points=2), run_id="20261021T100000Z-aaaaaa")]
        self.run_folder(self.tmp / "res", "20261021T100000Z-aaaaaa", {"calls": 1, "cost_usd": 10})
        # A project-made scheduled task's run is a thread session too; its id in the fire ledger keeps it
        # out of development.
        samples = [self.sample("2026-10-25T17:00:00Z", 0), self.sample("2026-10-26T17:00:00Z", 10),
                   dict(self.sample("2026-10-25T17:00:00Z", 0), session_id="cse_fired"),
                   dict(self.sample("2026-10-26T17:00:00Z", 30), session_id="cse_fired")]
        sched = {"usd_per_week": 4.0, "points_per_week": 1.0, "since": datetime(2026, 10, 20, tzinfo=timezone.utc),
                 "unmeasured": []}
        raw = {}
        weeks, summary_rows = self.cb(er=str(self.tmp / "res"), plan_rows=plan, samples=samples, explorer=explorer,
                                      raw=raw, legacy_rate=2.0, sched=sched, fire_sessions={"cse_fired"})
        w = weeks[0]
        # Reading 12 less the eval run's 5 points (recorded without token counts: $10 at the legacy $2) and the
        # scheduled tasks' estimated 1 leaves 6 points for $10 of development.
        thread_rate = 10 / 6
        self.assertEqual((w["api_usd"], w["dev_usd"], w["dev_estimated"]), (1.0, 10.0, False))
        self.assertEqual((w["run_count"], w["run_meter_points"], w["run_points_est"]), (1, 2, 5.0))
        # The allowance total is eval runs plus scheduled tasks; development and API credit never join it.
        self.assertEqual((w["sched_points"], w["total_points"], w["dev_points"]), (1.0, 6.0, 6.0))
        # The current week counts its scheduled tasks for the elapsed part only (Nov 2 17:00 to Nov 5 13:00).
        self.assertAlmostEqual(weeks[2]["sched_points"], round(68 / 168, 2))
        self.assertEqual([x["verdicts"] for x in weeks], [None, None, 2])
        sm = {r["key"]: r for r in summary_rows}
        self.assertEqual((sm["eval_usd_per_point"]["value"], sm["sched_usd_per_point"]["value"],
                          sm["thread_usd_per_point"]["value"]), (2.0, 4.0, round(thread_rate, 2)))
        system = 5 + 1 + 1 + 68 / 168
        self.assertEqual(sm["points_per_verdict"]["value"], round(system / 2, 2))
        self.assertEqual(sm["api_usd_per_verdict"]["value"], round(1.0 / 2, 2))
        self.assertIn("Development is not included", sm["points_per_verdict"]["note"])
        self.assertIn("$1.00", sm["api_usd_per_verdict"]["note"])
        self.assertNotIn("cost_per_verdict", sm)
        self.assertEqual({r["key"] for r in summary_rows if r["group"] == "development"},
                         {"dev_points", "bar_build", "thread_usd_per_point"})
        self.assertEqual(sm["dev_points"]["value"], 6.0)
        self.assertEqual(sm["sched_points_per_week"]["value"], 1.0)
        self.assertEqual(raw["rates"], {"eval_usd_per_point": 2.0, "scheduled_task_usd_per_point": 4.0,
                                        "thread_usd_per_point": thread_rate})
        self.assertEqual(raw["total"]["usd"], 10 + 4 + 4 + 4 * 68 / 168 + 1.0)
        self.assertEqual((raw["total"]["thread_spend_usd"], raw["total"]["scheduled_since"]), (10.0, "2026-10-19"))

    def test_the_loops_own_scheduled_tasks_are_kept_apart_from_every_scheduled_task(self):
        """the owner, 2026-12-30: the loop's share of a week leaves out the scheduled tasks outside the loop."""
        jobs = [{"kind": "scheduled task", "name": name, "lane": lane, "in_loop": loop, "usd_per_week": 4.0,
                 "points_per_week": points} for name, lane, loop, points in (
                     ("In", "meter", True, 3.0), ("Out", "meter", False, 2.0), ("Unmeasured", "meter", True, None),
                     ("Eval runner", "eval_cap", True, 9.0))]
        fires = [{"fired_at": "2026-10-28T00:00:00Z"}]
        sched = build.scheduled_tasks(({"jobs": jobs}, fires))
        self.assertEqual((sched["points_per_week"], sched["loop_points_per_week"]), (5.0, 3.0))
        raw = {}
        self.cb(sched=sched, raw=raw)
        weeks = build.spend_file(raw, NOW)["weeks"]
        self.assertEqual([w["scheduled_loop_points"] for w in weeks], [None, 3.0, 3.0 * (68 / 168)])
        self.assertEqual([w["scheduled_points"] for w in weeks][:2], [None, 5.0])

    def test_scheduled_tasks_before_the_fire_ledger_read_as_no_value(self):
        sched = {"usd_per_week": 7.0, "points_per_week": 1.0, "since": datetime(2026, 10, 28, tzinfo=timezone.utc),
                 "unmeasured": ["New"]}
        weeks, rows = self.cb(sched=sched)
        self.assertEqual([w["sched_points"] for w in weeks], [None, 1.0, round(68 / 168, 2)])
        self.assertEqual([w["total_points"] for w in weeks][0], None)
        sm = {r["key"]: r for r in rows}
        self.assertIn("1 unmeasured", sm["sched_points_per_week"]["note"])
        self.assertIn("from Oct 26", sm["points_per_verdict"]["note"])
        # Without the fire ledger there is no scheduled-task figure and no system total.
        weeks, rows = self.cb()
        self.assertEqual({w["sched_points"] for w in weeks} | {w["total_points"] for w in weeks}, {None})
        self.assertIsNone({r["key"]: r for r in rows}["sched_points_per_week"]["value"])

    def test_each_scheduled_task_row_carries_its_cost_in_points_most_expensive_first(self):
        jobs = [{"kind": "scheduled task", "id": "t1", "name": "Worker", "lane": "meter", "in_loop": True, "fires_per_week": 28,
                 "usd_per_fire": 2.0, "usd_per_week": 56.0, "points_per_fire": 0.5, "points_per_week": 14.0},
                {"kind": "scheduled task", "id": "t2", "name": "Runner", "lane": "eval_cap", "in_loop": True, "fires_per_week": 7,
                 "usd_per_fire": 0.4, "usd_per_week": 2.8, "points_per_fire": 0.1, "points_per_week": 0.7},
                {"kind": "scheduled task", "id": "t3", "name": "Unmeasured", "lane": "meter", "in_loop": False, "fires_per_week": 7,
                 "usd_per_fire": None, "usd_per_week": None, "points_per_fire": None, "points_per_week": None},
                {"kind": "workflow", "id": "w.yml", "lane": "actions_only", "usd_per_week": 0.0}]
        rows = [{"name": n, "id": i} for n, i in (("Unmeasured", "t3"), ("Workflow", "w.yml"), ("Runner", "t2"),
                                                  ("Worker", "t1"))]
        got = build.task_costs(rows, ({"jobs": jobs}, []))
        self.assertEqual([r["name"] for r in got][:2], ["Worker", "Runner"])
        by = {r["name"]: r for r in got}
        self.assertEqual((by["Worker"]["runs_per_week"], by["Worker"]["points_per_run"], by["Worker"]["points_per_week"]),
                         (28, 0.5, 14.0))
        self.assertEqual((by["Runner"]["lane"], by["Worker"]["in_loop"], by["Unmeasured"]["in_loop"]), ("eval_cap", True, False))
        # Unmeasured is no value, never a guess; a workflow uses no allowance and carries no cost.
        self.assertEqual((by["Unmeasured"]["runs_per_week"], by["Unmeasured"]["points_per_week"]), (7, None))
        self.assertNotIn("points_per_week", by["Workflow"])
        sched = build.scheduled_tasks(({"jobs": jobs}, [{"fired_at": "2026-11-13T06:56:00Z", "session_id": "cse_a"},
                                                        {"fired_at": "2026-11-10T02:06:00Z"}]))
        # The eval runner is inside eval runs: only meter-lane tasks count.
        self.assertEqual((sched["usd_per_week"], sched["points_per_week"], sched["unmeasured"], sched["sessions"]),
                         (56.0, 14.0, ["Unmeasured"], {"cse_a"}))
        self.assertEqual(sched["since"], datetime(2026, 11, 10, 2, 6, tzinfo=timezone.utc))
        self.assertIsNone(build.scheduled_tasks(None))

    def test_the_bars_follow_the_week_and_the_date(self):
        def bars(now, **kw):
            _, rows = self.cb(now=now, **kw)
            return {r["key"]: r for r in rows}
        sm = bars(self.cb_now())
        self.assertEqual((sm["bar_changes"]["status"], sm["bar_build"]["status"]), ("Not met", "Met"))
        self.assertIn("Due Dec 15", sm["bar_build"]["note"])
        self.assertNotIn("bar_verdict", sm)
        prs = [{"repo": "o/r", "number": n, "url": "u", "head_ref": f"eval-improve/s{n}", "title": "t",
                "state": "closed", "merged_at": "2026-10-20T10:00:00Z"} for n in (1, 2, 3)]
        usage = [{"week": "2026-10-19", "kind": "skill", "name": f"s{n}", "invocations": 1} for n in (1, 2, 3)]
        late = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)
        sm = bars(late, prs=prs, usage_rows=usage)
        self.assertEqual((sm["bar_changes"]["status"], sm["bar_verdict"]["value"]), ("Met", "Met: keep the eval system"))
        hot = [self.sample("2026-12-10T00:00:00Z", 100000, created="2026-12-10T00:00:00Z")]
        # A thread rate needs thread dollars in a complete week with a meter reading.
        hot = [self.sample("2026-10-20T00:00:00Z", 0, created="2026-10-20T00:00:00Z"),
               self.sample("2026-10-21T00:00:00Z", 100, created="2026-10-20T00:00:00Z")] + hot
        ppu_rows = [self.plan_row("2026-10-20T10:00:00Z", 1, after=50)]
        sm = bars(late, prs=prs, usage_rows=usage, samples=hot, plan_rows=ppu_rows)
        self.assertEqual(sm["bar_build"]["group"], "development")
        self.assertEqual((sm["bar_build"]["status"], sm["bar_verdict"]["value"]),
                         ("Not met", "Missed: cut back to guidance-only evals"))

    def test_summary_notes_show_no_iso_dates_only_eastern_day_labels(self):
        import re
        _, rows = self.cb(now=self.cb_now())
        notes = {r["key"]: r["note"] for r in rows}
        for key, note in notes.items():
            self.assertIsNone(re.search(r"\d{4}-\d{2}-\d{2}", note), f"{key}: {note}")
        self.assertIn("since Oct 19:", notes["points_per_verdict"])
        self.assertIn("since Oct 19 over", notes["api_usd_per_verdict"])
        self.assertIn("merged since Oct 19, against the keep and remove verdicts", notes["decision_yield"])
        self.assertIn("in the week of Mon Oct 26", notes["real_work_reach"])
        self.assertIn("Due Dec 15.", notes["bar_build"])
        self.assertIn("the week of Mon Oct 26", notes["bar_build"])
        self.assertEqual(build.day_text("2026-12-15"), "Dec 15")
        self.assertEqual(build.week_text("2026-11-02"), "week of Mon Nov 2")

    def test_cost_benefit_placeholder_before_the_first_week(self):
        weeks, summary_rows = self.cb(now=datetime(2026, 10, 1, tzinfo=timezone.utc))
        self.assertEqual([w["week"] for w in weeks], ["none"])
        self.assertTrue(summary_rows)

    def hb_item(self, n, state="open", created="2026-10-20T12:00:00Z", closed=None, **kw):
        row = {"repo": "example-adopter/example-repo", "number": n, "url": f"https://example.com/{n}", "title": f"T{n}",
               "state": state, "created_at": created, "closed_at": closed, "kind": "partial", "severity": "low",
               "finding_id": f"demo-{n}"}
        row.update(kw)
        return row

    HB_NOW = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)

    def test_half_built_missing_dump_is_not_checked(self):
        issues, summary = build.half_built({}, self.HB_NOW)
        self.assertEqual([r["key"] for r in issues], ["none"])
        self.assertEqual((summary[0]["status"], summary[0]["checked_at"]), ("not-checked", None))
        _, via_build = build.half_built(build.load(str(self.tmp / "absent.json"), {}), self.HB_NOW)
        self.assertEqual(via_build[0]["status"], "not-checked")

    def test_half_built_empty_dump_is_clear(self):
        dump = {"checked_at": "2026-11-03T10:00:00Z", "total_count": 0, "incomplete": False, "items": []}
        issues, summary = build.half_built(dump, self.HB_NOW)
        self.assertEqual([r["key"] for r in issues], ["none"])
        self.assertEqual((summary[0]["status"], summary[0]["checked_at"]), ("clear", "2026-11-03T10:00:00Z"))
        self.assertIs(summary[0]["incomplete"], False)

    def test_half_built_counts_sorts_and_drops_old_closed_items(self):
        items = [
            self.hb_item(1, severity="low", created="2026-10-01T12:00:00Z"),
            self.hb_item(2, severity="high", kind="broken", created="2026-10-30T12:00:00Z"),
            self.hb_item(3, severity="high", kind="idle", created="2026-10-25T12:00:00Z"),
            self.hb_item(4, severity="medium", kind="implied-only"),
            self.hb_item(5, state="closed", severity="high", closed="2026-10-30T12:00:00Z"),
            self.hb_item(6, state="closed", closed="2026-10-26T11:59:00Z"),
            self.hb_item(7, state="closed", closed=None)]
        dump = {"checked_at": "2026-11-03T10:00:00Z", "incomplete": True, "items": items}
        issues, summary = build.half_built(dump, self.HB_NOW)
        self.assertEqual([r["number"] for r in issues], [3, 2, 4, 1, 5])
        self.assertEqual(issues[0]["key"], "example-adopter/example-repo#3")
        self.assertEqual((issues[0]["opened"], issues[0]["age_days"], issues[0]["closed_at"]), ("2026-10-25", 9, None))
        self.assertEqual(issues[-1]["closed_at"], "2026-10-30T12:00:00Z")
        self.assertEqual({k: v for k, v in summary[0].items() if k != "key"},
                         # No counts: the page counts the issue rows, the one source.
                         {"checked_at": "2026-11-03T10:00:00Z", "incomplete": True, "status": "attention"})

    def test_half_built_puts_high_first_then_what_needs_the_owner(self):
        dump = {"checked_at": "2026-11-03T10:00:00Z", "items": [
            self.hb_item(1, severity="medium", created="2026-10-01T12:00:00Z"),
            self.hb_item(2, severity="low", labels=["half-built-or-broken", "needs-owner"]),
            self.hb_item(3, severity="high"),
            self.hb_item(4, severity="medium", labels=["needs-owner"], created="2026-10-30T12:00:00Z")]}
        issues, summary = build.half_built(dump, self.HB_NOW)
        self.assertEqual([r["number"] for r in issues], [3, 4, 2, 1])
        self.assertEqual([r["needs_owner"] for r in issues], ["", "needs you", "needs you", ""])

    def test_half_built_unknown_kind_and_severity(self):
        dump = {"checked_at": "2026-11-03T10:00:00Z", "items": [
            self.hb_item(1, kind=None, severity=None), self.hb_item(2, severity="low")]}
        issues, summary = build.half_built(dump, self.HB_NOW)
        self.assertEqual([(r["number"], r["kind"], r["severity"]) for r in issues],
                         [(2, "partial", "low"), (1, "unknown", "unknown")])
        self.assertEqual(summary[0]["status"], "attention")

    def test_a_build_without_the_explorer_document_refuses(self):
        (self.results / "explorer" / "latest.json").unlink()
        with self.assertRaises(SystemExit) as e:
            build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                        "--config", str(DASH / "config.example"), "--out", str(self.tmp / "ds"), "--now", NOW.isoformat()])
        self.assertIn("explorer", str(e.exception.code))

    def test_spend_writes_weekly_totals_in_the_spend_file_shape(self):
        """--spend writes what scripts/explorer_public.py's build_spend reads, totals only."""
        spend = self.tmp / "weekly.json"
        now = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
        build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                    "--config", str(DASH / "config.example"), "--out", str(self.tmp / "ds"),
                    "--now", now.isoformat(), "--spend", str(spend)])
        doc = json.loads(spend.read_text())
        self.assertEqual((doc["schema"], doc["generated_at"]), (1, "2026-10-30T12:00:00Z"))
        self.assertEqual([w["week"] for w in doc["weeks"]], ["2026-10-19", "2026-10-26"])
        for w in doc["weeks"]:
            self.assertEqual(set(w), {"week", "table", "eval_runs", "plan_meter_points", "run_usd", "scheduled_usd",
                                      "api_usd", "run_points", "scheduled_points", "scheduled_loop_points",
                                      "thread_spend_usd"})
            self.assertEqual(w["table"], allowance_points.read_lock()["tables"][0])
            self.assertIsInstance(w["eval_runs"], int)
        total = doc["total"]
        self.assertEqual(total["since"], "2026-10-19")
        for key, part in (("run_usd", "run_usd"), ("thread_spend_usd", "thread_spend_usd"), ("api_usd", "api_usd"),
                          ("run_points", "run_points")):
            self.assertAlmostEqual(sum(w[part] for w in doc["weeks"]), total[key], msg=key)
        # The total is the system's use; development (thread_spend_usd) is never in it.
        self.assertAlmostEqual(total["usd"], total["run_usd"] + (total["scheduled_usd"] or 0) + total["api_usd"])
        sys.path.insert(0, str(REPO / "scripts"))
        import explorer_public
        tree = self.tmp / "tree"
        write(tree / "spend" / "weekly.json", doc)
        got = explorer_public.build_spend(tree, True)
        self.assertEqual([w["week"] for w in got["weeks"]], ["2026-10-26", "2026-10-19"], "the public export reads it whole")

    def test_a_locked_week_on_the_results_branch_is_copied_by_the_refresh_and_its_figures_feed_the_pages(self):
        """skills-evals#1274 W4: `--results`' spend/weekly.json holds a locked row; the refresh writes it
        back unchanged, the dashboard's week rows and totals use its figures, and an open week that
        is due is stamped once."""
        locked = {"week": "2026-10-19", "table": "atlas-2026-10-29", "eval_runs": 7, "plan_meter_points": 4.0,
                  "run_usd": 12.0, "scheduled_usd": 3.0, "api_usd": 1.5, "run_points": 123.456789,
                  "scheduled_points": 2.5, "thread_spend_usd": 6.0, "plan": "Example plan",
                  "locked_at": "2026-11-09T17:00:00Z"}
        write(self.results / "spend" / "weekly.json", {"schema": 1, "generated_at": "2026-11-09T17:00:00Z", "weeks": [locked]})
        now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
        spend, out = self.tmp / "weekly.json", self.tmp / "ds"
        # A healthy refresh has session costs and the fire ledger; without either it locks nothing.
        inputs = self.tmp / "inputs"
        shutil.copytree(DASH / "inputs.example", inputs)
        sample = {"at": "2026-10-28T10:00:00Z", "session_id": "s1", "cost_usd": 2.0,
                  "created_at": "2026-10-28T09:00:00Z", "updated_at": "2026-10-28T10:00:00Z"}
        (inputs / "session_costs.jsonl").write_text(json.dumps(sample) + "\n")
        ledger = self.tmp / "routine-fires.jsonl"
        ledger.write_text(json.dumps({"trigger_id": "trig_example_worker", "fired_at": "2026-10-29T12:00:00Z",
                                      "total_cost_usd": 1.0, "last_served_model": "model-a"}) + "\n")
        wf = self.tmp / "roots" / "_agent-guidance" / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "fleet-worker-fire.yml").write_text("on:\n  schedule:\n    - cron: '0 */6 * * *'\njobs: {}\n")
        args = ["--results", str(self.results), "--inputs", str(inputs), "--config", str(DASH / "config.example"),
                "--out", str(out), "--now", now.isoformat(), "--spend", str(spend),
                "--workflows-root", str(self.tmp / "roots")]
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"ROUTINE_FIRES_LEDGER": str(ledger)}):
            build.main(args)
        doc = json.loads(spend.read_text())
        rows = {w["week"]: w for w in doc["weeks"]}
        self.assertEqual(rows["2026-10-19"], locked, "copied unchanged, its own table and stamp included")
        # The weeks the refresh adds are stamped once, with this refresh's time, and name the pin's table.
        stamped = {w["week"] for w in doc["weeks"] if w.get("locked_at") == "2026-12-16T12:00:00Z"}
        self.assertEqual(stamped, {"2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23"})
        self.assertEqual({rows[k]["table"] for k in stamped}, {allowance_points.read_lock()["tables"][0]})
        self.assertNotIn("locked_at", rows["2026-12-14"])
        # The same refresh with no fire ledger (a degraded one) stamps no new week, and still copies the locked row.
        degraded = self.tmp / "degraded.json"
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("ROUTINE_FIRES_LEDGER", None)
            build.main([*args[:args.index("--spend")], "--spend", str(degraded)])
        again = {w["week"]: w for w in json.loads(degraded.read_text())["weeks"]}
        self.assertEqual({k for k, w in again.items() if "locked_at" in w}, {"2026-10-19"})
        self.assertEqual(again["2026-10-19"], locked)
        weeks = {w["week"]: w for w in json.loads((out / "cost_benefit_weeks.json").read_text())}
        self.assertEqual((weeks["2026-10-19"]["run_count"], weeks["2026-10-19"]["run_points_est"],
                          weeks["2026-10-19"]["api_usd"], weeks["2026-10-19"]["dev_usd"]), (7, 123.46, 1.5, 6.0))
        self.assertAlmostEqual(doc["total"]["run_points"], sum(w["run_points"] for w in doc["weeks"]))
        self.assertGreaterEqual(doc["total"]["run_points"], 123.456789)
        # The file passes the gate and the schema, and the gate keeps the locked row.
        sys.path.insert(0, str(REPO / "scripts"))
        import ingest_routine_results as ingest
        import jsonschema
        schema = json.loads((REPO / "explorer" / "schema.json").read_text())
        jsonschema.validate(doc, schema["$defs"]["spend_file"], cls=jsonschema.validators.validator_for(schema))
        ingest.check_spend(doc, spend.read_text(), "built spend file")
        ingest.check_locked_kept(json.dumps({"weeks": [locked]}).encode(), spend.read_bytes(), "built spend file")

    def test_plan_meter_points_is_marked_reference_only_where_it_is_published(self):
        # 2026-12-08: published with no value for guidance runs and read by no page.
        schema = json.loads((REPO / "explorer" / "schema.json").read_text(encoding="utf-8"))
        for where in (schema["$defs"]["spend_week"]["properties"],
                      schema["$defs"]["spend_file"]["properties"]["weeks"]["items"]["properties"]):
            self.assertIn("Reference only", where["plan_meter_points"]["description"])
        pages = "".join(p.read_text(encoding="utf-8") for p in (REPO / "explorer" / "src").rglob("*.js"))
        self.assertNotIn("plan_meter_points", pages, "a page now reads it: drop the reference-only mark")

    def test_spend_carries_loop_jobs_only_with_a_fire_ledger(self):
        """--spend adds `loop_jobs` when ROUTINE_FIRES_LEDGER names a ledger (with --workflows-root), and omits it otherwise."""
        import os
        from unittest import mock
        now = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
        ledger = self.tmp / "routine-fires.jsonl"
        ledger.write_text(json.dumps({"trigger_id": "trig_example_worker", "fired_at": "2026-10-29T12:00:00Z",
                                      "total_cost_usd": 1.0, "last_served_model": "model-a"}) + "\n")
        # The example Fleet worker is fired by this workflow; without it its rate is unknown.
        wf = self.tmp / "roots" / "_agent-guidance" / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "fleet-worker-fire.yml").write_text(
            "on:\n  schedule:\n    - cron: '0 */6 * * *'\njobs: {}\n")
        for name, env in (("with", {"ROUTINE_FIRES_LEDGER": str(ledger)}), ("without", {})):
            spend = self.tmp / f"{name}.json"
            with mock.patch.dict(os.environ, env):
                if not env:
                    os.environ.pop("ROUTINE_FIRES_LEDGER", None)
                build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                            "--config", str(DASH / "config.example"), "--out", str(self.tmp / "ds"),
                            "--now", now.isoformat(), "--spend", str(spend),
                            "--workflows-root", str(self.tmp / "roots")])
            doc = json.loads(spend.read_text())
            if env:
                self.assertEqual(set(doc["loop_jobs"]), {"as_of", "points_per_week", "usd_per_week", "big_parts"})
                self.assertEqual(doc["loop_jobs"]["as_of"], "2026-10-30T12:00:00Z")
            else:
                self.assertNotIn("loop_jobs", doc)

    def test_spend_stops_when_an_in_loop_rate_cannot_be_read(self):
        """2026-12-21: a file without `loop_jobs` replaced a good one and stopped every eval fire."""
        import os
        from unittest import mock
        ledger = self.tmp / "routine-fires.jsonl"
        ledger.write_text("")
        spend = self.tmp / "spend.json"
        job = {"id": "t", "name": "Loop worker", "kind": "scheduled task", "in_loop": True, "lane": "meter",
               "points_per_week": None, "fires_per_week": None, "rate_source": "firing workflow a/b.yml not scanned"}
        tb = ({"jobs": [job], "loop_meter_usd_per_week": 0.0, "loop_meter_points_per_week": 0.0}, [])
        with mock.patch.dict(os.environ, {"ROUTINE_FIRES_LEDGER": str(ledger)}), \
                mock.patch.object(build, "task_breakdown", return_value=tb), \
                mock.patch.object(build, "build", return_value={}), \
                self.assertRaises(SystemExit) as stop:
            build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                        "--config", str(DASH / "config.example"), "--out", str(self.tmp / "ds"),
                        "--spend", str(spend), "--workflows-root", str(self.tmp)])
        self.assertIn("Loop worker: firing workflow a/b.yml not scanned", str(stop.exception))
        self.assertFalse(spend.exists())

    def test_spend_file_keeps_full_precision(self):
        raw = {"weeks": [{"week": "2026-10-19", "run_count": 3, "run_meter_points": 1.23456, "api_usd": 0.333333,
                          "dev_usd": 2.0000001, "run_usd": 0.1234567, "scheduled_usd": 0.7654321}],
               "total": {"usd": 1 / 3, "cost_per_verdict": 1 / 3}}
        doc = build.spend_file(raw, NOW, "Example plan")
        w = doc["weeks"][0]
        self.assertEqual((w["plan_meter_points"], w["api_usd"], w["thread_spend_usd"], w["run_usd"], w["scheduled_usd"]),
                         (1.23456, 0.333333, 2.0000001, 0.1234567, 0.7654321))
        self.assertNotIn("cost_per_verdict", w)
        # skills-evals#1274 W0 golden: the new `table` key is the only change to a week row, and
        # it is the id evals/usage-weights.lock pins, read from it.
        self.assertEqual(w["table"], allowance_points.read_lock()["tables"][0])
        self.assertEqual({k: v for k, v in w.items() if k != "table"},
                         {"week": "2026-10-19", "eval_runs": 3, "plan_meter_points": 1.23456,
                          "run_usd": 0.1234567, "scheduled_usd": 0.7654321, "api_usd": 0.333333,
                          "run_points": None, "scheduled_points": None, "scheduled_loop_points": None,
                          "thread_spend_usd": 2.0000001})
        self.assertEqual(doc["total"]["cost_per_verdict"], 1 / 3)
        self.assertEqual(doc["plan"], "Example plan")
        self.assertNotIn("plan", build.spend_file(raw, NOW))

    def test_scheduled_columns_are_labeled_an_estimate(self):
        # #1306: scheduled_usd is a flat modeled rate (scheduled_week_usd), not a weekly measurement.
        doc = build.spend_file({"weeks": []}, NOW)
        self.assertEqual(doc["scheduled_basis"], "estimate")
        self.assertIn("median run cost", doc["scheduled_model"])
        self.assertLessEqual(len(doc["scheduled_model"]), 300)

    def test_verdicts_including_removed_adds_removed_skills_with_runs(self):
        explorer = {"skills": [{"verdict": "keep"}, {"verdict": "insufficient"}],
                    "guidance": {"sections": [{"verdict": "remove"}]},
                    "removed_skills": [{"discarded_runs": {"total": 3}}, {"discarded_runs": None}, {}]}
        self.assertEqual(build.decided_count(explorer), 2)
        self.assertEqual(build.removed_with_runs(explorer), 1)
        self.assertEqual(build.removed_with_runs({}), 0)

    def test_allowance_counts_the_window_the_guard_enforces(self):
        """Spend since the Monday 17:00 UTC reset, not a rolling seven days (the guard's `window_start`)."""
        now = datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc)
        rows = build.allowance(self.results, now)
        self.assertEqual(rows[0]["measure"], "eval_spend_since_reset")
        self.assertEqual(rows[0]["window_start"], "2026-11-09T17:00:00Z")
        self.assertEqual(rows[0]["week_resets_at"], "2026-11-16T17:00:00Z")

    def test_the_page_is_the_explorer_build_and_reads_every_dataset(self):
        """dashboard/page/index.html is explorer/'s private build (explorer/build.js);
        explorer/test/run.js checks it is fresh."""
        page = (DASH / "page" / "index.html").read_text()
        self.assertTrue(page.startswith("<style>"), "a Dashboard page fragment")
        self.assertEqual(page.count("<script>"), 1)
        self.assertNotIn("d3.", page)
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        for name in defined:
            self.assertRegex(page, r'["\']' + name + r'["\']', f"the page never reads {name}")
        for name, key in (("half_built_issues", "key"), ("usage_rows", "kind"),
                          ("cost_benefit_weeks", "week"), ("run_stream", "key"), ("waiting", "id")):
            # The build writes string literals in whichever quote stores smaller.
            self.assertRegex(page, name + r':\s*["\']' + key + r'["\']', f"{name} placeholder rows stay hidden")

    def test_builds_from_fully_empty_inputs(self):
        # Cold start: a new adopter has no thread list and no dumps. The
        # example config builds anyway, and the empty thread dataset
        # carries one placeholder row.
        empty_results, empty_inputs, out = self.tmp / "r0", self.tmp / "i0", self.tmp / "ds0"
        empty_results.mkdir()
        empty_inputs.mkdir()
        # The one input a build requires: the public explorer document,
        # which explorer-data.yml writes on its first run.
        write(empty_results / "explorer" / "latest.json", {"schema_version": 1})
        build.main(["--results", str(empty_results), "--inputs", str(empty_inputs),
                    "--config", str(DASH / "config.example"), "--out", str(out), "--now", NOW.isoformat()])
        threads = json.loads((out / "threads.json").read_text())
        self.assertEqual([r["id"] for r in threads], ["none"])
        for name in {p.stem for p in out.glob("*.json")}:
            self.assertTrue(json.loads((out / f"{name}.json").read_text()), name)
        # The page (built from explorer/src) hides the placeholder.
        keys = (REPO / "explorer" / "src" / "private" / "datasets.js").read_text()
        self.assertIn("threads: 'id'", keys)

    def test_the_page_names_no_owner(self):
        page = (DASH / "page" / "index.html").read_text()
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        words = json.dumps({k: [v.get("title"), v.get("description")] for k, v in defined.items()})
        # The private page speaks to its reader: what waits, and the front tab's name.
        self.assertIn("Nothing is waiting on you.", page)
        self.assertIn("waiting on you", page)
        self.assertIn("Today", page)
        for text in (page, words):
            # The kit's invented person (bootstrap/lib/substitute.py gives
            # it the adopter's name); "the owner" is the page's own word.
            for name in ("Waiting on Example Adopter", "Example Adopter's", "Example Adopter "):
                self.assertNotIn(name, text)

    def test_build_py_prose_uses_no_banned_phrase(self):
        """Reader-facing strings in build.py avoid the phrases explorer/test/banned-phrases.json retires.

        Same list and matching as the explorer's test: case-insensitive on word
        boundaries. Docstrings are not reader-facing and are skipped.
        """
        import ast
        spec_ = json.loads((REPO / "explorer" / "test" / "banned-phrases.json").read_text())
        phrases = spec_["phrases"] if isinstance(spec_, dict) else spec_
        allow = spec_.get("allow", []) if isinstance(spec_, dict) else []
        self.assertGreaterEqual(len(phrases), 20)
        matchers = [(b["phrase"], re.compile(r"(?<![A-Za-z0-9_])" + re.escape(b["phrase"]) + r"(?![A-Za-z0-9_])", re.I))
                    for b in phrases]
        source = (DASH / "build.py").read_text()
        tree = ast.parse(source)
        docstrings = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) \
                    and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str):
                docstrings.add(id(n.body[0].value))
        # Every string constant, including the literal parts of an f-string (a
        # tokenizer sees those as FSTRING_MIDDLE, not STRING, on Python 3.12).
        found = []
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Constant) and isinstance(n.value, str)) or id(n) in docstrings or " " not in n.value:
                continue
            if any(a["file"] == "dashboard/build.py" and a["substring"] in n.value for a in allow):
                continue
            for phrase, rx in matchers:
                if rx.search(n.value):
                    found.append(f"build.py:{n.lineno}: {phrase!r} in {n.value[:80]}")
        self.assertEqual(found, [])

    def test_standing_yes_keeps_the_last_seven_days_newest_first(self):
        # NOW is 1:00 PM on Jan 6 UTC, so the window is Dec 31 through Jan 6.
        log = "\n".join([
            "# Standing yes: log of uses", "Prose that mentions 2026-01-05 | in passing is not a row.",
            "| Date (ET) | Thread | What was done | Link |", "|---|---|---|---|",
            "2025-12-30 | Old | too old | https://github.com/example-owner/r/pull/1",
            "2025-12-31 | Edge | oldest kept | https://github.com/example-owner/r/pull/2",
            "| 2026-01-05 | Piped | with outer pipes | https://github.com/example-owner/r/issues/3 |",
            "2026-01-05 11:58 AM | Timed | later that day | https://github.com/example-owner/r/pull/4 https://example.com/x",
            "2026-01-05 | Plain | a | b | https://github.com/example-owner/r/pull/5",
            "2026-01-07 | Future | after today | https://github.com/example-owner/r/pull/6",
            "2026-02-30 | Bad date | never | https://github.com/example-owner/r/pull/7",
        ])
        rows = build.standing_yes(log, NOW)
        self.assertEqual([r["thread"] for r in rows], ["Timed", "Plain", "Piped", "Edge"])
        self.assertEqual(rows[0]["date"], "Jan 5, 11:58 AM")
        self.assertEqual(rows[1]["date"], "Jan 5")
        self.assertEqual(rows[1]["what"], "a|b", "a pipe inside the middle cell stays in the text")
        self.assertEqual([(l["label"], l["url"]) for l in rows[0]["links"]],
                         [("r#4", "https://github.com/example-owner/r/pull/4"), ("example.com", "https://example.com/x")])
        self.assertEqual(rows[2]["links"][0]["label"], "r#3", "the trailing pipe is not part of the link")

    def test_standing_yes_reads_bullets_and_keeps_a_bullet_without_cells_whole(self):
        """Most log rows start with `- `; until 2026-12-23 those were skipped and the panel read empty."""
        rows = build.standing_yes("\n".join([
            "- 2026-01-05 | Bulleted | merged it | https://github.com/example-owner/r/pull/1",
            "- 2026-01-04, Commas: fixed it, https://github.com/example-owner/r/pull/2",
            "2026-01-03, prose that starts with a date", "- a bullet with no date"]), NOW)
        self.assertEqual([(r["thread"], r["what"]) for r in rows], [
            ("Bulleted", "merged it"), ("", "Commas: fixed it, https://github.com/example-owner/r/pull/2")])
        self.assertEqual([r["links"][0]["label"] for r in rows], ["r#1", "r#2"])

    def test_standing_yes_uses_the_utc_date(self):
        late = datetime(2026, 1, 6, 23, 30, tzinfo=timezone.utc)  # still Jan 6: Dec 31 is the oldest day kept
        self.assertEqual(build.standing_yes("2025-12-31 | T | w | l", late)[0]["thread"], "T")
        later = datetime(2026, 1, 7, 0, 30, tzinfo=timezone.utc)  # Jan 7: Dec 31 is out
        self.assertEqual(build.standing_yes("2025-12-31 | T | w | l", later)[0]["id"], "empty")

    def test_standing_yes_empty_and_missing_are_one_sentence_row_each(self):
        self.assertEqual(build.standing_yes("# Standing yes\n\n| Date | Thread |\n|---|---|\n", NOW),
                         [{"id": "empty", "day": None, "date": None, "thread": None,
                           "what": "No uses in the last 7 days", "links": []}])
        self.assertEqual(build.standing_yes("2025-01-01 | Old | w | l", NOW)[0]["id"], "empty")
        missing = build.standing_yes(None, NOW)
        self.assertEqual((missing[0]["id"], missing[0]["what"]), ("missing", "Log not found"))

    def test_the_build_writes_the_standing_yes_dataset_and_never_fails_without_the_log(self):
        out = self.tmp / "ds-sy"
        # inputs.example carries a log shaped like the real one: it is built, newest first.
        build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                    "--config", str(DASH / "config.example"), "--out", str(out), "--now", NOW.isoformat()])
        rows = json.loads((out / "standing_yes.json").read_text())
        self.assertEqual([r["thread"] for r in rows], ["Tidy the loop", "Fix the page"])
        self.assertEqual([l["label"] for l in rows[0]["links"]], ["notes#12", "notes#13"])
        # Without the input file the dataset is one "Log not found" row and the build still succeeds.
        bare = self.tmp / "inputs-bare"
        shutil.copytree(DASH / "inputs.example", bare)
        (bare / "standing_yes.md").unlink()
        out2 = self.tmp / "ds-sy2"
        build.main(["--results", str(self.results), "--inputs", str(bare),
                    "--config", str(DASH / "config.example"), "--out", str(out2), "--now", NOW.isoformat()])
        self.assertEqual(json.loads((out2 / "standing_yes.json").read_text())[0]["what"], "Log not found")
        defined = json.loads((DASH / "page" / "datasets.json").read_text())
        self.assertIn("standing_yes", defined)
        self.assertIn("standing_yes_log", json.loads((DASH / "config.example" / "site.json").read_text()))


def full_document():
    """An explorer document holding every field the private page reads, and plenty it does not."""
    subject = {"status": "covered", "verdict": "keep", "confidence": {"helps": 0.9, "no_help": 0.1, "cells": [1]},
               "run_utility": [{"class": "decisive", "date": "2026-01-02", "runs": 3, "cost_usd": 2.5, "cost_unknown": 0, "extra": 1},
                               {"class": "building", "date": "2026-01-03", "runs": 2, "cost_usd": 1.0, "cost_unknown": 1}],
               "decisions": [{"decided": "2026-01-02", "model": "m"}], "runs": [{"at": "2026-01-02T00:00:00Z"}]}
    alert = {"kind": "retire", "name": "public-skill", "subject": "skill", "text": "due for removal"}
    regression = {"kind": "regression", "name": "other-section", "subject": "guidance", "model": "m", "text": "fell"}
    return {"schema_version": 1, "generated_at": "2026-01-05T00:00:00Z", "newest_run": "2026-01-04T00:00:00Z", "eval_mode": "on-demand",
            "alerts": [alert, regression, {**alert, "name": "public-section", "subject": "guidance"}],
            "fires_without_results": {"without_results": 2, "rejected": 1, "counted": 9, "since": "2026-01-01T00:00:00Z", "sweeps": []},
            "calendar": {"anchor": "2026-01-05T17:00:00Z"}, "policy": {"benefit_confidence": 0.9}, "removal_policy": {"floor_weeks": 4},
            "usage": {"from": "2026-01-01T00:00:00Z", "to": "2026-01-05T00:00:00Z"},
            "lessons": {"date": "2026-01-04", "items": [], "issues": []},
            "roster": {"arms": [{"model": "claude-sonnet-9-9", "reason": "r"}], "judge": {"model": "claude-opus-9-9"}},
            "spend": {"rates": {"eval_usd_per_point": 10.0}, "weeks": [{"week": "2026-01-05"}]},
            "tour": {"words": {"sure": "How sure is it?", "head": "h"}, "stories": []},
            "fixture_queue": {"findings": [{"finding_id": "f1", "kind": "broken", "severity": "high", "subject": "x",
                                            "url": "https://github.com/example-owner/r/issues/1"}], "fixtures": [{"path": "p"}], "requests": []},
            "skills": [{"name": "public-skill", "description": "d", **subject}],
            "guidance": {"sections": [{"id": "public-section", "heading": "H", **subject}, {"id": "other-section", "heading": "O", "status": "covered"}],
                         "removed": [1]},
            "evals": {"runs": [{"skill": "public-skill"}], "bare_runs": []}, "activity": {"pulls": []}, "hooks": {"checks": []},
            "model_pairs": {"pairs": []}, "evolution": {"weeks": []}, "agent_made": {"items": []}, "removed_skills": []}


#: Renders every page of the committed private build from one explorer document and prints the node trees.
RENDER = r"""
const fs = require('fs'), vm = require('vm');
const [page, full, reduced] = process.argv.slice(2);
const script = /<script>([\s\S]*)<\/script>/.exec(fs.readFileSync(page, 'utf8'))[1];
const box = { module: { exports: {} }, URL, URLSearchParams, Intl, console, Date, Math, JSON };
vm.runInNewContext(script, box);
const P = box.module.exports;
const priv = { skills: [{ name: 'secret-skill', status: 'covered', description: 'Private. More.', runs: [] }, { name: 'untested', status: 'skipped' }],
  evals: { runs: [], bare_runs: [] } };
const table = { refresh: [{ refreshed_at: '2026-01-05T12:00:00Z', refresh_every_hours: 24, explorer_url: 'https://explorer.example.com/' }] };
const dash = { data: (id) => (id in table ? { status: 'ok', data: table[id] } : { status: 'error' }) };
const ext = P.makeExt(dash, { now: () => Date.parse('2026-01-05T13:00:00Z') });
const routes = ['#/needs', '#/activity', '#/private', '#/setup', '#/skills/secret-skill', '#/skills/public-skill', '#/hooks'].map((h) => P.parsePrivate(h, ''));
const render = (file) => {
  const doc = P.mergePrivate(JSON.parse(fs.readFileSync(file, 'utf8')), priv);
  const q = { text: 'secret', registry: '', verdict: '', model: '', stakes: '' };
  return routes.map((r) => JSON.stringify(P.renderPrivate(doc, r, { ext }))).concat(JSON.stringify(P.renderPrivate(doc, routes[0], { ext, search: q })));
};
process.stdout.write(JSON.stringify({ full: render(full), reduced: render(reduced) }));
"""


class ExplorerSplitTests(unittest.TestCase):
    """The dashboard keeps only what the public explorer does not show (2027-01-01)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.results = make_results(self.tmp)

    def build_with(self, **change):
        config = self.tmp / "config"
        shutil.rmtree(config, ignore_errors=True)
        shutil.copytree(DASH / "config.example", config)
        site = json.loads((config / "site.json").read_text())
        site.pop("explorer_url")
        site.update(change)
        (config / "site.json").write_text(json.dumps(site))
        out = self.tmp / "ds"
        shutil.rmtree(out, ignore_errors=True)
        build.main(["--results", str(self.results), "--inputs", str(DASH / "inputs.example"),
                    "--config", str(config), "--out", str(out), "--now", NOW.isoformat()])
        return json.loads((out / "refresh.json").read_text())[0]

    def test_the_refresh_row_carries_the_explorer_address(self):
        for url in ("https://explorer.example.com/tools/", "https://claude.ai/artifact/abc", None):
            self.assertEqual(self.build_with(explorer_url=url)["explorer_url"], url)

    def test_build_stops_without_a_valid_explorer_url(self):
        bad = ({}, {"explorer_url": "http://example.com/"}, {"explorer_url": "javascript:alert(1)"},
               {"explorer_url": ""}, {"explorer_url": "https://"}, {"explorer_url": "https://a b/"}, {"explorer_url": 7},
               {"explorer_url": False})
        for change in bad:
            with self.subTest(change=change):
                with self.assertRaises(SystemExit) as stop:
                    self.build_with(**change)
                message = str(stop.exception)
                self.assertIn("site.json", message)
                self.assertIn('"explorer_url"', message)
                self.assertIn("https address of your ACSI Explorer", message)
                self.assertIn("or null", message)
                self.assertFalse((self.tmp / "ds").exists(), "nothing is written")

    def test_the_example_config_has_no_address(self):
        self.assertIsNone(json.loads((DASH / "config.example" / "site.json").read_text())["explorer_url"])

    def test_the_explorer_dataset_is_cut_to_what_the_page_reads(self):
        cut = build.page_document(full_document())
        self.assertEqual(set(cut), {"schema_version", "generated_at", "newest_run", "eval_mode", "alerts", "fires_without_results",
                                    "calendar", "policy", "removal_policy", "usage", "lessons", "roster", "spend", "tour",
                                    "fixture_queue", "skills", "guidance"})
        self.assertEqual(cut["spend"], {"rates": {"eval_usd_per_point": 10.0}})
        self.assertEqual(cut["tour"], {"words": {"sure": "How sure is it?"}})
        self.assertEqual(set(cut["fixture_queue"]), {"findings"})
        self.assertEqual(set(cut["guidance"]), {"sections"})
        self.assertEqual(set(cut["skills"][0]), {"name", "status", "verdict", "confidence", "run_utility", "decisions"})
        self.assertEqual(set(cut["guidance"]["sections"][0]), {"id", "status", "verdict", "confidence", "run_utility", "decisions"})
        self.assertEqual(cut["skills"][0]["confidence"], {"helps": 0.9, "no_help": 0.1})
        self.assertEqual(set(cut["skills"][0]["run_utility"][0]), {"class", "date", "runs", "cost_usd", "cost_unknown"})
        self.assertEqual(cut["skills"][0]["decisions"], [{"decided": "2026-01-02"}])
        # A document with few blocks stays one.
        self.assertEqual(build.page_document({"schema_version": 1}), {"schema_version": 1})

    def test_the_build_uploads_the_cut_document_and_counts_from_the_full_one(self):
        write(self.results / "explorer" / "latest.json", full_document())
        self.build_with(explorer_url=None)
        uploaded = json.loads((self.tmp / "ds" / "explorer.json").read_text())
        self.assertEqual(uploaded, build.page_document(full_document()))
        self.assertNotIn("evals", uploaded)

    def test_the_private_page_renders_the_same_from_the_cut_document(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        full, cut, script = self.tmp / "full.json", self.tmp / "cut.json", self.tmp / "render.js"
        write(full, full_document())
        write(cut, build.page_document(full_document()))
        script.write_text(RENDER)
        run = subprocess.run([node, str(script), str(DASH / "page" / "index.html"), str(full), str(cut)],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        pages = json.loads(run.stdout)
        self.assertEqual(len(pages["full"]), 8)
        for i, (a, b) in enumerate(zip(pages["full"], pages["reduced"])):
            with self.subTest(page=i):
                self.assertEqual(a, b)
        # The pages compared are not empty shells.
        joined = "".join(pages["reduced"])
        for words in ("public-skill", "Do eval runs end in a verdict?", "Private skills", "Needs attention"):
            self.assertIn(words, joined)


if __name__ == "__main__":
    unittest.main()
