"""The account's allowance week, defined once (skills-evals#1265, section 4.7).

`evals/account-week.yml` holds the facts: the `anchor` (one weekly
reset; the others are whole weeks from it), the `manual_resets` the owner
pressed, the `cost_start` of the dashboard's cost weeks and, optionally, the
`rate_periods` in which the plan's limits counted use at a share of the usual
rate (`rate_share`). This module
reads it, holds it to its shape, and offers the week functions the readers
need. They had been four copies of the same facts: scripts/allowance_guard.py,
scripts/forecast_catch_up.py, dashboard/build.py and the explorer's
impact.js, which honored the pressed reset in two of the four.

Each function reads the module's `CALENDAR` when it is called, so a test that
needs another calendar patches `CALENDAR` (never a reader's copy). Which
readers honor a pressed reset stays as each had it: `week_start` and
`resets_between` take it, `scheduled_week_start` and `next_reset` do not
(the forecast and the guard count the pressed reset; the "next scheduled
reset" the status and the dashboard show never did, by design).

Pressed reset, defined once (`pressed_resets`): the weekly meter falls to at
most `PRESSED_FALL_TO` percent from at least `PRESSED_FALL_BY` points higher,
its `resets_at` (rounded to the minute) is the same before and after, and the
next reading is below the reading before the fall. It is listed when a
calendar reset lies between the reading before the fall and the one after it,
with `PRESSED_SLACK` of slack. The forecast's own rule for a fall
(scripts/forecast_catch_up.py `with_resets`) does not change.

Stdlib and PyYAML only: the guard runs in workflows beside the harness.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

#: The committed calendar, beside the budget and the schedule.
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "evals" / "account-week.yml"
KEYS = ("anchor", "manual_resets", "cost_start")
#: Optional, so a copy of the file from before them still loads: no period,
#: and every pressed reset fell to 0.
RATE_PERIODS = "rate_periods"
RESET_LEVELS = "reset_levels"
RATE_PERIOD_KEYS = ("from", "until", "share")
WEEK = timedelta(days=7)

#: A pressed reset's meter falls to at most this many percent...
PRESSED_FALL_TO = 1.0
#: ...from at least this many points higher.
PRESSED_FALL_BY = 5.0
#: A calendar reset within this of the two readings around the fall lists it.
PRESSED_SLACK = timedelta(minutes=5)

_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


class CalendarError(ValueError):
    """The calendar file is unusable; the message names the key and the rule,
    never a value from the file."""


@dataclass(frozen=True)
class Calendar:
    anchor: datetime
    manual_resets: tuple
    cost_start: datetime
    #: (from, until, share) of each `rate_periods` row, in time order.
    rate_periods: tuple = ()
    #: (reset, percent) of each pressed reset that did not clear the meter.
    reset_levels: tuple = ()

    def document(self) -> dict:
        """The calendar as the explorer's data document carries it
        (`calendar`): UTC ISO stamps, nothing else. The rate periods are not
        in it: the points the document carries already have them applied."""
        return {"anchor": _iso(self.anchor), "manual_resets": [_iso(t) for t in self.manual_resets],
                "cost_start": _iso(self.cost_start)}


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp(value, key: str) -> datetime:
    if not isinstance(value, str) or not _STAMP.fullmatch(value):
        raise CalendarError(f"{key} must be a quoted UTC time shaped YYYY-MM-DDTHH:MM:SSZ")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise CalendarError(f"{key} is not a real time") from None


def _rate_periods(rows) -> tuple:
    if not isinstance(rows, list):
        raise CalendarError(f"{RATE_PERIODS} must be a list")
    out = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(RATE_PERIOD_KEYS):
            raise CalendarError(f"each {RATE_PERIODS} row must have exactly the keys "
                                + ", ".join(RATE_PERIOD_KEYS))
        start, stop = (_stamp(row[key], f"{RATE_PERIODS} {key}") for key in ("from", "until"))
        share = row["share"]
        if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0 < share <= 1:
            raise CalendarError(f"{RATE_PERIODS} share must be a number above 0 and at most 1")
        if start >= stop or out and start < out[-1][1]:
            raise CalendarError(f"{RATE_PERIODS} rows must end after they start, in time order, "
                                "with no overlap")
        out.append((start, stop, float(share)))
    return tuple(out)


def _reset_levels(rows, resets: tuple) -> tuple:
    if not isinstance(rows, dict):
        raise CalendarError(f"{RESET_LEVELS} must be a mapping")
    out = []
    for key, level in rows.items():
        at = _stamp(key, RESET_LEVELS)
        if at not in resets:
            raise CalendarError(f"each {RESET_LEVELS} key must be one of manual_resets")
        if isinstance(level, bool) or not isinstance(level, (int, float)) or not 0 < level < 100:
            raise CalendarError(f"{RESET_LEVELS} must be percents above 0 and below 100")
        out.append((at, float(level)))
    return tuple(sorted(out))


def parse(raw) -> Calendar:
    """A Calendar from the file's mapping, or CalendarError."""
    if not isinstance(raw, dict) or set(raw) - {RATE_PERIODS, RESET_LEVELS} != set(KEYS):
        raise CalendarError("the account week file must be a mapping of exactly " + ", ".join(KEYS)
                            + f" and, optionally, {RATE_PERIODS} and {RESET_LEVELS}")
    anchor = _stamp(raw["anchor"], "anchor")
    cost_start = _stamp(raw["cost_start"], "cost_start")
    manual = raw["manual_resets"]
    if not isinstance(manual, list):
        raise CalendarError("manual_resets must be a list")
    resets = tuple(_stamp(v, "manual_resets") for v in manual)
    if list(resets) != sorted(set(resets)):
        raise CalendarError("manual_resets must be in time order, with no repeats")
    if (anchor - cost_start) % WEEK:
        raise CalendarError("cost_start must be a whole number of weeks from anchor")
    return Calendar(anchor, resets, cost_start, _rate_periods(raw.get(RATE_PERIODS, [])),
                    _reset_levels(raw.get(RESET_LEVELS, {}), resets))


def load(path: Path = DEFAULT_PATH) -> Calendar:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        raise CalendarError("the account week file cannot be read") from None
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError:
        raise CalendarError("the account week file is not valid YAML") from None
    return parse(raw)


CALENDAR = load()


def anchor() -> datetime:
    return CALENDAR.anchor


def manual_resets() -> tuple:
    return CALENDAR.manual_resets


def cost_start() -> datetime:
    return CALENDAR.cost_start


def document() -> dict:
    return CALENDAR.document()


def rate_share(t: datetime) -> float:
    """The share of the usual rate at which use at `t` counts toward the plan's
    limits: a `rate_periods` row's `share` inside it, else 1. Token-based points
    are at the usual rate, so points charged for work at `t` are multiplied by
    this, and a meter rise at `t` divided by it is at the usual rate."""
    return next((share for start, stop, share in CALENDAR.rate_periods if start <= t < stop), 1.0)


def mean_rate_share(t0: datetime, t1: datetime) -> float:
    """`rate_share` averaged over the time from `t0` to `t1` (`rate_share(t0)`
    for an empty span): for an amount spread over a week."""
    if t1 <= t0:
        return rate_share(t0)
    less = sum((1 - share) * max(timedelta(0), min(t1, stop) - max(t0, start)) / (t1 - t0)
               for start, stop, share in CALENDAR.rate_periods)
    return 1.0 - less


def scheduled_week_start(t: datetime) -> datetime:
    """The last scheduled weekly reset at or before `t`: the anchor plus whole
    weeks. Defined before the anchor too (the weeks run backward)."""
    return CALENDAR.anchor + WEEK * ((t - CALENDAR.anchor) // WEEK)


def next_reset(now: datetime) -> datetime:
    """The next scheduled weekly reset after `now`. A pressed reset does not
    move it."""
    return CALENDAR.anchor + ((now - CALENDAR.anchor) // WEEK + 1) * WEEK


def week_start(now: datetime, manual: bool = True) -> datetime:
    """When the allowance week holding `now` began: its last scheduled reset,
    or with `manual` a reset the owner pressed since then, at or before
    `now` (the pressed one starts the window at that instant for the rest of
    its week)."""
    start = scheduled_week_start(now)
    if not manual:
        return start
    return max([start] + [r for r in CALENDAR.manual_resets if start <= r <= now])


def first_reset_at_or_after(since: datetime) -> datetime:
    """The first scheduled weekly reset at or after `since`, never before the
    anchor."""
    start = CALENDAR.anchor
    if since > start:
        start += WEEK * -((start - since) // WEEK)
    return start


def resets_between(t0: datetime, t1: datetime) -> list:
    """Every reset strictly between two readings: the weekly one at or before
    `t1`, and each pressed one."""
    weekly = scheduled_week_start(t1)
    return [r for r in (weekly, *CALENDAR.manual_resets) if t0 < r < t1]


def reset_level(reset: datetime) -> float:
    """The percent the meter read right after `reset`: 0, or what a pressed
    reset that did not clear it left (`reset_levels`)."""
    return next((level for at, level in CALENDAR.reset_levels if at == reset), 0.0)


def manual_reset_within(start: datetime, stop: datetime) -> bool:
    """Whether the owner pressed a reset strictly inside (`start`, `stop`)."""
    return any(start < r < stop for r in CALENDAR.manual_resets)


def week_starts(start: datetime, now: datetime) -> list:
    """The cost weeks from `start` that have begun by `now`, oldest first;
    none when `now` is before `start`."""
    out = [start]
    while out[-1] + WEEK <= now:
        out.append(out[-1] + WEEK)
    return out if now >= start else []


def cost_weeks(now: datetime) -> list:
    return week_starts(CALENDAR.cost_start, now)


# --- The pressed reset ----------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """One reading of the weekly meter: when, percent used (0 to 100), and the
    `resets_at` the meter named, if it did."""
    at: datetime
    percent: float
    resets_at: datetime | None = None


@dataclass(frozen=True)
class PressedReset:
    before: Reading
    after: Reading
    listed: bool


def _minute(moment: datetime | None):
    """`moment` rounded to the nearest minute, or None."""
    if moment is None:
        return None
    return (moment + timedelta(seconds=30)).replace(second=0, microsecond=0)


def reset_listed(before_at: datetime, after_at: datetime,
                 calendar: Calendar | None = None) -> bool:
    """Whether the calendar has a reset (the scheduled weekly one or a
    pressed one in `manual_resets`) between two readings, `PRESSED_SLACK` of
    slack on each side. The one test of "listed": `pressed_resets` marks each
    fall with it, and the allowance guard asks it of every fall it reads
    through (scripts/allowance_guard.py `reset_carry`)."""
    cal = calendar or CALENDAR
    lo, hi = before_at - PRESSED_SLACK, after_at + PRESSED_SLACK
    weekly = cal.anchor + WEEK * ((hi - cal.anchor) // WEEK)
    return any(lo <= r <= hi for r in (weekly, *cal.manual_resets))


def pressed_resets(readings, calendar: Calendar | None = None) -> list:
    """Every pressed reset the readings show, oldest first, each marked
    `listed` when the calendar has a reset between its two readings.

    A fall counts when the meter goes to at most PRESSED_FALL_TO percent from
    at least PRESSED_FALL_BY points higher, `resets_at` is the same before and
    after (rounded to the minute: a weekly reset moves it), and the reading
    after the fall is below the one before it (a one-reading dip that comes
    back is a misread). The last reading cannot confirm a fall, so a fall at
    the very end is not reported yet."""
    cal = calendar or CALENDAR
    rows = sorted(readings, key=lambda r: r.at)
    out = []
    for i in range(1, len(rows) - 1):
        before, after, nxt = rows[i - 1], rows[i], rows[i + 1]
        if after.percent > PRESSED_FALL_TO or before.percent - after.percent < PRESSED_FALL_BY:
            continue
        if before.resets_at is None or after.resets_at is None \
                or _minute(before.resets_at) != _minute(after.resets_at):
            continue
        if not nxt.percent < before.percent:
            continue
        out.append(PressedReset(before, after, reset_listed(before.at, after.at, cal)))
    return out


def unlisted_resets(readings, calendar: Calendar | None = None) -> list:
    """The pressed resets the calendar does not list."""
    return [p for p in pressed_resets(readings, calendar) if not p.listed]
