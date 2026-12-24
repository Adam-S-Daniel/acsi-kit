"""The crons this repo's workflows run on, read from each workflow's file."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def schedule(workflow: str) -> list[dict]:
    """The workflow's `on.schedule`, by file name: [{"cron": ...}]."""
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    return doc.get("on", doc.get(True))["schedule"]


def scheduled_on(on: dict, workflow: str) -> dict:
    """`on`, after checking that it holds the schedule in the workflow's file."""
    if on.get("schedule") != schedule(workflow):
        raise AssertionError(f"{workflow}: `on` does not hold the file's schedule")
    return on
