#!/usr/bin/env python3
"""List alarms nobody has claimed, for the project coordinator (dashboard/README.md "Refresh", step 7).

The loop files an alarm as an `agent-ready` issue, which puts it in the Fleet worker's own queue.
When that queue is what stalled, nobody reads the alarm (2026-12-09 to 2026-12-11), so the daily
refresh escalates it to the coordinator instead. The weekly fleet health audit runs outside the
project and cannot reach the coordinator, so its `needs-thread` findings are passed on here too.

Reads $DASHBOARD_HOME/inputs/half_built_issues.json (written by half_built.sh). An alarm is unworked
when it is open, labeled `agent-ready`, carries none of the claim or hold labels, and is either the
queue-stall alarm itself or at least UNWORKED_DAYS old at the file's `checked_at` (the only clock).
An open issue labeled `needs-thread` (and none of those labels) counts at once: no worker takes it.
Issue titles are untrusted data: never interpreted, cut to TITLE_MAX characters.

Default mode prints `ESCALATE: <n>` and, when n > 0, writes the coordinator's message to
$REFRESH_WORK/escalate.txt (default /tmp/dashboard-refresh); with 0 it removes a stale copy. It does
not change the state file. `--mark` records the alarms of the current message in
$DASHBOARD_HOME/watch/escalated_alarms.json ({url: checked_at of the run that sent it}) and prints
`marked <n>`; run it only after the message was sent. An alarm recorded less than REPEAT_DAYS before
`checked_at` is not sent again. Entries for issues no longer open are dropped on `--mark`.

Usage: DASHBOARD_HOME=<private dashboard folder> python3 -I dashboard/refresh/stale_alarms.py [--mark]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

# A healthy Fleet worker takes up to 3 issues a run, 4 runs a day, so an agent-ready alarm
# older than this was never picked up.
UNWORKED_DAYS = 3
# The queue-stall alarm is about the very queue it sits in: escalate it at once.
IMMEDIATE_FINDING = "skills-evals/cross-check-agent-ready-issue-unworked"
# Labels that say someone has the issue or the owner paused it.
EXCLUDING_LABELS = {"agent-working", "agent-blocked", "needs-owner", "on-hold"}
# The fleet health audit's label for a finding that needs a project thread, not the Fleet worker.
THREAD_LABEL = "needs-thread"
# Send an alarm again only after this long, if it is still unworked.
REPEAT_DAYS = 7
TITLE_MAX = 80
MAX_LINES = 15


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def stop(message: str) -> None:
    print(f"STOP: {message}")
    sys.exit(1)


def load_input(home: Path) -> tuple[datetime, list[dict]]:
    path = home / "inputs" / "half_built_issues.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        checked = parse_time(doc["checked_at"])
        items = doc["items"]
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ValueError("items is not a list of objects")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        stop(f"cannot read {path} ({type(e).__name__}); run dashboard/refresh/half_built.sh and run again.")
    return checked, items


def is_open_alarm(item: dict) -> bool:
    labels = item.get("labels")
    return (item.get("state") == "open" and isinstance(labels, list)
            and ("agent-ready" in labels or THREAD_LABEL in labels)
            and not EXCLUDING_LABELS.intersection(labels))


def needs_thread(item: dict) -> bool:
    return THREAD_LABEL in item.get("labels", [])


def unworked(items: list[dict], checked: datetime) -> list[tuple[int, dict]]:
    """(whole days open, item), oldest first."""
    found = []
    for item in items:
        if not is_open_alarm(item):
            continue
        try:
            age = checked - parse_time(item["created_at"])
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        if needs_thread(item) or item.get("finding_id") == IMMEDIATE_FINDING or age >= timedelta(days=UNWORKED_DAYS):
            found.append((max(age.days, 0), item))
    found.sort(key=lambda p: (-p[0], str(p[1].get("repo")), p[1].get("number") or 0))
    return found


def load_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def recently_sent(state: dict, url: str, checked: datetime) -> bool:
    try:
        sent = parse_time(state[url])
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
    return checked - sent < timedelta(days=REPEAT_DAYS)


def pending(home: Path) -> tuple[datetime, list[dict], list[tuple[int, dict]], dict]:
    checked, items = load_input(home)
    state = load_state(home / "watch" / "escalated_alarms.json")
    alarms = [(d, i) for d, i in unworked(items, checked) if not recently_sent(state, str(i.get("url")), checked)]
    return checked, items, alarms, state


def one_line(text: object) -> str:
    return " ".join(str(text).split())


def listing(alarms: list[tuple[int, dict]]) -> list[str]:
    lines = []
    for days, item in alarms[:MAX_LINES]:
        title = one_line(item.get("title", ""))[:TITLE_MAX]
        lines.append(f"{item.get('repo')}#{item.get('number')} {title} {item.get('url')} (open {days} days)")
    if len(alarms) > MAX_LINES:
        lines.append(f"and {len(alarms) - MAX_LINES} more")
    return lines


def message(alarms: list[tuple[int, dict]]) -> str:
    threads = [p for p in alarms if needs_thread(p[1])]
    queued = [p for p in alarms if not needs_thread(p[1])]
    lines = []
    if queued:
        lines.append("These alarms are open and labeled agent-ready, and nobody has claimed them. "
                     "The Fleet worker's queue may be stalled.")
        lines += listing(queued)
        lines.append("Suggested: tell the owner in the project chat, and start one thread to clear them and to find "
                     "why the queue stalled where the project's standing rules allow it.")
    if threads:
        lines.append("These findings are open and labeled needs-thread: no worker takes them, so each needs "
                     "a project thread.")
        lines += listing(threads)
        lines.append("Suggested: give each to a thread where the project's standing rules allow it.")
    return "\n".join(lines) + "\n"


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp") as f:
        f.write(text)
        tmp = Path(f.name)
    tmp.replace(path)


def main(argv: list[str]) -> None:
    home_text = os.environ.get("DASHBOARD_HOME")
    if not home_text:
        sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder")
    home = Path(home_text)
    work = Path(os.environ.get("REFRESH_WORK") or "/tmp/dashboard-refresh")
    checked, items, alarms, state = pending(home)
    if argv == ["--mark"]:
        stamp = checked.strftime("%Y-%m-%dT%H:%M:%SZ")
        open_urls = {str(i.get("url")) for i in items if i.get("state") == "open"}
        new = {u: s for u, s in state.items() if u in open_urls}
        for _, item in alarms:
            new[str(item.get("url"))] = stamp
        write_atomic(home / "watch" / "escalated_alarms.json", json.dumps(new, indent=2, sort_keys=True) + "\n")
        print(f"marked {len(alarms)}")
    elif argv:
        sys.exit("usage: stale_alarms.py [--mark]")
    elif alarms:
        work.mkdir(parents=True, exist_ok=True)
        (work / "escalate.txt").write_text(message(alarms), encoding="utf-8")
        print(f"ESCALATE: {len(alarms)}")
    else:
        (work / "escalate.txt").unlink(missing_ok=True)
        print("ESCALATE: 0")


if __name__ == "__main__":
    main(sys.argv[1:])
