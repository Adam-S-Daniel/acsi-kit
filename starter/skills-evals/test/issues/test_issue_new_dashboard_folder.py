"""A new private dashboard folder builds, and shows nothing invented.

Added by the adoption kit's export. Invented data only; no network.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REFRESH = REPO / "dashboard" / "refresh"
sys.path.insert(0, str(REPO / "dashboard"))
import build  # noqa: E402

OWNER = ["--owner", "someone"]
PROJECT = ["--project", "chan_abc"]


def make(folder: Path, *more: str, project: list[str] = PROJECT) -> subprocess.CompletedProcess:
    """Through bash, which execs python3 on that one file, so no argv here can name the suite."""
    return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(REFRESH / "new_folder.py"), str(folder), *OWNER, *project, *more],
                          capture_output=True, text=True, timeout=60)


class NewFolder(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "dash"

    def test_a_new_folder_builds_with_nothing_waiting_and_no_example(self):
        made = make(self.home, "--eval-runner", "trig_A1")
        self.assertEqual(made.returncode, 0, made.stderr)
        results = self.tmp / "results"
        (results / "explorer").mkdir(parents=True)
        (results / "explorer" / "latest.json").write_text('{"schema_version": 1, "generated_at": "2027-01-02T00:00:00Z"}')
        with contextlib.redirect_stdout(io.StringIO()):
            build.main(["--results", str(results), "--inputs", str(self.home / "inputs"),
                        "--config", str(self.home / "config"), "--out", str(self.tmp / "ds"),
                        "--now", "2027-01-02T12:00:00+00:00"])
        waiting = json.loads((self.tmp / "ds" / "waiting.json").read_text())
        self.assertEqual([r.get("id") for r in waiting], [build.PLACEHOLDER_ID])
        logged = json.loads((self.tmp / "ds" / "standing_yes.json").read_text())
        self.assertEqual([r["what"] for r in logged], ["Nothing logged yet"])
        names = [r["name"] for r in json.loads((self.tmp / "ds" / "routines.json").read_text())]
        self.assertEqual(names, ["Explorer data", "Eval runner"])
        for path in (self.home / "config").iterdir():
            self.assertNotRegex(path.read_text(), r"example-owner|trig_example|chan_example|<", path.name)
        summary = json.loads((self.tmp / "ds" / "cost_benefit_summary.json").read_text())
        self.assertFalse([r["key"] for r in summary if r["key"].startswith("bar_")])

    def test_a_workflow_with_no_run_is_late_only_after_twice_its_interval(self):
        row = {"name": "Explorer data", "source": {"kind": "workflow", "repo": "someone/skills-evals", "workflow": "explorer-data.yml"},
               "what": "x", "schedule": "Daily", "note": "", "link": "https://github.com/", "expect_every_hours": 24}
        now = build.parse("2027-01-04T12:00:00Z")
        for added, health in (("2027-01-04", "Not run yet"), ("2027-01-01", "Late"), (None, "Late")):
            with self.subTest(added=added):
                self.assertEqual(build.routines([{**row, "added": added}], {}, {}, now)[0]["health"], health)

    def test_a_folder_in_use_is_left_alone_and_bad_values_are_refused(self):
        (self.home / "config").mkdir(parents=True)
        again = make(self.home)
        self.assertEqual(again.returncode, 1)
        self.assertEqual(list((self.home / "config").iterdir()), [])
        for bad in (["--explorer-url", "http://example.com/"], ["--eval-runner", "https://example.com"]):
            self.assertEqual(make(self.tmp / "other", *bad).returncode, 2, bad)
        for project in ([], [*PROJECT, "--no-project"]):
            self.assertEqual(make(self.tmp / "other", project=project).returncode, 2, "one of the two, never a guess")
        self.assertFalse((self.tmp / "other").exists())


class FirstRefresh(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "dash"
        self.assertEqual(make(self.home).returncode, 0)
        self.env = {**os.environ, "DASHBOARD_HOME": str(self.home)}

    def test_with_no_thread_list_it_says_which_step_makes_it(self):
        done = subprocess.run(["bash", str(REFRESH / "refresh.sh"), "{}", "{}"], env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn("STOP: inputs/threads.json does not exist yet.", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_with_no_project_there_is_no_thread_list_to_make(self):
        home = self.home.parent / "alone"
        self.assertEqual(make(home, project=["--no-project"]).returncode, 0)
        # "{}" has no live read for the eval runner added here, so it stops right after the thread check.
        rows = json.loads((home / "config" / "routines.json").read_text())
        rows.append({"name": "Eval runner", "source": {"kind": "trigger", "id": "trig_A1", "cron": ""}})
        (home / "config" / "routines.json").write_text(json.dumps(rows))
        done = subprocess.run(["bash", str(REFRESH / "refresh.sh"), "{}", "{}"], env={**self.env, "DASHBOARD_HOME": str(home)},
                              capture_output=True, text=True, timeout=60)
        self.assertIn("STOP: arg 1 lacks a live read for trig_A1", done.stderr)
        self.assertEqual(json.loads((home / "inputs" / "threads.json").read_text()), [])

    def helper(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(REFRESH / "threads_from_transcripts.py"), *args],
                              env=self.env, capture_output=True, text=True, timeout=60)

    def test_the_first_thread_list_can_come_from_two_copies(self):
        since = self.helper("--window")
        self.assertEqual((since.returncode, since.stdout.strip()), (0, "2020-01-01T00:00:00Z"))
        row = {"thread_id": "cmsg_a1", "title": "First", "state": "done", "resolved": None, "session_id": "cse_a1",
               "last_activity_at": "2027-01-01T00:00:00Z"}
        copies = [self.home / "one.json", self.home / "two.json"]
        for copy in copies:
            copy.write_text(json.dumps([row]))
        short = self.helper("--changed", *map(str, copies), "--listed", "1", "--total", "2")
        self.assertNotEqual(short.returncode, 0, "a listing with more threads than were copied stops")
        done = self.helper("--changed", *map(str, copies), "--listed", "1", "--total", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads((self.home / "inputs" / "threads.json").read_text()), [row])


if __name__ == "__main__":
    unittest.main()
