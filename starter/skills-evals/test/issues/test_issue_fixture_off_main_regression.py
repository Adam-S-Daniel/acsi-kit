#!/usr/bin/env python3
"""skills-evals#1306, item 4: `fixture_off_main` must not come back.

A run is discarded as `fixture_off_main` when its fixture is not one of the
subject's fixtures on main's schedule (harness/gates.py `pool_discard`: not
in `compute_gates.expected_content`, or `expected_guidance` for a section).
No run has hit it since 2026-11-03 (216 runs, $141.14 before that). This
holds the planner to it: every cell `plan_week` plans for this repository's
real config names a fixture that `pool_discard` would keep, and every
planned fixture is one `evals/scheduled.yml` lists.

Hermetic and deterministic: the committed `evals/` tree, an empty verdict
document and an injected `now`; no network, clock or sleep.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "harness"))

import compute_gates  # noqa: E402
import gates  # noqa: E402
import plan_week  # noqa: E402
import plan_scheduled_evals as schedule  # noqa: E402

EVALS = ROOT / "evals"
MODEL = "m1"
DOC = {"roster_models": [MODEL], "skills": {}, "guidance": {}}


def planned_cells() -> list:
    return plan_week.eval_cells(EVALS, DOC, [], plan_week.EMPTY_FIRES_SINCE)


def run_of(cell: dict) -> dict:
    """The arm run a fire of `cell` would record, as far as `pool_discard` reads it."""
    name = cell["fixture"].split("/")[-1]
    flat = cell["section"] is None and len(cell["fixture"].split("/")) == 3
    return {"fixture": name if cell["section"] is not None or flat else "", "model": cell["model"],
            "role": "with", "fixture_digest": "f", "tested_digest": "t", "pair_key": "k",
            "arm_context_digest": "c"}


class PlannerTargetsOnlyScheduledFixturesTests(unittest.TestCase):

    def test_the_real_config_plans_cells(self):
        # A vacuous pass (no cell planned) would prove nothing below.
        self.assertGreater(len(planned_cells()), 0)

    def test_every_planned_cell_is_a_fixture_on_the_schedule(self):
        committed = schedule.committed_fixtures(ROOT)
        scheduled = schedule.scheduled_fixtures(EVALS / "scheduled.yml", committed)
        for cell in planned_cells():
            with self.subTest(fixture=cell["fixture"]):
                self.assertIn(cell["fixture"], scheduled)

    def test_no_planned_cell_would_be_discarded_as_fixture_off_main(self):
        for cell in planned_cells():
            run = run_of(cell)
            if cell["section"] is not None:
                subject = cell["section"]
                expected = compute_gates.expected_guidance(EVALS, subject, None)
            else:
                subject = cell["skill"]
                expected = compute_gates.expected_content(EVALS, subject, {})
            with self.subTest(fixture=cell["fixture"]):
                self.assertIn(gates.pooled_fixture(run, subject, expected), expected)
                self.assertNotEqual(
                    gates.pool_discard(run, subject, [MODEL], expected, cell["section"] is not None,
                                       gates.DEFAULT_REST_POLICY), "fixture_off_main")

    def test_a_fixture_off_the_schedule_is_fixture_off_main(self):
        # The control: the check above can fail.
        run = {"fixture": "gone", "model": MODEL, "role": "with", "fixture_digest": "f",
               "tested_digest": "t", "pair_key": "k", "arm_context_digest": "c"}
        expected = {"bootstrap": {"fixture_digest": "f", "tested_digest": "t"}}
        self.assertEqual(gates.pool_discard(run, "demo", [MODEL], expected, False,
                                            gates.DEFAULT_REST_POLICY), "fixture_off_main")


if __name__ == "__main__":
    unittest.main()
