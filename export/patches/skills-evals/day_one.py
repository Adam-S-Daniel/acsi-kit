"""What a brand-new account would be told is broken (DECISIONS "A first day, run end to end").

export/tests/test_day_one.py runs the shipped workflows' steps on a new
account's state. Once they ran, the first explorer build would have opened two
issues about things that are not wrong:

1. The front page has no story, because the kit ships no `explorer/tour.yml`.
   A cross-check may now name a file it needs, and is left out without it.
2. Three skills "may be older than shown": `evals/agent-made-origins.yml`
   traced them past the source owner's own copies, and an adopter's history has
   other commits. The adopter's file starts with no row.

Runs on the substituted tree, and fails the export when a text it edits moves.
"""

from __future__ import annotations

import re
from pathlib import Path


def _sub(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"day_one: {rel}: expected 1 occurrence, found {text.count(old)}: {old[:70]!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def apply(root: Path, ctx) -> None:
    _sub(root, "evals/cross-checks.yml",
         "    since: 2027-01-01\n    relation: subset\n    left:\n      # With no story left the document",
         "    since: 2027-01-01\n    # Left out of a run until this file exists.\n    needs_file: explorer/tour.yml\n"
         "    relation: subset\n    left:\n      # With no story left the document")
    _sub(root, "scripts/cross_checks.py",
         "        checks = load_checks(args.checks)\n",
         "        checks = [c for c in load_checks(args.checks)\n"
         "                  if \"needs_file\" not in c or Path(c[\"needs_file\"]).is_file()]\n")

    rel = "evals/agent-made-origins.yml"
    path = root / rel
    text, n = re.subn(r"^floors:\n.*?(?=^# Looked at and new)",
                      "# None yet: add a row when a skill of yours began somewhere else.\nskills: []\n\n",
                      path.read_text(encoding="utf-8"), flags=re.M | re.S)
    text, m = re.subn(r"# Each row was traced by hand on 2026-12-03 past", "# Each row is traced by hand past", text)
    if (n, m) != (1, 1):
        raise SystemExit(f"day_one: {rel}: its rows or its comment moved")
    path.write_text(text, encoding="utf-8")
    _sub(root, "test/issues/test_issue_agent_made.py",
         "        rows = agent_made.load_traced()\n        self.assertTrue(rows)\n",
         "        rows = agent_made.load_traced()  # empty until you trace one\n")
