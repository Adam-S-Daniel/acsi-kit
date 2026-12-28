"""Every job sets timeout-minutes, except one that reports a required check.

About 3 times each job's measured max, so a hung run stops long before
GitHub's 360-minute default. Required checks carry none (the owner's rule,
2026-12-14): a job a timeout stops reports `cancelled`, and a cancelled
required check blocks the merge until someone re-runs it. A job that calls a
reusable workflow (`uses:`) cannot take one; its called workflow's jobs
carry their own. The YAML is parsed, never scanned as text.

Run: python3 -m pytest export/tests/test_workflow_timeouts.py -q
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).resolve().parents[2] / ".github" / "workflows").glob("*.yml"))
JOBS = [(wf.name, name, job) for wf in WORKFLOWS
        for name, job in (yaml.safe_load(wf.read_text(encoding="utf-8")).get("jobs") or {}).items()]

# The checks main's ruleset requires; each is reported by the job of that name.
REQUIRED = {"test", "agent-checks", "starter-suites"}


def test_there_are_jobs_to_check():
    assert len(JOBS) >= 8
    assert REQUIRED <= {job.get("name", name) for _, name, job in JOBS}


@pytest.mark.parametrize("wf,name,job", JOBS, ids=[f"{w}:{n}" for w, n, _ in JOBS])
def test_a_job_sets_a_timeout_unless_it_reports_a_required_check(wf, name, job):
    if "uses" in job:
        assert "timeout-minutes" not in job   # GitHub rejects it on a reusable-workflow call
        return
    if job.get("name", name) in REQUIRED:
        assert "timeout-minutes" not in job, f"{wf} job {name}: a required check carries no timeout"
        return
    t = job.get("timeout-minutes")
    assert isinstance(t, int) and 5 <= t < 360, f"{wf} job {name}: timeout-minutes is {t!r}"
