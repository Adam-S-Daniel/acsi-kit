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
        c = self.cause_repo = Repo(base / "cause")
        c.commit({"a": "1"}, AGENT, "2026-11-10T00:00:00Z",
                 "Plain\n\nCaptures: check plain\n")
        c.commit({"b": "1"}, AGENT, "2026-11-11T00:00:00Z",
                 "Asked\n\nCaptures: check asked-one asked\n")
        # the cause trailers are read from the guidance and registry repos, so mirror them there
        g.commit({"c": "1"}, AGENT, "2026-11-10T00:00:00Z", "Plain\n\nCaptures: check plain\n")
        g.commit({"d": "1"}, AGENT, "2026-11-11T00:00:00Z",
                 "Asked\n\nCaptures: check asked-one asked\n")
        r.commit({"plugins/p/skills/memo/SKILL.md": "m\n"}, AGENT, "2026-11-12T00:00:00Z",
                 "Memo\n\nCaptures: skill memo unasked memory\n")
        c.commit({"e": "1"}, AGENT, "2026-11-12T00:00:00Z",
                 "Memo\n\nCaptures: skill memo unasked memory\n")
        self.manifest = [{"id": "first-rule", "file": "agents-md/base.md"},
                         {"id": "turn-lessons", "file": "agents-md/base.md"}]

    def build_causes(self, rows):
        d = doc()
        d["hooks"]["checks"] += [{"name": n, "where": "fleet", "verdict": None, "window_totals": {}}
                                 for n in ("plain", "asked-one")]
        d["skills"].append({"name": "memo", "registry": "reg", "verdict": None, "usage": {}})
        return agent_made.build(d, self.guidance.path, {"reg": self.registry.path},
                                self.manifest, rows, traced={})

    def build(self, guidance=True):
        return agent_made.build(doc(), self.guidance.path if guidance else None,
                                {"reg": self.registry.path}, self.manifest, traced={})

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
                         ("agent", "first-appearance", True))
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

    def test_ci_run_check_keeps_counted_runs(self):
        d = doc()
        d["hooks"]["checks"][1]["window_totals"] = {"invocations": None, "invocations_counted": 4, "blocked": 2}
        out = agent_made.build(d, self.guidance.path, {"reg": self.registry.path}, self.manifest, traced={})
        impact = self.item(out, "check", "new-check")["impact"]
        self.assertEqual((impact["runs"], impact["runs_counted"]), (None, 4))
        self.assertEqual(out["summary"]["check"]["agent_runs"], 4)

    def test_summary_sums_agent_impact(self):
        s = self.build()["summary"]
        self.assertEqual(s["check"]["by_origin"], {"agent": 1, "loop": 0, "person": 1, "unknown": 0})
        self.assertEqual((s["check"]["agent_runs"], s["check"]["agent_blocked"]), (5, 2))
        self.assertEqual(s["check"]["agent_under_rule"], 1)
        self.assertEqual(s["skill"]["agent_invocations"], 4)
        self.assertEqual(s["skill"]["agent_verdicts"], {"keep": 1})
        self.assertEqual(s["section"]["by_origin"]["agent"], 1)

    def test_summary_counts_sessions_not_calls(self):
        # skills-evals#1491: one session's subagents called it 16 times.
        d = doc()
        d["skills"][0]["usage"] = {"invocations": 16, "sessions": 1, "reads": 2}
        out = agent_made.build(d, self.guidance.path, {"reg": self.registry.path}, self.manifest, traced={})
        self.assertEqual(out["summary"]["skill"]["agent_invocations"], 3)

    def test_trailer_words_parse_and_old_trailers_still_do(self):
        found = {k: v for k, v in agent_made.captures(self.cause_repo.path).items()}
        self.assertEqual((found[("check", "plain")]["trigger"], found[("check", "plain")]["memory"]),
                         (None, False))
        self.assertEqual((found[("check", "asked-one")]["trigger"], found[("check", "asked-one")]["memory"]),
                         ("asked", False))
        self.assertEqual((found[("skill", "memo")]["trigger"], found[("skill", "memo")]["memory"]),
                         ("unasked", True))

    def test_trailer_with_a_carriage_return_still_parses(self):
        self.assertEqual(agent_made._CAPTURES.findall("Captures: check foo\r\nCaptures: skill bar asked\r\n"),
                         [("check", "foo", "", ""), ("skill", "bar", "asked", "")])

    def test_trailer_trigger_and_source_on_agent_items(self):
        out = self.build_causes([])
        asked = self.item(out, "check", "asked-one")
        self.assertEqual((asked["trigger"], asked["source"]), ("asked", "session"))
        memo = self.item(out, "skill", "memo")
        self.assertEqual((memo["trigger"], memo["source"]), ("unasked", "memory"))
        plain = self.item(out, "check", "plain")
        self.assertEqual((plain["trigger"], plain["source"]), (None, None))

    def test_causes_row_applies_when_no_trailer_word(self):
        out = self.build_causes([{"kind": "check", "id": "plain", "trigger": "approved",
                                  "source": "memory"}])
        row = self.item(out, "check", "plain")
        self.assertEqual((row["trigger"], row["source"]), ("approved", "memory"))

    def test_trailer_word_beats_the_row(self):
        out = self.build_causes([{"kind": "check", "id": "asked-one", "trigger": "unasked",
                                  "source": "memory"}])
        row = self.item(out, "check", "asked-one")
        self.assertEqual((row["trigger"], row["source"]), ("asked", "session"))

    def test_non_agent_items_stay_null(self):
        out = self.build_causes([{"kind": "check", "id": "old-check", "trigger": "asked",
                                  "source": "session"},
                                 {"kind": "skill", "id": "beta-skill", "trigger": "asked",
                                  "source": "session"}])
        for kind, ident in (("check", "old-check"), ("skill", "beta-skill")):
            row = self.item(out, kind, ident)
            self.assertEqual((row["trigger"], row["source"]), (None, None))
        self.assertIsNone(self.item(out, "skill", "gamma-skill")["trigger"])  # unknown origin

    def test_invalid_rows_are_skipped_without_error(self):
        out = self.build_causes([
            {"kind": "widget", "id": "plain", "trigger": "asked", "source": "session"},
            {"kind": "check", "id": "plain", "trigger": "maybe", "source": "session"},
            {"kind": "check", "id": "plain", "trigger": "asked", "source": "dream"},
            "not a row", None])
        self.assertEqual((self.item(out, "check", "plain")["trigger"],
                          self.item(out, "check", "plain")["source"]), (None, None))

    def test_summary_counts_triggers_and_memory(self):
        s = self.build_causes([{"kind": "check", "id": "plain", "trigger": "approved",
                                "source": "session"}])["summary"]
        self.assertEqual(s["check"]["agent_triggers"],
                         {"asked": 1, "approved": 1, "unasked": 0, "unknown": 1})
        self.assertEqual(s["check"]["agent_from_memory"], 0)
        self.assertEqual(s["skill"]["agent_triggers"],
                         {"asked": 0, "approved": 0, "unasked": 1, "unknown": 1})
        self.assertEqual(s["skill"]["agent_from_memory"], 1)
        self.assertEqual(s["section"]["agent_triggers"],
                         {"asked": 0, "approved": 0, "unasked": 0, "unknown": 1})

    def test_the_causes_file_loads_and_a_missing_one_is_none(self):
        import explorer_data
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "causes.yml"
        self.assertIsNone(explorer_data.load_causes(path))
        path.write_text("causes:\n  - {kind: check, id: x, trigger: asked, source: session}\n",
                        encoding="utf-8")
        self.assertEqual(explorer_data.load_causes(path),
                         [{"kind": "check", "id": "x", "trigger": "asked", "source": "session"}])
        rows = explorer_data.load_causes(ROOT / "evals" / "agent-made-causes.yml")
        # Every checked-in row is valid: none is dropped by the reader.
        self.assertTrue(rows)
        self.assertEqual(len(agent_made._cause_rows(rows)), len(rows))

    def test_each_item_says_what_it_enforces(self):
        d = doc()
        d["hooks"]["checks"][0]["description"] = "Refuses an old thing."
        d["skills"][0]["description"] = "Write alpha docs, e.g. a README. Trigger on \"alpha\"."
        d["guidance"]["sections"][0]["description"] = "Asks for the first rule."
        out = agent_made.build(d, self.guidance.path, {"reg": self.registry.path},
                               self.manifest, traced={})
        self.assertEqual(self.item(out, "check", "old-check")["what"], "Refuses an old thing.")
        self.assertEqual(self.item(out, "skill", "alpha-skill")["what"], "Write alpha docs, e.g. a README.")
        self.assertEqual(self.item(out, "section", "first-rule")["what"], "Asks for the first rule.")
        # No description: null, never an empty string.
        for kind, ident in (("check", "new-check"), ("skill", "beta-skill"), ("section", "turn-lessons")):
            self.assertIsNone(self.item(out, kind, ident)["what"])

    def test_first_sentence(self):
        for text, want in (("One. Two.", "One."), ("No end", "No end"), (None, None), ("  ", None),
                           ("Do X, e.g. Y. Then Z.", "Do X, e.g. Y."), ("v1.2 ships. Next.", "v1.2 ships."),
                           ('Use it. "Quoted" next.', "Use it.")):
            self.assertEqual(agent_made.first_sentence(text), want, text)

    def test_trailers_naming_no_listed_subject_are_counted_per_repo(self):
        # #1247: `plain`, `asked-one` and `memo` are not listed in `doc()`, so
        # their trailers (two in guidance, one in the registry) were silently
        # dropped; `new-check` is listed, so it is not counted.
        out = self.build()
        self.assertEqual(out["unmatched_captures"], {"guidance": 2, "reg": 1})
        listed = self.build_causes(None)
        self.assertEqual(listed["unmatched_captures"], {"guidance": 0, "reg": 0})
        # An unusable guidance checkout is absent, not zero.
        self.assertEqual(self.build(guidance=False)["unmatched_captures"], {"reg": 1})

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


    def floor(self) -> str:
        return self.item(self.build(), "skill", "alpha-skill")["commit"]

    def test_traced_origin_replaces_a_copy_floor(self):
        row = {"registry": "reg", "skill": "alpha-skill", "floor": self.floor(),
               "origin": "person", "created": "2026-03-01T00:00:00Z",
               "repo": "example/older-registry", "commit": "abcdef012345"}
        out = agent_made.build(doc(), self.guidance.path, {"reg": self.registry.path},
                               self.manifest, traced={("reg", "alpha-skill"): row},
                               public=frozenset({"example/older-registry"}))
        alpha = self.item(out, "skill", "alpha-skill")
        self.assertEqual((alpha["origin"], alpha["method"], alpha["commit"], alpha["repo"]),
                         ("person", "traced", "abcdef012345", "example/older-registry"))
        self.assertEqual((alpha["created"], alpha["under_rule"]), ("2026-03-01T00:00:00Z", False))
        self.assertEqual(out["summary"]["skill"]["by_origin"]["person"], 1)

    def test_traced_commit_in_a_private_repo_is_not_published(self):
        row = {"registry": "reg", "skill": "alpha-skill", "floor": self.floor(),
               "origin": "agent", "created": "2026-03-01T00:00:00Z",
               "repo": "example/private-registry", "commit": "abcdef012345"}
        out = agent_made.build(doc(), self.guidance.path, {"reg": self.registry.path},
                               self.manifest, traced={("reg", "alpha-skill"): row},
                               public=frozenset({"example/older-registry"}))
        alpha = self.item(out, "skill", "alpha-skill")
        self.assertEqual((alpha["origin"], alpha["method"], alpha["created"], alpha["commit"]),
                         ("agent", "traced", "2026-03-01T00:00:00Z", None))
        self.assertNotIn("repo", alpha)
        self.assertNotIn("private-registry", json.dumps(out))

    def test_publishing_refuses_an_agent_made_repo_that_is_not_public(self):
        import explorer_data
        item = {"kind": "skill", "id": "alpha-skill", "repo": "example/private-registry"}
        doc_ = {"agent_made": {"items": [item]}}
        with self.assertRaises(explorer_data.Refused):
            explorer_data._finish_contract(doc_, frozenset({"example/older-registry"}))
        explorer_data._finish_contract(doc_, frozenset({"example/private-registry"}))

    def test_traced_row_with_no_history_is_unknown(self):
        row = {"registry": "reg", "skill": "alpha-skill", "floor": self.floor(), "origin": None,
               "created": None, "repo": "example/older-registry", "commit": "abcdef012345"}
        out = agent_made.build(doc(), self.guidance.path, {"reg": self.registry.path},
                               self.manifest, traced={("reg", "alpha-skill"): row})
        alpha = self.item(out, "skill", "alpha-skill")
        self.assertEqual((alpha["origin"], alpha["created"], alpha["under_rule"]), (None, None, None))
        self.assertEqual(out["summary"]["skill"]["by_origin"]["unknown"], 2)

    def test_traced_row_is_ignored_once_the_floor_moves(self):
        row = {"registry": "reg", "skill": "alpha-skill", "floor": "0123456789ab",
               "origin": "person", "created": "2026-03-01T00:00:00Z",
               "repo": "example/older-registry", "commit": "abcdef012345"}
        out = agent_made.build(doc(), self.guidance.path, {"reg": self.registry.path},
                               self.manifest, traced={("reg", "alpha-skill"): row})
        alpha = self.item(out, "skill", "alpha-skill")
        self.assertEqual((alpha["origin"], alpha["method"]), ("agent", "first-add"))
        self.assertNotIn("repo", alpha)

    def test_traced_output_matches_the_schema(self):
        import jsonschema
        schema = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/agent_made"}
        for origin, created in (("agent", "2026-03-01T00:00:00Z"), (None, None)):
            row = {"registry": "reg", "skill": "alpha-skill", "floor": self.floor(),
                   "origin": origin, "created": created,
                   "repo": "example/older-registry", "commit": "abcdef012345"}
            jsonschema.validate(agent_made.build(doc(), self.guidance.path,
                                                 {"reg": self.registry.path}, self.manifest,
                                                 traced={("reg", "alpha-skill"): row},
                                                 public=frozenset({"example/older-registry"})), sub)

    def test_the_repositorys_traced_origins_file_is_well_formed(self):
        rows = agent_made.load_traced()
        self.assertTrue(rows)
        for (reg, skill), r in rows.items():
            with self.subTest(skill=skill):
                self.assertRegex(str(r["floor"]), r"^[0-9a-f]{12}$")
                self.assertRegex(r["commit"], r"^[0-9a-f]{12}$")
                self.assertRegex(r["repo"], r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
                if r["origin"] is None:
                    self.assertIsNone(r["created"])
                else:
                    self.assertRegex(r["created"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                if r.get("how", "copied") != "copied":
                    self.assertTrue(r["why"])
                elif r["created"]:
                    self.assertLess(r["created"], "2026-09-24T22:23:59Z" if reg == "acsi-agentskills"
                                    else "2026-05-27T17:02:40Z")
        self.assertTrue(agent_made.load_confirmed_new())


SECTION_TEXT = "Write the address of the page beside its name, in the same sentence, every time you name it.\n"


class OlderThanShownTests(unittest.TestCase):
    """An edit, a rename or a move is not a creation (2027-01-01: the explorer
    called a skill that began in March new on Dec 29)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.guidance = Repo(Path(tmp.name) / "guidance")
        self.registry = Repo(Path(tmp.name) / "registry")
        self.base(f"## Link it\n\n{SECTION_TEXT}", "2026-08-01T00:00:00Z", "Add the link rule")
        self.skill("old-skill", "2026-08-02T00:00:00Z", "Add old-skill")

    def base(self, text, date, message, who=AGENT):
        self.guidance.commit({"agents-md/base.md": "# x\n\n" + text}, who, date, message)

    def skill(self, name, date, message, text="a\n"):
        self.registry.commit({f"plugins/p/skills/{name}/SKILL.md": text}, AGENT, date, message)

    def build(self, skills=("old-skill",), sections=(("link", "Link it"),), removed=(), traced=None, new=()):
        d = {"hooks": {"checks": []}, "removed_skills": [{"name": n} for n in removed],
             "skills": [{"name": n, "registry": "reg"} for n in skills],
             "guidance": {"sections": [{"id": i, "heading": h} for i, h in sections]}}
        out = agent_made.build(d, self.guidance.path, {"reg": self.registry.path}, None, None,
                               traced=traced or {}, new=frozenset(new))
        return {(i["kind"], i["id"]): i for i in out["items"]}, \
            {(u["kind"], u["id"]): u["reason"] for u in out["unexplained"]}

    def test_a_trailer_on_an_edit_does_not_date_the_item_or_give_its_trigger(self):
        self.base(f"## Link it\n\n{SECTION_TEXT}More.\n", "2026-12-29T00:00:00Z",
                  "Edit\n\nCaptures: section link asked\n")
        self.skill("old-skill", "2026-12-16T00:00:00Z", "Edit\n\nCaptures: skill old-skill asked\n", "b\n")
        items, suspects = self.build()
        for key, day in ((("section", "link"), "2026-08-01"), (("skill", "old-skill"), "2026-08-02")):
            self.assertEqual((items[key]["created"][:10], items[key]["trigger"]), (day, None))
        self.assertEqual(suspects, {})

    def test_a_renamed_section_dates_from_its_older_heading(self):
        self.base(f"## Name it and link it\n\n{SECTION_TEXT}", "2026-09-01T00:00:00Z", "Widen the rule", PERSON)
        items, suspects = self.build(sections=(("link", "Name it and link it"),))
        item = items[("section", "link")]
        self.assertEqual((item["created"][:10], item["origin"]), ("2026-08-01", "agent"))
        self.assertEqual((item["arrived"]["at"][:10], item["arrived"]["how"], item["arrived"]["why"]),
                         ("2026-09-01", "renamed", 'Renamed from "Link it".'))
        self.assertEqual(suspects, {})

    def test_a_section_that_replaces_an_unrelated_one_is_new(self):
        self.base("## Other rule\n\nNever commit a secret to any repository, however private it looks to you.\n",
                  "2026-09-01T00:00:00Z", "Swap the rule")
        items, _ = self.build(sections=(("other", "Other rule"),))
        self.assertEqual(items[("section", "other")]["created"][:10], "2026-09-01")
        self.assertNotIn("arrived", items[("section", "other")])

    def test_a_move_with_no_row_is_unexplained_and_a_row_or_a_confirmation_settles_it(self):
        self.skill("fresh-skill", "2026-12-29T00:00:00Z",
                   "Add fresh-skill\n\nThe guidance's how-to moves into a skill.\n")
        key = ("skill", "fresh-skill")
        items, suspects = self.build(skills=("fresh-skill",))
        self.assertEqual(suspects, {key: "commit-says-moved"})
        row = {"floor": items[key]["commit"], "origin": "agent", "created": "2026-03-31T00:00:00Z",
               "repo": "example/older", "commit": "abcdef012345", "how": "moved", "why": "Moved."}
        items, suspects = self.build(skills=("fresh-skill",), traced={("reg", "fresh-skill"): row})
        self.assertEqual((items[key]["created"][:10], items[key]["arrived"]["at"][:10], suspects),
                         ("2026-03-31", "2026-12-29", {}))
        _, suspects = self.build(skills=("fresh-skill",), new=[key])
        self.assertEqual(suspects, {})
        _, suspects = self.build(skills=("fresh-skill",), traced={("reg", "fresh-skill"): {**row, "floor": "0" * 12}})
        self.assertEqual(suspects, {key: "trace-row-unused"})

    def test_a_skill_named_like_an_older_section_or_a_removed_skill_is_unexplained(self):
        self.skill("linking-it-well", "2026-12-29T00:00:00Z", "Add linking-it-well")
        key = ("skill", "linking-it-well")
        self.assertEqual(self.build(skills=("linking-it-well",))[1], {})
        self.assertEqual(self.build(skills=("linking-it-well",), removed=("it-linking",))[1],
                         {key: "name-seen-before"})
        self.assertEqual(self.build(skills=("linking-it-well",), sections=(("linking-it-well", "Link it"),))[1],
                         {key: "name-seen-before"})

    def test_the_entry_claims_only_what_the_data_shows(self):
        made = {"kind": "skill", "origin": "agent", "created": "2026-12-09T00:00:00Z"}
        for subject, says in (({"verdict": None, "runs": 0}, "no eval run is on record yet"),
                              ({"verdict": None, "runs": []}, "no eval run is on record yet"),
                              ({"verdict": "insufficient", "runs": 4}, "its eval runs have not decided it yet"),
                              ({"verdict": "keep", "runs": 9}, "its evals have decided it")):
            self.assertEqual(agent_made.entry(made, subject)["why"], f"Added by an agent; {says}.")
        moved = agent_made.entry({**made, "arrived": {"at": "2026-12-29T00:00:00Z", "how": "moved",
                                                      "why": "Moved here.", "url": None}}, {"runs": 0})
        self.assertEqual(moved, {"at": "2026-12-29T00:00:00Z", "label": "Moved into a skill",
                                 "why": "Moved here.", "url": None})
        for how in agent_made.HOWS:
            self.assertIn((how, "skill"), agent_made._ARRIVED_LABELS)

    def test_a_date_only_a_trailer_gives_is_unexplained(self):
        self.skill("other", "2026-12-01T00:00:00Z", "Edit\n\nCaptures: skill ghost asked\n")
        items, suspects = self.build(skills=("ghost",))
        self.assertEqual(items[("skill", "ghost")]["method"], "trailer")
        self.assertEqual(suspects, {("skill", "ghost"): "dated-by-trailer"})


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
                                self.manifest, traced={})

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
