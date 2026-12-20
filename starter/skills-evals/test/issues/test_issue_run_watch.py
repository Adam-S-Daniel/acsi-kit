"""dashboard/refresh/run_watch.py: a failed, short or near-compact scheduled run, or a task that has
not completed for far longer than its cadence, goes to the coordinator.

Invented data only (example.com, made-up ids). Deterministic: `checked_at` in the input is the
only clock.
"""
import datetime as dt
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "dashboard" / "refresh" / "run_watch.py"
CHECKED = dt.datetime(2026, 12, 20, 12, 0, 0, tzinfo=dt.timezone.utc)
OK = "ROUTINE_RUN_STATUS_SUCCEEDED"
FAILED = "ROUTINE_RUN_STATUS_FAILED"


def stamp(when: dt.datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(hours_ago=1.0, seconds=400, status=OK, bucket="review_ready",
        reason="ROUTINE_RUN_FAILURE_REASON_UNSPECIFIED", sid="cse_example0001"):
    fired = CHECKED - dt.timedelta(hours=hours_ago)
    return {"status": status, "status_bucket": bucket, "failure_reason": reason,
            "fired_at": stamp(fired), "finished_at": stamp(fired + dt.timedelta(seconds=seconds)),
            "session_id": sid}


def task(last_run=None, recent=None, tokens=100_000, window=None, expect=24, enabled=True, **extra):
    t = {"trigger_id": "trig_example1", "name": "Example worker", "enabled": enabled,
         "expect_every_hours": expect, "last_run": last_run if last_run is not None else run(),
         "recent_runs": recent if recent is not None else [], "start_context_tokens": tokens}
    if window is not None:
        t["auto_compact_window"] = window
    else:
        t["compact_point_tokens"] = 304_000  # a 400,000 window's point
    t.update(extra)
    return t


def history(n=6, seconds=400):
    return [run(hours_ago=24 * (i + 2), seconds=seconds, sid=f"cse_old{i}") for i in range(n)]


class RunWatch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name) / "home"
        self.work = Path(self._tmp.name) / "work"
        for d in ("inputs", "watch"):
            (self.home / d).mkdir(parents=True)
        self.out = self.work / "run_watch.txt"
        self.state = self.home / "watch" / "run_watch_sent.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, tasks, checked=CHECKED):
        (self.home / "inputs" / "run_watch.json").write_text(
            json.dumps({"checked_at": stamp(checked), "tasks": tasks}))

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


class WiringTests(unittest.TestCase):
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

    def test_the_readme_says_how_the_input_is_written(self):
        text = (REPO / "dashboard" / "README.md").read_text(encoding="utf-8")
        self.assertIn("5a. **Run watch.**", text)
        self.assertIn("inputs/run_watch.json", text)


if __name__ == "__main__":
    unittest.main()
