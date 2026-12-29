"""The starters run on GitHub's own cron (export/schedules.py, MAINTAINING.md).

The sources keep their crons in scheduler files for the source owner's private
workflow scheduler, which an adopter does not have. The table below is what
each starter must carry; with KIT_EXPORT_SOURCES set (the re-sync and the fix
routine set it), it is also compared with the sources' files at the pins.

Run: python3 -m pytest KIT/export/tests -q
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest
import yaml

KIT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("schedules", KIT / "export" / "schedules.py")
schedules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(schedules)

SWEEP = {"dependabot-auto-merge.yml": ["47 6 * * 2"]}
HEALTH = {"scheduled-run-health.yml": ["47 8 * * *"]}
# kit tree -> {workflow: its crons}. A re-pin that moves a source's cron
# changes the row with it. The health callers carry theirs in the comment that
# bootstrap/regenerate.sh run-health-sha turns into the schedule.
CRONS = {
    "agent-guidance": {
        **SWEEP, **HEALTH,
        "actions-minutes.yml": ["17 5 * * *"],
        "article-watch.yml": ["41 * * * *"],
        "dependabot-config-health.yml": ["29 7 * * *"],
        "dependabot-sweep-fire.yml": ["17 6 * * *"],
        "drift-report.yml": ["0 6 * * *"],
        "fleet-worker-fire.yml": ["20 0 * * 2", "20 0 * * 0,1,3-6", "20 12 * * *", "20 6,18 * * *",
                                  "20 3,9,15,21 * * *"],
        "health-escalation.yml": ["41 14 * * *"],
        "impact-report.yml": ["53 6 * * *"],
        "skills-lock-bump.yml": ["41 1,7,13,19 * * *"],
    },
    "agent-skills": {
        **SWEEP, **HEALTH,
        "ci.yml": ["17 6 * * *"],
        "skill-freshness.yml": ["41 7 * * *"],
    },
    "agent-skills-private": {},
    "repo-settings": {**SWEEP, **HEALTH, "repo-settings.yml": ["0 7 * * 1"]},
    "skills-evals": {
        **SWEEP, **HEALTH,
        "credit-lane.yml": ["41 */3 * * *"],
        "draft-fixtures-follow.yml": ["7,37 * * * *"],
        "eval-scope.yml": ["41 5 * * *"],
        "explorer-data.yml": ["41 9 * * *"],
        "guidance-merge-window.yml": ["7 17 * * 1", "27 17 * * 1"],
        "propagation.yml": ["41 5 * * *"],
        "roster-refresh.yml": ["0 7 * * *"],
        "routine-draft-skill.yml": ["30 6 * * *"],
        "routine-eval-watchdog.yml": ["11 */6 * * *"],
        "routine-eval-weekly.yml": ["0 7 * * 2"],
        "routine-fixture-supply.yml": ["17 13 * * *"],
        "rules-consistency.yml": ["23 9 * * *"],
        "site-freshness.yml": ["23 */6 * * *"],
        "skill-coverage.yml": ["19 8 * * *", "19 17 * * 1"],
        "target-arrivals.yml": ["23 10 * * *"],
    },
    "wsl-automation": {**SWEEP, **HEALTH},
}
TREES = sorted(p.name for p in (KIT / "starter").iterdir() if p.is_dir())


def shipped(tree: str) -> dict:
    found = {}
    for path in sorted((KIT / "starter" / tree / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        slots = schedules.triggers(yaml.safe_load(text)).get("schedule") or []
        crons = [s["cron"] for s in slots] or schedules.PENDING_CRON.findall(text)
        if crons:
            found[path.name] = crons
    return found


# ---------------------------------------------------------------- the starters

@pytest.mark.parametrize("tree", TREES)
def test_each_starter_carries_its_crons(tree):
    assert shipped(tree) == CRONS[tree]


@pytest.mark.parametrize("folder", ["starter", "library"])
def test_nothing_shipped_depends_on_the_owners_scheduler(folder):
    files = [p for p in (KIT / folder).rglob("*") if p.is_file() and "node_modules" not in p.parts]
    assert files
    assert [p for p in files if p.name == "scheduler.yml" or p.parent.name == "scheduler.d"] == []
    needle = schedules.BOT.removesuffix("[bot]").encode()
    assert [str(p.relative_to(KIT)) for p in files if needle in p.read_bytes()] == []


@pytest.mark.parametrize("tree", TREES)
def test_the_shipped_workflow_rules_allow_a_cron(tree):
    text = (KIT / "starter" / tree / ".githooks" / "workflow-rules.js").read_text(encoding="utf-8")
    assert "KEEPS_GITHUB_CRON" not in text and "scheduler.yml" not in text


@pytest.mark.skipif(not os.environ.get("KIT_EXPORT_SOURCES"), reason="KIT_EXPORT_SOURCES names no sources")
@pytest.mark.parametrize("manifest", sorted((KIT / "export" / "manifests").glob("*.yml")), ids=lambda p: p.stem)
def test_every_source_entry_that_ships_is_in_the_starter(manifest):
    spec = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    if "source_sha" not in spec:
        pytest.skip("not a source's manifest")
    repo = Path(os.environ["KIT_EXPORT_SOURCES"]) / spec["source"]
    if not repo.is_dir():
        pytest.skip(f"no checkout of {manifest.stem}")

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout

    entries = {}
    for path in git("ls-tree", "-r", "--name-only", spec["source_sha"], ".github").split():
        if path == ".github/scheduler.yml" or path.startswith(".github/scheduler.d/"):
            for name, entry in (yaml.safe_load(git("show", f"{spec['source_sha']}:{path}")) or {}).items():
                entries[name] = [s["cron"] for s in entry["schedules"]]
    tree = KIT / "starter" / spec["kit_name"]
    kept = {n: c for n, c in entries.items() if (tree / ".github" / "workflows" / n).is_file()}
    assert kept.items() <= shipped(spec["kit_name"]).items()


# ---------------------------------------------------------------- restore()

WORKFLOW = """\
name: W
on:
  workflow_dispatch:
    inputs:
      dry_run:
        type: boolean
        default: false
jobs:
  a:
    if: (github.event_name == 'schedule' || github.actor == 'BOT')
  b:
    if: (github.event_name != 'schedule' && github.actor != 'BOT')
  c:
    if: github.actor == 'BOT' && inputs.dry_run == false
""".replace("BOT", schedules.BOT)
ENTRY = "w.yml:\n  # Why this slot.\n  schedules:\n    - cron: \"17 6 * * *\"\n    - cron: \"5 0 * * 2\"\n"


def tree(root: Path, entry: str = ENTRY, workflow: str = WORKFLOW) -> Path:
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "w.yml").write_text(workflow, encoding="utf-8")
    (root / ".github" / "scheduler.yml").write_text(entry, encoding="utf-8")
    return root / ".github" / "workflows" / "w.yml"


def test_restore_writes_the_crons_and_the_conditions(tmp_path):
    path = tree(tmp_path)
    assert schedules.restore(tmp_path) == {".github/workflows/w.yml": ["17 6 * * *", "5 0 * * 2"]}
    text = path.read_text(encoding="utf-8")
    assert text.startswith("name: W\non:\n  schedule:\n    # Why this slot.\n"
                           "    - cron: \"17 6 * * *\"\n    - cron: \"5 0 * * 2\"\n  workflow_dispatch:\n    inputs:\n")
    jobs = yaml.safe_load(text)["jobs"]
    assert [jobs[j]["if"] for j in "abc"] == ["github.event_name == 'schedule'", "github.event_name != 'schedule'",
                                              "github.event_name == 'schedule' && inputs.dry_run == false"]
    assert schedules.scheduler_files(tmp_path) == []


def test_restore_reads_scheduler_d_in_the_repo_and_in_a_template(tmp_path):
    path = tree(tmp_path)
    (tmp_path / ".github" / "scheduler.yml").unlink()
    template = tmp_path / "templates" / "sweep"
    for folder in (tmp_path / ".github", template):
        (folder / "scheduler.d").mkdir(parents=True)
        (folder / "scheduler.d" / "w.yml").write_text(ENTRY, encoding="utf-8")
    (template / "w.yml").write_text(WORKFLOW, encoding="utf-8")
    assert sorted(schedules.restore(tmp_path)) == [".github/workflows/w.yml", "templates/sweep/w.yml"]
    assert (template / "w.yml").read_text(encoding="utf-8") == path.read_text(encoding="utf-8")
    assert list(tmp_path.rglob("scheduler.d")) == []


def test_an_entry_whose_workflow_the_kit_leaves_out_is_dropped(tmp_path):
    tree(tmp_path, entry=ENTRY.replace("w.yml", "gone.yml"))
    assert schedules.restore(tmp_path) == {} and schedules.scheduler_files(tmp_path) == []


def test_a_cron_that_waits_for_its_pin_stays_a_comment(tmp_path):
    entry = 'w.yml:\n  schedules:\n    - cron: "47 8 * * *"\n'
    waiting = WORKFLOW.replace("on:\n", "on:\n  # schedule-starts-with-the-pin: - cron: '47 8 * * *'\n")
    path = tree(tmp_path / "same", entry, waiting)
    assert schedules.restore(tmp_path / "same") == {".github/workflows/w.yml": ["47 8 * * *"]}
    assert "schedule" not in schedules.triggers(yaml.safe_load(path.read_text(encoding="utf-8")))
    tree(tmp_path / "other", entry.replace("47 8", "48 8"), waiting)
    with pytest.raises(schedules.ScheduleError, match="waiting for a pin"):
        schedules.restore(tmp_path / "other")


@pytest.mark.parametrize("entry, message", [
    ("w.yml:\n  schedules:\n    - at: \"2026-12-24T09:00\"\n", "not a five-field UTC cron"),
    ("w.yml:\n  schedules:\n    - cron: \"0 9 * * 1\"\n      timezone: America/Chicago\n", "not a five-field UTC cron"),
    ("w.yml:\n  timezone: America/Chicago\n  schedules:\n    - cron: \"0 9 * * 1\"\n", "nothing else"),
    ("w.yml:\n  schedules:\n    - cron: \"0 9 * * 1\"\n      inputs:\n        dry_run: \"true\"\n", "cannot carry"),
])
def test_what_github_cannot_run_as_it_is_stops_the_export(tmp_path, entry, message):
    tree(tmp_path, entry)
    with pytest.raises(schedules.ScheduleError, match=message):
        schedules.restore(tmp_path)


def test_a_second_schedule_and_the_bots_name_stop_the_export(tmp_path):
    tree(tmp_path / "twice", workflow=WORKFLOW.replace("on:\n", "on:\n  schedule:\n    - cron: \"1 1 * * *\"\n"))
    with pytest.raises(schedules.ScheduleError, match="already has a schedule"):
        schedules.restore(tmp_path / "twice")
    tree(tmp_path / "named")
    (tmp_path / "named" / "notes.md").write_text(f"Runs come from {schedules.BOT}.\n", encoding="utf-8")
    with pytest.raises(schedules.ScheduleError, match=r"notes\.md:1"):
        schedules.restore(tmp_path / "named")
