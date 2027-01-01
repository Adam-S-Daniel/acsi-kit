#!/usr/bin/env python3
"""Record how full the dashboard's file store is and say when it needs attention
(dashboard/README.md "Refresh", step 5b).

usage: store_usage.py '<list_assets usage, json>' [<ISO time of the reading, default now>]
       store_usage.py --mark

The argument is the `usage` object `list_assets` returns: {"files", "bytes", "max_files",
"max_bytes"}. It is appended to $DASHBOARD_HOME/inputs/store_usage.jsonl, which build.py reads.
Prints `STORE: 1` and writes $REFRESH_WORK/store_usage.txt for the coordinator when
scripts/store_space.py finds a problem that was not sent in the last 7 days, else `STORE: 0`.
`--mark`, run after sending, records the send.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import store_space  # noqa: E402

RESEND = timedelta(days=7)


def parse_usage(text: str) -> dict[str, int]:
    try:
        usage = json.loads(text)
    except ValueError:
        usage = None
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in store_space.FIELDS) \
            or not usage["max_files"] or not usage["max_bytes"]:
        sys.exit("STOP: pass the `usage` object list_assets returned: whole numbers for "
                 + ", ".join(store_space.FIELDS) + ".")
    return {k: usage[k] for k in store_space.FIELDS}


def main(argv: list[str]) -> None:
    home_text = os.environ.get("DASHBOARD_HOME")
    if not home_text:
        sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder")
    home = Path(home_text)
    sent = home / "watch" / "store_usage_sent.json"
    note = Path(os.environ.get("REFRESH_WORK") or "/tmp/dashboard-refresh") / "store_usage.txt"
    ledger = home / "inputs" / "store_usage.jsonl"
    if argv == ["--mark"]:
        last = json.loads(ledger.read_text(encoding="utf-8").splitlines()[-1])
        sent.write_text(json.dumps({"at": last["at"]}) + "\n", encoding="utf-8")
        print("marked")
        return
    if len(argv) not in (1, 2):
        sys.exit(__doc__)
    at = datetime.fromisoformat(argv[1].replace("Z", "+00:00")) if len(argv) == 2 else datetime.now(timezone.utc)
    if at.tzinfo is None:
        sys.exit("the time needs a time zone")
    at = at.astimezone(timezone.utc)
    reading = {"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), **parse_usage(argv[0])}
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(reading) + "\n")
    readings = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    found = store_space.problem(readings, at)
    if found and sent.exists() and at - store_space.when(json.loads(sent.read_text(encoding="utf-8"))) < RESEND:
        found = None
    if found:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(f"{found}. When it is full the daily refresh can no longer publish. Old files can be deleted "
                        "only with the owner's yes, because a deleted file cannot be brought back; how the first "
                        "cleanup chose them: dashboard/README.md, \"When the file store fills up\".\n", encoding="utf-8")
    else:
        note.unlink(missing_ok=True)
    print(f"STORE: {1 if found else 0}")


if __name__ == "__main__":
    main(sys.argv[1:])
