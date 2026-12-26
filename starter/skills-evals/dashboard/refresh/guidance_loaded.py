#!/usr/bin/env python3
"""Whether this project thread was given the owner's fleet guidance (dashboard/tasks/refresh.md, step 6).

From 2026-12-23 new project threads ran their conversation outside the container. The guidance was
installed on the container's disk as before and no thread read it, for a day, with nothing to say so
(_agent-guidance#854): every record of a load is written by a hook inside the session, and those hooks
had stopped too. The daily refresh is a new project thread, so it can tell. The session passes the
check value it was given; this helper compares it with the one installed on the disk.

Usage: python3 -I dashboard/refresh/guidance_loaded.py <the 8-hex value the session was given, or none>

Prints `GUIDANCE: 0` when they match. Otherwise it prints `GUIDANCE: 1` and writes one line for the
coordinator to $REFRESH_WORK/guidance_loaded.txt (default /tmp/dashboard-refresh); a stale copy of that
file is removed on a match. It never prints the installed value, which would let a session report a
value it was not given. Exits 2 on an argument that is neither form.
"""
import os
import re
import sys
from pathlib import Path

VALUE = re.compile(r"[0-9a-f]{8}")
CHECK_LINE = re.compile(r"^fleet-guidance check value: ([0-9a-f]{8})\r?$", re.MULTILINE)


def installed_value(home: Path):
    """The check value in the user-level instructions file on this disk, or None."""
    try:
        found = CHECK_LINE.search((home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None
    return found.group(1) if found else None


def fault(given: str, installed):
    """What is wrong, in one line, or None."""
    if given != "none" and given == installed:
        return None
    if given == "none":
        where = ("is installed on the container's disk but was not loaded" if installed
                 else "is not installed in the container and was not loaded")
        return f"Today's dashboard refresh thread started without the fleet guidance: it {where}."
    if installed is None:
        return ("Today's dashboard refresh thread was given fleet guidance, but none is installed in "
                "the container.")
    return ("Today's dashboard refresh thread was given a different version of the fleet guidance than "
            "the one installed in the container.")


def main(argv) -> int:
    if len(argv) != 2 or not (argv[1] == "none" or VALUE.fullmatch(argv[1])):
        print("usage: guidance_loaded.py <8-hex check value|none>", file=sys.stderr)
        return 2
    out = Path(os.environ.get("REFRESH_WORK") or "/tmp/dashboard-refresh") / "guidance_loaded.txt"
    line = fault(argv[1], installed_value(Path(os.environ["HOME"])))
    if line is None:
        out.unlink(missing_ok=True)
        print("GUIDANCE: 0")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"{line} Other new project threads are likely the same. Background: "
                   "https://github.com/Adam-S-Daniel/_agent-guidance/issues/854\n", encoding="utf-8")
    print("GUIDANCE: 1")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
