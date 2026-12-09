"""The `usage_feed` block a trial summary carries (AI Usage's usage feed port,
ai-usage-dashboard `docs/ports/usage-feed.md`, version 1; pinned beside its
fixtures in test/fixtures/ports/usage-feed/).

`build(measured, run, tags)` turns a trial's `usage.measured` into the block.
It writes what AI Usage's collector files from the summary today
(`ConvertFrom-EvalSummary`, `collector/Timeline.psm1` at ai-usage-dashboard
a4db270), so the collector's shadow step can compare the block's result with
its own parse of the same file and find them equal:

- one record per role, named for the role; models whose names are equal once
  a trailing bracket suffix and then a trailing eight-digit date are removed
  are one entry, tokens and dollars summed;
- `calls` is the role's `num_turns`, else its `calls`, else its number of
  spans;
- one span per listed call of the role, ending at the call's `ended_at` (else
  `started_at`) and `duration_ms` long (at least 1 ms), to the millisecond; a
  role with no listed call gets one span at the trial's end;
- the 5-minute and 1-hour cache writes of a role with several models are told
  apart by the rule AI Usage measured (`Get-EvalRoleTokens`): when the role's
  two kinds add up to exactly one model's writes they are that model's and the
  other models' writes are 5-minute ones, else the 1-hour writes go to the
  models with the most writes first;
- a role with calls and dollars but no readable token counts is a record with
  no `usage`; a role with calls and neither is a record with neither;
- group tags `subject`, `target`, `arm` and `effort`, each left out when it
  is not in the shape the port keeps; no record tags and no other tag;
- the run's CLI meter snapshots as `readings`.

It returns None, and the summary goes without a block, unless the block passes
`usage_feed_check.check` and `conserves` and the summary with the block stays
under SUMMARY_MAX_BYTES, so a fault here drops a block and never blocks or
hides a run. It touches nothing a run is charged (`allowance_points.role_records`
and `estimate_blocks` are not read).

Where the collector reads a summary as nothing (more than 8 named roles, 8
models a role, 64 listed calls or 200 rows) `build` returns None, so the
summary has no block and both read it as nothing.
"""

from __future__ import annotations

import calendar
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import usage_feed_check as check_module  # noqa: E402
from usage_feed_check import count, dollars, model_key, parse_time, role_models  # noqa: E402

#: The most a summary may take as written once it carries the block (the
#: ingester's cap is 64 KiB, and the allowance guard skips a larger trial
#: summary: skills-evals#1265 rule 3).
SUMMARY_MAX_BYTES = 48 * 1024
#: Everything that can go wrong in `build` on a summary shape it did not
#: expect. A block is dropped on any of them, never a run.
FAULTS = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError,
          RecursionError)
#: What the collector takes as a role, a run id, a session, a target and an arm
#: (`$script:EvalRole`, `EvalRunId`, `EvalSession`, `EvalTarget`, `EvalArm`).
ROLE = check_module.RECORD_ID
RUN_ID = check_module.GROUP
SESSION = check_module.SESSION
TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
ARM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,47}")
EFFORT = re.compile(r"[a-z]{1,12}")
#: The collector reads at most this many listed calls and named roles, and
#: models a role; past them it files the whole summary as nothing.
MAX_LISTED_CALLS = 64
MAX_NAMED_ROLES = 8
MAX_ROWS = 200
BUCKET_SECONDS = 300
METER = "seven_day"
READER = "cli"
_EPOCH = datetime(1970, 1, 1)


def tags_from_summary(summary: dict) -> dict:
    """The group tags a summary's own fields give: `subject` and `target` are
    `guidance` and its `section` where its `subject` is `guidance`, else
    `skill` and its `skill`; `arm` is its `arm`; `effort` is
    `harness.effort`. Each is left out unless it has the shape the collector
    and the port keep (`subject` only together with `target`)."""
    tags = {}
    if summary.get("subject") == "guidance":
        target = summary.get("section")
        subject = "guidance"
    else:
        target = summary.get("skill")
        subject = "skill"
    if isinstance(target, str) and TARGET.fullmatch(target):
        tags["subject"], tags["target"] = subject, target
    arm = summary.get("arm")
    if isinstance(arm, str) and ARM.fullmatch(arm):
        tags["arm"] = arm
    harness = summary.get("harness")
    effort = harness.get("effort") if isinstance(harness, dict) else None
    if isinstance(effort, str) and EFFORT.fullmatch(effort) and effort != "advisor":
        tags["effort"] = effort
    return tags


def _epoch_seconds(value):
    """A summary's time as whole UTC seconds (the collector truncates), or
    None when it is not one."""
    moment = parse_time(value)
    return None if moment is None else calendar.timegm(moment.timetuple())


def _stamp_ms(milliseconds: int) -> str:
    moment = _EPOCH + timedelta(milliseconds=milliseconds)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def _spans(measured: dict) -> dict:
    """Each role's listed calls as `[start, end]` pairs of milliseconds, in
    the order listed. None when the collector would read nothing at all (more
    than MAX_LISTED_CALLS listed calls)."""
    spans: dict = {}
    seen = 0
    calls = measured.get("calls")
    for call in calls if isinstance(calls, list) else ():
        if not isinstance(call, dict):
            continue
        seen += 1
        if seen > MAX_LISTED_CALLS:
            return None
        role = call.get("role")
        ended = call.get("ended_at")
        end = _epoch_seconds(ended if ended is not None else call.get("started_at"))
        if not isinstance(role, str) or not ROLE.fullmatch(role) or end is None:
            continue
        length = max(1, count(call.get("duration_ms")) or 0)
        spans.setdefault(role, []).append([end * 1000 - length, end * 1000])
    return spans


def _written_tokens(block: dict, merged: dict) -> dict:
    """`{model: (input, 5-minute write, 1-hour write, cache read, output)}`
    for one role: the writes of each model told apart as AI Usage measured
    (`Get-EvalRoleTokens`)."""
    total = sum(slots[3] for slots in merged.values())
    kinds = block.get("cache_creation")
    five = hour = None
    if isinstance(kinds, dict):
        five = count(kinds.get("ephemeral_5m_input_tokens"))
        hour = count(kinds.get("ephemeral_1h_input_tokens"))
    if five is None or hour is None:
        five, hour = total, 0
    order = sorted(merged, key=lambda name: (-merged[name][3], name))
    one = None
    if five + hour < total:
        one = next((name for name in order if merged[name][3] == five + hour), None)
    left, out = hour, {}
    for name in order:
        writes = merged[name][3]
        if one is not None:
            taken = min(writes, hour) if name == one else 0
        else:
            taken = min(writes, left)
        left -= taken
        out[name] = (merged[name][0], writes - taken, taken, merged[name][2], merged[name][1])
    return out


def _model_dollars(block: dict) -> dict:
    """The dollars the role's models cost, summed by merged name."""
    cost: dict = {}
    for name, entry in block["models"].items():
        paid = dollars(entry.get("cost_usd"))
        if paid:
            cost[model_key(name)] = cost.get(model_key(name), 0.0) + paid
    return cost


def _record(role: str, block: dict, spans: list):
    """One role's record, or None when the collector files nothing for the
    role and there is nothing to say about it."""
    merged = role_models(block)
    entries, cost = None, None
    if merged is not None:
        written = _written_tokens(block, merged)
        paid = _model_dollars(block)
        entries = []
        for name in sorted(written, key=lambda n: (-sum(written[n]), n)):
            slots = written[name]
            entry = {"model": name, "tokens": {
                "input": slots[0], "output": slots[4], "cache_read": slots[3],
                "cache_write_5m": slots[1], "cache_write_1h": slots[2]}}
            if name in paid:
                entry["cost_usd"] = paid[name]
            entries.append(entry)
        cost = dollars(block.get("cost_usd"))
    else:
        # No readable token counts: the collector files the role's calls by
        # what they cost, under no model, and only with both. With calls and
        # no cost there is nothing to file and the record only says so.
        listed = count(block.get("calls"))
        if not listed:
            return None
        cost = dollars(block.get("cost_usd"))
    turns = count(block.get("num_turns")) or count(block.get("calls")) or len(spans)
    record = {"id": role, "calls": min(turns, check_module.MAX_CALLS), "spans": [
        [_stamp_ms(start), _stamp_ms(end)] for start, end in spans]}
    if entries is not None:
        record["usage"] = entries
    if cost:
        record["cost_usd"] = cost
    return record


def _records(measured: dict):
    """The block's records, or None when the collector would read nothing."""
    spans = _spans(measured)
    if spans is None:
        return None
    end = _epoch_seconds(measured.get("ended_at"))
    records, named = [], 0
    for role in sorted(k for k in measured if isinstance(k, str)):
        block = measured[role]
        if not ROLE.fullmatch(role) or not isinstance(block, dict):
            continue
        models = block.get("models")
        if isinstance(models, dict) and models:
            named += 1
            if named > MAX_NAMED_ROLES or len(models) > check_module.MAX_USAGE:
                return None
        mine = spans.get(role) or ([[end * 1000 - 1, end * 1000]] if end is not None else [])
        if not mine:
            continue
        record = _record(role, block, mine)
        if record is not None:
            records.append(record)
    return records


def _split(total: int, weights: list) -> list:
    """`total` shared by weight in whole numbers that add up to it: the
    cumulative floor, the last part taking the rest (`Split-EvalCount`)."""
    whole, run, given, out = sum(weights), 0, 0, []
    for index, weight in enumerate(weights):
        run += weight
        upto = total if index == len(weights) - 1 else total * run // whole
        out.append(upto - given)
        given = upto
    return out


def row_count(records: list) -> int:
    """How many rows (5-minute bucket, record, model) the collector files for
    these records: the number it holds to MAX_ROWS."""
    rows = set()
    for record in records:
        spans = [(parse_epoch_ms(a), parse_epoch_ms(b)) for a, b in record["spans"]]
        weights = [max(1, end - start) for start, end in spans]
        parts = []
        if "usage" in record:
            for entry in record["usage"]:
                slots = list(entry["tokens"].values())
                paid = entry.get("cost_usd", 0)
                if sum(slots) > 0 or paid > 0:
                    parts.append((entry["model"], slots, paid))
        elif record.get("cost_usd", 0) > 0 and record["calls"] > 0:
            parts.append(("", [0] * 5, record["cost_usd"]))
        parts.sort(key=lambda part: (-sum(part[1]), part[0]))
        turns = record["calls"] or len(spans)
        for index, (model, slots, paid) in enumerate(parts):
            calls = _split(max(1, turns - (len(parts) - 1)) if index == 0 else 1, weights)
            tokens = [_split(slot, weights) for slot in slots]
            for at, (_, end) in enumerate(spans):
                if calls[at] or any(share[at] for share in tokens) or paid * weights[at]:
                    second = end // 1000
                    rows.add((second - second % BUCKET_SECONDS, record["id"], model))
    return len(rows)


def parse_epoch_ms(value: str) -> int:
    moment = parse_time(value)
    return calendar.timegm(moment.timetuple()) * 1000 + moment.microsecond // 1000


def _readings(measured: dict) -> list:
    """The run's CLI meter snapshots as readings of the weekly window, in
    percent. The CLI prints a fraction (0.63 is 63 percent) rounded down."""
    meter = measured.get("meter")
    shots = meter.get("snapshots") if isinstance(meter, dict) else None
    out = []
    for shot in shots if isinstance(shots, list) else ():
        info = shot.get("info") if isinstance(shot, dict) else None
        windows = info.get("unifiedWindows") if isinstance(info, dict) else None
        week = windows.get(METER) if isinstance(windows, dict) else None
        used = week.get("utilization") if isinstance(week, dict) else None
        if isinstance(used, bool) or not isinstance(used, (int, float)):
            continue
        at = _normal_time(shot.get("at"))
        if at is None:
            continue
        out.append({"at": at, "meter": METER, "reader": READER,
                    "percent": float(Decimal(repr(used)) * 100)})
    return out


def _normal_time(value):
    """A snapshot's time as a port time (UTC, `Z`), or None."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return _stamp_ms(calendar.timegm(moment.utctimetuple()) * 1000
                     + moment.microsecond // 1000)


def _publisher(records: list):
    """`{"table", "token_points"}`: the weight table's id and its all-models
    points over the block's entries it prices, or None where the table cannot
    be read here."""
    try:
        import allowance_points  # noqa: PLC0415 (needs PyYAML; a kit without it has no table)
        points = 0.0
        for record in records:
            for entry in record.get("usage", ()):
                got = allowance_points.entry_points(entry["model"], entry["tokens"])
                points += got or 0.0
        return {"table": allowance_points.table()["id"], "token_points": points}
    except (ImportError, OSError, KeyError, ValueError):
        # `LockError` is a ValueError: no readable lock, no figure to compare.
        return None


def written_added(block: dict) -> int:
    """The bytes `block` adds to a summary written with `indent=2`: the comma
    and line end before it and its own key and lines."""
    entry = json.dumps({"usage_feed": block}, indent=2)[2:-2]
    return 2 + len(entry.encode("utf-8"))


def build(measured, run, tags, base_bytes=None):
    """The `usage_feed` block for one trial summary, or None.

    `measured` is the summary's `usage.measured`, `run` its `run` block and
    `tags` the group tags (`tags_from_summary`). `base_bytes` is the summary's
    size as written without the block; with it, a block that would take the
    summary past SUMMARY_MAX_BYTES is not built."""
    try:
        return _build(measured, run, tags, base_bytes)
    except FAULTS:
        return None


def _build(measured, run, tags, base_bytes):
    if not isinstance(measured, dict) or not isinstance(run, dict):
        return None
    # The collector counts one trial of a run; an arm's aggregate repeats its trials'.
    if measured.get("scope") != "trial":
        return None
    group = run.get("id")
    if not isinstance(group, str) or not RUN_ID.fullmatch(group):
        return None
    records = _records(measured)
    if not records:
        return None
    if row_count(records) > MAX_ROWS:
        return None
    block: dict = {"v": 1, "group": group}
    session = run.get("session_id")
    if isinstance(session, str) and SESSION.fullmatch(session):
        block["session"] = session
    elif run.get("location") in ("cloud", "local"):
        block["location"] = run["location"]
    billing = run.get("billing")
    if isinstance(billing, str) and len(billing) <= 32:
        block["billing"] = billing
    if tags:
        block["tags"] = dict(tags)
    publisher = _publisher(records)
    if publisher is not None:
        block["publisher"] = publisher
    block["records"] = records
    readings = _readings(measured)
    if readings:
        block["readings"] = readings
    # `billing` sits after `session` in the port's own example; move it there.
    order = ("v", "group", "session", "billing", "location", "tags", "publisher",
             "records", "readings")
    block = {key: block[key] for key in order if key in block}
    if check_module.check(block) or check_module.conserves(block, measured):
        return None
    if base_bytes is not None and base_bytes + written_added(block) > SUMMARY_MAX_BYTES:
        return None
    return block
