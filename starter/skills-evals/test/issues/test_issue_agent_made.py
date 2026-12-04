#!/usr/bin/env python3
"""scripts/agent_made.py: which checks, skills and guidance sections agents
made (_agent-guidance#451, 2026-11-04).

Builds throwaway git repositories with fixed author and committer dates, so
nothing reads the network or the clock. Names and data are invented.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import agent_made  # noqa: E402

AGENT = ("Claude", "noreply@anthropic.com")
PERSON = ("Pat Example", "pat@example.com")
BOT = ("eval-loop[bot]", "loop@example.com")


class Repo:
    def __init__(self, path: Path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")

    def git(self, *args, env=None):
        return subprocess.run(["git", "-C", str(self.path), *args], check=True,
                              capture_output=True, text=True, env=env).stdout

    def commit(self, files: dict, who, date: str, message: str = "change"):
        for rel, text in files.items():
            p = self.path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
            self.git("add", "--", rel)
        env = {**os.environ, "GIT_AUTHOR_NAME": who[0], "GIT_AUTHOR_EMAIL": who[1],
               "GIT_COMMITTER_NAME": who[0], "GIT_COMMITTER_EMAIL": who[1],
               "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date,
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("commit", "-q", "--no-verify", "-m", message, env=env)

    def merge_pr(self, number: int, branch: str, files: dict, who, date: str,
                 message: str = "change"):
        """A pull request from `branch`, merged with GitHub's merge-commit subject."""
        self.git("checkout", "-q", "-b", branch)
        self.commit(files, who, date, message)
        self.git("checkout", "-q", "main")
        env = {**os.environ, "GIT_AUTHOR_NAME": PERSON[0], "GIT_AUTHOR_EMAIL": PERSON[1],
               "GIT_COMMITTER_NAME": PERSON[0], "GIT_COMMITTER_EMAIL": PERSON[1],
               "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date,
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("merge", "-q", "--no-ff", "--no-verify", "-m",
                 f"Merge pull request #{number} from Owner/{branch}", branch, env=env)


def doc():
    return {
        "hooks": {"checks": [
            {"name": "old-check", "where": "fleet", "verdict": "never-blocked",
             "window_totals": {"invocations": 10, "blocked": 0}},
            {"name": "new-check", "where": "fleet", "verdict": "blocks",
             "window_totals": {"invocations": 5, "blocked": 2}},
            {"name": "local-only", "where": "repo", "verdict": None, "window_totals": {}},
        ]},
        "skills": [
            {"name": "alpha-skill", "registry": "reg", "verdict": "keep", "usage": {"invocations": 4}},
            {"name": "beta-skill", "registry": "reg", "verdict": None, "usage": {"invocations": 0}},
            {"name": "gamma-skill", "registry": "elsewhere", "verdict": None, "usage": {}},
        ],
        "guidance": {"sections": [
            {"id": "first-rule", "heading": "First rule", "verdict": "insufficient",
             "current_text_runs": 3},
            {"id": "turn-lessons", "heading": "Turn lessons into checks, skills and guidance",
             "verdict": None, "current_text_runs": 0},
        ]},
    }


class AgentMadeTests(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        g = self.guidance = Repo(base / "guidance")
        g.commit({"agents-md/base.md": "# x\n\n## First rule\n\ntext\n",
                  "templates/agent-checks/agent-checks": "problem old-check x\n"},
                 PERSON, "2026-09-01T10:00:00-04:00")
        g.commit({"agents-md/base.md": "# x\n\n## First rule\n\nA rule becomes a check first.\n"},
                 AGENT, "2026-10-26T10:00:00Z")
        g.commit({"templates/agent-checks/agent-checks": "problem old-check x\nproblem new-check y\n"},
                 AGENT, "2026-10-30T10:00:00Z",
                 "Add new-check\n\nCaptures: check new-check\nAgent: claude-code\n")
        g.commit({"agents-md/base.md": "# x\n\n## First rule\n\nA rule becomes a check first.\n\n"
                  "## Turn lessons into checks, skills and guidance\n\nDo it.\n"},
                 AGENT, "2026-11-04T18:00:00Z")
        r = self.registry = Repo(base / "registry")
        r.commit({"plugins/p/skills/alpha-skill/SKILL.md": "a\n"}, PERSON, "2026-09-02T00:00:00Z",
                 "Add alpha\n\nCo-Authored-By: Claude Example <noreply@anthropic.com>\n")
        r.commit({"plugins/p/skills/beta-skill/SKILL.md": "b\n"}, BOT, "2026-11-01T00:00:00Z")
        self.manifest = [{"id": "first-rule", "file": "agents-md/base.md"},
                         {"id": "turn-lessons", "file": "agents-md/base.md"}]

    def build(self, guidance=True):
        return agent_made.build(doc(), self.guidance.path if guidance else None,
                                {"reg": self.registry.path}, self.manifest)

    def item(self, out, kind, ident):
        return next(i for i in out["items"] if i["kind"] == kind and i["id"] == ident)

    def test_rule_dates_from_the_routing_sentence(self):
        self.assertEqual(self.build()["rule_since"], "2026-10-26T10:00:00Z")

    def test_origins_and_methods(self):
        out = self.build()
        old = self.item(out, "check", "old-check")
        self.assertEqual((old["origin"], old["method"], old["under_rule"]),
                         ("person", "first-appearance", False))
        self.assertEqual(old["created"], "2026-09-01T14:00:00Z")  # normalized to UTC
        new = self.item(out, "check", "new-check")
        self.assertEqual((new["origin"], new["method"], new["under_rule"]),
                         ("agent", "trailer", True))
        alpha = self.item(out, "skill", "alpha-skill")
        self.assertEqual((alpha["origin"], alpha["method"]), ("agent", "first-add"))
        self.assertEqual(self.item(out, "skill", "beta-skill")["origin"], "loop")
        self.assertEqual(self.item(out, "section", "first-rule")["origin"], "person")
        turn = self.item(out, "section", "turn-lessons")
        self.assertEqual((turn["origin"], turn["under_rule"]), ("agent", True))

    def test_unreachable_subjects_are_unknown_not_guessed(self):
        out = self.build()
        gamma = self.item(out, "skill", "gamma-skill")
        self.assertIsNone(gamma["origin"])
        self.assertIsNone(gamma["under_rule"])
        self.assertNotIn("local-only", [i["id"] for i in out["items"]])
        none = self.build(guidance=False)
        self.assertIsNone(none["rule_since"])
        self.assertIsNone(self.item(none, "check", "new-check")["origin"])

    def test_summary_sums_agent_impact(self):
        s = self.build()["summary"]
        self.assertEqual(s["check"]["by_origin"], {"agent": 1, "loop": 0, "person": 1, "unknown": 0})
        self.assertEqual((s["check"]["agent_runs"], s["check"]["agent_blocked"]), (5, 2))
        self.assertEqual(s["check"]["agent_under_rule"], 1)
        self.assertEqual(s["skill"]["agent_invocations"], 4)
        self.assertEqual(s["skill"]["agent_verdicts"], {"keep": 1})
        self.assertEqual(s["section"]["by_origin"]["agent"], 1)

    def test_no_personal_data_in_output(self):
        text = json.dumps(self.build())
        for leak in ("Pat Example", "pat@example.com", "noreply@anthropic.com", "Captures"):
            self.assertNotIn(leak, text)

    def test_matches_the_schema(self):
        import jsonschema
        schema = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/agent_made"}
        jsonschema.validate(self.build(), sub)

    def test_shallow_checkout_is_not_usable(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        clone = Path(tmp.name) / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1",
                        f"file://{self.guidance.path}", str(clone)], check=True)
        self.assertFalse(agent_made.usable(clone))
        self.assertTrue(agent_made.usable(self.guidance.path))



DRAFT_GATE = ("skills-evals draft-gate bot", "skills-evals@users.noreply.github.com")
IMPROVE_GATE = ("skills-evals improve-gate bot", "skills-evals@users.noreply.github.com")
AGENT_BODY = "x\n\nAgent: claude-code\nCo-Authored-By: Claude Example <noreply@anthropic.com>\n"


class LoopOriginTests(unittest.TestCase):
    """skills-evals#1214: the loop's commits were counted as person or agent."""

    def rec(self, who, body="x\n", branch=None):
        return {"sha": "0" * 40, "name": who[0], "email": who[1], "date": "", "body": body,
                "branch": branch}

    def test_each_loop_identity_is_loop_even_with_agent_marks(self):
        for who in (DRAFT_GATE, IMPROVE_GATE, BOT):
            self.assertEqual(agent_made.origin(self.rec(who)), "loop", who[0])
            self.assertEqual(agent_made.origin(self.rec(who, AGENT_BODY)), "loop", who[0])

    def test_each_loop_branch_prefix_is_loop(self):
        prefixes = json.loads((ROOT / "evals" / "loop-activity.json").read_text(
            encoding="utf-8"))["pull_branch_prefixes"]
        for named in ("draft-skill/", "eval-improve/", "agent/lesson-check-"):
            self.assertIn(named, prefixes)
        for prefix in prefixes:
            self.assertEqual(agent_made.origin(self.rec(AGENT, AGENT_BODY, prefix + "x")), "loop",
                             prefix)

    def test_other_agent_branches_stay_agent(self):
        for branch in ("agent/bump-branch-push-check", "claude/project-thread-abc", None):
            self.assertEqual(agent_made.origin(self.rec(AGENT, AGENT_BODY, branch)), "agent", branch)
        self.assertEqual(agent_made.origin(self.rec(PERSON, "x\n", "fix/thing")), "person")

    def test_loop_identities_match_the_gates(self):
        gate_sources = (ROOT / ".github/workflows/routine-draft-skill-gate.yml",
                        ROOT / "scripts/improve_gate.py")
        names = set()
        for path in gate_sources:
            names.update(re.findall(r'user\.name="?([^"\n]+?)"', path.read_text(encoding="utf-8")))
        self.assertTrue(names)
        self.assertEqual(names, set(agent_made._LOOP_AUTHORS))


class LoopBuildTests(unittest.TestCase):
    """Origins and loop edits read from merged pull requests in real histories."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        agent_made._mainline.cache_clear()
        self.addCleanup(agent_made._mainline.cache_clear)
        g = self.guidance = Repo(base / "guidance")
        g.commit({"agents-md/base.md": "# x\n\n## First rule\n\nA rule becomes a check first.\n\n"
                  "## Second rule\n\nOld text.\n",
                  "templates/agent-checks/agent-checks": "problem seed-check x\n"},
                 PERSON, "2026-10-26T10:00:00Z")
        g.merge_pr(10, "agent/lesson-check-loop-check",
                   {"templates/agent-checks/agent-checks":
                    "problem seed-check x\nproblem loop-check y\n"},
                   AGENT, "2026-11-01T00:00:00Z", "Add loop-check\n\nAgent: claude-code\n")
        g.merge_pr(11, "agent/bump-branch-push-check",
                   {"templates/agent-checks/agent-checks":
                    "problem seed-check x\nproblem loop-check y\nproblem thread-check z\n"},
                   AGENT, "2026-11-02T00:00:00Z", "Add thread-check\n\nAgent: claude-code\n")
        g.merge_pr(12, "eval-guidance-improve/second-rule",
                   {"agents-md/base.md": "# x\n\n## First rule\n\nA rule becomes a check first.\n\n"
                    "## Second rule\n\nNew text.\n"},
                   AGENT, "2026-11-03T00:00:00Z", "Edit second rule\n\nAgent: claude-code\n")
        r = self.registry = Repo(base / "registry")
        r.commit({"README.md": "r\n"}, PERSON, "2026-10-01T00:00:00Z")
        r.merge_pr(20, "draft-skill/drafted", {"plugins/p/skills/drafted/SKILL.md": "a\n"},
                   DRAFT_GATE, "2026-11-01T00:00:00Z")
        r.merge_pr(21, "claude/project-thread-x", {"plugins/p/skills/handmade/SKILL.md": "b\n"},
                   AGENT, "2026-11-01T01:00:00Z", "Add handmade\n\nAgent: claude-code\n")
        r.merge_pr(22, "eval-improve/handmade", {"plugins/p/skills/handmade/SKILL.md": "b2\n"},
                   IMPROVE_GATE, "2026-11-02T00:00:00Z", "Edit handmade\n\nAgent: claude-code\n")
        r.merge_pr(23, "eval-improve/handmade-2", {"plugins/p/skills/handmade/SKILL.md": "b3\n"},
                   IMPROVE_GATE, "2026-11-03T00:00:00Z")
        r.merge_pr(24, "claude/project-thread-y", {"plugins/p/skills/handmade/SKILL.md": "b4\n"},
                   AGENT, "2026-11-04T00:00:00Z", "Edit\n\nAgent: claude-code\n")
        self.doc = {
            "hooks": {"checks": [{"name": n, "where": "fleet", "window_totals": {}}
                                 for n in ("seed-check", "loop-check", "thread-check")]},
            "skills": [{"name": n, "registry": "reg"} for n in ("drafted", "handmade")],
            "guidance": {"sections": [{"id": "first-rule", "heading": "First rule"},
                                      {"id": "second-rule", "heading": "Second rule"}]},
        }
        self.manifest = [{"id": "first-rule"}, {"id": "second-rule"}]

    def build(self):
        return agent_made.build(self.doc, self.guidance.path, {"reg": self.registry.path},
                                self.manifest)

    def item(self, out, kind, ident):
        return next(i for i in out["items"] if i["kind"] == kind and i["id"] == ident)

    def test_merged_from_names_the_pull_request_branch(self):
        log = self.registry.git("log", "--no-merges", "--format=%H %s").splitlines()
        sha = {s.split(" ", 1)[1]: s.split(" ", 1)[0] for s in log}
        self.assertEqual(agent_made.merged_from(self.registry.path, sha["Edit handmade"]),
                         "eval-improve/handmade")
        direct = log[-1].split(" ", 1)[0]  # the first commit, made on main
        self.assertIsNone(agent_made.merged_from(self.registry.path, direct))

    def test_origins_from_identity_and_branch(self):
        out = self.build()
        self.assertEqual(self.item(out, "skill", "drafted")["origin"], "loop")
        self.assertEqual(self.item(out, "skill", "handmade")["origin"], "agent")
        self.assertEqual(self.item(out, "check", "loop-check")["origin"], "loop")
        self.assertEqual(self.item(out, "check", "thread-check")["origin"], "agent")
        self.assertEqual(self.item(out, "check", "seed-check")["origin"], "person")

    def test_loop_edits_count_later_loop_pull_requests(self):
        out = self.build()
        self.assertEqual(self.item(out, "skill", "handmade")["loop_edits"], 2)
        self.assertEqual(self.item(out, "skill", "drafted")["loop_edits"], 0)
        self.assertEqual(self.item(out, "section", "second-rule")["loop_edits"], 1)
        self.assertEqual(self.item(out, "section", "first-rule")["loop_edits"], 0)
        self.assertEqual(self.item(out, "check", "loop-check")["loop_edits"], 0)
        s = out["summary"]
        self.assertEqual((s["skill"]["loop_edits"], s["section"]["loop_edits"],
                          s["check"]["loop_edits"]), (2, 1, 0))
        self.assertEqual(s["skill"]["by_origin"], {"agent": 1, "loop": 1, "person": 0, "unknown": 0})

    def test_matches_the_schema(self):
        import jsonschema
        schema = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/agent_made"}
        jsonschema.validate(self.build(), sub)


if __name__ == "__main__":
    unittest.main()
