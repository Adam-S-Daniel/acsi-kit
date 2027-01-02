"""A reset that is not on a Monday in UTC: the spend gate and the dashboard's use counts."""

import dataclasses
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for folder in ("test/issues", "scripts", "harness", "dashboard"):
    sys.path.insert(0, str(ROOT / folder))

import account_week  # noqa: E402
import build  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
from test_issue_spend_ingest import spend_doc  # noqa: E402

# A Thursday.
THURSDAY = dataclasses.replace(account_week.CALENDAR, cost_start=datetime(2026, 10, 22, 3, tzinfo=timezone.utc))


class OtherResetDay(unittest.TestCase):
    def check(self, label):
        doc = spend_doc(weeks=[{**spend_doc()["weeks"][0], "week": label}])
        with mock.patch.object(account_week, "CALENDAR", THURSDAY):
            ingest.check_spend(doc, json.dumps(doc), "'spend/weekly.json'")

    def test_the_reset_day_and_monday_pass_and_another_day_does_not(self):
        self.check("2026-10-29")
        self.check("2026-10-26")
        with self.assertRaises(ingest.Rejected):
            self.check("2026-10-28")

    def test_use_counts_take_the_usage_week_most_of_the_cost_week_is_in(self):
        rows = [{"kind": "skill", "name": "a", "week": "2026-11-02", "sessions": 2}]
        change = {"kind": "skill", "subject": "a"}
        for label in ("2026-11-02", "2026-11-01", "2026-11-05"):  # Monday, Sunday, Thursday
            with self.subTest(label):
                self.assertEqual(build.week_uses(change, label, rows), 2)
        self.assertEqual(build.week_uses(change, "2026-11-06", rows), 0)  # a Friday's week is mostly the next


if __name__ == "__main__":
    unittest.main()
