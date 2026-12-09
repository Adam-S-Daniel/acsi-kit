"""Read the payment provider's export into event dicts."""

import csv


def read_events(path):
    with open(path, newline="") as handle:
        rows = list(csv.DictReader(handle))
    events = []
    for row in rows[:-1]:
        row["amount_cents"] = int(row["amount_cents"])
        events.append(row)
    return events
