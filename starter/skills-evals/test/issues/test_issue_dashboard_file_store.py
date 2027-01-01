"""skills-evals#1617: the dashboard's file store filled up unwatched.

Big datasets are uploaded compressed, each refresh records how full the store is, and a low or
unread store reaches the coordinator and the dashboard. Invented data, fixed times, no network.
"""
import base64
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REFRESH = REPO / "dashboard" / "refresh"
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "dashboard"))
import build  # noqa: E402
import store_space  # noqa: E402

NOW = datetime(2026, 11, 20, 12, tzinfo=timezone.utc)
GB = 1_000_000_000


def reading(days_ago: float, used: int, files: int = 100) -> dict:
    return {"at": (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": files, "bytes": used, "max_files": 5000, "max_bytes": GB}


def run(name: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    # bash execs python3 on that one helper, never the test runner, so no argv here can name the suite.
    return subprocess.run(["bash", "-c", 'exec python3 -I "$0" "$@"', str(REFRESH / name), *args], env={**os.environ, **(env or {})},
                          capture_output=True, text=True, timeout=60, check=False)


class StoreSpace(unittest.TestCase):
    def test_quiet_when_there_is_room_or_nothing_was_ever_recorded(self) -> None:
        self.assertIsNone(store_space.problem([], NOW))
        self.assertIsNone(store_space.problem([reading(0, GB // 2)], NOW))
        slow = [reading(d, GB // 2 - d * 1_000_000) for d in (6, 3, 0)]
        self.assertIsNone(store_space.problem(slow, NOW))

    def test_warns_by_pace_by_share_and_by_file_count(self) -> None:
        fast = [reading(d, 800_000_000 - d * 20_000_000) for d in (6, 3, 0)]
        self.assertEqual(store_space.problem(fast, NOW), "The dashboard's file storage is 80% full, about 10 days "
                         "from the limit at the last week's pace")
        self.assertEqual(store_space.problem([reading(0, 950_000_000)], NOW), "The dashboard's file storage is 95% full")
        self.assertIn("92% full by number of files", store_space.problem([reading(0, 1, files=4600)], NOW))

    def test_a_cleanup_does_not_hide_the_pace_and_old_readings_do_not_set_it(self) -> None:
        cleaned = [reading(4, 600_000_000), reading(2, 900_000_000), reading(0, 300_000_000)]
        self.assertAlmostEqual(store_space.days_left(cleaned, "bytes"), 700 / 75)
        self.assertIsNone(store_space.days_left([reading(30, 0), reading(0, 900_000_000)], "bytes"))

    def test_a_store_nobody_reads_any_more_is_a_problem(self) -> None:
        self.assertIn("last checked on 2026-11-17", store_space.problem([reading(3, 1)], NOW))

    def test_the_dashboard_lists_it_as_waiting(self) -> None:
        rows = build.waiting({}, [], [], {}, [], {}, {}, "Storage is full")
        self.assertEqual([(r["item"], r["id"]) for r in rows], [("Storage is full", "Storage is full")])
        self.assertEqual(build.waiting({}, [], [], {}, [], {}, {})[0]["id"], build.PLACEHOLDER_ID)


class StoreUsageHelper(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for d in ("inputs", "watch", "work"):
            (self.home / d).mkdir()
        self.env = {"DASHBOARD_HOME": str(self.home), "REFRESH_WORK": str(self.home / "work")}

    def record(self, used: int, at: str) -> str:
        usage = {"files": 1, "bytes": used, "max_files": 5000, "max_bytes": GB}
        r = run("store_usage.py", json.dumps(usage), at, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_records_warns_once_a_week_and_clears(self) -> None:
        note = self.home / "work" / "store_usage.txt"
        self.assertEqual(self.record(100, "2026-11-01T12:00:00Z"), "STORE: 0")
        self.assertEqual(self.record(950_000_000, "2026-11-20T12:00:00Z"), "STORE: 1")
        self.assertIn("95% full", note.read_text())
        self.assertEqual(run("store_usage.py", "--mark", env=self.env).stdout.strip(), "marked")
        self.assertEqual(self.record(950_000_000, "2026-11-21T12:00:00Z"), "STORE: 0")
        self.assertFalse(note.exists())
        self.assertEqual(self.record(950_000_000, "2026-11-27T12:00:00Z"), "STORE: 1")
        self.assertEqual(len((self.home / "inputs" / "store_usage.jsonl").read_text().splitlines()), 4)

    def test_stops_on_anything_but_the_usage_object(self) -> None:
        for bad in ("{}", "no", "[]", '{"files": 1, "bytes": "2", "max_files": 3, "max_bytes": 4}',
                    '{"files": 1, "bytes": 2, "max_files": 0, "max_bytes": 4}'):
            r = run("store_usage.py", bad, env=self.env)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("STOP:", r.stderr, bad)
        self.assertFalse((self.home / "inputs" / "store_usage.jsonl").exists())


class PackDatasets(unittest.TestCase):
    NAMES = ("explorer", "run_stream", "threads", "usage_rows")

    def test_packs_the_big_ones_once_and_leaves_the_rest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            docs = {n: [{"name": n, "text": "caf\u00e9 " * 500}] for n in (*self.NAMES, "waiting")}
            for n, d in docs.items():
                (folder / f"{n}.json").write_text(json.dumps(d, indent=1))
            small = (folder / "waiting.json").read_bytes()
            self.assertEqual(run("pack_datasets.py", tmp).returncode, 0)
            once = {n: (folder / f"{n}.json").read_bytes() for n in self.NAMES}
            self.assertEqual(run("pack_datasets.py", tmp).returncode, 0)
            for n in self.NAMES:
                self.assertEqual((folder / f"{n}.json").read_bytes(), once[n], "packing twice changes nothing")
                self.assertLess(len(once[n]), 500)
                self.assertEqual(json.loads(gzip.decompress(base64.b64decode(json.loads(once[n])["gz"]))), docs[n])
            self.assertEqual((folder / "waiting.json").read_bytes(), small)

    def test_a_missing_dataset_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            r = run("pack_datasets.py", tmp)
            self.assertIn("STOP:", r.stderr)
            self.assertNotEqual(r.returncode, 0)

    def test_the_refresh_packs_before_it_compares(self) -> None:
        text = (REFRESH / "refresh.sh").read_text()
        self.assertLess(text.index("dashboard/build.py --results"), text.index("pack_datasets.py \"$DS\""))
        self.assertLess(text.index("pack_datasets.py \"$DS\""), text.index("echo changed"))


if __name__ == "__main__":
    unittest.main()
