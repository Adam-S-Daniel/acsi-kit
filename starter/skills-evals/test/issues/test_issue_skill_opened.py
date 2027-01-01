#!/usr/bin/env python3
"""Every trial summary records whether the arm OPENED the skill under test.

A review found most with-skill runs never loaded the one skill they had, so a
skill could be removed for "no benefit" when it was never opened. These tests
pin what counts as opened (harness/skill_opened.py), that an undeterminable
trial reads null and never false, and that the figure reaches the ingester,
the verdict document and the removal text without changing any verdict.

Hermetic: canned message arrays, a stand-in CLI, temporary trees; no model,
network or clock.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ISSUES = Path(__file__).resolve().parent
ROOT = ISSUES.parent.parent
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ISSUES))

import gates  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
import retire_skill as rs  # noqa: E402
import skill_opened  # noqa: E402
import test_issue_70_retirement as retirement  # noqa: E402
import test_issue_trial_prompt_cache as prompt_cache  # noqa: E402
from test_issue_routine_eval_ingest import STAMP, summary  # noqa: E402

SKILL = "demo-skill"


def call(name: str, args: dict, *, error: bool = False, ident: str = "t1") -> list:
    """One CLI call's `--verbose` array holding one tool call and its result."""
    return [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": ident, "name": name, "input": args}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": ident, "content": "x",
             "is_error": error}]}},
        {"type": "result", "result": "done", "is_error": False},
    ]


class DetectTests(unittest.TestCase):

    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ws)
        self.skill_md = self.ws / ".claude" / "skills" / SKILL / "SKILL.md"

    def detect(self, messages, **kw):
        return skill_opened.detect(messages, skill=SKILL, skill_md=self.skill_md,
                                   workspace=self.ws, **kw)

    def assertOpened(self, how, messages, **kw):
        self.assertEqual(self.detect(messages, **kw),
                         {"opened": True, "how": how, "reason": None})

    def assertNotOpened(self, messages, **kw):
        self.assertEqual(self.detect(messages, **kw),
                         {"opened": False, "how": None, "reason": None})

    def test_skill_tool_with_and_without_a_plugin_prefix(self):
        for name in (SKILL, f"some-plugin:{SKILL}"):
            self.assertOpened("skill-tool", [call("Skill", {"skill": name})])
        self.assertOpened("skill-tool", [call("Skill", {"skill": f"b:{SKILL}"})], bundle="b")
        # An in-place arm's other plugins may hold a skill of the same name.
        self.assertNotOpened([call("Skill", {"skill": f"other:{SKILL}"})], bundle="b")

    def test_reading_its_own_skill_md(self):
        rel = f".claude/skills/{SKILL}/SKILL.md"
        for name, args in (
                ("Read", {"file_path": str(self.skill_md)}),
                ("Read", {"file_path": rel}),
                ("Bash", {"command": f"cat {rel}"}),
                ("Bash", {"command": f"ls; sed -n '1,40p' {self.skill_md} | head"}),
                ("Bash", {"command": f"cd .claude/skills/{SKILL} && head -50 SKILL.md"}),
                ("Bash", {"command": "cat .claude/skills/*/SKILL.md"})):
            with self.subTest(args=args):
                self.assertOpened("read", [call(name, args)])
        # A directory change carries to the next shell call.
        self.assertOpened("read", [
            call("Bash", {"command": f"cd .claude/skills/{SKILL}"}),
            call("Bash", {"command": "cat SKILL.md"}, ident="t2")])

    def test_another_skill_or_file_is_not_opened(self):
        for name, args in (
                ("Skill", {"skill": "other-skill"}),
                ("Read", {"file_path": "skills/other-skill/SKILL.md"}),
                # A file of the same name the seed carries is not the arm's skill.
                ("Read", {"file_path": f"skills/{SKILL}/SKILL.md"}),
                ("Bash", {"command": f"ls .claude/skills/{SKILL}/SKILL.md"}),
                ("Bash", {"command": f"cat notes > .claude/skills/{SKILL}/SKILL.md"}),
                ("Bash", {"command": "echo hello"})):
            with self.subTest(args=args):
                self.assertNotOpened([call(name, args)])

    def test_no_tool_call_is_not_opened(self):
        self.assertNotOpened([[{"type": "result", "result": "done"}]])

    def test_a_call_that_failed_loaded_nothing(self):
        self.assertNotOpened([call("Skill", {"skill": SKILL}, error=True)])

    def test_a_missing_transcript_is_unknown_never_false(self):
        for messages in (None, [], [{"type": "result", "result": "done"}]):
            with self.subTest(messages=messages):
                self.assertEqual(self.detect(messages),
                                 skill_opened.unknown("no_transcript"))

    def test_a_slash_command_prompt_injects_the_body_without_a_tool_call(self):
        self.assertEqual(
            self.detect([[{"type": "result"}]], prompts=("fix it", f"/{SKILL} now")),
            skill_opened.unknown("prompt_invokes_skill"))
        self.assertNotOpened([[{"type": "result"}]], prompts=("/admin shows nothing",))

    def test_a_command_whose_files_cannot_be_read_off_it_is_unknown(self):
        for command in (f'cat "$DIR/{SKILL}/SKILL.md"',
                        "find . -name SKILL.md -exec cat {} +"):
            with self.subTest(command=command):
                self.assertEqual(self.detect([call("Bash", {"command": command})]),
                                 skill_opened.unknown("unresolved_command"))


# The stand-in CLI: a `--verbose` array in which the with arm calls the Skill
# tool; the without arm (no skill in its workspace) calls nothing.
CLI = '''\
import json, os, sys
if "--version" in sys.argv:
    print("9.9.9 (stand-in)")
    raise SystemExit(0)
events = []
if os.path.isdir(".claude/skills/cache-skill"):
    events = [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Skill",
         "input": {"skill": "cache-skill"}}]}}]
events.append({"type": "result", "is_error": False, "result": "done", "usage": {},
               "total_cost_usd": 0, "num_turns": 1, "duration_ms": 1,
               "session_id": "s"})
print(json.dumps(events))
'''


class HarnessTests(unittest.TestCase):

    def test_a_run_writes_the_field_per_trial_and_per_arm(self):
        tmp = Path(tempfile.mkdtemp(prefix="skill-opened-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "t").mkdir()
        run = prompt_cache._Run(tmp / "a", tmp / "t")
        (run.cli / "claude").write_text(f"#!{sys.executable}\n{CLI}", encoding="utf-8")
        proc = run.start("both")
        output, _ = proc.communicate(timeout=600)
        self.assertEqual(proc.returncode, 0, output)
        base = run.results / prompt_cache.SKILL / prompt_cache.TS

        def read(*parts):
            return json.loads((base.joinpath(*parts) / "summary.json").read_text(
                encoding="utf-8"))
        opened = {"opened": True, "how": "skill-tool", "reason": None}
        self.assertEqual(read("with_skill", "trial-1")["skill_opened"], opened)
        self.assertEqual(read("without_skill", "trial-1")["skill_opened"],
                         skill_opened.unknown("not_offered"))
        self.assertEqual(read("with_skill")["aggregate"]["skill_opened"],
                         {"opened": 2, "judged": 2, "trials": 2})
        self.assertEqual(read("without_skill")["aggregate"]["skill_opened"],
                         {"opened": 0, "judged": 0, "trials": 2})
        # What the harness writes, the ingester takes.
        for arm in ("with_skill", "without_skill"):
            for trial, rel in ((None, (arm,)), (1, (arm, "trial-1"))):
                ingest.check_summary(read(*rel), arm, {
                    "key": prompt_cache.SKILL, "timestamp": prompt_cache.TS,
                    "fixture": None, "arm": arm, "trial": trial})


class IngestTests(unittest.TestCase):
    PARTS = {"key": "writing-adrs", "timestamp": STAMP, "fixture": "bootstrap",
             "arm": "with_skill", "trial": None}

    def check(self, **changes):
        ingest.check_summary(summary(**changes), "s", self.PARTS)

    def test_an_old_summary_without_the_field_still_ingests(self):
        self.assertNotIn("skill_opened", summary())
        self.check()

    def test_the_field_is_accepted(self):
        for block in ({"opened": True, "how": "read", "reason": None},
                      {"opened": False, "how": None, "reason": None},
                      skill_opened.unknown("no_transcript")):
            self.check(skill_opened=block)
        self.check(aggregate={"skill_opened": {"opened": 1, "judged": 2, "trials": 3}})

    def test_a_malformed_field_is_refused(self):
        ok = {"opened": True, "how": "read", "reason": None}
        for block in (None, True, {}, {**ok, "extra": 1}, {**ok, "opened": 1},
                      {**ok, "how": None}, {**ok, "how": "guess"},
                      {**ok, "opened": False}, {**ok, "reason": "no_transcript"},
                      {"opened": None, "how": None, "reason": None},
                      {"opened": None, "how": None, "reason": "free text"}):
            with self.subTest(block=block), self.assertRaises(ingest.Rejected):
                self.check(skill_opened=block)
        for counts in (None, {"opened": 1, "judged": 1},
                       {"opened": 2, "judged": 1, "trials": 2},
                       {"opened": 1, "judged": 3, "trials": 2},
                       {"opened": True, "judged": 1, "trials": 1}):
            with self.subTest(counts=counts), self.assertRaises(ingest.Rejected):
                self.check(aggregate={"skill_opened": counts})

    def test_the_ingester_and_harness_share_the_vocabulary(self):
        self.assertEqual(ingest.SKILL_OPENED_HOW, skill_opened.HOW)
        self.assertEqual(ingest.SKILL_OPENED_REASONS, skill_opened.REASONS)


class VerdictTests(unittest.TestCase):

    def setUp(self):
        self.helper = retirement.ComputeGatesTests()
        self.helper.setUp()
        self.addCleanup(self.helper.doCleanups)
        self.helper.write("flat", retirement.FLAT, retirement.FLAT_JUDGE)

    def test_verdicts_are_unchanged_and_the_cell_carries_the_count(self):
        _, before = self.helper.run_gates("before.json")
        self.assertEqual(before["skills"]["flat"]["verdict"], "retire")
        # One with trial in three opened it; the without arm is not offered it.
        for path in self.helper.tree.glob("routine-results/*/flat/*/*/trial-*/summary.json"):
            opened = path.parent.name == "trial-1"
            block = (skill_opened.unknown("not_offered")
                     if path.parent.parent.name == "without_skill" else
                     {"opened": opened, "how": "read" if opened else None, "reason": None})
            self.helper.edit(path, lambda d, block=block: d.update(skill_opened=block))
        out, after = self.helper.run_gates("after.json")
        cells = after["skills"]["flat"]["cells"]
        runs = cells[0]["with"]["runs"]
        self.assertEqual(cells[0]["with"].pop("skill_opened"),
                         {"opened": runs, "judged": 3 * runs, "trials": 3 * runs})
        self.assertNotIn("skill_opened", cells[0]["without"])
        self.assertEqual(json.dumps(after, sort_keys=True),
                         json.dumps(before, sort_keys=True))

    def test_a_malformed_block_is_unknown_and_keeps_the_run(self):
        for block in (None, "yes", {"opened": "false"}, skill_opened.unknown("no_transcript")):
            record = gates.trial_record({**retirement.trial(), "skill_opened": block})
            self.assertEqual(record, gates.trial_record(retirement.trial()))


class RemovalTextTests(unittest.TestCase):

    def body(self, block):
        cell = {"fixture": None, "model": "m", "class": "no-benefit",
                "with": {"runs": 2, **({"skill_opened": block} if block else {})},
                "without": {"runs": 2}}
        doc = {"as_of": "20261231T000000Z",
               "skills": {SKILL: {"reason": "r", "cells": [cell, dict(cell)]}}}
        return rs._pr_body(doc, SKILL, {"path": "p"}, {}, None)

    def test_the_removal_body_says_how_many_opened_it(self):
        self.assertIn("Skill opened in the with-skill runs: 2 of 10 judged (of 12 trials).",
                      self.body({"opened": 1, "judged": 5, "trials": 6}))

    def test_nothing_judged_reads_not_recorded(self):
        self.assertIn("Skill opened in the with-skill runs: not recorded.", self.body(None))


if __name__ == "__main__":
    unittest.main()
