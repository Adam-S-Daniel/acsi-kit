#!/usr/bin/env python3
"""account_week.py: the adopter's allowance week, in skills-evals' evals/account-week.yml.

    account_week.py check <their file> <the kit's starter file>
    account_week.py write <their file> <the kit's starter file> \\
        --reset "Mon 13:00" --zone IANA_NAME [--now YYYY-MM-DDTHH:MM:SSZ]

The export ships the source owner's calendar (their reset day, the resets they
pressed, the first cost week). `check` exits 0 when their file holds none of
those, 1 when it still does or is missing, 2 when it cannot be read. `write`
replaces it: `anchor` and `cost_start` are the last weekly reset at or before
now, worked out from the day and time the account resets on in their zone, with
no reset history. `rate_periods` (Anthropic's offers, not the owner's) are
kept. Needs PyYAML and, for `write`, a time zone database.
"""
import argparse
import sys
import zoneinfo
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

WEEK = timedelta(days=7)
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
STAMP = "%Y-%m-%dT%H:%M:%SZ"

HEADER = """\
# Your account's allowance week. harness/account_week.py reads this file; the
# allowance guard and the dashboard's cost weeks take the week from it. The
# kit's bootstrap wrote it (regenerate.sh account-week, from WEEKLY_RESET and
# TIME_ZONE in fleet.env); change it here from now on.
#
# anchor: one weekly reset of your allowance, in UTC; the others are whole
# weeks from it. Update it if your account's reset moves.
# manual_resets: weekly-limit resets you pressed, oldest first, each a quoted
# UTC time like anchor.
# cost_start: the first cost week of the dashboard, a whole number of weeks
# from anchor.
# rate_periods: when the plan's limits counted use at a share of the usual
# rate (Anthropic's offers). Keep past ones, or those weeks' figures change.
"""


class AccountWeekError(Exception):
    pass


def load(path: Path) -> dict:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise AccountWeekError(f"{path.name} cannot be read as YAML") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("manual_resets"), list):
        raise AccountWeekError(f"{path.name} is not an account week file")
    return doc


def still_shipped(theirs: dict, kit: dict) -> bool:
    """Whether any of the source owner's own values is left. A re-export can
    move one of them, so any one of the three counts."""
    return (theirs.get("anchor") == kit["anchor"] or theirs.get("cost_start") == kit["cost_start"]
            or any(r in kit["manual_resets"] for r in theirs["manual_resets"]))


def last_reset(reset: str, zone: str, now: datetime) -> datetime:
    """The last weekly reset at or before `now`, in UTC. The account's reset is
    a fixed UTC time, so it is taken from the next one (the one the usage page
    shows) and counted back in whole weeks, across any clock change."""
    try:
        day, clock = reset.split()
        weekday = next(i for i, name in enumerate(DAYS) if day.lower() in (name, name[:3]))
        at = datetime.strptime(clock, "%H:%M").time()
    except (ValueError, StopIteration):
        raise AccountWeekError(f"WEEKLY_RESET {reset!r} is not a day and a 24-hour time, such as Mon 13:00") from None
    try:
        tz = zoneinfo.ZoneInfo(zone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        raise AccountWeekError(f"python3 cannot load TIME_ZONE {zone!r}; install the tzdata package") from None
    today = now.astimezone(tz).date()
    days = (today + timedelta(days=n) for n in range(9))
    upcoming = (datetime.combine(d, at, tz).astimezone(timezone.utc) for d in days if d.weekday() == weekday)
    moment = next(m for m in upcoming if m > now)
    while moment > now:
        moment -= WEEK
    return moment


def render(start: datetime, rate_periods: list) -> str:
    stamp = start.strftime(STAMP)
    text = f'{HEADER}anchor: "{stamp}"\nmanual_resets: []\ncost_start: "{stamp}"\n'
    if rate_periods:
        text += "rate_periods:\n" + "".join(
            f'  - from: "{p["from"]}"\n    until: "{p["until"]}"\n    share: {p["share"]}\n' for p in rate_periods)
    return text


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check", "write"))
    parser.add_argument("file", type=Path)
    parser.add_argument("kit_file", type=Path)
    parser.add_argument("--reset")
    parser.add_argument("--zone")
    parser.add_argument("--now")
    args = parser.parse_args(argv)
    try:
        kit = load(args.kit_file)
        theirs = load(args.file) if args.file.exists() else None
        if args.command == "check":
            return 1 if theirs is None or still_shipped(theirs, kit) else 0
        if not args.reset or not args.zone:
            parser.error("write needs --reset and --zone")
        now = (datetime.strptime(args.now, STAMP).replace(tzinfo=timezone.utc) if args.now
               else datetime.now(timezone.utc))
        start = last_reset(args.reset, args.zone, now)
        args.file.write_text(render(start, (theirs or kit).get("rate_periods") or []), encoding="utf-8")
        print(f"account week: your weeks start {start.strftime(STAMP)} and every 7 days from it")
        return 0
    except AccountWeekError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
