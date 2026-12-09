"""Print the weekly revenue report."""

import sys

from pipeline.aggregate import revenue_by_day
from pipeline.ingest import read_events

WINDOW_DAYS = 7


def main(path):
    events = read_events(path)
    totals = revenue_by_day(events)
    days = list(totals)[-WINDOW_DAYS:]
    print(f"Revenue, last {WINDOW_DAYS} days")
    for day in days:
        print(f"  {day}  ${totals[day] / 100:,.2f}")
    print(f"  total  ${sum(totals.values()) / 100:,.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
