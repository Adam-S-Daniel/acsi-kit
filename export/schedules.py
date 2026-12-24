"""schedules.py: give every starter workflow its schedule back as GitHub's own cron.

The source owner's repos keep their crons in `.github/scheduler.yml` and
`.github/scheduler.d/*.yml`, for a private workflow scheduler that dispatches
each workflow as its own bot. An adopter has no such scheduler, so a workflow
exported as it is would never run by itself. `restore()` runs on every staged
tree, after the patches and before the regenerate steps:

  1. each entry becomes the workflow's `on: schedule`, with the entry's
     comments; `workflow_dispatch` and its inputs stay as they are;
  2. every expression that names the scheduler's bot tests for a `schedule`
     event instead, in the workflows and in the tests that quote them;
  3. the scheduler files are removed.

A `scheduler.d/` folder in a template (`templates/<name>/scheduler.d/x.yml`)
schedules the workflow file beside the folder, `templates/<name>/x.yml`.

An entry whose workflow the kit leaves out is dropped. A caller whose cron
waits for a pin (PENDING_CRON: bootstrap/regenerate.sh writes it) must carry
the entry's cron in that comment, and is left alone.

What a `schedule` event cannot carry is an error, never a guess: a key other
than `cron` and `inputs` (a one-off `at:`, a `timezone:`), or an input a
scheduled run would need. Settle it with an edit on the scheduler file in the
source's manifest: write the cron in UTC, or remove the entry, and record it
in DECISIONS.md. The bot's name left anywhere in the tree is an error too.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

BOT = "asd-fleet-workflow-scheduler[bot]"
PENDING_CRON = re.compile(r"^  # schedule-starts-with-the-pin: - cron: '([^']+)'$", re.M)

_ACTOR = f"github.actor == '{BOT}'"
_NOT_ACTOR = f"github.actor != '{BOT}'"
_IS, _IS_NOT = "github.event_name == 'schedule'", "github.event_name != 'schedule'"
# Longest first: each pair is (the source's expression, the same test for a
# `schedule` event alone).
EXPRESSIONS = [
    (f"({_IS} || {_ACTOR})", _IS),
    (f"({_IS_NOT} && {_NOT_ACTOR})", _IS_NOT),
    (f"{_IS} || {_ACTOR}", _IS),
    (f"{_IS_NOT} && {_NOT_ACTOR}", _IS_NOT),
    (f"{_ACTOR} && 'schedule' || github.event_name", "github.event_name"),
    (_ACTOR, _IS),
    (_NOT_ACTOR, _IS_NOT),
]


class ScheduleError(Exception):
    pass


def triggers(doc: dict) -> dict:
    """The parsed workflow's `on:` as a mapping (PyYAML reads the bare key as True)."""
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        on = [on]
    return dict.fromkeys(on) if isinstance(on, list) else dict(on or {})


def scheduler_files(root: Path) -> list[Path]:
    """The scheduler files of a tree: `.github/scheduler.yml` and every `scheduler.d/*.yml`."""
    main = root / ".github" / "scheduler.yml"
    found = [p for p in root.rglob("scheduler.d/*") if p.suffix in (".yml", ".yaml")]
    return ([main] if main.is_file() else []) + sorted(found)


def workflow_folder(root: Path, path: Path) -> Path:
    """Where the workflows a scheduler file names live."""
    if path.parent == root / ".github" or path.parent.parent == root / ".github":
        return root / ".github" / "workflows"
    return path.parent.parent


def _comments(text: str, name: str) -> list[str]:
    """The comment lines of `name`'s entry in a scheduler file, without their indent."""
    body = re.search(rf"(?m)^{re.escape(name)}:[ \t]*\n((?:[ \t]+.*\n|\n)*)", text)
    return [ln.strip() for ln in body.group(1).splitlines() if ln.strip().startswith("#")] if body else []


def _crons(where: str, entry) -> list[str]:
    if not isinstance(entry, dict) or set(entry) - {"schedules", "inputs"} or not entry.get("schedules"):
        raise ScheduleError(f"{where}: an entry needs `schedules` and may have `inputs`, nothing else")
    for slot in entry["schedules"]:
        extra = sorted(set(slot) - {"cron", "inputs"})
        if extra or not isinstance(slot.get("cron"), str) or len(slot["cron"].split()) != 5:
            raise ScheduleError(f"{where}: {slot} is not a five-field UTC cron, so GitHub's `on: schedule` cannot "
                                "run it as it is; rewrite or remove the entry with an edit in the manifest")
    return [slot["cron"] for slot in entry["schedules"]]


def _check_inputs(where: str, entry: dict, on: dict, text: str) -> None:
    """A `schedule` event has no inputs, so each reads as empty. That matches
    the scheduler's dispatch only for an input it left empty or false."""
    declared = (on.get("workflow_dispatch") or {}).get("inputs") or {}
    for slot in entry["schedules"]:
        sent = {name: (spec or {}).get("default") for name, spec in declared.items()}
        sent.update(entry.get("inputs") or {})
        sent.update(slot.get("inputs") or {})
        for name, value in sent.items():
            if value in (None, "", False, "false"):
                continue
            if value == slot["cron"] and f"github.event.schedule || inputs.{name}" in text:
                continue
            raise ScheduleError(f"{where}: a scheduled run gets the input {name}={value!r}, which a `schedule` "
                                "event cannot carry; make the workflow read it another way with an edit")


def add_schedule(text: str, crons: list[str], comments: list[str], where: str) -> str:
    """`text` with `on: schedule` holding `crons`, and nothing else changed."""
    before = yaml.safe_load(text)
    block = "".join([f"{ln}\n" for ln in ["  schedule:", *(f"    {c}" for c in comments),
                                          *(f'    - cron: "{c}"' for c in crons)]])
    new, n = re.subn(r"(?m)^(on:[ \t]*\n)", lambda m: m.group(1) + block, text)
    if n == 1:
        after = yaml.safe_load(new)
        want = {**triggers(before), "schedule": [{"cron": c} for c in crons]}
        if triggers(after) == want and {k: v for k, v in after.items() if k not in ("on", True)} \
                == {k: v for k, v in before.items() if k not in ("on", True)}:
            return new
    raise ScheduleError(f"{where}: could not write `on: schedule` into the workflow")


def restore(root: Path) -> dict:
    """Apply the three steps to the tree at `root`; {workflow path: its crons}."""
    done: dict = {}
    files = scheduler_files(root)
    for path in files:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        for name, entry in (yaml.safe_load(text) or {}).items():
            workflow = workflow_folder(root, path) / name
            if not workflow.is_file():
                continue
            wrel, where = workflow.relative_to(root).as_posix(), f"{rel}: {name}"
            crons = _crons(where, entry)
            body = workflow.read_text(encoding="utf-8")
            on = triggers(yaml.safe_load(body))
            if wrel in done or "schedule" in on:
                raise ScheduleError(f"{where}: the workflow already has a schedule")
            pending = PENDING_CRON.findall(body)
            if pending and pending != crons:
                raise ScheduleError(f"{where}: the cron waiting for a pin is {pending}, and the entry says {crons}")
            _check_inputs(where, entry, on, body)
            if not pending:
                workflow.write_text(add_schedule(body, crons, _comments(text, name), where), encoding="utf-8")
            done[wrel] = crons
    for path in files:
        path.unlink()
        if path.parent.name == "scheduler.d" and not any(path.parent.iterdir()):
            path.parent.rmdir()
    _rename_actor(root)
    return done


def _rename_actor(root: Path) -> None:
    left = []
    needle = BOT.removesuffix("[bot]").encode()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()):
        data = path.read_bytes()
        if needle not in data:
            continue
        text = data.decode("utf-8")
        for old, new in EXPRESSIONS:
            text = text.replace(old, new)
        path.write_bytes(text.encode("utf-8"))
        left += [f"{path.relative_to(root).as_posix()}:{n}" for n, line in enumerate(text.splitlines(), 1)
                 if needle.decode() in line]
    if left:
        raise ScheduleError(f"{BOT}, the source owner's scheduler, is still named at {', '.join(left)}; "
                            "an edit has to say what holds for an adopter")
