"""dashboard/refresh/run_watch.py: a failed, short or near-compact scheduled run, a task that has
not completed for far longer than its cadence, or a task nobody is watching goes to the coordinator.

Invented data only (example.com, made-up ids). Deterministic: `checked_at` in the input is the
only clock.
"""
import ast
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "dashboard" / "refresh" / "run_watch.py"
CHECKED = dt.datetime(2026, 12, 20, 12, 0, 0, tzinfo=dt.timezone.utc)
OK = "ROUTINE_RUN_STATUS_SUCCEEDED"
FAILED = "ROUTINE_RUN_STATUS_FAILED"
EXPECT = "(registry) expect_every_hours"  # a test-only key; it never reaches the input file
DAILY = "CRON_TZ=America/New_York 47 12 * * *"


def stamp(when: dt.datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(hours_ago=1.0, seconds=400, status=OK, bucket="review_ready",
        reason="ROUTINE_RUN_FAILURE_REASON_UNSPECIFIED", sid="cse_example0001"):
    fired = CHECKED - dt.timedelta(hours=hours_ago)
    return {"status": status, "status_bucket": bucket, "failure_reason": reason,
            "fired_at": stamp(fired), "finished_at": stamp(fired + dt.timedelta(seconds=seconds)),
            "session_id": sid}


def task(last_run=None, recent=None, tokens=100_000, window=None, expect=24, enabled=True, **extra):
    """One record of the input. `expect` is not part of it: `write` moves it to the task's registry
    row, the only place the helper reads a cadence from."""
    t = {"trigger_id": "trig_example1", "name": "Example worker", "enabled": enabled,
         "last_run": last_run if last_run is not None else run(),
         "recent_runs": recent if recent is not None else [], "start_context_tokens": tokens,
         EXPECT: expect}
    if window is not None:
        t["auto_compact_window"] = window
    else:
        t["compact_point_tokens"] = 304_000  # a 400,000 window's point
    t.update(extra)
    return t


def row(trigger_id="trig_example1", name="Example worker", expect=None, cron=None, **extra):
    """One registry row (config/routines.json) for a scheduled task."""
    r = {"name": name, "what": "An invented task", "schedule": "Invented", "note": "", "link": None,
         "source": {"kind": "trigger", "id": trigger_id}}
    if cron is not None:
        r["source"]["cron"] = cron
    if expect is not None:
        r["expect_every_hours"] = expect
    r.update(extra)
    return r


def entry(**over):
    """One entry of config/cancelled_runs.json."""
    e = {"trigger_id": "trig_example1", "session_id": "cse_stopped",
         "fired_at": stamp(CHECKED - dt.timedelta(hours=1)),  # `run`'s default fire time
         "reason": "Stopped by hand",
         "link": "https://example.com/evidence"}
    e.update(over)
    return e


def history(n=6, seconds=400):
    return [run(hours_ago=24 * (i + 2), seconds=seconds, sid=f"cse_old{i}") for i in range(n)]


class RunWatch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name) / "home"
        self.work = Path(self._tmp.name) / "work"
        for d in ("config", "inputs", "watch"):
            (self.home / d).mkdir(parents=True)
        self.registry = self.home / "config" / "routines.json"
        self.registry.write_text("[]")
        self.out = self.work / "run_watch.txt"
        self.state = self.home / "watch" / "run_watch_sent.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, tasks, checked=CHECKED, rows=None):
        """Write the input and the registry. Without `rows`, every record with an id gets a row of
        its own, carrying the cadence `task` was given, so a test of one check sees only that check."""
        records, auto = [], {}
        for t in tasks:
            t = dict(t)
            expect = t.pop(EXPECT, None)
            records.append(t)
            if isinstance(t.get("trigger_id"), str):
                auto.setdefault(t["trigger_id"], row(t["trigger_id"], t.get("name") or "Unnamed", expect))
        (self.home / "inputs" / "run_watch.json").write_text(
            json.dumps({"checked_at": stamp(checked), "tasks": records}))
        self.registry.write_text(json.dumps(list(auto.values()) if rows is None else rows))

    def run_helper(self, *args, home=True):
        env = {k: v for k, v in os.environ.items() if k not in ("DASHBOARD_HOME", "REFRESH_WORK")}
        if home:
            env["DASHBOARD_HOME"] = str(self.home)
        env["REFRESH_WORK"] = str(self.work)
        return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(HELPER), *args], env=env,
                              check=False, capture_output=True, text=True, timeout=60)

    def count(self, *args):
        r = self.run_helper(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip()

    def kinds(self):
        self.count()
        return [line.split(":", 1)[0] for line in self.out.read_text().splitlines()[1:-1]]

    def line(self, kind):
        """The one line of that kind in the message."""
        self.count()
        found = [x for x in self.out.read_text().splitlines()[1:-1] if x.startswith(kind + ": ")]
        self.assertEqual(len(found), 1, self.out.read_text())
        return found[0]

    # 1. a failed or dead run
    def test_a_failed_run_is_reported(self):
        self.write([task(last_run=run(status=FAILED, bucket="failed",
                                      reason="ROUTINE_RUN_FAILURE_REASON_RUN_ERRORED"), recent=history())])
        self.assertEqual(self.count(), "RUN-WATCH: 1")
        self.assertEqual(self.kinds(), ["run-failed"])
        self.assertIn("RUN_ERRORED", self.out.read_text())

    def test_a_good_run_is_quiet(self):
        self.write([task(recent=history())])
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        self.assertFalse(self.out.exists())

    def test_a_failure_reason_on_a_succeeded_status_is_reported(self):
        self.write([task(last_run=run(reason="ROUTINE_RUN_FAILURE_REASON_RUN_ERRORED"))])
        self.assertEqual(self.kinds(), ["run-failed"])

    def test_a_run_still_running_is_not_a_failure(self):
        r = run(status="ROUTINE_RUN_STATUS_RUNNING", bucket="running")
        r["finished_at"] = None
        self.write([task(last_run=r, recent=history())])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_succeeded_run_that_ended_far_too_early_is_reported(self):
        self.write([task(last_run=run(seconds=183), recent=history())])
        self.assertEqual(self.kinds(), ["run-short"])

    def test_a_short_run_needs_enough_history_to_judge(self):
        self.write([task(last_run=run(seconds=183), recent=history(n=4))])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_run_a_little_short_is_not_reported(self):
        self.write([task(last_run=run(seconds=250), recent=history())])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_one_more_quick_exit_of_a_task_that_has_them_is_not_reported(self):
        # Issue 1442: under half the median (400 s) but not a new low against the 90 s run.
        quick = run(hours_ago=24 * 9, seconds=90, sid="cse_oldquick")
        self.write([task(last_run=run(seconds=80), recent=[*history(), quick])])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_run_far_under_the_shortest_on_record_is_reported_with_that_run(self):
        quick = run(hours_ago=24 * 9, seconds=90, sid="cse_oldquick")
        self.write([task(last_run=run(seconds=40), recent=[*history(), quick])])
        self.assertEqual(self.kinds(), ["run-short"])
        self.assertIn("under 50% of the shortest (90 s) of 7 earlier runs", self.line("run-short"))

    def test_a_failed_earlier_run_is_not_the_shortest_run(self):
        died = run(hours_ago=24 * 9, seconds=5, status="ROUTINE_RUN_STATUS_FAILED", sid="cse_olddied")
        self.write([task(last_run=run(seconds=183), recent=[*history(), died])])
        self.assertEqual(self.kinds(), ["run-short"])

    # 2. start context near the compact point
    def test_the_compact_point_is_point_eight_of_window_minus_twenty_thousand(self):
        # 200,000 window: 0.8 x 180,000 = 144,000, so 157,000 is over; 122,400 is the 15% line.
        self.write([task(tokens=157_000, window=200_000)])
        self.assertEqual(self.kinds(), ["context-over"])
        self.assertIn("144000", self.out.read_text())

    def test_within_fifteen_percent_is_near_and_just_outside_is_quiet(self):
        self.write([task(tokens=122_400, window=200_000)])
        self.assertEqual(self.kinds(), ["context-near"])
        self.write([task(tokens=122_399, window=200_000)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_given_threshold_beats_the_window_formula(self):
        # The window would put the point at 144,000; the run's own threshold says 300,000.
        self.write([task(tokens=157_000, window=200_000, compact_point_tokens=300_000)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        self.write([task(tokens=157_000, compact_point_tokens=157_000)])
        self.assertEqual(self.kinds(), ["context-over"])
        self.write([task(tokens=258_400, compact_point_tokens=304_000)])
        self.assertEqual(self.kinds(), ["context-near"])

    def test_neither_threshold_nor_window_is_unknown_context_not_a_guess(self):
        self.write([task(tokens=399_000, compact_point_tokens=None)])
        self.assertEqual(self.kinds(), ["unknown-context"])

    def test_a_threshold_without_start_tokens_is_unknown_context(self):
        self.write([task(tokens=None, compact_point_tokens=144_000)])
        self.assertEqual(self.kinds(), ["unknown-context"])

    def test_a_bad_threshold_is_an_unreadable_record(self):
        for bad in (0, -5, "144000", 1.5, True):
            with self.subTest(bad=bad):
                self.write([task(tokens=100, compact_point_tokens=bad)])
                self.assertEqual(self.kinds(), ["unreadable-record"])

    def test_an_unknown_context_is_a_finding_not_a_pass(self):
        self.write([task(tokens=None), task(tokens=None, trigger_id="trig_example2", name="Other")])
        self.assertEqual(self.count(), "RUN-WATCH: 1")
        text = self.out.read_text()
        self.assertIn("unknown-context", text)
        self.assertIn("Example worker, Other", text)

    # 3. no completed run for much longer than the cadence
    def test_no_completed_run_for_over_twice_the_cadence_is_reported(self):
        old = run(hours_ago=49, sid="cse_old")
        self.write([task(last_run=old, expect=24)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])
        self.write([task(last_run=run(hours_ago=47), expect=24)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_failed_last_run_does_not_hide_how_stale_the_last_success_is(self):
        bad = run(hours_ago=1, status=FAILED, bucket="failed", reason="ROUTINE_RUN_FAILURE_REASON_RUN_ERRORED")
        self.write([task(last_run=bad, recent=[run(hours_ago=100, sid="cse_old")], expect=24)])
        self.assertEqual(sorted(self.kinds()), ["no-recent-completion", "run-failed"])

    def test_a_task_with_no_run_on_record_is_reported(self):
        t = task(expect=24)
        t["last_run"] = None
        self.write([t])
        self.assertEqual(self.kinds(), ["no-recent-completion"])
        self.assertIn("no run on record", self.out.read_text())

    def test_a_run_in_flight_is_not_a_missed_run_until_it_outlasts_the_limit(self):
        # The refresh often starts minutes after a fire: that run is live and nothing else is known.
        live = run(hours_ago=0.1, status="ROUTINE_RUN_STATUS_RUNNING", bucket="running")
        live["finished_at"] = None
        self.write([task(last_run=live, expect=24)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        stuck = run(hours_ago=49, status="ROUTINE_RUN_STATUS_RUNNING", bucket="running")
        stuck["finished_at"] = None
        self.write([task(last_run=stuck, expect=24)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])
        self.assertIn("has not finished", self.out.read_text())

    def test_a_failed_run_with_no_other_history_is_one_line(self):
        self.write([task(last_run=run(status=FAILED, bucket="failed"), expect=24)])
        self.assertEqual(self.kinds(), ["run-failed"])

    # earlier runs come from the run console's input, since a task record shows only its last run
    def write_stream(self, rows):
        (self.home / "inputs" / "run_stream.json").write_text(json.dumps({"routine_runs": rows}))

    def stream_rows(self, runs, trigger_id="trig_example1"):
        return [{"trigger_id": trigger_id, "name": "Example worker", "fired_at": r["fired_at"],
                 "finished_at": r["finished_at"], "status": r["status"]} for r in runs]

    def live_run(self, hours_ago):
        live = run(hours_ago=hours_ago, status="ROUTINE_RUN_STATUS_RUNNING", bucket="running")
        live["finished_at"] = None
        return live

    def test_a_run_in_flight_after_a_day_old_sample_that_completed_is_quiet(self):
        self.write_stream(self.stream_rows([run(hours_ago=24, sid="cse_old")]))
        self.write([task(last_run=self.live_run(10 / 60), expect=6)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_run_in_flight_past_the_limit_after_a_day_old_sample_is_reported(self):
        self.write_stream(self.stream_rows([run(hours_ago=24, sid="cse_old")]))
        self.write([task(last_run=self.live_run(13), expect=6)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_run_in_flight_after_a_sample_that_did_not_complete_is_reported(self):
        unfinished = self.live_run(24)
        self.write_stream(self.stream_rows([run(hours_ago=48, sid="cse_older"), unfinished]))
        self.write([task(last_run=self.live_run(10 / 60), expect=6)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_run_in_flight_after_a_failed_sample_that_finished_is_reported(self):
        failed = run(hours_ago=24, status=FAILED, bucket="failed", sid="cse_failed")
        self.write_stream(self.stream_rows([run(hours_ago=48, sid="cse_older"), failed]))
        self.write([task(last_run=self.live_run(10 / 60), expect=6)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_run_in_flight_after_a_succeeded_sample_with_no_finish_time_is_reported(self):
        unfinished = run(hours_ago=24, sid="cse_unfinished")
        unfinished["finished_at"] = None
        self.write_stream(self.stream_rows([run(hours_ago=48, sid="cse_older"), unfinished]))
        self.write([task(last_run=self.live_run(10 / 60), expect=6)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_failed_recent_last_run_after_a_day_old_good_sample_is_still_late(self):
        self.write_stream(self.stream_rows([run(hours_ago=24, sid="cse_old")]))
        failed = run(hours_ago=10 / 60, seconds=60, status=FAILED, bucket="failed", sid="cse_failed")
        self.write([task(last_run=failed, expect=6)])
        self.assertEqual(sorted(self.kinds()), ["no-recent-completion", "run-failed"])

    def test_a_run_in_flight_after_a_days_old_sample_that_completed_is_reported(self):
        self.write_stream(self.stream_rows([run(hours_ago=72, sid="cse_old")]))
        self.write([task(last_run=self.live_run(10 / 60), expect=6)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_short_run_is_judged_against_the_run_streams_earlier_runs(self):
        self.write_stream(self.stream_rows(history()))
        self.write([task(last_run=run(seconds=183))])
        self.assertEqual(self.kinds(), ["run-short"])

    def test_the_run_stream_of_another_task_is_not_this_tasks_history(self):
        self.write_stream(self.stream_rows(history(), trigger_id="trig_example9"))
        self.write([task(last_run=run(seconds=183))])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_the_run_stream_shows_a_success_older_than_a_failed_last_run(self):
        self.write_stream(self.stream_rows([run(hours_ago=100, sid="cse_old")]))
        bad = run(status=FAILED, bucket="failed", reason="ROUTINE_RUN_FAILURE_REASON_RUN_ERRORED")
        self.write([task(last_run=bad, expect=24)])
        self.assertEqual(sorted(self.kinds()), ["no-recent-completion", "run-failed"])

    def test_a_run_in_both_lists_counts_once(self):
        rows = history(n=3)
        self.write_stream(self.stream_rows(rows))
        self.write([task(last_run=run(seconds=183), recent=rows)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")  # 3 earlier runs, not 6: too few to judge

    def test_an_unreadable_run_stream_is_no_history_not_a_crash(self):
        (self.home / "inputs" / "run_stream.json").write_text("{not json")
        self.write([task(last_run=run(seconds=183))])
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        self.write_stream([{"trigger_id": "trig_example1", "fired_at": "never", "status": OK}, "x", {"trigger_id": 5}])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_an_unknown_cadence_is_a_finding_not_a_pass(self):
        self.write([task(expect=None)])
        self.assertEqual(self.kinds(), ["unknown-cadence"])

    def test_a_disabled_task_is_skipped(self):
        self.write([task(enabled=False, last_run=run(hours_ago=500))])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    # fail-visible
    def test_a_record_that_does_not_parse_is_reported_not_passed(self):
        bad = [{"trigger_id": "trig_example3", "name": "Broken one", "enabled": True,
                "last_run": {"status": OK, "fired_at": "not a time"}},
               {"name": "No id", "enabled": True},
               task(last_run=run(), tokens="lots")]
        self.write(bad + [task()])
        self.assertEqual(self.count(), "RUN-WATCH: 1")
        text = self.out.read_text()
        self.assertIn("unreadable-record", text)
        self.assertIn("Broken one", text)
        self.assertIn("No id", text)

    def test_a_missing_or_malformed_input_is_a_finding_and_never_stops_the_refresh(self):
        # The refresh feeds the loop's spend guard, so this check may report but never hold it up.
        for text in (None, "{not json", '{"checked_at": "2026-12-20T12:00:00Z"}', '{"tasks": []}'):
            with self.subTest(text=text):
                if text is not None:
                    (self.home / "inputs" / "run_watch.json").write_text(text)
                r = self.run_helper()
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.strip(), "RUN-WATCH: 1")
                self.assertNotIn("STOP", r.stdout)
                self.assertEqual(self.kinds(), ["unreadable-input"])
                self.assertIn("run_watch.json", self.out.read_text())

    def test_an_unreadable_input_is_sent_once_then_waits_out_the_repeat_window(self):
        self.assertEqual(self.count(), "RUN-WATCH: 1")
        self.assertEqual(self.count("--mark"), "marked 1")
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_it_stops_without_dashboard_home(self):
        r = self.run_helper(home=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DASHBOARD_HOME", r.stderr + r.stdout)

    # sending
    def test_mark_silences_the_rerun_until_seven_days_pass(self):
        self.write([task(last_run=run(status=FAILED, bucket="failed"), recent=history(), expect=9999)])
        self.assertEqual(self.count(), "RUN-WATCH: 1")
        self.assertEqual(self.count("--mark"), "marked 1")
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        self.assertFalse(self.out.exists())
        later = CHECKED + dt.timedelta(days=7)
        self.write([task(last_run=run(status=FAILED, bucket="failed"), recent=history(), expect=9999)], checked=later)
        self.assertEqual(self.count(), "RUN-WATCH: 1")

    def test_default_mode_does_not_write_the_state(self):
        self.write([task(last_run=run(status=FAILED, bucket="failed"))])
        self.count()
        self.assertFalse(self.state.exists())

    def test_a_new_failed_run_is_sent_even_inside_the_window(self):
        self.write([task(last_run=run(status=FAILED, bucket="failed", sid="cse_a"))])
        self.count("--mark")
        self.write([task(last_run=run(status=FAILED, bucket="failed", sid="cse_b"))])
        self.assertEqual(self.count(), "RUN-WATCH: 1")

    def test_more_than_fifteen_are_capped(self):
        tasks = [task(last_run=run(status=FAILED, bucket="failed"), trigger_id=f"trig_example{n}",
                      recent=history(), name=f"Task {n}") for n in range(18)]
        self.write(tasks)
        self.assertEqual(self.count(), "RUN-WATCH: 18")
        self.assertIn("and 3 more", self.out.read_text())


    # deliberately cancelled runs (config/cancelled_runs.json)
    def abandoned(self, sid="cse_stopped", **extra):
        return task(last_run=run(status="ROUTINE_RUN_STATUS_ABANDONED", bucket=None, sid=sid),
                    recent=history(), expect=9999, **extra)

    def cancel(self, *entries):
        (self.home / "config" / "cancelled_runs.json").write_text(json.dumps(list(entries)))

    def test_a_run_recorded_as_cancelled_is_not_reported(self):
        self.write([self.abandoned()])
        self.assertEqual(self.kinds(), ["run-failed"])
        for sid in ("cse_stopped", "session_stopped"):
            with self.subTest(sid=sid):
                self.cancel(entry(session_id=sid))
                self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_an_abandoned_run_nobody_recorded_is_still_reported(self):
        self.write([self.abandoned()])
        self.cancel()
        self.assertEqual(self.kinds(), ["run-failed"])

    def test_a_later_failed_run_and_another_tasks_run_are_still_reported(self):
        self.cancel(entry())
        self.write([self.abandoned(sid="cse_later")])
        self.assertEqual(self.kinds(), ["run-failed"])
        self.write([self.abandoned(trigger_id="trig_example2", name="Other")])
        self.assertEqual(self.kinds(), ["run-failed"])

    def test_a_cancelled_run_is_still_checked_for_context(self):
        self.cancel(entry())
        self.write([self.abandoned(tokens=157_000, window=200_000)])
        self.assertEqual(self.kinds(), ["context-over"])

    def test_an_entry_without_a_reason_or_a_link_is_ignored_and_reported(self):
        self.write([self.abandoned()])
        for field, value in (("reason", None), ("reason", "  "), ("link", None), ("link", "see the thread"),
                             ("link", "https://"), ("link", "https:///"), ("trigger_id", ""),
                             ("session_id", 7), ("fired_at", None), ("fired_at", "yesterday")):
            with self.subTest(field=field, value=value):
                self.cancel(entry(**{field: value}))
                self.assertEqual(self.kinds(), ["bad-cancelled-run", "run-failed"])
                self.assertIn(field, self.line("bad-cancelled-run"))

    def test_a_cancelled_runs_file_that_does_not_parse_is_reported_and_hides_nothing(self):
        self.write([self.abandoned()])
        for text in ("{not json", '{"runs": []}', '["a string"]', "[" * 200_000 + "]" * 200_000):
            with self.subTest(text=text):
                (self.home / "config" / "cancelled_runs.json").write_text(text)
                r = self.run_helper()
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(self.kinds(), ["bad-cancelled-run", "run-failed"])

    def test_an_entry_whose_session_id_is_only_a_prefix_matches_no_run(self):
        self.write([self.abandoned(sid=None)])
        for sid in ("cse_", "session_", " cse_ "):
            with self.subTest(sid=sid):
                self.cancel(entry(session_id=sid))
                self.assertEqual(self.kinds(), ["bad-cancelled-run", "run-failed"])
                self.assertIn("session_id", self.line("bad-cancelled-run"))

    def test_a_later_failed_run_in_the_same_session_is_still_reported(self):
        self.cancel(entry())
        later = run(hours_ago=0.5, status=FAILED, bucket="failed", sid="cse_stopped")
        self.write([task(last_run=later, recent=history(), expect=9999)])
        self.assertEqual(self.kinds(), ["run-failed"])

    def test_a_cancelled_run_gets_no_line_in_its_place(self):
        # No completed run in the history read: the recorded run must not turn into another finding.
        self.cancel(entry())
        self.write([task(last_run=run(status="ROUTINE_RUN_STATUS_ABANDONED", bucket=None, sid="cse_stopped"),
                         expect=24)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_task_overdue_beyond_its_cancelled_run_is_still_reported(self):
        stopped = run(hours_ago=49, status="ROUTINE_RUN_STATUS_ABANDONED", bucket=None, sid="cse_stopped")
        self.cancel(entry(fired_at=stopped["fired_at"]))
        self.write([task(last_run=stopped, expect=24)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])
        # So is one whose last completed run is over the limit, however recent the cancelled run.
        self.cancel(entry())
        self.write([task(last_run=run(status="ROUTINE_RUN_STATUS_ABANDONED", bucket=None, sid="cse_stopped"),
                         recent=[run(hours_ago=100, sid="cse_old")], expect=24)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    # 4. coverage: the registry (config/routines.json) and the input must name the same tasks
    def three_rows(self):
        return [row("trig_example1", "Example worker", expect=24), row("trig_example2", "Second worker", expect=24),
                row("trig_example3", "Third worker", expect=24)]

    def test_a_registered_task_with_no_record_is_reported_by_name(self):
        # The first real run (2026-12-20) watched eleven tasks and nothing said which ones it had not.
        self.write([task()], rows=self.three_rows())
        self.assertEqual(self.count(), "RUN-WATCH: 1")
        text = self.line("unwatched-task")
        self.assertIn("Second worker, Third worker", text)
        self.assertNotIn("Example worker", text)
        self.assertIn("config/routines.json", text)

    def test_every_registered_task_with_a_record_is_quiet(self):
        tasks = [task(), task(trigger_id="trig_example2", name="Second worker"),
                 task(trigger_id="trig_example3", name="Third worker")]
        self.write(tasks, rows=self.three_rows())
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_record_that_does_not_parse_still_counts_as_a_record(self):
        broken = {"trigger_id": "trig_example2", "name": "Second worker", "enabled": "yes"}
        self.write([task(), broken, task(trigger_id="trig_example3")], rows=self.three_rows())
        self.assertEqual(self.kinds(), ["unreadable-record"])

    def test_a_retired_row_and_a_workflow_row_need_no_record(self):
        rows = [row(expect=24), row("trig_example2", "Old worker", retired=True),
                {"name": "Weekly sweep", "source": {"kind": "workflow", "repo": "example-owner/example-repo",
                                                    "workflow": "sweep.yml", "cron": "0 7 * * 2"}},
                {"name": "No source"}]
        self.write([task()], rows=rows)
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_task_with_a_record_and_no_row_is_reported_and_its_run_is_still_checked(self):
        # Three live tasks had no row on 2026-12-20; a task on no list is still a task that can fail.
        stray = task(trigger_id="trig_example7", name="Unlisted worker", cron_expression="",
                     last_run=run(status=FAILED, bucket="failed", reason="ROUTINE_RUN_FAILURE_REASON_RUN_ERRORED"))
        self.write([task(), stray], rows=[row(expect=24)])
        self.assertEqual(sorted(self.kinds()), ["run-failed", "unregistered-task"])
        self.assertIn("Unlisted worker", self.line("unregistered-task"))
        self.assertIn("Unlisted worker", self.line("run-failed"))

    def test_a_task_whose_row_is_retired_but_still_runs_is_unregistered(self):
        self.write([task(cron_expression=DAILY)], rows=[row(expect=24, retired=True)])
        self.assertEqual(self.kinds(), ["unregistered-task"])

    def test_a_one_off_check_in_with_no_row_is_not_a_task_to_watch(self):
        # The account lists dozens of these; each would be a finding a day.
        failed = run(status=FAILED, bucket="failed")
        once = task(trigger_id="trig_example8", name="Check the merge", last_run=failed,
                    run_once_at="2026-12-20T09:00:00Z")
        reminder = task(trigger_id="trig_example9", name="Remind me", last_run=failed, created_kind="reminder")
        self.write([task(), once, reminder], rows=[row(expect=24)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_switched_off_task_with_no_row_is_quiet(self):
        self.write([task(), task(trigger_id="trig_example7", name="Parked", enabled=False)], rows=[row(expect=24)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_newly_unwatched_task_is_sent_even_while_an_older_one_waits_out_its_week(self):
        self.write([task()], rows=self.three_rows()[:2])
        self.assertEqual(self.count("--mark"), "marked 1")
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        self.write([task()], rows=self.three_rows())
        text = self.line("unwatched-task")
        self.assertIn("Third worker", text)
        self.assertNotIn("Second worker", text)

    def test_an_unreadable_registry_is_a_finding_and_the_records_are_still_checked(self):
        # The refresh feeds the loop's spend guard: a bad registry is reported, never a STOP.
        bad = task(last_run=run(status=FAILED, bucket="failed"))
        for text in (None, "{not json", '{"rows": []}', '"a string"'):
            with self.subTest(text=text):
                self.write([bad])
                if text is None:
                    self.registry.unlink()
                else:
                    self.registry.write_text(text)
                r = self.run_helper()
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout.strip(), "RUN-WATCH: 2")
                self.assertNotIn("STOP", r.stdout + r.stderr)
                self.assertEqual(self.kinds(), ["unreadable-registry", "run-failed"])
                self.assertIn("config/routines.json", self.line("unreadable-registry"))

    def test_an_unreadable_registry_and_an_unreadable_input_are_two_findings_and_exit_zero(self):
        self.registry.write_text("{not json")
        r = self.run_helper()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.kinds(), ["unreadable-registry", "unreadable-input"])

    def test_a_registry_row_that_does_not_parse_is_reported_by_name(self):
        rows = [row(expect=24), row("", "No id worker"), row("trig_example1", "Twice listed"),
                row("trig_example4", "Bad number", expect="daily"), "not a row"]
        self.write([task(), task(trigger_id="trig_example4", name="Bad number")], rows=rows)
        text = self.line("unreadable-registry")
        for name in ("No id worker", "Twice listed", "Bad number", "row 4"):
            self.assertIn(name, text)
        self.assertEqual(self.kinds(), ["unreadable-registry", "unknown-cadence"])

    # 5. the cadence comes from the registry, else from the task's own cron, never from the record
    def test_the_registry_gives_the_cadence_and_the_records_own_number_is_not_read(self):
        old = task(last_run=run(hours_ago=30), expect_every_hours=1)
        self.write([old], rows=[row(expect=24)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        self.write([task(last_run=run(hours_ago=30), expect_every_hours=999)], rows=[row(expect=6)])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_task_with_a_cron_and_no_expected_interval_takes_its_cadence_from_the_cron(self):
        for cron, quiet, late in ((DAILY, 47, 49), ("59 8 * * 1", 330, 340), ("0 9 * * 1-5", 140, 150),
                                  ("20 0,6,12,18 * * *", 11, 13), ("0 0 1 * *", 1400, 1500)):
            with self.subTest(cron=cron):
                self.write([task(last_run=run(hours_ago=quiet), cron_expression=cron)], rows=[row()])
                self.assertEqual(self.count(), "RUN-WATCH: 0")
                self.write([task(last_run=run(hours_ago=late), cron_expression=cron)], rows=[row()])
                self.assertEqual(self.kinds(), ["no-recent-completion"])
                self.assertIn("its cron", self.out.read_text())

    def test_the_rows_cron_is_used_when_the_record_has_none(self):
        self.write([task(last_run=run(hours_ago=49))], rows=[row(cron="47 12 * * *")])
        self.assertEqual(self.kinds(), ["no-recent-completion"])

    def test_a_task_with_no_row_takes_its_cadence_from_its_own_cron(self):
        self.write([task(last_run=run(hours_ago=49), cron_expression=DAILY)], rows=[])
        self.assertEqual(sorted(self.kinds()), ["no-recent-completion", "unregistered-task"])

    def test_a_cron_that_does_not_parse_is_an_unknown_cadence_not_a_pass(self):
        for cron in ("every day", "61 * * * *", "0 0 30 2 *", "* * * *"):
            with self.subTest(cron=cron):
                self.write([task(cron_expression=cron)], rows=[row()])
                self.assertEqual(self.kinds(), ["unknown-cadence"])

    def test_a_task_fired_on_demand_with_no_expected_interval_is_never_late_but_its_failed_run_alerts(self):
        # The Loop worker: fired by a workflow that holds every fire while the account is ahead of
        # its weekly pace, so days pass with no run, on purpose. Its row and its record say so (an
        # empty cron, no expect_every_hours); nothing here knows its name.
        held = dict(trigger_id="trig_example5", name="Held worker", cron_expression="")
        rows = [row("trig_example5", "Held worker", cron="")]
        self.write([task(last_run=run(hours_ago=24 * 7), **held)], rows=rows)
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        none = task(**held)
        none["last_run"] = None
        self.write([none], rows=rows)
        self.assertEqual(self.count(), "RUN-WATCH: 0")
        bad = run(hours_ago=1, status=FAILED, bucket="failed", reason="ROUTINE_RUN_FAILURE_REASON_RUN_ERRORED")
        self.write([task(last_run=bad, recent=[run(hours_ago=24 * 7, sid="cse_old")], **held)], rows=rows)
        self.assertEqual(self.kinds(), ["run-failed"])
        self.write([task(tokens=157_000, window=200_000, **held)], rows=rows)
        self.assertEqual(self.kinds(), ["context-over"])

    def test_the_rows_empty_cron_alone_says_on_demand(self):
        self.write([task(last_run=run(hours_ago=24 * 7))], rows=[row(cron="")])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_task_fired_on_demand_on_a_fixed_cadence_is_still_late(self):
        # The Fleet worker: no cron of its own, fired by a workflow every 6 hours that nothing holds.
        self.write([task(last_run=run(hours_ago=13), cron_expression="")], rows=[row(expect=6, cron="")])
        self.assertEqual(self.kinds(), ["no-recent-completion"])
        self.assertIn("expect_every_hours", self.out.read_text())

    # 6. the context readings: say which one is missing, for which task, and what the tool showed
    def test_the_sessions_autocompact_state_gives_the_compact_point(self):
        state = {"effective_window": 180_000, "enabled": True, "enforced": True, "source": "auto", "threshold": 144_000}
        self.write([task(tokens=157_851, compact_point_tokens=None, autocompact_state=state)])
        self.assertEqual(self.kinds(), ["context-over"])
        self.assertIn("144000", self.out.read_text())
        self.write([task(tokens=122_399, compact_point_tokens=None, autocompact_state=state)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_an_effective_window_without_a_threshold_is_point_eight_of_it(self):
        state = {"effective_window": 380_000, "threshold": None}
        self.write([task(tokens=304_000, compact_point_tokens=None, autocompact_state=state)])
        self.assertEqual(self.kinds(), ["context-over"])
        self.write([task(tokens=258_399, compact_point_tokens=None, autocompact_state=state)])
        self.assertEqual(self.count(), "RUN-WATCH: 0")

    def test_a_start_size_with_no_compact_point_is_named_with_its_size_and_what_was_shown(self):
        # 2026-12-20: the Fleet worker's record had a start size (157,851) and no compact point.
        self.write([task(tokens=157_851, compact_point_tokens=None, context_note="get_session: HTTP 404")])
        text = self.line("unknown-context")
        for part in ("Example worker", "157851", "no autocompact_state", "get_session: HTTP 404", "compact point"):
            self.assertIn(part, text)
        self.write([task(tokens=157_851, compact_point_tokens=None, autocompact_state={"state": "idle", "enabled": True})])
        text = self.line("unknown-context")
        self.assertIn("its keys: enabled, state", text)

    def test_the_two_missing_readings_are_two_lines_each_naming_its_tasks(self):
        no_start = task(tokens=None, context_note="stub   session:\nno events")
        no_point = task(tokens=90_000, compact_point_tokens=None, trigger_id="trig_example2", name="Other")
        both = task(tokens=None, compact_point_tokens=None, trigger_id="trig_example3", name="Third")
        self.write([no_start, no_point, both])
        self.assertEqual(self.count(), "RUN-WATCH: 2")
        self.count()
        lines = self.out.read_text().splitlines()[1:-1]
        self.assertTrue(lines[0].startswith("unknown-context: Example worker (stub session: no events), Third: "), lines)
        self.assertIn("starting context size was not read", lines[0])
        self.assertTrue(lines[1].startswith("unknown-context: Other (started at 90000 tokens; "), lines)

    def test_a_task_that_newly_lacks_a_reading_is_sent_alone(self):
        self.write([task(tokens=None)])
        self.assertEqual(self.count("--mark"), "marked 1")
        self.write([task(tokens=None), task(tokens=None, trigger_id="trig_example2", name="Other")])
        text = self.line("unknown-context")
        self.assertIn("Other", text)
        self.assertNotIn("Example worker", text)

    def test_a_copied_state_with_odd_values_is_no_reading_not_an_unreadable_record(self):
        # The object is copied as read; a shape not seen before must not cost the task its other checks.
        failed = run(status=FAILED, bucket="failed")
        for state in ({"threshold": 0}, {"threshold": "144000"}, {"effective_window": True}, {}):
            with self.subTest(state=state):
                self.write([task(last_run=failed, compact_point_tokens=None, autocompact_state=state)])
                self.assertEqual(sorted(self.kinds()), ["run-failed", "unknown-context"])
        self.write([task(compact_point_tokens=None, autocompact_state=[144_000])])
        self.assertEqual(self.kinds(), ["unreadable-record"])


class WiringTests(unittest.TestCase):
    """The README's step 5a is prose a model executes, so it has to say what the helper reads."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("run_watch_under_test", HELPER)
        cls.helper = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.helper  # dataclasses looks its module up by name
        cls.addClassCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(cls.helper)
        readme = (REPO / "dashboard" / "README.md").read_text(encoding="utf-8")
        cls.readme = readme
        cls.step = " ".join(readme.split("\n5a. **Run watch.**", 1)[1].split("\n6. **Run console.**", 1)[0].split())

    def test_the_refresh_task_sends_and_marks_the_run_watch(self):
        text = (REPO / "dashboard" / "tasks" / "refresh.md").read_text(encoding="utf-8")
        run_section = text.split("\n## Run\n", 1)[1]
        self.assertIn("run_watch.py", run_section)
        self.assertIn("run_watch.py --mark", run_section)
        self.assertIn("RUN-WATCH: <n>", run_section)
        self.assertIn("message_coordinator", run_section)
        # Step 5a must be handed to a worker, or nobody runs it: the main session only dispatches.
        dispatch = run_section.split("\n3. ", 1)[1].split("\n4. ", 1)[0]
        self.assertIn("5a", dispatch)
        # The two coverage findings reach the main session by name, and the worker is told whom to record.
        for kind in ("unwatched-task", "unregistered-task"):
            self.assertIn(kind, run_section)
        brief = " ".join(run_section.split("Worker brief", 1)[1].split("Prompt (as stored", 1)[0].replace(">", " ").split())
        self.assertIn("with or without a row in `config/routines.json`", brief)

    def test_the_readme_says_how_the_input_is_written(self):
        self.assertIn("5a. **Run watch.**", self.readme)
        self.assertIn("inputs/run_watch.json", self.step)
        self.assertIn("python3 -I dashboard/refresh/run_watch.py", self.step)

    def test_step_5a_names_every_finding_and_every_record_key_the_helper_reads(self):
        for kind in self.helper.KINDS:
            self.assertIn(f"`{kind}`", self.step, f"step 5a never explains the finding {kind}")
        for key in self.helper.RECORD_FIELDS:
            self.assertIn(f"`{key}`", self.step, f"step 5a never says what to write in {key}")

    def test_every_kind_the_helper_can_send_is_in_its_list(self):
        # A new finding added to the code without a line in KINDS would skip the check above.
        tree = ast.parse(HELPER.read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "finding"]
        self.assertGreater(len(calls), 10)
        for call in calls:
            self.assertIsInstance(call.args[2], ast.Constant, "a finding's kind is a literal, so this test can read it")
        self.assertEqual({call.args[2].value for call in calls}, set(self.helper.KINDS))

    def test_step_5a_takes_the_tasks_from_the_listing_and_the_registry_from_the_helper(self):
        for phrase in ("The registry is `config/routines.json`, and the helper reads it itself",
                       "never use its rows as the list of tasks to write",
                       "every row `list_triggers` returned, on every page, except a one-off check-in",
                       "`run_once_at` is set or whose `created_kind` is `reminder`",
                       "every task step 5 read with `get_trigger`",
                       "`get_session` on `last_run.session_id`",
                       "copy the object under the key `autocompact_state` whole",
                       "`input_tokens`, `cache_read_input_tokens` and `cache_creation_input_tokens`",
                       "Never write a later request's usage",
                       "never prints `STOP:`"):
            self.assertIn(phrase, self.step)

    def test_the_readme_keeps_a_held_task_without_an_expected_interval(self):
        # The Loop worker's exemption is data: an empty cron and no expect_every_hours on its row.
        step_10 = " ".join(self.readme.split("\n10. **Routine rows.**", 1)[1].split("\n11. **Log.**", 1)[0].split())
        self.assertIn("gets NO `expect_every_hours`", step_10)
        self.assertIn("skipped: the account is ahead of its weekly pace", step_10)
        self.assertIn("gets no `no-recent-completion` check", self.step)

    def test_the_example_registry_and_the_example_input_name_the_same_tasks(self):
        # The pair a new worker copies from: every example row has a record and every record a row.
        rows, bad = self.helper.load_registry(REPO / "dashboard" / "config.example" / "routines.json")
        doc = json.loads((REPO / "dashboard" / "inputs.example" / "run_watch.json").read_text(encoding="utf-8"))
        self.assertEqual(bad, [])
        self.assertEqual(sorted(rows), sorted(t["trigger_id"] for t in doc["tasks"]))
        checked, found = self.helper.evaluate(doc, {}, rows)
        self.assertEqual(sorted(f["kind"] for f in found), ["run-failed", "unknown-context"])
        for t in doc["tasks"]:
            self.assertLessEqual(set(t), set(self.helper.RECORD_FIELDS), "the example writes a key the helper never reads")

    def test_the_example_cancelled_runs_file_is_read_whole(self):
        runs, bad = self.helper.load_cancelled(REPO / "dashboard" / "config.example" / "cancelled_runs.json")
        self.assertEqual((len(runs), bad), (1, []))


if __name__ == "__main__":
    unittest.main()
