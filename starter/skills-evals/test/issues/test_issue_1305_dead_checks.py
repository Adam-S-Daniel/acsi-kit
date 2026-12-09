"""skills-evals#1305: a fixture check that passes 0% in both arms is a dead
check; a retire verdict whose cells carry one is not acted on for removal."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))

import explorer_data  # noqa: E402
import gates  # noqa: E402
import retire_skill  # noqa: E402

MODELS = ["claude-opus-5-5"]
SKILL = "example-skill"


def trial(**checks: bool) -> dict:
    return {"scored": True, "errored": False, "checks": {gates.check_key(k): v
                                                         for k, v in checks.items()},
            "judge": None, "cost_usd": None}


def run(**checks: bool) -> dict:
    trials = [trial(**checks)]
    return {"trials": trials, "cli_versions": [],
            "numbers": gates.run_numbers(trials, True, {gates.check_key(k) for k in checks},
                                         True)}


def window(n: int, with_checks: dict, without_checks: dict) -> list:
    return [(run(**with_checks), run(**without_checks)) for _ in range(n)]


class DeadChecksTests(unittest.TestCase):
    def test_dead_check_detected(self):
        pairs = window(5, {"dead": False, "live": True}, {"dead": False, "live": False})
        self.assertEqual(gates.dead_checks(pairs), ["dead"])

    def test_check_passing_in_one_arm_is_not_dead(self):
        pairs = window(5, {"inverted": True}, {"inverted": False})
        self.assertEqual(gates.dead_checks(pairs), [])
        pairs = window(5, {"inverted": False}, {"inverted": True})
        self.assertEqual(gates.dead_checks(pairs), [])

    def test_one_pass_anywhere_is_not_dead(self):
        pairs = window(4, {"c": False}, {"c": False}) + window(1, {"c": False}, {"c": True})
        self.assertEqual(gates.dead_checks(pairs), [])

    def test_too_few_runs_not_flagged(self):
        pairs = window(gates.DEAD_CHECK_MIN_PAIRS - 1, {"dead": False}, {"dead": False})
        self.assertEqual(gates.dead_checks(pairs), [])


def retire_doc(dead: list) -> dict:
    def cell(fixture: str) -> dict:
        return {"fixture": fixture, "model": MODELS[0], "class": "no-clear-effect",
                "with": {"runs": 10}, "without": {"runs": 10}, "dead_checks": dead}
    return {"as_of": "20261025T120000Z", "roster_models": MODELS, "retirement_mode": "auto",
            "skills": {SKILL: {"verdict": "retire", "reason": "r", "removal": "auto",
                               "cells": [cell("basic")]}}}


class RemovalRefusedTests(unittest.TestCase):
    def test_retire_with_dead_checks_is_refused(self):
        with self.assertRaises(retire_skill.RetireError) as ctx:
            retire_skill.retiring(retire_doc(["missing-actions-secret"]))
        self.assertIn("missing-actions-secret", str(ctx.exception))
        self.assertIn("0% in both arms", str(ctx.exception))

    def test_plan_takes_no_action_instead_of_failing_the_run(self):
        # A refusal would exit 2 on every scheduled run until the fixture
        # changes; the dead-check alert carries the news instead.
        action = retire_skill.plan(retire_doc(["missing-actions-secret"]), {}, gh=None)
        self.assertEqual(action["action"], "none")
        self.assertIn("missing-actions-secret", action["reason"])

    def test_retire_without_dead_checks_stands(self):
        self.assertEqual(retire_skill.retiring(retire_doc([])), SKILL)

    def test_withdrawal_reads_dead_checks_as_stale(self):
        doc = retire_doc(["x"])
        status, why = retire_skill.removal_support(doc, doc["skills"][SKILL])
        self.assertEqual(status, "stale")
        self.assertIn("x", why)

    def test_alerts_name_class_and_dead_checks_without_claiming_zero_effect(self):
        doc = retire_doc(["x"])
        alerts = explorer_data.build_alerts(doc, None, {}, {SKILL}, set())
        text = " ".join(a["text"] for a in alerts)
        self.assertNotIn("measurable", text)
        self.assertIn("1 no-clear-effect", text)
        self.assertIn("docs/rules.md", text)
        self.assertEqual([a["kind"] for a in alerts], ["retire", "dead-check"])

    def test_impact_entry_states_cell_class_and_links_rules(self):
        doc = retire_doc([])
        entry = retire_skill.impact_entry(doc, SKILL, "plug", None, ("1.0.0", "2.0.0"),
                                          "2026-10-27")
        self.assertIn("1 no-clear-effect", entry)
        self.assertIn("docs/rules.md", entry)
        self.assertNotIn("shows no benefit", entry)


if __name__ == "__main__":
    unittest.main()
