#!/usr/bin/env python3
"""Scheduled-task run watch: tell the coordinator when a task's run failed or died, started near
its compact point, or has not completed for far longer than its cadence, and when a task is not
being watched at all (dashboard/README.md "Refresh", step 5a).

Why: the Fleet worker's session fired 2026-12-20 00:22 UTC died 210 s in ("Autocompact is
thrashing": it started above its compact point). The task record showed the run as failed
(status FAILED, failure_reason RUN_ERRORED), nothing read that record, and the fire workflow stayed
green. The fire workflow has no token that can read sessions (the owner declined one), so the check
runs here, where the refresh session already reads tasks and sessions.

Which tasks: the registry is $DASHBOARD_HOME/config/routines.json, the dashboard's own list of
routines (every row that is not `retired` and whose `source.kind` is `trigger`). This helper reads
it itself and compares it with the input both ways, because the first real run (2026-12-20) watched
only the eleven tasks that had a row: three live tasks had none, and nothing said so.
  * a row with no record in the input            -> `unwatched-task`
  * an enabled task with a record and no row     -> `unregistered-task` (its runs are still checked)
A one-off check-in (`run_once_at` set, or `created_kind` ending in `reminder`) is not a task to
watch and is skipped when it has no row.

Reads $DASHBOARD_HOME/inputs/run_watch.json, written by the refresh session from the task records
step 5 read and each last run's session (README step 5a):
  {"checked_at": "<UTC>", "tasks": [{
     "trigger_id", "name", "enabled",
     "cron_expression": "<as read>" ("" for a task fired on demand),
     "run_once_at", "created_kind"                (optional; only to tell a one-off from a task),
     "last_run": {"status", "status_bucket", "failure_reason", "fired_at", "finished_at",
                  "session_id"} or null,
     "recent_runs": [{"status", "fired_at", "finished_at"}, ...]   (optional),
     "start_context_tokens": int or null,   (first request: input + cache read + cache write)
     "autocompact_state": {...} or null,    (the session record's object, copied whole)
     "context_note": "<what the tool answered when a reading is null>"   (optional)}]}
`compact_point_tokens` and `auto_compact_window` are still read when a record gives them.
A task record shows only its last run, so each task's earlier runs also come from the run console's
input, $DASHBOARD_HOME/inputs/run_stream.json `routine_runs` (README step 6 of earlier refreshes),
when that file is there. `checked_at` is the only clock.

A run somebody stopped on purpose reads as failed or abandoned, and stays the task's last run until
the task runs again. $DASHBOARD_HOME/config/cancelled_runs.json (private, optional; README step 5a)
records such a run: [{"trigger_id", "session_id", "fired_at", "reason", "link"}]. An entry leaves
out `run-failed` for that one run of that one task and nothing else: `fired_at` is part of the match
because a task may reuse one session for every run. No status is excused by itself, since a run
nobody cancelled can end `ABANDONED` too. An entry that lacks any of the five (a session id that is
only its prefix, a time that does not parse and a link that is not https with something after it
count as lacking) is ignored and reported (`bad-cancelled-run`), as is a file that does not parse.

Cadence, in this order: the row's `expect_every_hours`; else the longest wait between two fires of
the task's cron (the record's `cron_expression`, else the row's `source.cron`); else none. A task
with an empty cron and no `expect_every_hours` is fired on demand and has nothing to be late
against, so it gets no `no-recent-completion` check: that is how a task whose fires are held on
purpose (the Loop worker's pace hold) is exempt, by its row and its record, never by its name. Its
failed runs and its context are checked like any task's. A record's own `expect_every_hours` is
not read.

A registry or an input file that is missing or does not parse is one more finding
(`unreadable-registry`, `unreadable-input`), never a `STOP:`: this check must not hold up the
refresh, which the loop's spend guard depends on. With an unreadable registry the records are still
checked for failed runs and context. Field names are as observed on 2026-12-20, not documented, so
a task record that does not parse is a finding of its own, never a pass; so is a reading a check
needs (`unknown-context`, `unknown-cadence`: one line per kind, naming the tasks).

Default mode prints `RUN-WATCH: <n>`, the number of lines to send, and, when n > 0, writes the
coordinator's message to $REFRESH_WORK/run_watch.txt (default /tmp/dashboard-refresh); with 0 it
removes a stale copy. It does not change the state file. `--mark` records the findings of the
current message in $DASHBOARD_HOME/watch/run_watch_sent.json ({key: checked_at}) and prints
`marked <n>`; run it only after the message was sent. A finding recorded less than REPEAT_DAYS
before `checked_at` is not sent again; each task's standing finding has its own key, so a task that
newly joins a line is sent at once.

Usage: DASHBOARD_HOME=<private dashboard folder> python3 -I dashboard/refresh/run_watch.py [--mark]
"""
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Owner's ask, 2026-12-19: raise when a run's starting context is within 15% of its compact point.
CONTEXT_MARGIN = 0.15
# Claude Code compacts at 0.8 x (auto-compact window - 20,000) tokens. The compact point comes from
# the run itself: `compact_point_tokens`, else the session's `autocompact_state` (`threshold`, else
# 0.8 x `effective_window`, which is the window less the reserve), else `auto_compact_window`
# through this formula. No date or default guesses a window: an environment picks up a window
# setting only when its setup snapshot refreshes.
COMPACT_FRACTION = 0.8
COMPACT_RESERVE = 20_000
# Same rule as dashboard/build.py's "Late": no completed run for twice the task's cadence.
STALE_FACTOR = 2
# While a run is in flight, the earlier completed run on record excuses an old completion only if it
# fired this recently: the refresh samples once a day, so two days is yesterday's sample with room
# for a late refresh. An older one says nothing about the runs since.
SAMPLE_MAX_AGE = timedelta(hours=48)
# A cron's cadence is its longest wait between two fires in this many days from `checked_at`.
CRON_DAYS = 366
# A run shorter than this share of the task's own shortest earlier completed run, with at least
# MIN_SAMPLES earlier completed runs, is a new low by a clear margin and is reported once: a heuristic
# for a run that ends early with no error status. A task that stops at a start check (nothing due, a
# held fire, no new release) has quick exits in its history, so one more is not a finding, and a
# reported low joins that history, so the same task cannot report at every quick exit.
# Basis, 2026-12-21, from the completed runs in the refresh's input for 2026-12-15 to 2026-12-21
# (the three tasks with five or more, 20 runs): nine healthy runs set a new low, between 0.56 and
# 0.95 of the shortest run before them, and one run was a real change (87 s against 468 s, 0.19).
# 0.5 sits between. The rule before this one, half the median, reported two healthy quick exits on
# its first day (issue 1442).
SHORT_RUN_FRACTION = 0.5
MIN_SAMPLES = 5
# Send a finding again only after this long, if it is still there.
REPEAT_DAYS = 7
MAX_LINES = 15
NAME_MAX = 60
NOTE_MAX = 80
NAMES_MAX = 600
REGISTRY = "config/routines.json"
CANCELLED = "config/cancelled_runs.json"

OK_STATUS = "ROUTINE_RUN_STATUS_SUCCEEDED"
LIVE_STATUSES = {"ROUTINE_RUN_STATUS_RUNNING", "ROUTINE_RUN_STATUS_PENDING"}
FAILURE_OK = {None, "", "ROUTINE_RUN_FAILURE_REASON_UNSPECIFIED"}

# Every kind of finding this helper can send, and every key of a task record it reads. README step
# 5a names each one; test_issue_run_watch.py fails when the two lists and that text drift apart.
KINDS = ("unreadable-registry", "unreadable-input", "unwatched-task", "unregistered-task", "run-failed",
         "run-short", "context-over", "context-near", "no-recent-completion", "unreadable-record",
         "unknown-context", "unknown-cadence", "bad-cancelled-run")
RECORD_FIELDS = ("trigger_id", "name", "enabled", "cron_expression", "run_once_at", "created_kind", "last_run",
                 "recent_runs", "start_context_tokens", "autocompact_state", "context_note",
                 "compact_point_tokens", "auto_compact_window")

NO_START = "the last run's starting context size was not read, so the compact-point check did not run"
NO_POINT = ("the last run's compact point was not read, so the compact-point check did not run; "
            "compare the start size with the task's window by hand")
NO_CADENCE = ("no expect_every_hours in the registry and no cron that could be read, so the "
              "no-completed-run check did not run")
UNWATCHED = (f"registered in {REGISTRY} but the input has no record, so no run was checked; "
             "write one as README step 5a says")
UNREGISTERED = (f"has a record but no row in {REGISTRY} (or a retired one); its runs were checked, "
                "but it is on no list, so add or un-retire its row")
UNREADABLE = "task record could not be read, so it was not checked"
BAD_ROW = f"row of {REGISTRY} could not be read, so its task was not matched or has no expect_every_hours"
BAD_CANCELLED = (f"ignored in {CANCELLED}, so it hides no failed run; an entry needs trigger_id, session_id, "
                 "fired_at, reason and an https link")

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")


class BadRecord(ValueError):
    """A task record, a registry row or a cron line that does not have the shape this check reads."""


@dataclass(frozen=True)
class Row:
    """One scheduled task the registry lists: a row that is not retired and whose source is a trigger."""
    trigger_id: str
    name: str
    expect: float | None  # expect_every_hours
    cron: str | None  # source.cron: "" for a task fired on demand, None when the row has no such key


def clean(text: object, limit: int = NAME_MAX) -> str:
    return " ".join(str(text).split())[:limit]


def bare_session(session_id: str) -> str:
    """A session id without its prefix: a task record says `cse_`, the session's page `session_`."""
    return session_id.strip().removeprefix("cse_").removeprefix("session_")


def parse_time(text: object) -> datetime:
    if not isinstance(text, str):
        raise BadRecord(f"time is not a string: {type(text).__name__}")
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError as e:
        raise BadRecord("time does not parse") from e


def compact_point(window: int) -> float:
    return COMPACT_FRACTION * (window - COMPACT_RESERVE)


def count_field(task: dict, name: str) -> int | None:
    value = task.get(name)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise BadRecord(f"{name} is not a positive integer")
    return value


def loose_count(state: dict, name: str) -> int | None:
    """A positive integer out of an object copied as read; anything else there is no reading."""
    value = state.get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def point_for(task: dict) -> tuple[float | None, str]:
    """(the run's compact point, or None; what the record showed in its place)."""
    threshold = count_field(task, "compact_point_tokens")
    window = count_field(task, "auto_compact_window")
    if threshold is not None:
        return float(threshold), ""
    state = task.get("autocompact_state")
    if state is not None and not isinstance(state, dict):
        raise BadRecord("autocompact_state is not an object")
    if state is not None:
        if loose_count(state, "threshold") is not None:
            return float(state["threshold"]), ""
        if loose_count(state, "effective_window") is not None:
            return COMPACT_FRACTION * state["effective_window"], ""
    if window is not None:
        if window <= COMPACT_RESERVE:
            raise BadRecord("auto_compact_window is not a usable window")
        return compact_point(window), ""
    if state is not None:
        keys = clean(", ".join(sorted(str(k) for k in state)) or "none", NOTE_MAX)
        return None, f"its autocompact_state has no threshold or effective_window; its keys: {keys}"
    return None, "no autocompact_state"


def cron_field(text: str, low: int, high: int, names: tuple[str, ...] = ()) -> set[int]:
    def number(word: str) -> int:
        if word.lower() in names:
            return names.index(word.lower()) + low
        if not word.isdigit():
            raise BadRecord("cron field is not a number")
        return int(word)

    out: set[int] = set()
    for part in text.split(","):
        span, _, step = part.partition("/")
        if step and (not step.isdigit() or int(step) < 1):
            raise BadRecord("cron step is not a positive number")
        if span in ("*", "?"):
            first, last = low, high
        elif "-" in span:
            first, last = (number(w) for w in span.split("-", 1))
        else:
            first = number(span)
            last = high if step else first
        if not low <= first <= last <= high:
            raise BadRecord("cron field is out of range")
        out.update(range(first, last + 1, int(step) if step else 1))
    return out


def cron_gap_hours(cron: str, start: datetime) -> float | None:
    """The longest wait in hours between two fires of a five-field cron line in the CRON_DAYS days from
    `start`, or None when it fires fewer than twice. A leading `CRON_TZ=<zone>` or `TZ=<zone>` is
    dropped: a time zone moves every fire alike. Raises BadRecord for a line that does not parse."""
    parts = cron.split()
    if parts and "=" in parts[0]:
        parts = parts[1:]
    if len(parts) != 5:
        raise BadRecord("cron is not five fields")
    minutes = cron_field(parts[0], 0, 59)
    hours = cron_field(parts[1], 0, 23)
    days = cron_field(parts[2], 1, 31)
    months = cron_field(parts[3], 1, 12, MONTHS)
    weekdays = {d % 7 for d in cron_field(parts[4], 0, 7, WEEKDAYS)}
    either = parts[2] not in ("*", "?") and parts[4] not in ("*", "?")  # cron's rule: day OR weekday
    times = sorted(h * 60 + m for h in hours for m in minutes)
    longest = max((b - a for a, b in zip(times, times[1:])), default=0)
    last = None
    for n in range(CRON_DAYS):
        day = (start + timedelta(days=n)).date()
        on_day, on_weekday = day.day in days, day.isoweekday() % 7 in weekdays
        if day.month not in months or not ((on_day or on_weekday) if either else (on_day and on_weekday)):
            continue
        if last is not None:
            longest = max(longest, n * 1440 + times[0] - last)
        last = n * 1440 + times[-1]
    return longest / 60 if longest and last is not None else None


def cadence(task: dict, row: Row | None, checked: datetime) -> tuple[float | None, str, bool]:
    """(hours between runs or None, where that came from, whether a cadence that should exist is unknown)."""
    if row is not None and row.expect is not None:
        return row.expect, "expect_every_hours", False
    cron = task.get("cron_expression")
    if not isinstance(cron, str):
        cron = row.cron if row is not None else None
    if cron is None:
        return None, "", True  # nothing says whether the task has a schedule
    if not cron.strip():
        return None, "", False  # fired on demand: no schedule to be late against
    try:
        hours = cron_gap_hours(cron, checked)
    except BadRecord:
        return None, "", True
    return hours, "its cron", hours is None


def one_off(task: dict) -> bool:
    """A check-in that runs once: the account lists dozens, and none is a task to watch."""
    return bool(task.get("run_once_at")) or str(task.get("created_kind") or "").lower().endswith("reminder")


def finding(tid: str, name: str, kind: str, detail: str, key_part: str, group: bool = False) -> dict:
    """`group`: findings that share a kind and a detail are sent as one line naming each task."""
    return {"kind": kind, "name": name, "detail": detail, "key": f"{tid}|{kind}|{key_part}", "group": group}


def durations(runs: list[dict]) -> list[float]:
    out = []
    for r in runs:
        try:
            if r.get("status") != OK_STATUS or not r.get("finished_at"):
                continue
            out.append((parse_time(r["finished_at"]) - parse_time(r["fired_at"])).total_seconds())
        except (BadRecord, KeyError, AttributeError):
            continue
    return out


def in_flight_after_a_good_sample(run: object, recent: list[dict], checked: datetime, limit: timedelta) -> bool:
    """True when `run` is live within `limit` and the newest earlier run on record completed and
    fired within SAMPLE_MAX_AGE of `checked`. The history holds one reading of a last run per
    refresh, not every run, so while today's run is in flight
    its newest completion can be a day old although the runs between them may have finished."""
    if not isinstance(run, dict) or run["status"] not in LIVE_STATUSES:
        return False
    fired = parse_time(run["fired_at"])
    if checked - fired > limit:
        return False
    earlier = []
    for r in recent:
        try:
            at = parse_time(r.get("fired_at"))
        except BadRecord:
            continue
        if at < fired:
            earlier.append((at, r))
    if not earlier:
        return False
    at, previous = max(earlier, key=lambda pair: pair[0])
    if checked - at > SAMPLE_MAX_AGE:
        return False
    return previous.get("status") == OK_STATUS and bool(previous.get("finished_at"))


def check_task(task: object, checked: datetime, history: dict[str, list[dict]] | None = None,
               row: Row | None = None, registry_read: bool = True,
               cancelled: frozenset[tuple[str, str, datetime]] = frozenset()) -> list[dict]:
    """The findings for one task record. Raises BadRecord."""
    if not isinstance(task, dict):
        raise BadRecord("task entry is not an object")
    if not task.get("trigger_id"):
        raise BadRecord("task entry has no trigger_id")
    if not isinstance(task.get("enabled"), bool):
        raise BadRecord("enabled is not a boolean")
    if not task["enabled"]:
        return []  # the dashboard shows it Paused; nothing runs to watch
    tid = str(task["trigger_id"])
    name = row.name if row is not None else clean(task.get("name") or tid)
    found: list[dict] = []
    run = task.get("last_run")
    recent = task.get("recent_runs") or []
    if not isinstance(recent, list) or not all(isinstance(r, dict) for r in recent):
        raise BadRecord("recent_runs is not a list of objects")
    seen = {r.get("fired_at") for r in recent}
    recent = [*recent, *(r for r in (history or {}).get(tid, []) if r.get("fired_at") not in seen)]
    fired = None
    stopped = False  # the last run is one recorded as cancelled on purpose
    if run is not None:
        if not isinstance(run, dict) or not isinstance(run.get("status"), str):
            raise BadRecord("last_run has no status")
        fired = parse_time(run.get("fired_at"))
        run_id = str(run.get("session_id") or run["fired_at"])
        status = run["status"]
        bucket = run.get("status_bucket")
        reason = run.get("failure_reason")
        if status != OK_STATUS and status not in LIVE_STATUSES or bucket == "failed" or reason not in FAILURE_OK:
            stopped = (tid, bare_session(str(run.get("session_id") or "")), fired) in cancelled
            if not stopped:
                found.append(finding(tid, name, "run-failed", f"last run {status.removeprefix('ROUTINE_RUN_STATUS_')}"
                                     f" ({reason or 'no reason'}), fired {run['fired_at']}", run_id))
        elif status == OK_STATUS and run.get("finished_at"):
            length = (parse_time(run["finished_at"]) - fired).total_seconds()
            earlier = durations([r for r in recent if r.get("fired_at") != run["fired_at"]])
            if len(earlier) >= MIN_SAMPLES and length < SHORT_RUN_FRACTION * min(earlier):
                found.append(finding(tid, name, "run-short", f"last run ended after {int(length)} s, under "
                                     f"{int(SHORT_RUN_FRACTION * 100)}% of the shortest ({int(min(earlier))} s) "
                                     f"of {len(earlier)} earlier runs; its status is succeeded, "
                                     f"so read its session", run_id))
        tokens = task.get("start_context_tokens")
        if tokens is not None and (not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0):
            raise BadRecord("start_context_tokens is not a count")
        point, shown = point_for(task)
        note = clean(task["context_note"], NOTE_MAX) if isinstance(task.get("context_note"), str) else ""
        if tokens is None:
            found.append(finding(tid, f"{name} ({note})" if note else name, "unknown-context", NO_START, "start", True))
        elif point is None:
            label = f"{name} (started at {tokens} tokens; {shown}{'; ' + note if note else ''})"
            found.append(finding(tid, label, "unknown-context", NO_POINT, "point", True))
        elif tokens >= point:
            found.append(finding(tid, name, "context-over", f"last run started at {tokens} tokens, over its "
                                 f"compact point of {int(point)}", run_id))
        elif tokens >= point * (1 - CONTEXT_MARGIN):
            found.append(finding(tid, name, "context-near", f"last run started at {tokens} tokens, within "
                                 f"{int(CONTEXT_MARGIN * 100)}% of its compact point of {int(point)}", run_id))
    expect, source, unknown = cadence(task, row, checked)
    if expect is None:
        # An unread registry is one line of its own; it is why no row gave a cadence.
        if unknown and registry_read:
            found.append(finding(tid, name, "unknown-cadence", NO_CADENCE, "", True))
        return found
    every = f"{STALE_FACTOR} x {expect:g} h ({source})"
    completed = [parse_time(r["finished_at"]) for r in [run, *recent]
                 if isinstance(r, dict) and r.get("status") == OK_STATUS and r.get("finished_at")]
    limit = timedelta(hours=STALE_FACTOR * expect)
    if completed:
        last = max(completed)
        if checked - last > limit and not in_flight_after_a_good_sample(run, recent, checked, limit):
            found.append(finding(tid, name, "no-recent-completion", f"last completed run ended {last:%Y-%m-%dT%H:%MZ}, "
                                 f"over {every} ago", last.strftime("%Y-%m-%dT%H:%M:%SZ")))
    elif run is None:
        found.append(finding(tid, name, "no-recent-completion", "no run on record", "none"))
    elif run["status"] in LIVE_STATUSES:
        # A run in flight is not a missed one (the refresh often starts minutes after a fire),
        # unless it has been in flight for longer than the limit.
        if checked - fired > limit:
            found.append(finding(tid, name, "no-recent-completion", f"last run, fired {run['fired_at']}, has not "
                                 f"finished {every} later", run_id))
    # A failed run is already one line. A run recorded as cancelled gets no line in its place until
    # it is itself older than the limit: then the task is overdue.
    elif not any(f["kind"] == "run-failed" for f in found) and not (stopped and checked - fired <= limit):
        found.append(finding(tid, name, "no-recent-completion", "no completed run in the history read", "none"))
    return found


def evaluate(doc: object, history: dict[str, list[dict]] | None = None,
             rows: dict[str, Row] | None = None,
             cancelled: frozenset[tuple[str, str, datetime]] = frozenset()) -> tuple[datetime, list[dict]]:
    """All findings for one input document, coverage first. `rows` is the registry by trigger id, or
    None when it could not be read. Raises BadRecord when the document itself is unusable."""
    if not isinstance(doc, dict) or not isinstance(doc.get("tasks"), list):
        raise BadRecord("input has no tasks list")
    checked = parse_time(doc.get("checked_at"))
    if not doc["tasks"]:
        return checked, [finding("*", "(no tasks)", "unreadable-record", "the input lists no tasks", "")]
    found: list[dict] = []
    unregistered: list[dict] = []
    recorded: set[str] = set()
    for i, task in enumerate(doc["tasks"]):
        tid = str(task.get("trigger_id") or "") if isinstance(task, dict) else ""
        row = (rows or {}).get(tid)
        if row is not None:
            label = row.name
        else:
            label = clean((task.get("name") if isinstance(task, dict) else None) or tid or f"entry {i}")
        recorded.add(tid)
        if row is None and isinstance(task, dict) and one_off(task):
            continue
        try:
            found.extend(check_task(task, checked, history, row, rows is not None, cancelled))
        except BadRecord as e:
            found.append(finding(tid or f"entry {i}", f"{label} ({e})", "unreadable-record", UNREADABLE, str(e), True))
            continue
        if rows is not None and row is None and task["enabled"]:
            unregistered.append(finding(tid, label, "unregistered-task", UNREGISTERED, "", True))
    unwatched = [finding(tid, row.name, "unwatched-task", UNWATCHED, "", True)
                 for tid, row in (rows or {}).items() if tid not in recorded]
    return checked, [*unwatched, *unregistered, *found]


def load_registry(path: Path) -> tuple[dict[str, Row], list[str]]:
    """The registry's scheduled tasks by trigger id, and its rows that could not be read. Raises
    OSError or ValueError when the file itself is missing or is not a list of rows."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, list):
        raise BadRecord("the registry is not a list of rows")
    rows: dict[str, Row] = {}
    bad: list[str] = []
    for i, r in enumerate(doc):
        if not isinstance(r, dict):
            bad.append(f"row {i} (not an object)")
            continue
        src = r.get("source")
        if r.get("retired") or not isinstance(src, dict) or src.get("kind") != "trigger":
            continue  # a workflow, a retired row or a row with no source is not a task to watch
        name = clean(r.get("name") or f"row {i}")
        tid = src.get("id")
        if not isinstance(tid, str) or not tid.strip():
            bad.append(f"{name} (no source.id)")
            continue
        if tid in rows:
            bad.append(f"{name} (its trigger id is on an earlier row too)")
            continue
        expect = r.get("expect_every_hours")
        if expect is not None and (not isinstance(expect, (int, float)) or isinstance(expect, bool) or expect <= 0):
            bad.append(f"{name} (expect_every_hours is not a positive number)")
            expect = None
        cron = src.get("cron")
        rows[tid] = Row(tid, name, expect, cron if isinstance(cron, str) else None)
    return rows, bad


def load_cancelled(path: Path) -> tuple[frozenset[tuple[str, str, datetime]], list[str]]:
    """The deliberately cancelled runs as (trigger id, bare session id, fire time), and the entries
    ignored. No file is no entries. Raises OSError, ValueError or RecursionError (nested too deeply)
    for a file that cannot be read as a list."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return frozenset(), []
    doc = json.loads(text)
    if not isinstance(doc, list):
        raise BadRecord("the file is not a list of entries")
    runs: set[tuple[str, str, datetime]] = set()
    bad: list[str] = []
    for i, entry in enumerate(doc):
        if not isinstance(entry, dict):
            bad.append(f"entry {i} (not an object)")
            continue
        values = {k: v.strip() if isinstance(v := entry.get(k), str) else ""
                  for k in ("trigger_id", "session_id", "fired_at", "reason", "link")}
        session = bare_session(values["session_id"])
        if not session:
            values["session_id"] = ""
        try:
            fired = parse_time(values["fired_at"])
        except (BadRecord, OverflowError):
            values["fired_at"] = ""
        if not (values["link"].startswith("https://") and values["link"].removeprefix("https://").strip("/")):
            values["link"] = ""
        missing = [k for k, v in values.items() if not v]
        if missing:
            bad.append(f"entry {i} (no {', '.join(missing)})")
            continue
        runs.add((values["trigger_id"], session, fired))
    return frozenset(runs), bad


def load_history(path: Path) -> dict[str, list[dict]]:
    """Earlier runs by task from the run console's input; empty when the file is missing or unreadable.
    A row whose times do not parse is left out, so an old row cannot make a task unreadable."""
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("routine_runs")
    except (OSError, ValueError, AttributeError):
        return {}
    out: dict[str, list[dict]] = {}
    for r in rows if isinstance(rows, list) else []:
        try:
            if not isinstance(r, dict) or not isinstance(r.get("trigger_id"), str):
                continue
            parse_time(r.get("fired_at"))
            if r.get("finished_at"):
                parse_time(r["finished_at"])
        except BadRecord:
            continue
        out.setdefault(r["trigger_id"], []).append(r)
    return out


def recently_sent(state: dict, key: str, checked: datetime) -> bool:
    try:
        return checked - parse_time(state[key]) < timedelta(days=REPEAT_DAYS)
    except (KeyError, BadRecord):
        return False


def lines_for(found: list[dict]) -> list[str]:
    """One line per finding, in order; grouped findings of one kind and detail share a line."""
    names: dict[tuple[str, str], list[str]] = {}
    order: list[tuple[str, str] | dict] = []
    for f in found:
        if not f["group"]:
            order.append(f)
            continue
        key = (f["kind"], f["detail"])
        if key not in names:
            order.append(key)
        names.setdefault(key, []).append(f["name"])
    lines = []
    for item in order:
        if isinstance(item, dict):
            lines.append(f"{item['kind']}: {item['name']}: {item['detail']}")
            continue
        joined = ", ".join(sorted(set(names[item])))
        if len(joined) > NAMES_MAX:
            joined = joined[:NAMES_MAX - 3] + "..."
        lines.append(f"{item[0]}: {joined}: {item[1]}")
    return lines


def message(lines: list[str]) -> str:
    out = ["Scheduled-task run watch: these need a look. Open the task's session when a line says so; "
           "run-short is a heuristic, not a known failure.", *lines[:MAX_LINES]]
    if len(lines) > MAX_LINES:
        out.append(f"and {len(lines) - MAX_LINES} more")
    out.append("Suggested: tell the owner in the project chat; never switch a task off or edit it for this.")
    return "\n".join(out) + "\n"


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp") as f:
        f.write(text)
        tmp = Path(f.name)
    tmp.replace(path)


def load_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def main(argv: list[str]) -> None:
    home_text = os.environ.get("DASHBOARD_HOME")
    if not home_text:
        sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder")
    home = Path(home_text)
    work = Path(os.environ.get("REFRESH_WORK") or "/tmp/dashboard-refresh")
    rows: dict[str, Row] | None
    try:
        rows, bad_rows = load_registry(home / REGISTRY)
        found = [finding("*", text, "unreadable-registry", BAD_ROW, text, True) for text in bad_rows]
    except (OSError, ValueError) as e:  # BadRecord is a ValueError
        rows = None
        found = [finding("*", REGISTRY, "unreadable-registry", f"the registry could not be read ({type(e).__name__}), "
                         "so it is not known which tasks have no record, and no row gave a cadence; the records "
                         "were still checked for failed runs and context", "file")]
    try:
        cancelled, bad_entries = load_cancelled(home / CANCELLED)
        found += [finding("*", text, "bad-cancelled-run", BAD_CANCELLED, text, True) for text in bad_entries]
    except (OSError, ValueError, RecursionError) as e:
        cancelled = frozenset()
        found.append(finding("*", CANCELLED, "bad-cancelled-run", f"the file could not be read "
                             f"({type(e).__name__}), so no run was treated as cancelled", "file"))
    path = home / "inputs" / "run_watch.json"
    try:
        checked, checks = evaluate(json.loads(path.read_text(encoding="utf-8")),
                                   load_history(home / "inputs" / "run_stream.json"), rows, cancelled)
    except (OSError, ValueError) as e:
        checked = datetime.now(timezone.utc)
        checks = [finding("*", path.name, "unreadable-input", f"the input could not be read ({type(e).__name__}), "
                          "so no task was checked; write it as README step 5a says", "")]
    found += checks
    state_path = home / "watch" / "run_watch_sent.json"
    state = load_state(state_path)
    fresh = [f for f in found if not recently_sent(state, f["key"], checked)]
    lines = lines_for(fresh)
    if argv == ["--mark"]:
        stamp = checked.strftime("%Y-%m-%dT%H:%M:%SZ")
        live = {f["key"] for f in found}
        new = {k: v for k, v in state.items() if k in live}
        for f in fresh:
            new[f["key"]] = stamp
        write_atomic(state_path, json.dumps(new, indent=2, sort_keys=True) + "\n")
        print(f"marked {len(lines)}")
    elif argv:
        sys.exit("usage: run_watch.py [--mark]")
    elif lines:
        work.mkdir(parents=True, exist_ok=True)
        (work / "run_watch.txt").write_text(message(lines), encoding="utf-8")
        print(f"RUN-WATCH: {len(lines)}")
    else:
        (work / "run_watch.txt").unlink(missing_ok=True)
        print("RUN-WATCH: 0")


if __name__ == "__main__":
    main(sys.argv[1:])
