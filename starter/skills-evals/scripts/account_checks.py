#!/usr/bin/env python3
"""The account checks (skills-evals#1265 phase 4 step 2, #1274 W5): what the
loop's own accounting says against what the account export and the meter say,
as numbers in `checks/account.json` on the results branch.

    account_checks.py --export-dir <dir> --feed-name <name> --results <tree> \
        [--meter-history <csv>] --out <file> [--now <ISO time>]

Inputs: the account export folder (AI Usage's `usage-hourly.json`, the port
pinned in test/fixtures/ports/account-export/), the name of the export's feed
that holds this loop's eval runs (`ACCOUNT_FEED_NAME`; no default), the results
checkout the census job already makes, the meter history CSV
(`ts_utc,meter_name,percent,resets_at`; the usage endpoint's whole-percent
readings) and `evals/account-week.yml`. Output, numbers and week labels only:

    {"schema": 1, "generated_at": "...Z",
     "eval_points": {"week": "2026-11-30", "loop": 8.45, "ai_usage": 8.44} | null,
     "calendar": {"unlisted_resets": 0} | {"unlisted_resets": null},
     "account_ratio": {"days": 7, "low": 0.8, "high": 0.9},
     "loop_ratio": {"days": 28, "points": 31.5, "low": 0.8, "high": 0.9}}

Stdlib plus the repo's own harness modules (PyYAML for the calendar, the
vendored usage-weights package for prices and meter bounds). No network, no
model call, no clock but `--now`.

EVAL POINTS, on one clock. `week` is the newest cost week (Monday 17:00 UTC to
the next, `evals/account-week.yml` `cost_start`; the week of `dashboard/build.py`,
which a pressed reset never moves) that the export covers in full, while the
export says `complete`. `loop` is worked out here from `usage.measured`, never
from a stored block: every trial summary under `routine-results/` billed to the
subscription goes through `harness/usage_feed.build` afresh; each record's
tokens are shared among its spans by duration in whole numbers (the port's
rule), each share is filed at its span's end hour and priced at the table the
export says it priced that hour at (`tables`), unscaled, so the two sums differ
only in what they counted; at the table the guard charged then, when the lock
does not accept the export's. An entry the table does not price, and a record with no
`usage`, are priced at their `cost_usd` over `evals/budget.yml`
`legacy_usd_per_point`; one with neither adds nothing. `ai_usage` is the sum of
`feeds.<name>.by_hour` over the same hours. This is not `run_points` as the
explorer shows it: the explorer files a whole run in the week it fired, prices a
multi-model role's writes unsplit and prices some runs whole from their scored
rows' dollars (skills-evals#1265 section 4.6).

PRESSED RESETS. `calendar.unlisted_resets` counts the pressed resets the meter
history shows in the last UNLISTED_DAYS days that the calendar does not list
(`harness/account_week.py`, the one definition). Nothing is filed for it.

THE TWO RATIOS (information only: the guard never reads them). Each is the
meter's rise over the logged points of the same hours, on a rolling window.
The rise is summed stretch by stretch: a stretch is a run of readings that
never falls; a weekly or listed pressed reset between two readings, or a fall
with none listed (an unlisted press), ends a stretch, and after a listed reset
the next one starts from a zero reading at the reset (the way
scripts/forecast_catch_up.py `with_resets` does). A window that crosses a
reset therefore gives the same rise as the same use with none.
A stretch's rise is its last reading less its first, with the range the
package's `delta_bounds` gives for the usage endpoint's readings; `low` and
`high` are two standard errors either side of the sum, each reading's rounding
taken as independent and uniform within the range `reading_bounds` gives it
(adding up every stretch's hard bounds would be too wide to read).
Logged points are at the usual rate, while the meter counts use at a share of it
during a `rate_periods` row of the calendar, so each logged hour takes its share
(`counted`) before a ratio is made: the ratio then reads the same in and out of
such a period. `eval_points` compares two sums at the usual rate, so neither does.
A ratio whose window holds under MIN_RISE points of rise, or no logged
points, has `low` and `high` null.

  * `account_ratio`: the trailing 7 days of the export, every hour.
  * `loop_ratio`: the trailing 28 days, only the runs of whole hours in which
    the feed's points are at least LOOP_SHARE of the logged points, pooled;
    `points` is the rise those stretches hold. The export keeps open weeks
    only, so hours before its `from` cannot qualify.

Exit 0 and the file written; 1 with one named line and nothing written when an
input is missing, stale or malformed (the message names the rule, never a
value); 2 on a bad command line.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))
sys.path.insert(0, str(HERE))

SCHEMA = 1
EXPORT_FILE = "usage-hourly.json"
#: The export is read only while it is this fresh (`generated_at`): the collector
#: rewrites it every 30 minutes, and a ratio over a stale one would lack the
#: newest hours' points.
MAX_EXPORT_AGE = timedelta(hours=36)
ACCOUNT_DAYS = 7
LOOP_DAYS = 28
#: An hour belongs to a loop stretch when the feed holds at least this share of its logged points.
LOOP_SHARE = 0.8
#: A ratio over less meter rise than this is null: whole-percent readings cannot say more.
MIN_RISE = 20.0
#: How many standard errors either side of the ratio `low` and `high` lie.
SE_COUNT = 2
#: The meter history is searched for unlisted resets this far back.
UNLISTED_DAYS = 28
#: A summary file bigger than this is not read (the ingester's cap is 64 KiB).
MAX_SUMMARY_BYTES = 1 << 20
HOUR = timedelta(hours=1)
WEEK = timedelta(days=7)
READER = "usage_endpoint"
METER = "seven_day"
SHIPPED_KEYS = ("schema", "generated_at", "eval_points", "calendar", "account_ratio", "loop_ratio")
_HOUR = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:00:00Z")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_FEED = re.compile(r"[a-z][a-z0-9-]{0,31}")


class AccountError(ValueError):
    """An input is missing, stale or malformed. The message names the rule,
    never a value from a file."""


# --- time -------------------------------------------------------------------------


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(text) -> datetime:
    """A UTC time shaped `YYYY-MM-DDTHH:MM:SSZ`, or AccountError."""
    if not isinstance(text, str) or not _TIME.fullmatch(text):
        raise AccountError("a time is not shaped YYYY-MM-DDTHH:MM:SSZ")
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise AccountError("a time is not a real time") from None


def _hour_start(epoch_seconds: int) -> datetime:
    return datetime.fromtimestamp(epoch_seconds - epoch_seconds % 3600, timezone.utc)


# --- the export --------------------------------------------------------------------


@dataclass(frozen=True)
class Export:
    generated_at: datetime
    start: datetime
    end: datetime
    complete: bool
    logged: dict
    feeds: dict
    tables: tuple = ()  # (from, table id), oldest first


def _hours(raw, key: str) -> dict:
    if not isinstance(raw, dict):
        raise AccountError(f"{key} must be a mapping of hours to points")
    out = {}
    for hour, points in raw.items():
        if not isinstance(hour, str) or not _HOUR.fullmatch(hour):
            raise AccountError(f"{key} has a key that is not the start of a UTC hour")
        if isinstance(points, bool) or not isinstance(points, (int, float)) \
                or not math.isfinite(points) or points < 0:
            raise AccountError(f"{key} has points that are not a number from 0 up")
        out[_parse(hour)] = float(points)
    return out


def read_export(directory: Path, now: datetime) -> Export:
    """The export's `usage-hourly.json`, held to the pinned port's shape (the
    keys this script reads) and to MAX_EXPORT_AGE, or AccountError."""
    try:
        raw = json.loads((Path(directory) / EXPORT_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise AccountError("the export folder has no usage-hourly.json") from None
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        raise AccountError("usage-hourly.json cannot be read as JSON") from None
    if not isinstance(raw, dict) or raw.get("schema") != 1:
        raise AccountError("usage-hourly.json is not schema 1")
    for key in ("generated_at", "from", "to", "complete", "logged", "feeds"):
        if key not in raw:
            raise AccountError(f"usage-hourly.json has no {key}")
    generated = _parse(raw["generated_at"])
    if not isinstance(raw["complete"], bool):
        raise AccountError("usage-hourly.json complete must be true or false")
    if now - generated > MAX_EXPORT_AGE:
        raise AccountError("usage-hourly.json is older than the export's age limit")
    feeds = raw["feeds"]
    if not isinstance(feeds, dict):
        raise AccountError("usage-hourly.json feeds must be a mapping")
    parsed = {}
    for name, feed in feeds.items():
        if not isinstance(name, str) or not _FEED.fullmatch(name) or not isinstance(feed, dict):
            raise AccountError("usage-hourly.json has a feed that is not a named mapping")
        parsed[name] = _hours(feed.get("by_hour"), "a feed's by_hour")
    tables = raw.get("tables", [])
    if not isinstance(tables, list) or not all(isinstance(t, dict) and isinstance(t.get("id"), str) for t in tables):
        raise AccountError("usage-hourly.json tables must be a list of named tables")
    priced = tuple(sorted((_parse(t.get("from")), t["id"]) for t in tables))
    return Export(generated, _parse(raw["from"]), _parse(raw["to"]), raw["complete"],
                  _hours(raw["logged"], "logged"), parsed, priced)


# --- the loop's own hourly points ------------------------------------------------------


def _split(total: int, weights: list) -> list:
    """`total` shared by weight in whole numbers that add up to it: the
    cumulative floor, the last part taking the rest (the port's rule; the
    publisher's `harness/usage_feed._split` is the same function)."""
    whole, run, given, out = sum(weights), 0, 0, []
    for index, weight in enumerate(weights):
        run += weight
        upto = total if index == len(weights) - 1 else total * run // whole
        out.append(upto - given)
        given = upto
    return out


def block_hours(block: dict, usd_per_point: float, price) -> dict:
    """{epoch hour start: points} of one usage feed block: each record's
    entries shared among its spans by duration, each share filed at its span's
    end hour. `price(model, tokens, hour)` is the points of a model's token counts
    at the table that prices that hour, or None for a model it does not price."""
    import usage_feed  # noqa: PLC0415 (harness/, on sys.path above)
    out: dict = {}
    for record in block["records"]:
        spans = [(usage_feed.parse_epoch_ms(a), usage_feed.parse_epoch_ms(b))
                 for a, b in record["spans"]]
        weights = [max(1, end - start) for start, end in spans]
        whole = sum(weights)
        parts = []
        if "usage" in record:
            for entry in record["usage"]:
                tokens = {k: entry["tokens"].get(k, 0) for k in
                          ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h",
                           "cache_write")}
                paid = entry.get("cost_usd", 0)
                if sum(tokens.values()) > 0 or paid > 0:
                    parts.append((entry["model"], tokens, paid))
        elif record.get("cost_usd", 0) > 0 and record["calls"] > 0:
            parts.append((None, {}, record["cost_usd"]))
        for model, tokens, paid in parts:
            shares = {k: _split(v, weights) for k, v in tokens.items()}
            for at, (_, end) in enumerate(spans):
                hour = int(end // 1000)
                hour -= hour % 3600
                points = None
                if model is not None:
                    points = price(model, {k: s[at] for k, s in shares.items()}, hour)
                if points is None:
                    points = (paid * weights[at] / whole) / usd_per_point if paid > 0 else 0.0
                out[hour] = out.get(hour, 0.0) + points
    return out


def table_pricer(tables: tuple = ()):
    """`price(model, tokens, hour)`: the all-models points of a model's token
    counts (unscaled) at the table `tables` (the export's, oldest first) names
    for `hour` (epoch seconds), else the table charged then, or None for a model that table does not price (the port's
    reader rule: a guess by family does not count)."""
    import allowance_points  # noqa: PLC0415 (harness/, on sys.path above)

    accepted = {row["id"] for row in allowance_points.table_index()["tables"]}

    def price(model, tokens, hour):
        at = datetime.fromtimestamp(hour, timezone.utc)
        table_id = next((name for start, name in reversed(tables) if start <= at), None)
        if table_id not in accepted:
            table_id = allowance_points.charged_table(at)
        return allowance_points.entry_points(model, tokens, table_id=table_id)

    return price


def loop_hours(results: Path, usd_per_point: float, tables: tuple = ()) -> dict:
    """{hour start: points} of every trial summary under `routine-results/`
    billed to the subscription, from a usage feed block built afresh from its
    `usage.measured` (`harness/usage_feed.build`)."""
    import usage_feed  # noqa: PLC0415
    price = table_pricer(tables)
    root = Path(results) / "routine-results"
    if not root.is_dir():
        raise AccountError("the results checkout has no routine-results")
    total: dict = {}
    for path in sorted(root.rglob("summary.json")):
        try:
            if path.is_symlink() or path.stat().st_size > MAX_SUMMARY_BYTES:
                continue
            summary = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError, RecursionError):
            continue
        usage = summary.get("usage") if isinstance(summary, dict) else None
        measured = usage.get("measured") if isinstance(usage, dict) else None
        block = usage_feed.build(measured, summary.get("run"), usage_feed.tags_from_summary(summary))
        if block is None or block.get("billing") != "subscription":
            continue
        for hour, points in block_hours(block, usd_per_point, price).items():
            total[hour] = total.get(hour, 0.0) + points
    return {datetime.fromtimestamp(h, timezone.utc): p for h, p in total.items()}


def legacy_rate(budget_path: Path | None = None) -> float:
    import budget  # noqa: PLC0415 (harness/)
    try:
        rate = budget.load_budget(budget_path)[budget.LEGACY_RATE]
    except (OSError, budget.BudgetError, KeyError):
        raise AccountError("evals/budget.yml cannot be read for its legacy rate") from None
    return float(rate)


# --- eval points -----------------------------------------------------------------------


def covered_week(export: Export, now: datetime):
    """The start of the newest cost week the export holds in full (it begins at
    or after the export's `from` and ends by its `to` and `now`), or None."""
    import account_week  # noqa: PLC0415
    end = min(now, export.end)
    for start in reversed(account_week.cost_weeks(end)):
        if start >= export.start and start + WEEK <= end:
            return start
    return None


def eval_points(export: Export, feed: str, loop: dict, week: datetime) -> dict:
    if feed not in export.feeds:
        raise AccountError("the export has no feed with the name given in ACCOUNT_FEED_NAME")
    hours = [week + HOUR * i for i in range(168)]
    return {"week": week.date().isoformat(),
            "loop": sum(loop.get(h, 0.0) for h in hours),
            "ai_usage": sum(export.feeds[feed].get(h, 0.0) for h in hours)}


# --- the meter ---------------------------------------------------------------------------


def read_meter(path: Path) -> list:
    """The `seven_day` readings of the meter history CSV as `account_week.Reading`s,
    oldest first. A row that is not a reading is skipped."""
    import account_week  # noqa: PLC0415
    rows = []
    try:
        with Path(path).open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not {"ts_utc", "meter_name", "percent"} <= set(reader.fieldnames):
                raise AccountError("the meter history needs ts_utc, meter_name and percent")
            for row in reader:
                if row.get("meter_name") != METER:
                    continue
                try:
                    at = _parse(row["ts_utc"])
                    percent = float(row["percent"])
                    resets = row.get("resets_at") or None
                    resets_at = _parse(resets) if resets else None
                except (AccountError, ValueError, TypeError):
                    continue
                if math.isfinite(percent) and 0 <= percent <= 100:
                    rows.append(account_week.Reading(at, percent, resets_at))
    except (OSError, UnicodeDecodeError, csv.Error):
        raise AccountError("the meter history cannot be read") from None
    return sorted(rows, key=lambda r: r.at)


@dataclass(frozen=True)
class Stretch:
    """A run of meter readings with no fall and no reset inside: from `start`
    to `end` the meter rose by `rise` points (its middle) with `variance`."""
    start: datetime
    end: datetime
    rise: float
    variance: float


def _stretch(first, last) -> Stretch | None:
    """The stretch from `first` to `last`, each a (time, percent) pair."""
    import allowance_points  # noqa: PLC0415
    if last[0] <= first[0]:
        return None
    low, high = allowance_points.delta_range(first[1], last[1], READER)
    widths = [b - a for a, b in (allowance_points.reading_range(p, READER) for p in (first[1], last[1]))]
    return Stretch(first[0], last[0], (low + high) / 2, sum(w * w / 12 for w in widths))


def stretches(readings: list, start: datetime, end: datetime) -> list:
    """The stretches of the readings from `start` to `end`. A reset the calendar
    lists, between two readings, ends a stretch and the next begins at the reset,
    at zero or at what a partial one left (`reset_level`); a fall with none listed ends one and the next begins
    at the lower reading."""
    import account_week  # noqa: PLC0415
    rows = [r for r in readings if start <= r.at <= end]
    out, first, prev = [], None, None
    for row in rows:
        if prev is None:
            first = (row.at, row.percent)
        else:
            resets = account_week.resets_between(prev.at, row.at)
            if resets or row.percent < prev.percent:
                found = _stretch(first, (prev.at, prev.percent))
                if found:
                    out.append(found)
                first = (max(resets), account_week.reset_level(max(resets))) if resets else (row.at, row.percent)
        prev = row
    if prev is not None:
        found = _stretch(first, (prev.at, prev.percent))
        if found:
            out.append(found)
    return out


def _logged_in(logged: dict, spans: list) -> float:
    """The logged points inside the (start, end) spans. An hour a span holds only
    part of gives that part of its points: a span runs from one meter reading to
    another, so its ends rarely fall on the hour, and the meter's rise counts the
    whole of it. Leaving part hours out nearly doubled the loop ratio, whose
    stretches are often an hour or two long."""
    total = 0.0
    for start, end in spans:
        hour = _hour_start(int(start.timestamp()))
        while hour < end:
            inside = min(end, hour + HOUR) - max(start, hour)
            total += logged.get(hour, 0.0) * (inside / HOUR)
            hour += HOUR
    return total


def counted(logged: dict) -> dict:
    """Logged points by hour as the plan's limits counted them: each hour's points
    times `account_week.rate_share` of the hour."""
    import account_week  # noqa: PLC0415
    return {hour: points * account_week.rate_share(hour) for hour, points in logged.items()}


def ratio_of(found: list, logged: dict) -> tuple:
    """(rise, low, high): the stretches' rise in points and the ratio's two-sigma
    range over the logged points of the same hours; low and high are None when
    the rise is under MIN_RISE or nothing was logged."""
    rise = sum(s.rise for s in found)
    points = _logged_in(logged, [(s.start, s.end) for s in found])
    if rise < MIN_RISE or points <= 0:
        return rise, None, None
    spread = SE_COUNT * math.sqrt(sum(s.variance for s in found))
    return rise, max(0.0, rise - spread) / points, (rise + spread) / points


def account_ratio(readings: list, export: Export, now: datetime) -> dict:
    end = min(now, export.end)
    _, low, high = ratio_of(stretches(readings, end - timedelta(days=ACCOUNT_DAYS), end),
                            counted(export.logged))
    return {"days": ACCOUNT_DAYS, "low": low, "high": high}


def loop_runs(export: Export, feed: str, end: datetime) -> list:
    """The runs of consecutive whole hours in the last LOOP_DAYS days in which
    the feed holds at least LOOP_SHARE of the logged points, as (start, end)."""
    first = end - timedelta(days=LOOP_DAYS)
    qualifying = sorted(h for h, points in export.logged.items()
                        if points > 0 and h >= first and h + HOUR <= end
                        and export.feeds[feed].get(h, 0.0) >= LOOP_SHARE * points)
    runs = []
    for hour in qualifying:
        if runs and runs[-1][1] == hour:
            runs[-1][1] = hour + HOUR
        else:
            runs.append([hour, hour + HOUR])
    return [(a, b) for a, b in runs]


def loop_ratio(readings: list, export: Export, feed: str, now: datetime) -> dict:
    found = []
    for start, stop in loop_runs(export, feed, min(now, export.end)):
        found += stretches(readings, start, stop)
    rise, low, high = ratio_of(found, counted(export.logged))
    return {"days": LOOP_DAYS, "points": rise, "low": low, "high": high}


def unlisted_count(readings: list, now: datetime) -> int:
    import account_week  # noqa: PLC0415
    recent = [r for r in readings if now - timedelta(days=UNLISTED_DAYS) <= r.at <= now]
    return len(account_week.unlisted_resets(recent))


# --- the file ------------------------------------------------------------------------------


def _number(value) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and value >= 0)


def _maybe(value) -> bool:
    return value is None or _number(value)


def _exact(value, keys: tuple) -> bool:
    return isinstance(value, dict) and set(value) == set(keys)


def problems(doc) -> list:
    """What keeps `doc` from being a `checks/account.json`: exact keys, numbers,
    counts, two time or day labels and nothing else. Empty when it passes; each
    entry names a path and a rule, never a value."""
    if not _exact(doc, SHIPPED_KEYS):
        return ["(root): the keys are not exactly " + ", ".join(SHIPPED_KEYS)]
    out = []
    if doc["schema"] != 1 or type(doc["schema"]) is not int:
        out.append("schema: must be 1")
    if not (isinstance(doc["generated_at"], str) and _TIME.fullmatch(doc["generated_at"])):
        out.append("generated_at: must be a UTC time to the second")
    points = doc["eval_points"]
    if points is not None:
        if not _exact(points, ("week", "loop", "ai_usage")):
            out.append("eval_points: the keys are not exactly week, loop, ai_usage")
        else:
            if not (isinstance(points["week"], str) and _DAY.fullmatch(points["week"])):
                out.append("eval_points.week: must be a day, YYYY-MM-DD")
            for key in ("loop", "ai_usage"):
                if not _number(points[key]):
                    out.append(f"eval_points.{key}: must be a number from 0 up")
    calendar = doc["calendar"]
    if not _exact(calendar, ("unlisted_resets",)):
        out.append("calendar: the key is not exactly unlisted_resets")
    elif calendar["unlisted_resets"] is not None and not (
            type(calendar["unlisted_resets"]) is int and calendar["unlisted_resets"] >= 0):
        out.append("calendar.unlisted_resets: must be a whole number from 0 up or null")
    for name, keys, days in (("account_ratio", ("days", "low", "high"), ACCOUNT_DAYS),
                             ("loop_ratio", ("days", "points", "low", "high"), LOOP_DAYS)):
        ratio = doc[name]
        if not _exact(ratio, keys):
            out.append(f"{name}: the keys are not exactly " + ", ".join(keys))
            continue
        if ratio["days"] != days or type(ratio["days"]) is not int:
            out.append(f"{name}.days: must be {days}")
        for key in keys[1:]:
            if not _maybe(ratio[key]):
                out.append(f"{name}.{key}: must be a number from 0 up or null")
        if (ratio["low"] is None) != (ratio["high"] is None):
            out.append(f"{name}: low and high are both numbers or both null")
        elif _number(ratio["low"]) and _number(ratio["high"]) and ratio["low"] > ratio["high"]:
            out.append(f"{name}: low is above high")
    return out


def build(export_dir: Path, feed: str, results: Path, meter_history: Path | None, now: datetime,
          budget_path: Path | None = None) -> dict:
    """The document, or AccountError. Without a meter history the unlisted count
    and both ratios are null; with an export that is not `complete` the week and
    both ratios are."""
    export = read_export(export_dir, now)
    if feed not in export.feeds:
        raise AccountError("the export has no feed with the name given in ACCOUNT_FEED_NAME")
    readings = read_meter(meter_history) if meter_history else None
    doc = {"schema": SCHEMA, "generated_at": _iso(now), "eval_points": None,
           "calendar": {"unlisted_resets": None if readings is None else unlisted_count(readings, now)},
           "account_ratio": {"days": ACCOUNT_DAYS, "low": None, "high": None},
           "loop_ratio": {"days": LOOP_DAYS, "points": None, "low": None, "high": None}}
    if readings is not None and export.complete:
        doc["account_ratio"] = account_ratio(readings, export, now)
        doc["loop_ratio"] = loop_ratio(readings, export, feed, now)
    week = covered_week(export, now) if export.complete else None
    if week is not None:
        rate = legacy_rate(budget_path)
        doc["eval_points"] = eval_points(export, feed, loop_hours(results, rate, export.tables), week)
    return doc


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--export-dir", type=Path, required=True)
    parser.add_argument("--feed-name", required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--meter-history", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--now", default=None, help="a UTC time, YYYY-MM-DDTHH:MM:SSZ (default: the clock)")
    args = parser.parse_args(argv)
    try:
        now = _parse(args.now) if args.now else datetime.now(timezone.utc).replace(microsecond=0)
        doc = build(args.export_dir, args.feed_name, args.results, args.meter_history, now)
        found = problems(doc)
        if found:
            raise AccountError("the document is not valid: " + "; ".join(found))
    except AccountError as error:
        print(f"account checks: {error}", file=sys.stderr)
        return 1
    except ImportError:
        print("account checks: a module the checks need is not installed (PyYAML)", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
