"""dashboard/refresh/stale_alarms.py: unworked agent-ready alarms go to the coordinator.

Invented data only. Deterministic: `checked_at` in the input is the only clock.
"""
import datetime as dt
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "dashboard" / "refresh" / "stale_alarms.py"
CHECKED = dt.datetime(2026, 12, 11, 12, 0, 0, tzinfo=dt.timezone.utc)
STALL = "skills-evals/cross-check-agent-ready-issue-unworked"


def stamp(when: dt.datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def item(number, days_old=0.0, labels=("agent-ready", "half-built-or-broken"), state="open",
         title="Cross-check failed: x", finding_id=None):
    return {"repo": "example/repo", "number": number, "url": f"https://example.com/i/{number}",
            "title": title, "state": state, "created_at": stamp(CHECKED - dt.timedelta(days=days_old)),
            "labels": list(labels), "finding_id": finding_id}


class StaleAlarms(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name) / "home"
        self.work = Path(self._tmp.name) / "work"
        for d in ("inputs", "watch"):
            (self.home / d).mkdir(parents=True)
        self.escalate = self.work / "escalate.txt"
        self.state = self.home / "watch" / "escalated_alarms.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, items, checked=CHECKED):
        (self.home / "inputs" / "half_built_issues.json").write_text(
            json.dumps({"checked_at": stamp(checked), "items": items}))

    def run_helper(self, *args, home=True):
        env = {k: v for k, v in os.environ.items() if k not in ("DASHBOARD_HOME", "REFRESH_WORK")}
        if home:
            env["DASHBOARD_HOME"] = str(self.home)
        env["REFRESH_WORK"] = str(self.work)
        # Through bash, as test_issue_dashboard_refresh_helpers.py does: bash execs python3 on
        # this one file, so no argv here can name the suite.
        return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(HELPER), *args], env=env,
                              check=False, capture_output=True, text=True, timeout=60)

    def count(self, *args):
        r = self.run_helper(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip()

    def test_the_queue_stall_alarm_escalates_on_day_zero(self):
        self.write([item(1, 0, finding_id=STALL)])
        self.assertEqual(self.count(), "ESCALATE: 1")
        self.assertIn("example/repo#1 ", self.escalate.read_text())

    def test_another_alarm_escalates_at_three_days_not_two(self):
        self.write([item(1, 2.9)])
        self.assertEqual(self.count(), "ESCALATE: 0")
        self.write([item(1, 3)])
        self.assertEqual(self.count(), "ESCALATE: 1")

    def test_each_excluding_label_keeps_an_alarm_out(self):
        for label in ("agent-working", "agent-blocked", "needs-owner", "on-hold"):
            with self.subTest(label=label):
                self.write([item(1, 9, labels=("agent-ready", label)),
                            item(2, 0, labels=("agent-ready", label), finding_id=STALL)])
                self.assertEqual(self.count(), "ESCALATE: 0")

    def test_a_needs_thread_finding_escalates_at_once_in_its_own_list(self):
        labels = ("needs-thread", "half-built-or-broken")
        self.write([item(1, 0, labels=labels), item(2, 1), item(3, 4)])
        self.assertEqual(self.count(), "ESCALATE: 2")
        queued, threads = self.escalate.read_text().split("labeled needs-thread", 1)
        self.assertIn("example/repo#3 ", queued)
        self.assertNotIn("example/repo#1 ", queued)
        self.assertIn("example/repo#1 ", threads)
        self.write([item(1, 9, labels=(*labels, "agent-working")), item(2, 9, state="closed", labels=labels)])
        self.assertEqual(self.count(), "ESCALATE: 0")

    def test_a_needs_thread_finding_alone_says_nothing_of_a_stalled_queue(self):
        self.write([item(1, 0, labels=("needs-thread",))])
        self.count()
        self.assertNotIn("stalled", self.escalate.read_text())

    def test_closed_or_unlabeled_alarms_are_out(self):
        self.write([item(1, 9, state="closed"), item(2, 9, labels=("half-built-or-broken",))])
        self.assertEqual(self.count(), "ESCALATE: 0")

    def test_mark_silences_the_rerun_and_removes_the_message(self):
        self.write([item(1, 5)])
        self.assertEqual(self.count(), "ESCALATE: 1")
        self.assertTrue(self.escalate.exists())
        self.assertEqual(self.count("--mark"), "marked 1")
        self.assertEqual(json.loads(self.state.read_text()), {"https://example.com/i/1": stamp(CHECKED)})
        self.assertEqual(self.count(), "ESCALATE: 0")
        self.assertFalse(self.escalate.exists())

    def test_default_mode_does_not_write_the_state(self):
        self.write([item(1, 5)])
        self.count()
        self.assertFalse(self.state.exists())

    def test_it_escalates_again_after_seven_days(self):
        self.write([item(1, 5)])
        self.count("--mark")
        self.write([item(1, 11)], checked=CHECKED + dt.timedelta(days=6.9))
        self.assertEqual(self.count(), "ESCALATE: 0")
        self.write([item(1, 12)], checked=CHECKED + dt.timedelta(days=7))
        self.assertEqual(self.count(), "ESCALATE: 1")

    def test_mark_drops_entries_for_issues_no_longer_open(self):
        self.write([item(1, 5), item(2, 5)])
        self.count("--mark")
        self.write([item(1, 6, state="closed"), item(2, 6)], checked=CHECKED + dt.timedelta(days=1))
        self.count("--mark")
        self.assertEqual(list(json.loads(self.state.read_text())), ["https://example.com/i/2"])

    def test_more_than_fifteen_are_capped_oldest_first(self):
        self.write([item(n, 10 + n) for n in range(1, 19)])
        self.assertEqual(self.count(), "ESCALATE: 18")
        lines = self.escalate.read_text().splitlines()
        self.assertEqual(len(lines), 1 + 15 + 1 + 1)
        self.assertTrue(lines[1].startswith("example/repo#18 "), lines[1])
        self.assertEqual(lines[16], "and 3 more")
        self.assertIn("(open 28 days)", lines[1])

    def test_a_long_title_is_cut(self):
        self.write([item(1, 5, title="T" * 300)])
        self.count()
        line = self.escalate.read_text().splitlines()[1]
        self.assertIn("T" * 80 + " ", line)
        self.assertNotIn("T" * 81, line)

    def test_a_missing_or_malformed_input_stops(self):
        r = self.run_helper()
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith("STOP:"), r.stdout)
        self.assertIn("half_built_issues.json", r.stdout)
        (self.home / "inputs" / "half_built_issues.json").write_text("{not json")
        r = self.run_helper()
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith("STOP:"), r.stdout)

    def test_it_stops_without_dashboard_home(self):
        r = self.run_helper(home=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DASHBOARD_HOME", r.stderr + r.stdout)


class WiringTests(unittest.TestCase):
    def test_the_cross_check_waits_three_days(self):
        doc = yaml.safe_load((REPO / "evals" / "cross-checks.yml").read_text(encoding="utf-8"))
        checks = {c["id"]: c for c in doc["checks"]}
        self.assertEqual(checks["agent-ready-issue-unworked"]["days"], 3)

    def test_the_run_section_sends_and_marks(self):
        text = (REPO / "dashboard" / "tasks" / "refresh.md").read_text(encoding="utf-8")
        run = text.split("\n## Run\n", 1)[1]
        self.assertIn("message_coordinator", run)
        self.assertIn("stale_alarms.py --mark", run)
        self.assertIn("ESCALATE: <n>", run)


if __name__ == "__main__":
    unittest.main()
