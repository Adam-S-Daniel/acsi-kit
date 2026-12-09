#!/usr/bin/env python3
"""Session surfaces and the `skill-surface` census rows
(`harness/session_surface.py`, `scripts/model_usage_census.py`,
`skill_usage.surface_rates`). Every transcript is invented and written under
a mkdtemp; no real path, name or prompt appears."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "harness"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_usage_census as census  # noqa: E402
import session_surface as ss  # noqa: E402
import skill_usage  # noqa: E402
import test_issue_skill_usage as su  # noqa: E402

PROJECT = "/home/example/proj"


class ClassifyTests(unittest.TestCase):

    def test_every_surface(self):
        cases = {
            "desktop-code": ("claude-desktop", PROJECT, "fix the bug"),
            "desktop-scheduled": ("claude-desktop", PROJECT, "<scheduled-task name='x'>go"),
            "remote-control": ("cli", PROJECT, '<wake reason="timer">'),
            "cli": ("cli", PROJECT, "hello"),
            "claude-p": ("sdk-cli", PROJECT, "hello"),
            "harness": ("cli", "/tmp/run-1", "hello"),
            "cowork": ("local-agent", PROJECT, "hello"),
            "other": ("something-new", PROJECT, "hello"),
        }
        self.assertEqual(set(cases), set(ss.SURFACES))
        for surface, args in cases.items():
            with self.subTest(surface=surface):
                self.assertEqual(ss.classify(*args), surface)

    def test_temp_cwd_beats_desktop_and_scheduled(self):
        self.assertEqual(ss.classify("claude-desktop", "/tmp/x", "hi"), "harness")
        self.assertEqual(ss.classify("claude-desktop", "/tmp/x", "<scheduled-task>"), "harness")

    def test_windows_and_macos_temp_paths(self):
        for cwd in ("C:\\Users\\example\\AppData\\Local\\Temp\\run",
                    "c:\\users\\example\\appdata\\local\\temp",
                    "/mnt/c/Users/example/AppData/Local/Temp/run",
                    "C:\\Windows\\Temp\\run", "/var/tmp/run", "/tmp",
                    "/private/var/folders/ab/cd/T/run", "/var/folders/ab/cd/T/run"):
            with self.subTest(cwd=cwd):
                self.assertEqual(ss.classify("cli", cwd, "hi"), "harness")

    def test_project_folders_named_temp_or_t_are_real_work(self):
        for cwd in ("/home/example/t/run", "D:\\work\\Temp\\run", "<drive>:\\repos\\temp",
                    "/home/example/repos/T/app", "/home/example/temp", "/srv/tmp/app",
                    "/home/example/tmp", "C:\\Users\\example\\Temp\\notes",
                    "/home/example/var/folders/ab/cd/T/run"):
            with self.subTest(cwd=cwd):
                self.assertEqual(ss.classify("cli", cwd, "hi"), "cli")

    def test_scheduled_task_needs_the_desktop_entrypoint(self):
        self.assertEqual(ss.classify("cli", PROJECT, "<scheduled-task>x"), "cli")
        self.assertTrue(ss.excluded("cli", ss.is_scheduled("<scheduled-task>x")))
        self.assertFalse(ss.excluded("cli", False))

    def test_thread_prompts_and_flags_are_remote_control(self):
        for entry in ("claude-desktop", "sdk-cli", "cli"):
            for prompt in ('<wake reason="x">', '<relay from="coordinator">',
                           "<coordinator-relay>", "<project_claude_message>"):
                with self.subTest(entry=entry, prompt=prompt):
                    self.assertEqual(ss.classify(entry, PROJECT, prompt), "remote-control")
        self.assertEqual(ss.classify("cli", PROJECT, "hi", projects_session=True),
                         "remote-control")
        # Remote Control is on by default, so a bridge-session entry alone is no thread.
        with self.assertRaises(TypeError):
            ss.classify("cli", PROJECT, "hi", bridge=True)

    def test_cowork_by_entrypoint_or_root(self):
        self.assertEqual(ss.classify("cli", PROJECT, "hi", root="cowork"), "cowork")

    def test_excluded_surfaces(self):
        self.assertTrue(ss.excluded("desktop-scheduled", False))
        self.assertTrue(ss.excluded("harness", False))
        self.assertFalse(ss.excluded("desktop-code", False))


class EffectiveSkillTests(unittest.TestCase):

    def test_orchestration_names_bare_prefixed_and_slashed(self):
        self.assertEqual(ss.effective_skills(
            ["loop", "x:schedule", "/launch-top-level-claude-session",
             "acsi-coding-local:launch-top-level-claude-session"]), [])

    def test_mixed_list_keeps_the_rest_in_order(self):
        self.assertEqual(ss.effective_skills(["loop", "a:finding-unknowns", "schedule",
                                              "workflow-path-audit"]),
                         ["a:finding-unknowns", "workflow-path-audit"])

    def test_a_lookalike_is_not_orchestration(self):
        self.assertEqual(ss.effective_skills(["scheduler", "loops"]), ["scheduler", "loops"])


def entry(kind, text=None, session="s1", when="2026-09-03T10:00:00Z", entrypoint="cli",
          cwd=PROJECT, **extra):
    base = {"type": kind, "timestamp": when, "sessionId": session, "entrypoint": entrypoint,
            "cwd": cwd, **extra}
    if text is not None:
        base["message"] = {"role": "user", "content": text}
    return base


def call(skill, session="s1", call_id="toolu_1", entrypoint="cli", cwd=PROJECT):
    return su.skill_call(skill, call_id, sessionId=session, entrypoint=entrypoint, cwd=cwd)


class CensusSurfaceTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skill-surfaces-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.projects = self.tmp / "projects"
        sessions = {
            "cli-used": [entry("user", "hello"), call("finding-unknowns")],
            "cli-orch": [entry("user", "hello", session="s2"),
                         call("loop", session="s2"), call("x:schedule", "s2", "toolu_2")],
            "cli-sub": [entry("user", "hello", session="s3"),
                        call("workflow-path-audit", "s3")],
            "desk-code": [entry("user", "hello", session="s4", entrypoint="claude-desktop")],
            "desk-sched": [entry("user", "<scheduled-task name='x'>run", session="s5",
                                 entrypoint="claude-desktop"),
                           call("finding-unknowns", "s5", "toolu_5", "claude-desktop")],
            "cli-sched": [entry("user", "<scheduled-task>run", session="s6")],
            "tmp": [entry("user", "hello", session="s7", cwd="/tmp/x")],
        }
        for name, entries in sessions.items():
            su.write_transcript(self.projects / "-home-example-proj" / f"{name}.jsonl", entries)
        su.write_transcript(
            self.projects / "-home-example-proj" / "s3" / "subagents" / "agent-1.jsonl",
            [entry("user", "task", session="s3"),
             call("finding-unknowns", "s3", "toolu_sub")])
        self.tally = census.census_all(self.projects, su.NOW, 8, su.ALLOW)[1]
        self.doc = census.build_weekly_document(self.tally, su.NOW, 8)

    def rows(self, kind):
        return {r["name"]: (r["sessions"], r["invocations"]) for r in self.doc["rows"]
                if r["kind"] == kind and r["week"] == "2026-08-31"}

    def test_surface_rows_count_sessions_and_effective_use(self):
        self.assertEqual(self.rows("skill-surface"), {
            "cli": (3, 2), "desktop-code": (1, 0), "desktop-scheduled": (1, 1),
            "scheduled-other": (1, 0), "harness": (1, 0)})

    def test_raw_rows_count_orchestration_too_and_not_subagents_as_sessions(self):
        self.assertEqual(self.rows("skill-surface-raw")["cli"], (3, 3))

    def test_rates_exclude_scheduled_and_harness_by_default(self):
        rates = skill_usage.surface_rates(self.doc)
        self.assertEqual(set(rates), {"cli", "desktop-code"})
        self.assertEqual(rates["cli"], {"sessions": 3, "used": 2, "rate": 2 / 3})
        self.assertEqual(rates["desktop-code"]["rate"], 0.0)

    def test_rates_include_excluded_with_the_flag_and_raw_view(self):
        rates = skill_usage.surface_rates(self.doc, include_excluded=True)
        self.assertEqual(set(rates), {"cli", "desktop-code", "desktop-scheduled",
                                      "scheduled-other", "harness"})
        self.assertEqual(skill_usage.surface_rates(self.doc, raw=True)["cli"]["rate"], 1.0)

    def test_rates_sum_over_weeks_and_filter_them(self):
        self.assertEqual(skill_usage.surface_rates(self.doc, ["2026-W36"])["cli"]["sessions"], 3)
        self.assertEqual(skill_usage.surface_rates(self.doc, ["2026-08-31"])["cli"]["sessions"], 3)
        self.assertEqual(skill_usage.surface_rates(self.doc, ["2026-W35"]), {})

    def test_the_document_passes_the_public_gate(self):
        self.assertEqual(skill_usage.check_public(self.doc, su.ALLOW, set()), [])
        bad = {"rows": [skill_usage.surface_row("2026-W36", "/home/example", 1, 1)]}
        self.assertTrue(skill_usage.check_public(bad, su.ALLOW, set()))


if __name__ == "__main__":
    unittest.main()
