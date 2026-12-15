"""Every job in this repo's workflows sets timeout-minutes.

The owner's rule (2026-12-14): about 3 times each job's measured max, on
ordinary jobs and on required-check and gate jobs alike, so a hung run
stops long before GitHub's 360-minute default. A job that calls a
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


def test_there_are_jobs_to_check():
    assert len(JOBS) >= 8


@pytest.mark.parametrize("wf,name,job", JOBS, ids=[f"{w}:{n}" for w, n, _ in JOBS])
def test_every_job_sets_a_timeout_below_the_default(wf, name, job):
    if "uses" in job:
        assert "timeout-minutes" not in job   # GitHub rejects it on a reusable-workflow call
        return
    t = job.get("timeout-minutes")
    assert isinstance(t, int) and 5 <= t < 360, f"{wf} job {name}: timeout-minutes is {t!r}"
