"""The table index: which weight table prices an instant, and at what dollar rate.

`data/index.json` sits beside the `weights/` folder (not in it, because
`list_tables()` lists every file there). It is `{"schema": 1, "tables": [...]}`
with one entry per table that prices, in order of `effective`, each
`{"id", "effective", "usd_per_point"}`: `effective` is a UTC instant written
`YYYY-MM-DDTHH:MM:SS[.ffffff]Z`, and `usd_per_point` is the dollars one point is
worth for a record that has no token counts. A table prices what happens from
its `effective` instant on, so adding an entry never changes an earlier week.
Released tables and index entries are never edited.
"""
from __future__ import annotations

import bisect
import json
import math
import os
from datetime import datetime, timezone
from importlib import resources

from .table import list_tables

SCHEMA = 1
ENTRY_KEYS = {"id", "effective", "usd_per_point"}


def _utc(value, where: str) -> datetime:
    """An aware datetime, or an ISO 8601 string that names its zone, as UTC."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError(f"{where}: not an ISO 8601 instant: {value!r}") from None
    if not isinstance(value, datetime):
        raise ValueError(f"{where}: expected a datetime or an ISO 8601 string, got {value!r}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{where}: {value.isoformat()!r} names no time zone; give a UTC instant")
    return value.astimezone(timezone.utc)


def _effective(entry: dict, where: str) -> datetime:
    raw = entry["effective"]
    if not isinstance(raw, str) or not raw.endswith("Z"):
        raise ValueError(f"{where}: effective must be a UTC instant ending in Z, got {raw!r}")
    return _utc(raw, f"{where}.effective")


def validate_index(doc, check_ids: bool = True) -> dict:
    """Return the index when it is sound, else raise ValueError saying what is wrong.

    Sound: schema 1; at least one entry; each entry has exactly `id`, `effective`
    and `usd_per_point`; `effective` instants strictly increase (so they are
    sorted and unique); ids are unique and, when `check_ids`, name a packaged
    weight table; every `usd_per_point` is a finite number above zero.
    """
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"unsupported index schema {doc.get('schema') if isinstance(doc, dict) else doc!r}; expected {SCHEMA}")
    entries = doc.get("tables")
    if not isinstance(entries, list) or not entries:
        raise ValueError("index: tables must be a non-empty list")
    known = set(list_tables()) if check_ids else None
    seen: set[str] = set()
    previous: datetime | None = None
    for n, entry in enumerate(entries):
        where = f"index entry {n}"
        if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
            raise ValueError(f"{where}: needs exactly {', '.join(sorted(ENTRY_KEYS))}, got {entry!r}")
        tid = entry["id"]
        if not isinstance(tid, str) or not tid:
            raise ValueError(f"{where}: id must be a non-empty string, got {tid!r}")
        where = f"index entry {tid}"
        if tid in seen:
            raise ValueError(f"{where}: duplicate id")
        seen.add(tid)
        if known is not None and tid not in known:
            raise ValueError(f"{where}: no such weight table (packaged: {', '.join(sorted(known))})")
        rate = entry["usd_per_point"]
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
            raise ValueError(f"{where}: usd_per_point must be a finite number above zero, got {rate!r}")
        when = _effective(entry, where)
        if previous is not None and when <= previous:
            raise ValueError(f"{where}: effective {entry['effective']} is not after the entry before it (entries must be sorted and unique)")
        previous = when
    return doc


def load_index(name_or_path=None) -> dict:
    """Load and validate the packaged index, or an index file by path."""
    if name_or_path is None:
        text = resources.files("usage_weights").joinpath("data", "index.json").read_text(encoding="utf-8")
    else:
        with open(os.fspath(name_or_path), encoding="utf-8") as fh:
            text = fh.read()
    return validate_index(json.loads(text))


def table_for(instant, index=None) -> str:
    """The id of the table that prices `instant`: the last entry whose `effective` is not after it.

    `instant` is an aware datetime or an ISO 8601 string that names its zone
    (`Z` or an offset); a time with no zone is refused rather than guessed.
    `index` is an index document (default: the packaged one). Raises ValueError
    before the first entry's `effective`.
    """
    doc = load_index() if index is None else validate_index(index, check_ids=False)
    when = _utc(instant, "instant")
    entries = doc["tables"]
    starts = [_effective(e, e["id"]) for e in entries]
    pos = bisect.bisect_right(starts, when)
    if pos == 0:
        raise ValueError(f"instant {when.isoformat()} is before the first table's effective {entries[0]['effective']}; no table prices it")
    return entries[pos - 1]["id"]
