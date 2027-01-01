#!/usr/bin/env python3
"""Hook runs of listed automated publishers are left out of the weekly file.

A job that pushes on a timer runs the same git hooks as a person, so a refused
one retrying all night read as over a thousand mistakes. The list is a file on
the publishing machine; only a per-week count of what it kept out is published.
Every log, store and name here is synthetic; `now` is passed in.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "test" / "issues"))
import model_usage_census as census  # noqa: E402
import test_issue_cloud_hook_records as cloud  # noqa: E402
import test_issue_skill_usage as su  # noqa: E402

FEED = "example/Timer-Feed"
LISTED = frozenset({"example/timer-feed"})


def line(repo, ts="2026-09-02T10:06:00Z", failed=()):
    return json.dumps({"v": 1, "ts": ts, "event": "pre-push", "repo": repo,
                       "checks": ["local-identity"], "failed": list(failed)})


LINES = [line("example/open"),
         line(FEED, failed=["local-identity"]),
         line(FEED, ts="2026-09-02T10:07:00Z", failed=["local-identity"]),
         line("example/hidden", failed=["local-identity"])]


def local_identity(tally):
    return {key[2]: counts for key, counts in tally["rows"].items()
            if key[1] == "local-identity"}


class ListTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="publishers-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = self.tmp / "automated-publishers"

    def read(self, text):
        self.path.write_text(text, encoding="utf-8")
        return census.automated_publishers(self.path)

    def test_names_are_read_lower_cased_past_comments_and_blanks(self):
        self.assertEqual(self.read(f"# a job\n\n  {FEED}\r\n"), LISTED)

    def test_an_empty_file_is_an_empty_list_and_no_file_is_no_list(self):
        self.assertEqual(self.read(""), frozenset())
        self.assertIsNone(census.automated_publishers(self.tmp / "absent"))

    def test_a_bad_line_is_named_by_number_and_never_by_value(self):
        with self.assertRaises(ValueError) as caught:
            self.read(f"{FEED}\nsecretname\n")
        self.assertIn("line 2", str(caught.exception))
        self.assertNotIn("secretname", str(caught.exception))
        self.assertNotIn(str(self.tmp), str(caught.exception))


class TallyTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="publishers-log-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.log = self.tmp / "runs.jsonl"
        self.log.write_text("\n".join(LINES) + "\n", encoding="utf-8")

    def tally(self, publishers, events=None):
        return census.hook_tally([self.log], cloud.NOW, 8, cloud.PUBLIC, events,
                                 publishers=publishers)

    def test_a_listed_repository_is_in_no_row_and_is_counted_by_week(self):
        events = []
        tally = self.tally(LISTED, events)
        self.assertEqual(local_identity(tally), {"example/open": [1, 0], "other": [1, 1]})
        self.assertEqual(tally["runs_scanned"], 2)
        self.assertEqual(tally["left_out"], {"2026-W36": 2})
        # The private per-run records still hold every run.
        self.assertEqual(len(events), 4)

    def test_without_a_list_nothing_is_left_out_and_no_count_is_claimed(self):
        tally = self.tally(None)
        self.assertEqual(local_identity(tally)["other"], [3, 3])
        self.assertNotIn("left_out", tally)


class CloudTests(cloud.StoreCase):

    def test_cloud_records_leave_the_same_repository_out(self):
        self.shard(cloud.hook(id="a" * 16), cloud.hook(id="b" * 16, repo=FEED))
        tally = census.cloud_hook_tally(self.store, cloud.NOW, 8, cloud.PUBLIC,
                                        publishers=LISTED)
        self.assertEqual(tally["records_scanned"], 1)
        self.assertEqual(tally["left_out"], {"2026-W36": 1})
        self.assertNotIn("other", {key[2] for key in tally["rows"]})


class PublisherScriptTests(su.PublisherTests):
    """The whole path: the list file, the published file and the summary."""

    def publish(self, listed):
        log = self.tmp / "runs.jsonl"
        log.write_text("\n".join(LINES) + "\n", encoding="utf-8")
        self.env["USAGE_HOOK_LOGS"] = str(log)
        if listed is not None:
            path = self.tmp / "home" / ".config" / "skills-evals" / "automated-publishers"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(listed, encoding="utf-8")
        return self.run_script()

    def published(self):
        return self.git("show", f"{self.BRANCH}:usage/weekly-local.json", cwd=self.origin)

    def test_the_list_in_the_config_folder_is_applied_and_never_printed(self):
        proc = self.publish(FEED + "\n")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("automated publishers: 2 runs left out", proc.stdout)
        text = self.published()
        source = next(s for s in json.loads(text)["sources"] if s["scope"] == "hooks")
        self.assertEqual(source["left_out_runs"], {"2026-W36": 2})
        self.assertEqual(source["runs_scanned"], 2)
        for output in (text, proc.stdout + proc.stderr):
            self.assertNotIn("timer-feed", output.lower())

    def test_a_new_list_is_published_though_every_other_count_is_unchanged(self):
        self.assertEqual(self.publish(None).returncode, 0)
        proc = self.publish("example/never-seen\n")
        self.assertIn("published", proc.stdout)
        self.assertNotIn("unchanged", proc.stdout)

    def test_no_list_says_so(self):
        proc = self.publish(None)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("automated publishers: no list", proc.stdout)
        self.assertNotIn("left_out_runs", self.published())

    def test_a_bad_line_publishes_nothing(self):
        before = self.head()
        proc = self.publish("not-a-repo\n")
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(self.head(), before)


# The inherited publisher cases belong to test_issue_skill_usage; do not run
# them twice.
for _name in [n for n in dir(su.PublisherTests) if n.startswith("test_")]:
    setattr(PublisherScriptTests, _name, None)


if __name__ == "__main__":
    unittest.main()
