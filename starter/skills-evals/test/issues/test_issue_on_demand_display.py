"""Evals only when needed (evals/on-demand.yml, docs/decisions/0020): alarms
and labels that would mislead once no new run comes. In on-demand mode they are
quiet or say so; in continuous mode they are unchanged."""

import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "harness"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import cross_checks as cc  # noqa: E402
import explorer_data  # noqa: E402
import fixture_queue as fq  # noqa: E402
import regression_issue  # noqa: E402

NOW = dt.datetime(2027, 2, 1, tzinfo=dt.timezone.utc)
CHECKS = {c["id"]: c for c in cc.load_checks(REPO_ROOT / "evals" / "cross-checks.yml")}


def checkout(test: unittest.TestCase, mode: str, asked: dict | None = None) -> Path:
    """A directory holding the real on-demand.yml in `mode` and requests for
    `asked`, {skill name: day asked}."""
    root = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, root)
    (root / "evals").mkdir()
    shutil.copy(REPO_ROOT / "evals" / "budget.yml", root / "evals")  # on-demand.yml is read against it
    policy = (REPO_ROOT / "evals" / "on-demand.yml").read_text(encoding="utf-8")
    (root / "evals" / "on-demand.yml").write_text(
        policy.replace("\nmode: on-demand\n", f"\nmode: {mode}\n"), encoding="utf-8")
    rows = [{"skill": name, "purpose": "rewrite", "asked_on": day, "reason": "r",
             "link": "https://example.com/x"} for name, day in (asked or {}).items()]
    (root / "evals" / "requests.yml").write_text(json.dumps({"requests": rows}), encoding="utf-8")
    return root


class UnusedFixtureTests(unittest.TestCase):
    def findings(self, asked: dict | None) -> list:
        fixture = {"path": "evals/writing-adrs/never-ran", "subject": "writing-adrs",
                   "added_at": "2027-01-01T00:00:00Z", "origin_kind": "invented"}
        report = fq.build_report([], [], [fixture], {}, {}, Path("."), NOW, asked=asked)
        return [f["finding_id"] for f in report["findings"]]

    def test_only_an_asked_for_subject_owes_a_run(self):
        self.assertEqual(len(self.findings(None)), 1)  # continuous
        self.assertEqual(self.findings({}), [])
        self.assertEqual(self.findings({"writing-adrs": dt.date(2027, 1, 30)}), [])
        self.assertEqual(len(self.findings({"writing-adrs": dt.date(2027, 1, 10)})), 1)

    def test_asked_since_reads_the_switch(self):
        day = {"writing-adrs": "2027-01-20"}
        self.assertIsNone(fq.asked_since(checkout(self, "continuous", day), NOW))
        self.assertEqual(fq.asked_since(checkout(self, "on-demand", day), NOW),
                         {"writing-adrs": dt.date(2027, 1, 20)})


class CrossCheckTests(unittest.TestCase):
    def arm_errors(self, mode: str, newest: dt.datetime) -> str:
        root = checkout(self, mode)
        results = root / "results"
        for when in (newest - dt.timedelta(days=1), newest):
            run = results / "routine-results" / when.strftime("%Y%m%dT%H%M%SZ-abc") / "s" / "with"
            run.mkdir(parents=True)
            (run / "summary.json").write_text('{"error": {"type": "x"}}', encoding="utf-8")
        env = cc.Env({}, results, None, NOW, evals=root / "evals")
        return cc.evaluate(CHECKS["arm-error-on-every-arm"], env).status

    def test_an_old_arm_error_goes_quiet_and_a_fresh_one_alerts(self):
        old, fresh = NOW - dt.timedelta(days=30), NOW - dt.timedelta(days=1)
        self.assertEqual(self.arm_errors("on-demand", old), "pass")
        self.assertEqual(self.arm_errors("on-demand", fresh), "fail")
        self.assertEqual(self.arm_errors("continuous", old), "fail")

    def retest(self, mode: str, asked: dict) -> str:
        root = checkout(self, mode, asked)
        pull = {"merged_at": "2027-01-10T00:00:00Z", "head": "eval-improve/a-skill"}
        env = cc.Env({"skills": [{"name": "a-skill", "runs": []}]}, None,
                     lambda args, stdin=None: json.dumps(pull), NOW, evals=root / "evals")
        return cc.evaluate(CHECKS["improvement-retest-wait"], env).status

    def test_a_retest_is_owed_only_where_an_eval_was_asked_for(self):
        self.assertEqual(self.retest("on-demand", {}), "pass")
        self.assertEqual(self.retest("on-demand", {"a-skill": "2027-01-20"}), "fail")
        self.assertEqual(self.retest("continuous", {}), "fail")

    def test_missing_evidence_uses_the_same_quiet_age(self):
        root = checkout(self, "on-demand")
        check = CHECKS["evidence-file-never-written"]
        env = cc.Env({}, None, None, NOW, evals=root / "evals")
        self.assertTrue(cc.quiet(check, env, NOW - dt.timedelta(days=60)))
        self.assertFalse(cc.quiet(check, env, NOW - dt.timedelta(days=1)))
        cont = cc.Env({}, None, None, NOW, evals=checkout(self, "continuous") / "evals")
        self.assertFalse(cc.quiet(check, cont, NOW - dt.timedelta(days=60)))


class ExplorerTests(unittest.TestCase):
    def test_the_mode_comes_from_the_switch(self):
        view = explorer_data.on_demand_view
        self.assertEqual(view(Path(tempfile.gettempdir()) / "no-such" / "evals", NOW), (None, None))
        self.assertEqual(view(checkout(self, "continuous") / "evals", NOW), ("continuous", None))
        self.assertEqual(view(checkout(self, "on-demand", {"a": "2027-01-20"}) / "evals", NOW),
                         ("on-demand", {("skill", "a")}))

    def test_next_test_is_asked_for_or_none(self):
        queue = {("skill", "idle"): {"position": 1, "band": "missing", "due": None,
                                     "scheduled": True},
                 ("skill", "a"): {"position": None, "band": None,
                                  "due": "2027-03-01T00:00:00Z", "scheduled": True}}
        out = explorer_data.asked_queue(queue, {("skill", "a"), ("guidance", "g")})
        self.assertEqual(out[("skill", "idle")],
                         {"position": None, "band": None, "due": None, "scheduled": True})
        self.assertEqual(out[("skill", "a")]["band"], "asked")
        self.assertIsNone(out[("skill", "a")]["due"])
        self.assertEqual(out[("guidance", "g")]["band"], "asked")

    def test_the_bot_does_not_wait_on_a_verdict_nobody_asked_for(self):
        unasked = explorer_data.unasked_removal
        self.assertTrue(unasked("skill", "a", {"state": "queued"}, set()))
        self.assertFalse(unasked("skill", "a", {"state": "queued"}, {("skill", "a")}))
        self.assertFalse(unasked("skill", "a", {"state": "queued"}, None))
        self.assertFalse(unasked("skill", "a", {"state": "pr-open"}, set()))

    def test_a_retire_alert_is_not_due_unless_asked_for(self):
        gates = {"skills": {"a": {"verdict": "retire", "reason": "r", "cells": []}}}
        text = lambda asked: explorer_data.build_alerts(
            gates, None, {}, {"a"}, set(), asked=asked)[0]["text"]
        self.assertIn("is due for retirement", text(None))
        self.assertIn("is due for retirement", text({("skill", "a")}))
        self.assertNotIn("is due for", text(set()))

    def test_the_schema_takes_the_field_and_does_not_require_it(self):
        schema = json.loads((REPO_ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["eval_mode"]["enum"], ["on-demand", "continuous"])
        self.assertNotIn("eval_mode", schema["required"])


class RegressionIssueTests(unittest.TestCase):
    def test_the_closing_comment_promises_no_re_check_on_demand(self):
        args = ("skill", "a", "keep", "2027-02-01T00:00:00Z")
        self.assertIn("re-check", regression_issue.decided_comment(*args))
        self.assertIn("with the next re-check", regression_issue.decided_comment(*args))
        asked = regression_issue.decided_comment(*args, asked_only=True)
        self.assertIn("no re-check is planned", asked)
        self.assertNotIn("with the next re-check", asked)


if __name__ == "__main__":
    unittest.main()
