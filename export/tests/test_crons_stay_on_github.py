"""The kit's scheduled workflows keep GitHub's own cron (MAINTAINING.md).

The kit is public and adopters clone it, so no workflow may depend on the
owner's private workflow scheduler: a clone has nothing to dispatch it. #201
moved the crons there and was reverted.

Run: python3 -m pytest KIT/export/tests -q
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

KIT = Path(__file__).resolve().parents[2]
WORKFLOWS = KIT / ".github" / "workflows"
# The workflows that run on a schedule. Add one here when a workflow gains a cron.
SCHEDULED = ("dependabot-auto-merge.yml", "resync.yml", "scheduled-run-health.yml")


@pytest.mark.parametrize("rel", [".github/scheduler.yml", ".github/scheduler.d"])
def test_no_scheduler_files(rel):
    assert not (KIT / rel).exists(), (
        f"{rel} hands this repo's crons to the owner's private workflow scheduler; "
        "keep them in each workflow's `on: schedule` (MAINTAINING.md)")


@pytest.mark.parametrize("name", SCHEDULED)
def test_scheduled_workflow_keeps_its_cron(name):
    doc = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    on = doc.get("on", doc.get(True))  # PyYAML reads a bare `on` key as True
    crons = [s.get("cron") for s in (on or {}).get("schedule") or []]
    assert crons and all(crons), f"{name} lost its `on: schedule` cron (MAINTAINING.md)"
