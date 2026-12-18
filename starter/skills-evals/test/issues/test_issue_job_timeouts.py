"""Every workflow job declares `timeout-minutes` (fleet audit, 2026-12-14).

A job without one runs for GitHub's 6-hour default when a step hangs.
The owner's decision on _agent-guidance#754 row 11: about 3 times each job's
measured longest run. The two required checks are left out on purpose: a
timed-out job ends `cancelled`, which no merge mechanism overrides
(cms-platform#437; `CiDispatchTests` and test_issue_privacy_scan_ci_step.py
pin `test`). A job that calls a reusable workflow (`uses:`) takes no
`timeout-minutes` key.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

#: (workflow, job) -> why it has no timeout.
EXEMPT = {
    ("ci.yml", "test"): "the required `test` context (cms-platform#437)",
    ("agent-checks.yml", "agent-checks"): "the required `agent-checks` context",
}


class JobTimeoutTests(unittest.TestCase):
    def jobs(self) -> list[tuple[str, str, dict]]:
        found = []
        for path in sorted(WORKFLOWS.glob("*.yml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
            for name, job in (doc.get("jobs") or {}).items():
                found.append((path.name, name, job))
        return found

    def test_every_job_but_the_required_checks_has_a_timeout(self) -> None:
        jobs = self.jobs()
        self.assertGreater(len(jobs), 50, "the workflow walk found too few jobs")
        missing = [f"{wf}:{name}" for wf, name, job in jobs
                   if "uses" not in job and (wf, name) not in EXEMPT
                   and "timeout-minutes" not in job]
        self.assertEqual(missing, [], "add timeout-minutes: about 3 times the job's "
                         "longest measured run")

    def test_each_timeout_is_a_positive_whole_number(self) -> None:
        for wf, name, job in self.jobs():
            if "timeout-minutes" in job:
                with self.subTest(job=f"{wf}:{name}"):
                    value = job["timeout-minutes"]
                    self.assertIsInstance(value, int)
                    self.assertGreater(value, 0)

    def test_the_exemptions_are_still_the_required_checks_and_have_no_timeout(self) -> None:
        jobs = {(wf, name): job for wf, name, job in self.jobs()}
        for key, why in EXEMPT.items():
            with self.subTest(job=key, why=why):
                self.assertIn(key, jobs)
                self.assertNotIn("timeout-minutes", jobs[key])


if __name__ == "__main__":
    unittest.main()
