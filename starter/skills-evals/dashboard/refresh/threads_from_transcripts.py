#!/usr/bin/env python3
"""Bring $DASHBOARD_HOME/inputs/threads.json up to date: from list_threads results in
this session's transcripts, or, in a session that saves none, from its changed rows.

usage: threads_from_transcripts.py --since <ISO time> [--root <dir>]
       threads_from_transcripts.py --window
       threads_from_transcripts.py --changed <copy 1> <copy 2> --listed <n> --total <n> [--partial]

Reads every *.jsonl under --root (default ~/.claude/projects: the main
session's transcript and its subagents'), takes each list_threads result whose
call was made at or after --since with no `since` or `state` filter, and keeps
the newest row per thread. It refuses to write unless it holds as many threads
as the listing's own `total`, so a run that skipped a page stops instead of
writing a short file.

Why: on 2026-11-18 a Haiku worker held all 238 threads but would not retype
about 50 KB into a file, and the Opus session did it instead.

The other two forms are for a session with no transcript files (2026-12-23: the
first refresh in a container that saves none stopped here). `--window` prints the
`since` to pass to list_threads: the stored file's newest activity less OVERLAP.
That call returns every thread active or resolved after it, a handful of rows,
which `--changed` lays over the stored ones. `--listed` is that call's `total`,
`--total` the unfiltered listing's. A skipped row or a removed thread breaks one
of the two counts. A miscopied value breaks the comparison: two workers each call
list_threads and copy the rows on their own, and the copies must be identical.
The one difference allowed is the activity time of a thread both copies call
working, up to COPY_GAP apart, since it moves between the two calls. Otherwise
nothing is written.

A listing may answer `"complete": false`: it read only the most recently started
threads, so its `total` leaves out older ones (2026-12-29: it said 512 while the
stored and changed rows made 518, and the refresh stopped). `--partial` says the
unfiltered answer had that mark. Its `total` is then a floor, not an exact count,
and stored rows are kept: rows short of it still stop. The transcript form sees
the mark for itself and lays what was listed over the stored rows.
"""
import datetime
import glob
import json
import os
import re
import sys

H = os.environ.get("DASHBOARD_HOME") or sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder (config/, inputs/, ds/, watch/) and run again.")
H = os.path.abspath(H)
OUT = os.path.join(H, "inputs/threads.json")
FIELDS = ("thread_id", "title", "state", "last_activity_at", "resolved", "session_id")
# list_threads pages are read over a few minutes: a thread can change after its page
# was read and before the newest activity another page shows.
OVERLAP = datetime.timedelta(minutes=15)
COPY_GAP = datetime.timedelta(minutes=10)
THREAD, SESSION = re.compile(r"cmsg_[A-Za-z0-9]+"), re.compile(r"cse_[A-Za-z0-9]+")
STATES = {"working", "blocked", "review_ready", "done", "failed", "stopped"}


def ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def payload(content):
    """The JSON object inside a tool result, whatever envelope text surrounds it."""
    texts = [content] if isinstance(content, str) else [b.get("text", "") for b in content or [] if isinstance(b, dict)]
    dec = json.JSONDecoder()
    for text in texts:
        i = text.find("{")
        while i != -1:
            try:
                obj, _ = dec.raw_decode(text, i)
            except ValueError:
                i = text.find("{", i + 1)
                continue
            if isinstance(obj, dict) and "sessions" in obj:
                return obj
            i = text.find("{", i + 1)
    return None


def pages(root, since):
    for path in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        calls = {}
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                content = (d.get("message") or {}).get("content")
                if not isinstance(content, list):
                    continue
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and str(b.get("name", "")).endswith("list_threads"):
                        calls[b.get("id")] = (b.get("input") or {}, d.get("timestamp"))
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                        args, at = calls[b["tool_use_id"]]
                        if not at or ts(at) < since or args.get("since") or args.get("state"):
                            continue
                        obj = payload(b.get("content"))
                        if obj is not None:
                            yield at, obj


def write(rows: dict[str, dict]) -> None:
    out = sorted(rows.values(), key=lambda r: r["last_activity_at"] or "", reverse=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, OUT)


def stored() -> dict[str, dict]:
    """threads.json as the last refresh left it, by thread id."""
    if not os.path.exists(OUT):
        return {}  # the first refresh: every thread counts as changed
    try:
        with open(OUT) as f:
            rows = {r["thread_id"]: r for r in json.load(f)}
    except (OSError, ValueError):
        rows = {}
    if not rows:
        sys.exit("STOP: inputs/threads.json is missing or empty, so there is nothing to lay changed rows over. "
                 "It needs one run in a session that saves transcripts.")
    return rows


def window(rows: dict[str, dict]) -> str:
    if not rows:
        return "2020-01-01T00:00:00Z"
    newest = max(ts(r["last_activity_at"]) for r in rows.values() if r.get("last_activity_at"))
    return (newest - OVERLAP).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fault(row: object) -> str | None:
    """What is wrong with one changed row, or None."""
    if not isinstance(row, dict):
        return "not an object"
    for key, pattern in (("thread_id", THREAD), ("session_id", SESSION)):
        if not isinstance(row.get(key), str) or not pattern.fullmatch(row[key]):
            return f"bad {key}"
    if row.get("state") not in STATES:
        return "bad state"
    if not isinstance(row.get("title"), str) or not row["title"].strip():
        return "no title"
    if row.get("resolved") not in (None, True, False):
        return "bad resolved"
    try:
        if ts(row["last_activity_at"]).tzinfo is None:
            return "last_activity_at has no zone"
    except (KeyError, AttributeError, TypeError, ValueError):
        return "bad last_activity_at"
    return None


def read_copy(path: str, listed: int, since: str) -> dict[str, dict]:
    """One worker's changed rows by thread id, each checked on its own."""
    with open(path) as f:
        changed = json.load(f)
    bad = [f"row {i + 1}: {why}" for i, r in enumerate(changed) if (why := fault(r))]
    if bad:
        sys.exit(f"STOP: {path}: " + "; ".join(bad) + ". Copy those rows again from the list_threads answer and run again.")
    ids = {r["thread_id"] for r in changed}
    if len(ids) != len(changed) or len(ids) != listed:
        sys.exit(f"STOP: {path}: {len(changed)} changed rows with {len(ids)} thread ids, but list_threads since {since} says "
                 f"{listed}. Write one row for every thread it returned (every page) and run again.")
    return {r["thread_id"]: {k: r.get(k) for k in FIELDS} for r in changed}


def agree(one: dict[str, dict], two: dict[str, dict]) -> dict[str, dict]:
    """The rows two copies agree on, with a working thread's later activity time; stops on any other difference."""
    out, bad = {}, sorted(set(one) ^ set(two))
    for tid in sorted(set(one) & set(two)):
        a, b = one[tid], two[tid]
        differ = [k for k in FIELDS if a[k] != b[k]]
        at = [ts(r["last_activity_at"]) for r in (a, b)]
        if differ == ["last_activity_at"] and a["state"] == "working" and abs(at[0] - at[1]) <= COPY_GAP:
            differ = []
        if differ:
            bad.append(f"{tid} ({', '.join(differ)})")
        out[tid] = a if at[0] >= at[1] else b
    if bad:
        sys.exit("STOP: the two copies differ on " + "; ".join(bad) + ". Never edit one to match the other: have both "
                 "workers call list_threads and copy the rows again, then run again.")
    return out


def merge(paths: list[str], listed: int, total: int, partial: bool = False) -> None:
    if os.path.realpath(paths[0]) == os.path.realpath(paths[1]):
        sys.exit("STOP: --changed got the same file twice; pass each worker's own copy.")
    rows = stored()
    since = window(rows)
    changed = agree(*(read_copy(p, listed, since) for p in paths))
    new = len(set(changed) - set(rows))
    rows.update(changed)
    if len(rows) < total or (len(rows) > total and not partial):
        sys.exit(f"STOP: stored and changed rows make {len(rows)} threads but the full listing says {total}. Check each "
                 f"changed row's thread_id, and that list_threads was called with since {since}, and run again. "
                 "If the full listing's answer has \"complete\": false, add --partial.")
    write(rows)
    print(f"wrote {len(rows)} threads (listing total {total}{', partial' if partial else ''}): {len(changed)} changed since {since}, {new} of them new")


def main(argv):
    if argv == ["--window"]:
        print(window(stored()))
        return
    if (len(argv) == 7 or (len(argv) == 8 and argv[7] == "--partial")) and argv[0] == "--changed" and argv[3:7:2] == ["--listed", "--total"]:
        merge(argv[1:3], int(argv[4]), int(argv[6]), len(argv) == 8)
        return
    if len(argv) not in (2, 4) or argv[0] != "--since" or (len(argv) == 4 and argv[2] != "--root"):
        sys.exit(__doc__)
    since = ts(argv[1])
    root = argv[3] if len(argv) == 4 else os.path.expanduser("~/.claude/projects")
    rows, total, partial = {}, None, False
    for at, obj in sorted(pages(root, since), key=lambda p: p[0]):
        if isinstance(obj.get("total"), int):
            total, partial = obj["total"], obj.get("complete") is False
        for s in obj.get("sessions") or []:
            if isinstance(s, dict) and s.get("thread_id"):
                rows[s["thread_id"]] = {k: s.get(k) for k in FIELDS}
    if total is None:
        sys.exit(f"STOP: no unfiltered list_threads result since {argv[1]} in {root}. Call list_threads (no since or state filter, every page) and run again; in a session that saves no transcripts, use --window and --changed (dashboard/README.md, Refresh step 1).")
    if len(rows) < total:
        sys.exit(f"STOP: list_threads results hold {len(rows)} threads but the listing says {total}. Fetch every page (follow next_cursor) and run again.")
    if partial:
        rows = {**stored(), **rows}
    write(rows)
    print(f"wrote {len(rows)} threads (listing total {total}{', partial' if partial else ''})")


if __name__ == "__main__":
    main(sys.argv[1:])
