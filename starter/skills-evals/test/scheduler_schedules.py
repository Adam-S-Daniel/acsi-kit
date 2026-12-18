"""The crons the fleet's workflow scheduler fires for this repo's workflows.

The scheduler (example-adopter/aws-estate, docs/scheduler.md) dispatches each
workflow named in .github/scheduler.yml or a .github/scheduler.d/*.yml file
as asd-fleet-workflow-scheduler[bot]. Those workflows carry no `on: schedule`
of their own, so a test that pins a workflow's cron reads it from here.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEDULER_BOT = "asd-fleet-workflow-scheduler[bot]"


def scheduler_entry(workflow: str) -> dict:
    """The scheduler's entry for a workflow file name, such as `x.yml`."""
    files = [ROOT / ".github" / "scheduler.yml",
             *sorted((ROOT / ".github" / "scheduler.d").glob("*.yml"))]
    for path in files:
        if not path.is_file():
            continue
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if workflow in doc:
            return doc[workflow]
    raise KeyError(f"{workflow} has no entry in the scheduler's files")


def schedule(workflow: str) -> list[dict]:
    """The workflow's crons, shaped like `on.schedule`: [{"cron": ...}]."""
    return [{"cron": s["cron"]} for s in scheduler_entry(workflow)["schedules"]]


def scheduled_on(on: dict, workflow: str) -> dict:
    """`on` as it was with the cron in the workflow file: the scheduler's
    crons under `schedule`, after checking the file holds none of its own."""
    if "schedule" in on:
        raise AssertionError(f"{workflow} keeps an on.schedule beside the scheduler's")
    return {**on, "schedule": schedule(workflow)}
