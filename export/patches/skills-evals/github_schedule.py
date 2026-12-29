"""Re-pin round 42: the source's docs and comments say a workflow scheduler
starts each run. export/schedules.py puts every cron back into its workflow,
so the kit's text says GitHub's own `on: schedule`. Each old text must occur
the stated number of times; `scheduler cron` rows in docs/workflows.md are
replaced wherever they are, and at least one must exist.
"""

from __future__ import annotations

from pathlib import Path

ONCE = {
    "docs/workflows.md": [
        ("""A `scheduler cron` is an entry in [`.github/scheduler.yml`](../.github/scheduler.yml)
or `.github/scheduler.d/*.yml`. No workflow here has `on: schedule`: the fleet's
workflow scheduler dispatches each entry on time, as
`asd-fleet-workflow-scheduler[bot]`.""",
         """A `schedule` row is the workflow's own `on: schedule` cron, in UTC. GitHub may
start it late or skip it, so a workflow that must not wait a week for a missed
run also has a `workflow_run` backstop, as `guidance-merge-window.yml` does."""),
    ],
    ".github/workflows/guidance-merge-window.yml": [
        ("""The two cron entries in
#   .github/scheduler.yml are
""", """The two cron entries below are
"""),
    ],
    ".github/workflows/site-freshness.yml": [
        ("the 6-hourly scheduler run is the backstop.", "the 6-hourly cron is the backstop."),
    ],
    ".github/workflows/draft-fixtures-follow.yml": [
        ("""  # After every ingest too, so a follow-up need not wait for the
  # scheduler's next slot.
""", """  # After every ingest too, so a follow-up need not wait for the
  # next scheduled run.
"""),
    ],
}


def apply(root: Path, ctx) -> None:
    for rel, edits in ONCE.items():
        path = root / rel
        text = path.read_text(encoding="utf-8")
        for old, new in edits:
            if text.count(old) != 1:
                raise RuntimeError(f"{rel}: expected one occurrence of {old[:70]!r}, found {text.count(old)}")
            text = text.replace(old, new)
        if rel == "docs/workflows.md":
            if "scheduler cron" not in text:
                raise RuntimeError(f"{rel}: expected `scheduler cron` rows, found none")
            text = text.replace("scheduler cron", "schedule")
        path.write_text(text, encoding="utf-8")
