#!/usr/bin/env python3
"""How full a claude.ai artifact's file store is, and whether that needs attention.

The ACSI Dashboard keeps every uploaded dataset file, so its store only grows. On 2026-12-31 it was
83% full, two weeks from refusing the daily refresh's uploads, and nothing had read the number
(skills-evals#1617). dashboard/refresh/store_usage.py records one reading per refresh and
dashboard/build.py puts what `problem` returns on the dashboard's waiting list.

A reading is {"at": ISO UTC, "files", "bytes", "max_files", "max_bytes"}, the last four as the
artifact's `list_assets` answers them under `usage`.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

FIELDS = ("files", "bytes", "max_files", "max_bytes")
#: Warn at this share of either limit, or when the recent pace fills it within WARN_DAYS.
WARN_SHARE = 0.9
WARN_DAYS = 30
#: The pace is measured over the readings of this many days.
PACE_WINDOW = timedelta(days=7)
#: A last reading older than two daily refreshes and a margin means the step stopped running.
READ_MAX_AGE = timedelta(hours=50)


def when(reading: dict) -> datetime:
    return datetime.fromisoformat(reading["at"].replace("Z", "+00:00"))


def days_left(readings: Sequence[dict], unit: str) -> float | None:
    """Days until `unit` ("bytes" or "files") reaches its limit; None without a day of readings or growth.

    Only increases count, so a cleanup between two readings does not hide the pace.
    """
    last = readings[-1]
    recent = [r for r in readings if when(last) - when(r) <= PACE_WINDOW]
    span = (when(last) - when(recent[0])) / timedelta(days=1)
    added = sum(max(0, b[unit] - a[unit]) for a, b in zip(recent, recent[1:]))
    if span < 1 or not added:
        return None
    return max(0, last["max_" + unit] - last[unit]) / (added / span)


def problem(readings: Sequence[dict], now: datetime) -> str | None:
    """One sentence on what is wrong with the store, or None. No readings at all is not a problem:
    a dashboard that never recorded one does not use this check."""
    if not readings:
        return None
    readings = sorted(readings, key=when)
    last = readings[-1]
    if now - when(last) > READ_MAX_AGE:
        return f"The dashboard's file storage was last checked on {when(last):%Y-%m-%d}, so nobody knows how full it is"
    shares = {u: last[u] / last["max_" + u] for u in ("bytes", "files")}
    left = {u: d for u in shares if (d := days_left(readings, u)) is not None}
    if max(shares.values()) < WARN_SHARE and min(left.values(), default=WARN_DAYS) >= WARN_DAYS:
        return None
    # Name the limit that is reached first; without a pace, the fuller one.
    unit = min(left, key=left.__getitem__) if left else max(shares, key=shares.__getitem__)
    text = f"The dashboard's file storage is {shares[unit]:.0%} full" + (" by number of files" if unit == "files" else "")
    return text + (f", about {int(left[unit])} days from the limit at the last week's pace" if unit in left else "")
