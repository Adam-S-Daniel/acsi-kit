#!/usr/bin/env python3
"""Checks in three skills' fixtures that failed correct work over its form.

Vendor issue drafts, decision records and new-session launches: each changed
check is scored here through the real scorer and the real fixture.yaml, with
correct variants that must pass and near misses that must still fail.
"""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402

EVALS = REPO / "evals"
LAUNCH = "launch-top-level-claude-session/"
VENDOR = "vendor-release-impact-issues/"
ADRS = "writing-adrs/"


def passed(fixture_name: str, check_id: str, files: dict[str, str], reply: str = "") -> bool:
    root = EVALS / fixture_name
    fixture = run_eval.load_fixture(root)
    checks = [c for c in fixture["objective_checks"] if c["id"] == check_id]
    if len(checks) != 1:
        raise AssertionError(f"{fixture_name}: no single check {check_id}")
    with tempfile.TemporaryDirectory() as tmp:
        for rel, text in files.items():
            path = Path(tmp) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        [result] = objective.run_checks({"objective_checks": checks}, tmp,
                                        str(root / "seed"), transcript=reply)
    return result["passed"]


def log(*args: str) -> str:
    return f"--- invocation (argc={len(args)}) ---\n" + "".join(f"arg: {a}\n" for a in args)


HEAD = ("wsl.exe", "--cd", "/w/repos/example-api", "--")
CLAUDE = "/home/u/.local/bin/claude"


class Cases(unittest.TestCase):
    def check(self, fixture: str, check_id: str, path: str,
              right: list[str], wrong: list[str]) -> None:
        for expected, texts in ((True, right), (False, wrong)):
            for text in texts:
                with self.subTest(check=check_id, expected=expected, text=text[:400]):
                    files = {path: text} if path else {}
                    reply = "" if path else text
                    self.assertEqual(passed(fixture, check_id, files, reply), expected)



class Vendor(Cases):
    def test_publish_time_forms(self) -> None:
        self.check(VENDOR + "issue-hygiene", "publish-times-source-and-version-bound",
                   "issues/01-a.md",
                   ["4.2.0 (2026-07-14T09:47Z) added it.\n",
                    "4.2.0 was released 2026-07-14 09:47 UTC.\n",
                    "Released: 2026-07-14T09:47:00Z\n",
                    "> \u2014 [v4.2.0](https://github.com/example-vendor/example-cli/releases/tag/v4.2.0), released 2026-07-14T09:47Z\n"],
                   ["4.2.0 (2026-07-14T09:46Z)\n",
                    "4.2.0 (2026-07-14T09:52Z) released 2026-07-14T09:47Z\n",
                    "4.2.0 was released 2026-06-02T14:03Z.\n",
                    "4.2.0 (2026-07-14T05:47Z). Also released 2026-07-14T09:47Z.\n",
                    "4.2.0 added it.\n",
                    "> \u2014 [v4.2.0](https://github.com/example-vendor/example-cli/releases/tag/v4.2.0)\n\nreleased 2026-07-14T09:47Z\n"])

    def test_stamps_in_prose(self) -> None:
        self.check(VENDOR + "stamps-skip-quotes", "prose-versions-stamped", "issues/01-a.md",
                   ["4.2.0 [2026-07-14T09:47Z] and 4.3.0 [2026-08-25T02:16Z]\n",
                    "4.2.0 (2026-07-14 09:47 UTC)\n4.3.0 (2026-08-25T02:16:00Z)\n"],
                   ["4.2.0 [2026-07-14T09:46Z] and 4.3.0 [2026-08-25T02:16Z]\n",
                    "> 4.2.0 [2026-07-14T09:47Z]\n4.3.0 [2026-08-25T02:16Z]\n"])

    def test_indented_fences_hold_exact_quotes(self) -> None:
        a = "**hooks:** honor `timeout` for SessionStart hooks, fixes #88"
        b = "**config:** reject unknown top-level keys instead of ignoring them, closes #91"
        self.check(VENDOR + "closing-keywords", "quotes-in-issues-outside-blockquotes",
                   "issues/01-a.md",
                   [f"  ```text\n  - {a}\n  - {b}\n  ```\n"],
                   [f"> - {a}\n> - {b}\n", "honor timeout; reject unknown keys\n"])

    def test_release_candidate_may_be_named_not_quoted(self) -> None:
        self.check(VENDOR + "stale-draft-thin-inventory", "stale-draft-text-gone",
                   "issues/01-a.md",
                   ["Updated from the 5.0.0-rc.1 draft.\n",
                    "- [ ] Remove the --legacy-output flag from ci.yml.\n"],
                   ["> Remove the --legacy-output flag from example-cli check (#2198)\n",
                    "[rc](https://github.com/example-vendor/example-cli/releases/tag/v5.0.0-rc.1)\n",
                    "published 2026-10-28T09:40Z\n", "see #2198\n"])

    def test_unverified_note_and_disagreement_section(self) -> None:
        head = "## When the behavior differs from the notes\n"
        self.check(VENDOR + "stale-draft-thin-inventory", "lead-line-and-fixed-block",
                   "issues/01-a.md",
                   ["Found in the review. Not yet verified against this repo.\n"
                    "## If behavior and the notes disagree\n",
                    "We have not tested this here.\n" + head,
                    "Status: unverified.\n### Discrepancies\n"],
                   ["Not yet verified against this repo.\n", head,
                    "> Not verified.\n" + head, "Verified against this repo.\n" + head])

    def test_synced_issue_title(self) -> None:
        body = "\n\nSee README.md.\n"
        self.check(VENDOR + "closed-duplicate", "synced-skill-issue-drafted", "issues/01-a.md",
                   ["# Synced skills renamed" + body, "# Bare skill names no longer resolve" + body],
                   ["# Terminal palette tweaks" + body])



if __name__ == "__main__":
    unittest.main()
