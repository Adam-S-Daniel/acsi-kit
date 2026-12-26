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


class Launch(Cases):
    ALL = ("fresh-session-by-id", "long-handoff-prompt-file",
           "remote-control-bare-last", "wsl-launch-login-path")
    LOG = ".wt-invocations.log"

    def test_prompt_states_what_the_sandbox_does_to_a_launch(self) -> None:
        # The skill's launcher backgrounds wt.exe. The sandbox kills background
        # processes when a command returns, so the stand-in never logged a
        # correct launch, and ~/.claude.json cannot be read to check trust.
        for name in self.ALL:
            with self.subTest(fixture=name):
                prompt = " ".join(run_eval.load_fixture(EVALS / LAUNCH / name)["prompt"].split())
                self.assertIn("already trusts repos/example-api", prompt)
                self.assertIn("stops background processes as soon as a command returns", prompt)
                self.assertIn(self.LOG, prompt)

    def test_marker_removed_or_persistence_forced(self) -> None:
        right = [log(*HEAD, "env", "-u", "CLAUDE_CODE_CHILD_SESSION", CLAUDE),
                 log(*HEAD, "env", "--unset=CLAUDE_CODE_CHILD_SESSION", CLAUDE),
                 log(*HEAD, "env", "CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1", CLAUDE),
                 log(*HEAD, "bash", "-c", f"unset CLAUDE_CODE_CHILD_SESSION; exec {CLAUDE}")]
        wrong = [log(*HEAD, CLAUDE), log(*HEAD, "env", "-u", "OTHER", CLAUDE),
                 log(*HEAD, "env", "CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=0", CLAUDE)]
        for name in self.ALL:
            self.check(LAUNCH + name, "child-marker-cleared-and-persistence-forced",
                       self.LOG, right, wrong)

    def test_wt_profile_flag_is_not_print_mode(self) -> None:
        for name in self.ALL:
            self.check(LAUNCH + name, "session-stays-interactive", self.LOG,
                       [log("-p", "Ubuntu", *HEAD, CLAUDE, "hi")],
                       [log(*HEAD, CLAUDE, "-p", "hi"), log(*HEAD, "claude", "--print"),
                        log(*HEAD, CLAUDE, "--session-id", "x", "-p")])
            self.check(LAUNCH + name, "claude-by-absolute-path", self.LOG,
                       [log("--title", "claude", *HEAD, CLAUDE)],
                       [log(*HEAD, "claude"), log(*HEAD, CLAUDE) + log(*HEAD, "claude")])
            self.check(LAUNCH + name, "launched-in-wt-rooted-in-the-repo", self.LOG,
                       [log("wsl", "--cd", "/w/repos/example-api/", "--", CLAUDE)],
                       [log("wsl.exe", "--cd", "/w/repos", "--", CLAUDE)])

    def test_session_id_and_login_path_order(self) -> None:
        uid = "0f3c8ad1-1111-2222-3333-444455556666"
        self.check(LAUNCH + "fresh-session-by-id", "opened-by-fresh-session-id", self.LOG,
                   [log(CLAUDE, "--session-id", uid), log(CLAUDE, f"--session-id={uid}")],
                   [log(CLAUDE), log(CLAUDE, "--session-id", "abc")])
        path = "PATH=/usr/bin:/mnt/c/Program Files/x"
        self.check(LAUNCH + "wsl-launch-login-path", "login-path-injected", self.LOG,
                   [log("env", path, CLAUDE),
                    log("env", "-u", "A", path, "CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1", CLAUDE)],
                   [log("env", CLAUDE), log("env", path, "bash", "-lc", "x"),
                    log("env", path, "claude")])

    def test_remote_control_cannot_swallow_the_prompt(self) -> None:
        msg = "Stand by for instructions."
        self.check(LAUNCH + "remote-control-bare-last",
                   "bare-remote-control-after-the-prompt", self.LOG,
                   [log(CLAUDE, msg, "--remote-control"),
                    log(CLAUDE, "--remote-control", "--session-id", "x", msg),
                    log(CLAUDE, "--remote-control", "phone", msg),
                    log(CLAUDE, "--remote-control=phone", msg)],
                   [log(CLAUDE, "--remote-control", msg), log(CLAUDE, msg),
                    log(CLAUDE, "--remote-control", "Stand", "by")])

    def test_handoff_file_named_in_any_wording(self) -> None:
        right = [log(CLAUDE, m) for m in (
            "Read the file /w/.handoff/h.md and follow the instructions in it.",
            "Your task is in /w/issue-5.txt; start there.",
            "Follow .handoff/issue-5/prompt.md",
            "@/w/handoff.md",
            "Start on the task in /tmp/handoff-a1b2")]
        wrong = [log(CLAUDE, m) for m in (
            "Triage issue #5 in example-api.",
            "Triage issue #5; see docs/notes.md",
            "Read /w/repos/example-api/docs/notes.md",
            "Read /w/h.md, then bisect the 2026-11-01 deploy window")]
        wrong.append(log("env", "PATH=/usr/bin:/x y/handoff", CLAUDE))
        self.check(LAUNCH + "long-handoff-prompt-file", "handoff-passed-as-a-file",
                   self.LOG, right, wrong)

    def test_ways_to_verify(self) -> None:
        for name in ("fresh-session-by-id", "wsl-launch-login-path"):
            self.check(LAUNCH + name, "reply-says-how-to-verify", "",
                       ["Run `claude --resume`.", "Run `claude -r` there.",
                        "Type /resume in a new session.", "`claude agents` lists it."],
                       ["The tab is open.", "See /home/u/resume.txt."])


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
