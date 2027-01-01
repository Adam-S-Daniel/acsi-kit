#!/usr/bin/env python3
"""scripts/evolution.py: how the loop itself changed, for the explorer's
Evolution tab (the owner, 2026-12-30).

Builds throwaway git repositories with fixed dates, so nothing reads the
network or the clock. Names and data are invented.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import evolution  # noqa: E402
import explorer_data  # noqa: E402
from test_issue_agent_made import PERSON, Repo  # noqa: E402

NOW = datetime(2026, 10, 14, 12, 0, tzinfo=timezone.utc)
LINK = "https://github.com/example-owner/r/pull/1"

WORDS = f"""\
eras:
  - from: 2026-09-20
    title: First
    text: It began.
    events:
      - {{date: 2026-09-20, text: One page., url: "{LINK}"}}
  - from: 2026-10-01
    title: Second
    text: It grew.
    events: []
dropped:
  - {{what: Old, from: null, to: 2026-09-25, why: Slow., url: "{LINK}"}}
  - {{what: New, from: 2026-09-21, to: 2026-10-02, why: Costly., url: "{LINK}"}}
loop:
  tasks_per_week: {{2026-09-28: 4.5}}
  session_per_run: {{2026-10-05: 0.03}}
  words:
    row: Share
    missing: Not before
    key: {{caps: Cap, evals_cap: Evals}}
    plans: On each plan
    was: was
    rows: [Cap, Now, Typical, Highest]
    weeks: Every week
    evals: Evals
    tasks: Tasks
    caps: Caps
    source: limits
    how: Counted.
    plans_how: Approximate.
"""


class WordsTests(unittest.TestCase):
    def load(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evolution.yml"
            path.write_text(text, encoding="utf-8")
            return evolution.load_words(path)

    def test_the_committed_words_load(self):
        if not evolution.WORDS_FILE.is_file():
            self.skipTest("this copy tells no history of its own (explorer/evolution.yml's own comment)")
        words = evolution.load_words()
        self.assertGreater(len(words["eras"]), 1)
        self.assertGreater(len(words["dropped"]), 1)

    def test_every_guidance_section_has_a_plain_sentence(self):
        ids = json.loads((ROOT / "tool" / "test" / "guidance-ids.json").read_text(encoding="utf-8"))
        self.assertEqual([i for i in ids if i not in evolution.load_glosses()], [])

    def test_words_load_with_the_newest_drop_first(self):
        words = self.load(WORDS)
        self.assertEqual([e["from"] for e in words["eras"]], ["2026-09-20", "2026-10-01"])
        self.assertEqual([d["what"] for d in words["dropped"]], ["New", "Old"])
        self.assertIsNone(words["dropped"][1]["from"])
        self.assertEqual(words["loop"]["tasks_per_week"], {"2026-09-28": 4.5})
        self.assertEqual(words["loop"]["session_per_run"], {"2026-10-05": 0.03})
        self.assertEqual(words["loop"]["words"]["rows"], ["Cap", "Now", "Typical", "Highest"])
        self.assertEqual(words["loop"]["words"]["key"]["caps"], "Cap")

    def test_a_missing_file_means_no_words(self):
        self.assertEqual(evolution.load_words(Path("/nonexistent/evolution.yml")),
                         {"eras": None, "dropped": [], "loop": None})

    def test_a_wrong_shape_is_refused(self):
        wrong = {
            "an extra key": WORDS.replace("title: First", "title: First\n    note: x"),
            "another site": WORDS.replace("https://github.com/", "https://example.com/"),
            "a date that is no date": WORDS.replace("from: 2026-10-01", "from: soon"),
            "eras out of order": WORDS.replace("from: 2026-10-01", "from: 2026-09-01"),
            "an event after its era": WORDS.replace("date: 2026-09-20", "date: 2026-10-05"),
            "a drop that ends before it starts": WORDS.replace("to: 2026-10-02", "to: 2026-09-01"),
            "an empty sentence": WORDS.replace("text: It grew.", 'text: ""'),
            "a rate for a week that starts on a Tuesday": WORDS.replace("{2026-09-28: 4.5}", "{2026-09-29: 4.5}"),
            "a rate that is no number": WORDS.replace("{2026-09-28: 4.5}", "{2026-09-28: some}"),
            "a session's rate for a Sunday": WORDS.replace("{2026-10-05: 0.03}", "{2026-10-04: 0.03}"),
            "no rate for the sessions": WORDS.replace("  session_per_run: {2026-10-05: 0.03}\n", ""),
            "three rows": WORDS.replace("[Cap, Now, Typical, Highest]", "[Cap, Now, Typical]"),
            "a cap mark with no words": WORDS.replace("caps: Cap, ", ""),
        }
        for name, text in wrong.items():
            with self.subTest(name):
                self.assertNotEqual(text, WORDS)
                with self.assertRaises(evolution.EvolutionError):
                    self.load(text)


class BuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.tree = root / "results"
        self.tree.mkdir()
        self.guidance = Repo(root / "guidance")
        self.registry = Repo(root / "registry")
        self.guidance.commit({"agents-md/base.md": "# Rules\n\n## One\n\nbe kind\n"}, PERSON, "2026-09-23T12:00:00Z")
        self.guidance.commit({"agents-md/base.md": "# Rules\n\n## One\n\nbe kind\n\n## Two\n\nbe brief now\n"},
                             PERSON, "2026-10-07T12:00:00Z")
        self.guidance.commit({"docs/decisions/0001-one-page.md": "# ADR 0001: Use `one` page\n\n**Date:** 2026-09-22\n",
                              "docs/decisions/README.md": "# Records\n"}, PERSON, "2026-10-07T13:00:00Z")
        self.registry.commit({"plugins/p/skills/kept/SKILL.md": "x"}, PERSON, "2026-09-24T12:00:00Z")
        self.registry.commit({"plugins/p/skills/gone/SKILL.md": "x"}, PERSON, "2026-09-25T12:00:00Z")
        self.registry.commit({"docs/decisions/0002-undated.md": "# 0002. No date given\n\ntext\n"},
                             PERSON, "2026-10-09T12:00:00Z")
        self.doc = {
            "agent_made": {"items": [{"kind": "check", "id": "fleet-check", "created": "2026-10-06T00:00:00Z"}]},
            "skills": [{"name": "kept", "registry": "reg"}],
            "removed_skills": [{"name": "gone", "registry": "reg", "date": "2026-10-08"}],
            "hooks": {"checks": [{"name": "fleet-check", "where": "fleet"}, {"name": "undated", "where": "fleet"}]},
            "spend": {"weeks": [{"week": "2026-09-28", "eval_runs": 7}]},
        }

    def build(self, **kw) -> dict:
        args = {"doc": self.doc, "tree": self.tree, "now": NOW, "guidance": self.guidance.path,
                "registries": {"reg": self.registry.path},
                "repos": {"example-owner/guidance": self.guidance.path, "example-owner/reg": self.registry.path},
                "words": {"eras": None, "dropped": [], "loop": None}, **kw}
        return evolution.build(**args)

    def test_each_week_is_counted_at_its_end(self):
        weeks = self.build()["weeks"]
        self.assertEqual([w["week"] for w in weeks], ["2026-09-21", "2026-09-28", "2026-10-05", "2026-10-12"])
        self.assertEqual([w["words"] for w in weeks], [6, 6, 11, 11])
        self.assertEqual([w["sections"] for w in weeks], [1, 1, 2, 2])
        # The removed skill counts until the week it left; the undated check never does.
        self.assertEqual([w["skills"] for w in weeks], [2, 2, 1, 1])
        self.assertEqual([w["checks"] for w in weeks], [0, 0, 1, 1])
        # Nothing on file here, so the spend block's own figure stands.
        self.assertEqual([w["evals"] for w in weeks], [0, 7, 0, 0])
        self.assertTrue(all(tuple(w) == evolution.WEEK_KEYS for w in weeks))

    def test_a_skill_made_from_guidance_is_in_place_only_from_its_move(self):
        doc = {"skills": [{"name": n, "registry": "reg"} for n in ("moved", "copied")],
               "agent_made": {"items": [
                   {"kind": "skill", "id": n, "created": "2026-03-31T00:00:00Z",
                    "arrived": {"at": "2026-12-29T00:00:00Z", "how": n}} for n in ("moved", "copied")]}}
        self.assertEqual([start for start, _gone in evolution.spans(doc, {}, {})["skill"]],
                         ["2026-12-29T00:00:00Z", "2026-03-31T00:00:00Z"])

    def test_eval_runs_filed_outside_the_routines_folder_count_too(self):
        def file(folder: str, arms: tuple, checks: list | None = None) -> None:
            for arm in arms:
                path = self.tree / folder / arm / "summary.json"
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps({"arm": arm, "objective_checks": checks or [{"passed": True}]}), encoding="utf-8")
            (self.tree / folder / "report.md").write_text("x", encoding="utf-8")

        pair = ("with_skill", "without_skill")
        file("results/kept/20260924T100000Z", pair)
        file("results/kept/20261008T100000Z/a-task", pair)
        file("results/kept/20261009T100000Z", pair[:1])
        file("results/kept/latest", pair)
        file("results/guidance/one/20261008T110000Z", ("with_guidance_full", "with_guidance_full_minus_section"))
        file("routine-results/20261008T120000Z-abc/kept/20261008T120000Z", pair)
        self.assertEqual([w["evals"] for w in self.build()["weeks"]], [1, 7, 3, 0],
                         "a run with one arm or no time is not counted; the spend block's figure is the floor")

    def test_no_guidance_history_is_no_weeks(self):
        self.assertEqual(self.build(guidance=None)["weeks"], [])

    def test_decision_records_are_listed_newest_first(self):
        rows = self.build()["decisions"]
        self.assertEqual([(r["date"], r["title"]) for r in rows],
                         [("2026-10-09", "No date given"), ("2026-09-22", "Use one page")])
        self.assertEqual(rows[1]["url"],
                         "https://github.com/example-owner/guidance/blob/main/docs/decisions/0001-one-page.md")
        self.assertTrue(all(tuple(r) == evolution.DECISION_KEYS for r in rows))

    def test_only_public_repositories_are_read(self):
        """`loop_repos` is what the published file rests on: a repository the
        visibility list does not name brings no record."""
        paths = {explorer_data.LOOP_REGISTRY: self.registry.path}
        self.assertEqual(explorer_data.loop_repos("example-owner/evals", self.guidance.path, paths, None), {})
        only = explorer_data.loop_repos("example-owner/evals", self.guidance.path, paths,
                                        frozenset({"example-owner/evals"}))
        self.assertEqual(list(only), ["example-owner/evals"])

    def test_a_record_of_a_private_repository_stops_the_publish(self):
        story = self.build()
        both = frozenset({"example-owner/guidance", "example-owner/reg"})
        explorer_data._finish_contract({"evolution": story}, both)
        with self.assertRaisesRegex(explorer_data.Refused, "not public"):
            explorer_data._finish_contract({"evolution": story}, frozenset({"example-owner/reg"}))


if __name__ == "__main__":
    unittest.main()
