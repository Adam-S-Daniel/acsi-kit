"""Sum revenue per day."""

from collections import defaultdict


def dedupe(events):
    seen = set()
    unique = []
    for event in events:
        key = (event["id"], event["status"], event["amount_cents"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(event)
    return unique


def revenue_by_day(events):
    totals = defaultdict(int)
    for event in events:
        if event["status"] == "paid":
            totals[event["day"]] += event["amount_cents"]
    return dict(sorted(totals.items()))
