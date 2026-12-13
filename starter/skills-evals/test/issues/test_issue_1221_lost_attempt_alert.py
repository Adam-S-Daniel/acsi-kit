"""A lost improve attempt is alerted, not only classified (skills-evals#1221).

PR 1225 made an accepted attempt with no pushed branch `lost` instead of
`rejected`. That fix said nothing to anyone: the remaining part of the issue
is one `half-built-or-broken` issue per lost fire run, filed by the weekly
sweep's work-issues job (scripts/work_item_issues.py) from a `lost-attempt`
work item (scripts/plan_week.py, `lost_attempt_items`).
"""
import ast
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import improve_outcomes  # noqa: E402
import plan_week  # noqa: E402
import work_item_issues  # noqa: E402
from test_issue_fire_deadlines import FakeGh  # noqa: E402

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
LOST = {"mode": "guidance-improve", "subject": "turn-lessons-into-checks",
        "fire_run": 45387027953, "at": "2026-12-08T11:45:14Z",
        "run_id": "20261208T114530Z-a1b2c3"}
ITEM = {"kind": "lost-attempt", "change_type": None, "route": "issue", **LOST}


def record(key, subject, outcome, fire_run, at, run_id="20261208T114530Z-a1b2c3"):
    return {key: subject, "fire_run": fire_run, "at": at, "outcome": outcome, "run_id": run_id}


class LostAttemptItemTests(unittest.TestCase):
    def test_only_a_recent_lost_attempt_is_listed(self):
        recent = (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = (NOW - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        records = [record("skill", "a-skill", "lost", 1, recent),
                   record("skill", "b-skill", "rejected", 2, recent),
                   record("skill", "c-skill", "lost", 3, old)]
        grecords = [record("section", "some-section", "lost", 4, recent)]
        items = plan_week.lost_attempt_items(records, grecords, NOW)
        self.assertEqual(
            [(i["mode"], i["subject"], i["fire_run"]) for i in items],
            [("improve", "a-skill", 1), ("guidance-improve", "some-section", 4)])

    def test_a_private_skill_is_never_listed(self):
        recent = (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        records = [record("skill", "secret-skill", "lost", 1, recent)]
        self.assertEqual(
            plan_week.lost_attempt_items(records, [], NOW, frozenset({"secret-skill"})), [])

    def test_the_plan_carries_a_lost_attempt_to_its_work_items(self):
        # gather puts the items in ctx["lost_attempts"]; eval_items must pass
        # them on, or the work-issues job never sees one.
        ctx = {"model_weights": {}, "removal_prs": [], "cells": [], "reservation": 0.035,
               "overrun": 0.005, "points_per_usd": None, "lost_attempts": [LOST]}
        _, work = plan_week.eval_items(ctx, NOW)
        self.assertEqual([w for w in work if w["kind"] == "lost-attempt"], [ITEM])

    def test_gather_lists_both_modes_and_holds_back_private_skills(self):
        # gather is too heavy to run here, so its one call is read from the
        # AST: skill records, guidance records, now, and the private skills.
        tree = ast.parse((ROOT / "scripts" / "plan_week.py").read_text(encoding="utf-8"))
        gather = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef) and n.name == "gather")
        calls = [v for d in ast.walk(gather) if isinstance(d, ast.Dict)
                 for k, v in zip(d.keys, d.values)
                 if isinstance(k, ast.Constant) and k.value == "lost_attempts"]
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertIsInstance(call, ast.Call)
        self.assertEqual(ast.unparse(call.func), "lost_attempt_items")
        self.assertEqual([ast.unparse(a) for a in call.args],
                         ["records", "grecords", "now", "private_skills(evals_dir)"])
        # grecords are the guidance-improve outcomes, records the improve ones.
        assigned = {t.id: ast.unparse(n.value) for n in ast.walk(gather)
                    if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        self.assertIn("mode='guidance-improve'", assigned["grecords"])
        self.assertNotIn("mode=", assigned["records"])

    def test_a_lost_record_names_its_cost_records_run(self):
        t = datetime(2026, 12, 8, 11, 45, 14, tzinfo=timezone.utc)
        runs = [{"id": 7, "name": "Fire eval routine: improve writing-adrs ",
                 "display_title": "Fire eval routine: improve writing-adrs ",
                 "status": "completed", "conclusion": "success",
                 "run_started_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "created_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "updated_at": (t + timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")}]
        cost = {"run_id": (t + timedelta(seconds=16)).strftime("%Y%m%dT%H%M%SZ") + "-a1b2c3",
                "target": "writing-adrs", "outcome": "accepted"}
        got = improve_outcomes.outcomes(runs, [], NOW, costs=[cost])
        self.assertEqual([(r["outcome"], r["run_id"]) for r in got], [("lost", cost["run_id"])])
        self.assertEqual(plan_week.lost_attempt_items(got, [], NOW)[0]["run_id"], cost["run_id"])


class LostAttemptIssueTests(unittest.TestCase):
    def run_main(self, work, issues):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "items.json"
            path.write_text(json.dumps({"routine_down": False, "work": work}), encoding="utf-8")
            gh = FakeGh(issues)
            code = work_item_issues.main(["--items", str(path)], gh=gh, out=io.StringIO())
        return code, gh.calls

    def creates(self, calls):
        return [(args, stdin) for args, stdin in calls if args[:2] == ["issue", "create"]]

    def test_one_issue_per_fire_run_labeled_half_built_or_broken(self):
        code, calls = self.run_main([ITEM], [])
        self.assertEqual(code, 0)
        (args, body), = self.creates(calls)
        self.assertIn("<!-- skills-evals:lost-attempt:45387027953 -->", body)
        self.assertIn("actions/runs/45387027953", body)
        self.assertIn("improve-costs/20261208T114530Z-a1b2c3.json", body)
        labels = [args[i + 1] for i, a in enumerate(args) if a == "--label"]
        self.assertEqual(labels, ["half-built-or-broken"])
        self.assertIn("half-built-or-broken", work_item_issues.LABELS)

    def test_an_open_issue_is_not_filed_twice(self):
        body = "<!-- skills-evals:lost-attempt:45387027953 -->\n"
        code, calls = self.run_main([ITEM], [{"number": 5, "state": "open", "body": body}])
        self.assertEqual((code, self.creates(calls)), (0, []))

    def test_an_issue_a_person_closed_is_not_filed_again(self):
        body = "<!-- skills-evals:lost-attempt:45387027953 -->\n"
        code, calls = self.run_main([ITEM], [{"number": 5, "state": "closed", "body": body}])
        self.assertEqual((code, self.creates(calls)), (0, []))

    def test_the_issue_closes_once_the_attempt_leaves_the_report_window(self):
        body = "<!-- skills-evals:lost-attempt:45387027953 -->\n"
        code, calls = self.run_main([], [{"number": 5, "state": "open", "body": body}])
        self.assertEqual(code, 0)
        self.assertEqual([args[:2] for args, _ in calls if args[0] == "issue"],
                         [["issue", "comment"], ["issue", "close"]])

    def test_a_malformed_item_writes_nothing(self):
        for bad in ({**ITEM, "fire_run": "x"}, {**ITEM, "mode": "other"},
                    {**ITEM, "subject": "../x"}, {**ITEM, "at": "soon"},
                    {**ITEM, "run_id": None}, {**ITEM, "run_id": "x`y"}):
            with self.subTest(bad=bad):
                code, calls = self.run_main([bad], [])
                self.assertEqual((code, self.creates(calls)), (2, []))


if __name__ == "__main__":
    unittest.main()
