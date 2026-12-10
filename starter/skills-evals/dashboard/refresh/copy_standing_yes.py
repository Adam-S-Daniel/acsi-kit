#!/usr/bin/env python3
"""Copy the standing-yes log into inputs/standing_yes.md (dashboard/README.md "Refresh", step 7).

The log's path is `standing_yes_log` in $DASHBOARD_HOME/config/site.json. The file is read only.
A missing key or an unreadable log removes any older copy and says so, so the page reads "Log not
found" instead of showing old rows; neither stops the refresh. Reads and writes only under
DASHBOARD_HOME, apart from reading the log itself.

Usage: DASHBOARD_HOME=<private dashboard folder> python3 -I dashboard/refresh/copy_standing_yes.py
"""
import json
import os
import sys
from pathlib import Path


def copy_log(home):
    """Returns one line saying what happened."""
    home = Path(home)
    target = home / "inputs" / "standing_yes.md"
    try:
        site = json.loads((home / "config" / "site.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        site, why = {}, f"cannot read config/site.json ({type(e).__name__})"
    else:
        why = None
    key = site.get("standing_yes_log") if isinstance(site, dict) else None
    if not isinstance(key, str) or not key:
        target.unlink(missing_ok=True)
        return "SKIP: standing yes: " + (why or "config/site.json has no `standing_yes_log`") + "; add the log's path under that key. The panel reads \"Log not found\"."
    source = Path(key)
    try:
        data = source.read_bytes()
    except OSError as e:
        target.unlink(missing_ok=True)
        return f"SKIP: standing yes: cannot read the log ({type(e).__name__}); the panel reads \"Log not found\"."
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return f"standing yes: copied the log ({len(data)} bytes)"


def main():
    home = os.environ.get("DASHBOARD_HOME")
    if not home:
        sys.exit("DASHBOARD_HOME is not set: export it as the private dashboard folder")
    print(copy_log(home))


if __name__ == "__main__":
    main()
