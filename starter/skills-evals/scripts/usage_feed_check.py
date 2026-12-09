#!/usr/bin/env python3
"""The usage feed block's own checks: stdlib only, so it runs from a checkout
that holds nothing but `scripts/` (the private-skill ingest) and from the
harness.

`check(block)` holds a `usage_feed` block to version 1 of AI Usage's usage
feed port (ai-usage-dashboard `docs/ports/usage-feed.md`, pinned beside its
fixtures in test/fixtures/ports/usage-feed/): the exact key sets, types, caps,
tag patterns, the 16 KB compact size and the checks a schema cannot state (a
span ending before it starts, a model named twice, a record id used twice, a
time that is not a real date). `conserves(block, measured)` holds a block to
the `usage.measured` it was built from: for every role and model its input,
output and cache-read counts equal the measured ones, and its three cache-write
kinds add up to the measured cache-creation total.

Both return a list of short problem names, empty when the block passes. A
problem names a path and a rule, never a value, so it can go to a log.

Run directly it reads a summary file and prints the same, for a person:

    python3 scripts/usage_feed_check.py summary.json
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

MAX_RECORDS = 8
MAX_USAGE = 8
MAX_SPANS = 64
MAX_TAGS = 8
MAX_TAG_VALUE = 96
MAX_BLOCK_BYTES = 16384
MAX_CALLS = 100000
MAX_COUNT = 10 ** 12
MAX_DOLLARS = 10000

BLOCK_KEYS = {"v", "group", "session", "billing", "location", "tags",
              "publisher", "records", "readings"}
BLOCK_REQUIRED = {"v", "group", "records"}
RECORD_KEYS = {"id", "calls", "tags", "spans", "usage", "cost_usd"}
RECORD_REQUIRED = {"id", "calls", "spans"}
USAGE_KEYS = {"model", "tokens", "cost_usd"}
TOKEN_KEYS = ("input", "output", "cache_read", "cache_write_5m",
              "cache_write_1h", "cache_write")
PUBLISHER_KEYS = {"table", "token_points"}
READING_KEYS = {"at", "meter", "reader", "percent"}

GROUP = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
SESSION = re.compile(r"cse_[A-Za-z0-9]{8,80}")
TABLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
RECORD_ID = re.compile(r"[a-z][a-z0-9_-]{0,23}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,79}")
TAG_KEY = re.compile(r"[a-z][a-z0-9_]{0,23}")
LABEL = re.compile(r"[a-z][a-z0-9_]{0,23}")
# A lexical token, not a code shape: a tag value holds no control character
# and no line separator.
TAG_VALUE_BAD = re.compile("[\u0000-\u001f\u007f-\u009f  ]")
TIME = re.compile(
    r"([0-9]{4})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
    r"T([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])(\.[0-9]{1,3})?Z")
_BRACKET_SUFFIX = re.compile(r"\[.*\]$")
_DATE_SUFFIX = re.compile(r"-\d{8}$")


def model_key(model: str) -> str:
    """A model's name with a trailing bracketed suffix, then a trailing
    eight-digit date suffix, removed: the port's (and the collector's) rule
    for when two names are one model."""
    return _DATE_SUFFIX.sub("", _BRACKET_SUFFIX.sub("", model))


def count(value):
    """A token count as AI Usage's collector reads one (`Get-EvalCount`):
    absent or null is 0; a whole number from 0 to 1e12 is itself; anything
    else (a boolean, a string, a fraction, a number out of range) is None."""
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (not math.isfinite(value) or value != math.floor(value)):
        return None
    return int(value) if 0 <= value <= MAX_COUNT else None


def dollars(value):
    """Dollars as the collector reads them (`Get-EvalDollars`): a number from
    0 to 10000, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and 0 <= value <= MAX_DOLLARS else None


def _number(value, low, high) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and low <= value <= high)


def _integer(value, low, high) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and low <= value <= high


def _text(value, pattern) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def parse_time(value):
    """A port time as a datetime, or None when it is not one: UTC with a `Z`,
    to the second or the millisecond, and a real calendar date."""
    if not isinstance(value, str):
        return None
    match = TIME.fullmatch(value)
    if match is None:
        return None
    year, month, day, hour, minute, second, fraction = match.groups()
    try:
        return datetime(int(year), int(month), int(day), int(hour), int(minute),
                        int(second), int((fraction or ".")[1:].ljust(3, "0")) * 1000)
    except ValueError:
        return None


def compact_bytes(block) -> int:
    """The block's size as the port measures it: compact JSON, UTF-8, no
    escape JSON does not require."""
    return len(json.dumps(block, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _tags(tags, where: str, problems: list) -> None:
    if not isinstance(tags, dict):
        problems.append(f"{where}: not an object")
        return
    if len(tags) > MAX_TAGS:
        problems.append(f"{where}: more than {MAX_TAGS} tags")
    for key, value in tags.items():
        if not _text(key, TAG_KEY):
            problems.append(f"{where}: a tag key is out of shape")
        elif (not isinstance(value, str) or len(value) > MAX_TAG_VALUE
              or TAG_VALUE_BAD.search(value)):
            problems.append(f"{where}.{key}: a tag value is not one short line")


def _usage_entry(entry, where: str, problems: list) -> None:
    if not isinstance(entry, dict):
        problems.append(f"{where}: not an object")
        return
    extra, missing = set(entry) - USAGE_KEYS, {"model", "tokens"} - set(entry)
    if extra or missing:
        problems.append(f"{where}: keys are not exactly the port's")
    if "model" in entry and not _text(entry["model"], MODEL):
        problems.append(f"{where}.model: out of shape")
    tokens = entry.get("tokens")
    if "tokens" in entry:
        if not isinstance(tokens, dict) or set(tokens) - set(TOKEN_KEYS):
            problems.append(f"{where}.tokens: not an object of the port's token types")
        elif not all(_integer(v, 0, MAX_COUNT) for v in tokens.values()):
            problems.append(f"{where}.tokens: a count is not a whole number in range")
    if "cost_usd" in entry and not _number(entry["cost_usd"], 0, MAX_DOLLARS):
        problems.append(f"{where}.cost_usd: out of range")


def _record(record, where: str, problems: list) -> None:
    if not isinstance(record, dict):
        problems.append(f"{where}: not an object")
        return
    extra, missing = set(record) - RECORD_KEYS, RECORD_REQUIRED - set(record)
    if extra or missing:
        problems.append(f"{where}: keys are not exactly the port's")
    if "id" in record and not _text(record["id"], RECORD_ID):
        problems.append(f"{where}.id: out of shape")
    if "calls" in record and not _integer(record["calls"], 0, MAX_CALLS):
        problems.append(f"{where}.calls: not a whole number in range")
    if "tags" in record:
        _tags(record["tags"], f"{where}.tags", problems)
    if "cost_usd" in record and not _number(record["cost_usd"], 0, MAX_DOLLARS):
        problems.append(f"{where}.cost_usd: out of range")
    spans = record.get("spans")
    if "spans" in record:
        if not isinstance(spans, list) or not 1 <= len(spans) <= MAX_SPANS:
            problems.append(f"{where}.spans: not 1 to {MAX_SPANS} spans")
        else:
            for index, span in enumerate(spans):
                _span(span, f"{where}.spans[{index}]", problems)
    usage = record.get("usage")
    if "usage" in record:
        if not isinstance(usage, list) or not 1 <= len(usage) <= MAX_USAGE:
            problems.append(f"{where}.usage: not 1 to {MAX_USAGE} entries")
        else:
            for index, entry in enumerate(usage):
                _usage_entry(entry, f"{where}.usage[{index}]", problems)
            names = [model_key(e["model"]) for e in usage
                     if isinstance(e, dict) and _text(e.get("model"), MODEL)]
            if len(names) != len(set(names)):
                problems.append(f"{where}.usage: a model is named twice (model-twice)")


def _span(span, where: str, problems: list) -> None:
    if not isinstance(span, list) or len(span) != 2:
        problems.append(f"{where}: not a pair of times")
        return
    start, end = parse_time(span[0]), parse_time(span[1])
    if start is None or end is None:
        problems.append(f"{where}: a time is not a real UTC time with a Z")
    elif end < start:
        problems.append(f"{where}: the span ends before it starts (span-order)")


def check(block) -> list:
    """The problems that keep `block` from being a version 1 feed block, as
    short names (path and rule, never a value). Empty means it is one."""
    problems: list = []
    if not isinstance(block, dict):
        return ["usage_feed: not an object"]
    extra, missing = set(block) - BLOCK_KEYS, BLOCK_REQUIRED - set(block)
    if extra or missing:
        problems.append("usage_feed: keys are not exactly the port's")
    if "v" in block and not (isinstance(block["v"], int) and not isinstance(block["v"], bool)
                             and block["v"] == 1):
        problems.append("usage_feed.v: not 1")
    if "group" in block and not _text(block["group"], GROUP):
        problems.append("usage_feed.group: out of shape")
    if "session" in block and not _text(block["session"], SESSION):
        problems.append("usage_feed.session: out of shape")
    if "billing" in block and not (isinstance(block["billing"], str) and len(block["billing"]) <= 32):
        problems.append("usage_feed.billing: not a short string")
    if "location" in block and block["location"] not in ("cloud", "local"):
        problems.append("usage_feed.location: not cloud or local")
    if "tags" in block:
        _tags(block["tags"], "usage_feed.tags", problems)
    if "publisher" in block:
        publisher = block["publisher"]
        if not isinstance(publisher, dict) or set(publisher) != PUBLISHER_KEYS:
            problems.append("usage_feed.publisher: keys are not exactly the port's")
        else:
            if not _text(publisher["table"], TABLE):
                problems.append("usage_feed.publisher.table: out of shape")
            if not _number(publisher["token_points"], 0, 10 ** 9):
                problems.append("usage_feed.publisher.token_points: out of range")
    records = block.get("records")
    if "records" in block:
        if not isinstance(records, list) or len(records) > MAX_RECORDS:
            problems.append(f"usage_feed.records: not a list of at most {MAX_RECORDS}")
        else:
            for index, record in enumerate(records):
                _record(record, f"usage_feed.records[{index}]", problems)
            ids = [r["id"] for r in records
                   if isinstance(r, dict) and _text(r.get("id"), RECORD_ID)]
            if len(ids) != len(set(ids)):
                problems.append("usage_feed.records: an id is used twice (record-id-twice)")
    if "readings" in block:
        readings = block["readings"]
        if not isinstance(readings, list):
            problems.append("usage_feed.readings: not a list")
        else:
            for index, reading in enumerate(readings):
                _reading(reading, f"usage_feed.readings[{index}]", problems)
    if not problems:
        try:
            size = compact_bytes(block)
        except (TypeError, ValueError):
            return ["usage_feed: not JSON"]
        if size > MAX_BLOCK_BYTES:
            problems.append(f"usage_feed: over {MAX_BLOCK_BYTES} bytes as compact JSON (size)")
    return problems


def _reading(reading, where: str, problems: list) -> None:
    if not isinstance(reading, dict) or set(reading) != READING_KEYS:
        problems.append(f"{where}: keys are not exactly the port's")
        return
    if parse_time(reading["at"]) is None:
        problems.append(f"{where}.at: not a real UTC time with a Z")
    if not (_text(reading["meter"], LABEL) and _text(reading["reader"], LABEL)):
        problems.append(f"{where}: a label is out of shape")
    if not _number(reading["percent"], 0, 100):
        problems.append(f"{where}.percent: out of range")


# ---------------------------------------------------------------------------
# Conservation: the block against the `usage.measured` it was built from.

def role_models(role):
    """One `usage.measured.<role>` block's token counts by model, with names
    merged as the collector merges them: `{model_key: [input, output,
    cache_read, cache_write_total]}`. None when the role names no model, or a
    name or a count is not one the collector reads (it then files the role by
    its dollars, and a block says the same by giving the record no `usage`)."""
    models = role.get("models") if isinstance(role, dict) else None
    if not isinstance(models, dict) or not models:
        return None
    merged: dict = {}
    for name in sorted(models):
        counts = models[name]
        if not _text(name, MODEL) or not isinstance(counts, dict):
            return None
        figures = [count(counts.get(field)) for field in
                   ("input_tokens", "output_tokens", "cache_read_input_tokens",
                    "cache_creation_input_tokens")]
        if None in figures:
            return None
        mine = merged.setdefault(model_key(name), [0, 0, 0, 0])
        for slot, figure in enumerate(figures):
            mine[slot] += figure
    return merged


def conserves(block, measured) -> list:
    """The ways `block` does not carry `measured` (a summary's
    `usage.measured`) exactly: a record without a role, a role with tokens and
    no record, a model whose input, output or cache-read count differs, or
    whose three cache-write kinds do not add up to the measured cache-creation
    total. Empty means every token is accounted for."""
    if not isinstance(block, dict) or not isinstance(measured, dict):
        return ["not objects"]
    records = block.get("records")
    if not isinstance(records, list):
        return ["usage_feed.records: not a list"]
    problems: list = []
    seen = set()
    for record in records:
        role = record.get("id") if isinstance(record, dict) else None
        seen.add(role)
        if not isinstance(role, str) or not isinstance(measured.get(role), dict):
            problems.append("a record names no role of the measured usage")
            continue
        wanted = role_models(measured[role])
        entries = record.get("usage") if isinstance(record, dict) else None
        if entries is None:
            if wanted is not None:
                problems.append(f"{role}: the role has token counts and the record has no usage")
            continue
        if wanted is None:
            problems.append(f"{role}: the record has usage and the role has no readable token counts")
            continue
        got: dict = {}
        for entry in entries if isinstance(entries, list) else ():
            tokens = entry.get("tokens") if isinstance(entry, dict) else None
            if not isinstance(tokens, dict) or not isinstance(entry.get("model"), str):
                problems.append(f"{role}: an entry is not readable")
                continue
            mine = got.setdefault(model_key(entry["model"]), [0, 0, 0, 0])
            for slot, names in enumerate((("input",), ("output",), ("cache_read",),
                                          ("cache_write_5m", "cache_write_1h", "cache_write"))):
                mine[slot] += sum(tokens.get(name, 0) for name in names
                                  if isinstance(tokens.get(name, 0), int))
        if got != wanted:
            problems.append(f"{role}: the block's tokens differ from the measured ones")
    for role, value in measured.items():
        if (role not in seen and isinstance(role, str) and RECORD_ID.fullmatch(role)
                and role_models(value) is not None):
            problems.append(f"{role}: the role has token counts and the block has no record")
    return problems


def problems_in_summary(doc) -> list:
    """What is wrong with a summary's `usage_feed` block: `check`, then
    `conserves` against the summary's own `usage.measured`. Empty when the
    summary has no block."""
    if not isinstance(doc, dict) or "usage_feed" not in doc:
        return []
    block = doc["usage_feed"]
    problems = check(block)
    if problems:
        return problems
    usage = doc.get("usage")
    measured = usage.get("measured") if isinstance(usage, dict) else None
    return conserves(block, measured)


def main(argv: list) -> int:
    if len(argv) != 1:
        print("usage: usage_feed_check.py <summary.json>", file=sys.stderr)
        return 2
    try:
        doc = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"unreadable: {type(error).__name__}", file=sys.stderr)
        return 2
    if not isinstance(doc, dict) or "usage_feed" not in doc:
        print("no usage_feed block")
        return 0
    problems = problems_in_summary(doc)
    for problem in problems:
        print(problem)
    print("ok" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
