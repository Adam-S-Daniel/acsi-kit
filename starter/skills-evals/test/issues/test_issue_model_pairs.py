#!/usr/bin/env python3
"""scripts/model_pairs.py: two models compared only on the tasks both ran, in
the same version, each task counted once (the owner, 2026-12-30).

The runs are invented records in compute_gates.build_index's shape, but for one
test that builds the document from a small tree of invented results. Nothing
reads the network or the clock.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from itertools import count
from math import comb
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / part) for part in ("scripts", "harness", "test", "test/issues")]

import explorer_data  # noqa: E402
import gates  # noqa: E402
import model_pairs  # noqa: E402
from test_issue_72_explorer_data import MANIFEST, Tree  # noqa: E402

NEW, OLD, OTHER, OTHER_OLD = "claude-fable-3-1", "claude-fable-3-0", "claude-saga-3-1", "claude-saga-3-0"
SKILLS = {"sk": "sk", "sk2": "sk2"}
SECTIONS = {"sec": "A section"}


class Runs:
    """An index under construction: each `add` is one run of both arms, scored on ten checks."""

    def __init__(self) -> None:
        self.index: dict = {"runs": [], "guidance_runs": []}
        self.at = count(1)

    def add(self, model: str, without: int | None, passed: int | None, *, skill: str = "sk", fixture: str | None = "one",
            kind: str = "runs", version: str | None = "v1", text: str | None = "t1", times: int = 1,
            pair: str = "in_situ", without_version: str | None = None) -> "Runs":
        for _ in range(times):
            n = next(self.at)
            for role, k in (("with", passed), ("without", without)):
                if k is None:
                    continue
                trials = [{"scored": k >= 0, "checks": {str(i): i < k for i in range(10)} if k >= 0 else {}}]
                digest = version if role == "with" or without_version is None else without_version
                self.index[kind].append({"skill": skill, "fixture": fixture, "model": model, "role": role, "pair": pair,
                                         "path": f"r{n}", "timestamp": f"2026-10-01T00:{n // 60:02}:{n % 60:02}Z",
                                         "fixture_digest": digest, "tested_digest": text, "trials": trials})
        return self

    def build(self, roster: tuple = (NEW, OTHER)) -> dict | None:
        return model_pairs.build(self.index, list(roster), SKILLS, SECTIONS)

    def only(self, roster: tuple = (NEW, OTHER)) -> dict:
        pairs = self.build(roster)["pairs"]
        assert len(pairs) == 1, [p["said"]["title"] for p in pairs]
        return pairs[0]


class MatchingTests(unittest.TestCase):
    def test_a_task_only_one_model_ran_moves_neither_share(self):
        runs = Runs().add(NEW, 5, 9).add(OTHER, 5, 9).add(NEW, 0, 0, fixture="hard").add(OTHER, 10, 10, skill="sk2")
        pair = runs.only()
        self.assertEqual((pair["tasks"], pair["skills"], pair["sections"], pair["changed"]), (1, 1, 0, 0))
        self.assertEqual(pair["share"], {"without": {"a": 0.5, "b": 0.5}, "with": {"a": 0.9, "b": 0.9}})

    def test_each_task_counts_once_however_often_it_ran(self):
        runs = Runs().add(NEW, 0, 10, times=9).add(OTHER, 0, 10).add(NEW, 10, 10, fixture="two").add(OTHER, 10, 10, fixture="two")
        self.assertEqual(runs.only()["share"]["without"], {"a": 0.5, "b": 0.5})

    def test_a_task_that_changed_between_the_two_is_counted_apart_and_not_compared(self):
        for change in ({"version": "v2"}, {"text": "t2"}):
            runs = Runs().add(NEW, 5, 9).add(OTHER, 5, 9).add(NEW, 1, 1, fixture="two").add(OTHER, 9, 9, fixture="two", **change)
            pair = runs.only()
            self.assertEqual((pair["tasks"], pair["changed"]), (1, 1), change)
            self.assertEqual(pair["said"]["left"], "1 more task changed between the two, so it is left out.")
        self.assertIsNone(Runs().add(NEW, 5, 9).add(OTHER, 5, 9, version="v2").build(), "nothing shared is no block")

    def test_the_newest_version_both_ran_is_the_one_compared(self):
        runs = Runs().add(NEW, 1, 1).add(OTHER, 1, 1).add(NEW, 6, 7, version="v2").add(OTHER, 6, 7, version="v2").add(NEW, 9, 9, version="v3")
        pair = runs.only()
        self.assertEqual(pair["share"]["with"], {"a": 0.7, "b": 0.7})
        self.assertEqual((pair["tasks"], pair["changed"]), (1, 0))
        self.assertEqual(pair["rows"][0]["tasks"][0]["with"]["a"], {"passed": 7, "checks": 10, "runs": 1})

    def test_a_run_that_cannot_be_matched_is_left_out(self):
        for name, odd in {"unknown files": {"version": None}, "unknown text": {"text": None},
                          "arms on different files": {"without_version": "v0"}, "a pair of another kind": {"pair": "alone"},
                          "a target the page does not list": {"skill": "private"}}.items():
            self.assertIsNone(Runs().add(NEW, 5, 9, **odd).add(OTHER, 5, 9, **odd).build(), name)
        self.assertIsNone(Runs().add(NEW, None, 9).add(OTHER, 5, 9).build(), "one arm only")
        self.assertIsNone(Runs().add(NEW, -1, -1).add(OTHER, 5, 9).build(), "the judge's score alone")

    def test_a_renamed_task_is_one_task(self):
        with mock.patch.dict(gates.FIXTURE_ALIASES, {("sk", ""): "one"}, clear=True):
            pair = Runs().add(NEW, 5, 9, fixture=None).add(OTHER, 5, 9).only()
        self.assertEqual([t["task"] for t in pair["rows"][0]["tasks"]], ["one"])

    def test_one_skill_and_one_section_of_the_same_task_name_stay_two_tasks(self):
        runs = Runs()
        for model in (NEW, OTHER):
            runs.add(model, 5, 9).add(model, 8, 9, skill="sec", kind="guidance_runs")
        pair = runs.only()
        self.assertEqual((pair["tasks"], pair["skills"], pair["sections"]), (2, 1, 1))
        self.assertEqual({(r["kind"], r["name"]) for r in pair["rows"]}, {("skills", "sk"), ("guidance", "A section")})
        self.assertEqual(pair["said"]["over"], "2 tasks from 1 skill and 1 guidance section.")


class ChanceTests(unittest.TestCase):
    def test_every_way_to_deal_the_runs_is_counted(self):
        low, high = [(1, 10)] * 4, [(9, 10)] * 4
        self.assertEqual(model_pairs.chance(low, high), 2 / comb(8, 4), "the seen deal and its mirror")
        self.assertEqual(model_pairs.chance(low, low), 1.0)
        self.assertEqual(model_pairs.chance([(0, 10)], [(10, 10)] * 3), 1 / 4)

    def test_runs_scored_on_different_numbers_of_checks_are_compared_by_share(self):
        self.assertEqual(model_pairs.chance([(1, 2)] * 3, [(4, 8), (5, 10), (3, 6)]), 1.0)

    def test_a_clear_gap_names_the_model_that_passed_more(self):
        low, high = [(1, 10)] * 4, [(9, 10)] * 4
        self.assertEqual((model_pairs.call(high, low), model_pairs.call(low, high)), ("a", "b"))

    def test_too_few_runs_is_not_the_same_as_no_difference(self):
        low, high = [(0, 10)], [(10, 10)]
        self.assertEqual(model_pairs.call(low * 3, high * 3), "few", "2 of 20 deals: no gap could pass")
        self.assertEqual(model_pairs.call(low * 3, high * 4), "b", "1 of 35")
        self.assertEqual(model_pairs.call([(5, 10)] * 4, [(5, 10)] * 4), "close")

    def test_the_call_over_all_tasks(self):
        self.assertEqual(model_pairs.overall([0.1] * 6), "a")
        self.assertEqual(model_pairs.overall([-0.1] * 6), "b")
        self.assertEqual(model_pairs.overall([0.1, -0.1] * 6), "close")
        self.assertEqual(model_pairs.overall([0.0] * 6), "close")
        self.assertEqual(model_pairs.overall([0.9, -0.3, 0.3, -0.3, 0.3, -0.3]), "unsure", "a wide gap chance could still explain")
        self.assertEqual(model_pairs.overall([0.1] * 5), "unsure", "too few tasks")


class PairTests(unittest.TestCase):
    ALL = (NEW, OLD, OTHER, OTHER_OLD)

    def test_the_new_models_then_each_against_its_last_version_then_the_old_ones(self):
        runs = Runs()
        for model in self.ALL:
            runs.add(model, 5, 9)
        self.assertEqual([(p["a"], p["b"], p["kind"]) for p in runs.build()["pairs"]],
                         [(NEW, OTHER, "current"), (OLD, NEW, "version"), (OTHER_OLD, OTHER, "version"),
                          (OLD, OTHER_OLD, "previous")])

    def test_a_pair_with_no_shared_task_is_missing_not_zero(self):
        runs = Runs().add(NEW, 5, 9).add(OTHER, 5, 9).add(OLD, 5, 9, fixture="two")
        self.assertEqual([p["kind"] for p in runs.build()["pairs"]], ["current"])

    def test_the_version_before_is_the_newest_earlier_one_of_the_same_family(self):
        ran = {"claude-fable-3-9", "claude-fable-3-10", "claude-fable-3-12", "claude-saga-3-10"}
        self.assertEqual(model_pairs.previous("claude-fable-3-11", ran), "claude-fable-3-10")
        self.assertIsNone(model_pairs.previous("claude-saga-3-10", ran))

    def test_a_roster_of_three_gives_every_two(self):
        third, runs = "claude-tale-3", Runs()
        for model in (NEW, OTHER, third):
            runs.add(model, 5, 9)
        self.assertEqual([p["said"]["title"] for p in runs.build((NEW, OTHER, third))["pairs"]],
                         ["Fable 3.1 and Saga 3.1", "Fable 3.1 and Tale 3", "Saga 3.1 and Tale 3"])

    def test_the_targets_that_differ_most_come_first(self):
        runs = Runs()
        for fixture in ("one", "two"):
            runs.add(NEW, 5, 5, fixture=fixture, times=4).add(OTHER, 5, 5, fixture=fixture, times=4)
        runs.add(NEW, 9, 9, skill="sk2", times=4).add(OTHER, 1, 9, skill="sk2", times=4)
        pair = runs.only()
        self.assertEqual([r["id"] for r in pair["rows"]], ["sk2", "sk"])
        self.assertEqual(pair["calls"], {"without": {"close": 2, "a": 1, "b": 0, "few": 0},
                                         "with": {"close": 3, "a": 0, "b": 0, "few": 0}})
        self.assertEqual(pair["said"]["without"],
                         "Without it: no clear difference on 2 of 3 tasks, Fable 3.1 better on 1.")
        self.assertTrue(all(sum(n.values()) == pair["tasks"] for n in pair["calls"].values()))

    def test_a_models_name_leaves_out_its_date(self):
        self.assertEqual([model_pairs.friendly(m) for m in ("claude-fable-3-1", "claude-fable-3-20991231", "tale", "7")],
                         ["Fable 3.1", "Fable 3", "Tale", "7"])


class SentenceTests(unittest.TestCase):
    def lead(self, *calls) -> str:
        """`calls`: (kind, call with, call without) of invented pairs."""
        return model_pairs.finding([{"kind": kind, "names": {"a": "A 1", "b": "B 2"},
                                     "overall": {"with": helped, "without": alone}} for kind, helped, alone in calls])

    def test_the_lead_follows_the_calls(self):
        for helped, words in {"close": "A 1 and B 2 pass about the same share of checks", "a": "A 1 passes more checks than B 2",
                              "b": "B 2 passes more checks than A 1", "unsure": "A 1 and B 2 cannot be told apart yet"}.items():
            self.assertEqual(self.lead(("current", helped, helped)),
                             f"On the same tasks, {words}, with the matching skill or guidance or without it.")
        self.assertEqual(self.lead(("current", "close", "b")),
                         "On the same tasks, A 1 and B 2 pass about the same share of checks with the matching skill or "
                         "guidance. Without it, B 2 passes more.")

    def test_versions_share_a_sentence_only_when_they_came_out_alike(self):
        alike = self.lead(("current", "close", "close"), ("version", "close", "b"), ("version", "close", "b"))
        self.assertTrue(alike.endswith("Each passes more without it than the version before, and about the same with it."), alike)
        mixed = self.lead(("current", "close", "close"), ("version", "close", "b"), ("version", "a", "b"))
        self.assertNotIn("Each passes", mixed)
        self.assertEqual(mixed.count("A 1"), 3, mixed)

    def test_older_versions_against_each_other_stay_out_of_the_lead(self):
        self.assertEqual(self.lead(("current", "close", "close"), ("previous", "a", "a")), self.lead(("current", "close", "close")))

    def test_the_lead_from_runs(self):
        runs = Runs()
        for i in range(6):
            runs.add(NEW, 3, 9, fixture=f"f{i}").add(OTHER, 6, 9, fixture=f"f{i}")
        self.assertEqual(runs.build()["finding"],
                         "On the same tasks, Fable 3.1 and Saga 3.1 pass about the same share of checks with the matching "
                         "skill or guidance. Without it, Saga 3.1 passes more.")

    def test_the_pages_words_are_plain(self):
        said = [w for v in model_pairs.WORDS.values() for w in (v if isinstance(v, list) else [v])]
        for text in said:
            self.assertIsNone(re.search("[\u2013\u2014\u2192]|\\btest", text), text)


class ContractTests(unittest.TestCase):
    def setUp(self):
        runs = Runs()
        for model in PairTests.ALL:
            runs.add(model, 5, 9, times=4).add(model, 5, 9, skill="sec", kind="guidance_runs", fixture=None)
        self.block = runs.build()
        self.doc = {"model_pairs": self.block, "skills": [{"name": "sk"}], "guidance": {"sections": [{"id": "sec"}]}}

    def test_the_block_matches_the_published_contract(self):
        import jsonschema
        schema = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        block = {**schema["properties"]["model_pairs"], "$defs": schema["$defs"]}
        for value in (self.block, None):
            jsonschema.validate(value, block, cls=jsonschema.validators.validator_for(schema))
            explorer_data._finish_contract({**self.doc, "model_pairs": value}, frozenset())

    def test_the_document_compares_the_rosters_models_on_the_results_tree(self):
        tree = Tree(self)
        tree.roster.write_text(json.dumps({"arms": [{"id": m, "reason": "invented"} for m in (NEW, OTHER)],
                                           "judge": {"id": "model-j", "reason": "invented"}}), encoding="utf-8")
        for hour, (model, alone) in enumerate(((NEW, 1), (OTHER, 3)), 10):
            stamp = f"20261030T{hour}0000Z"
            for arm, mode, passed in (("with_guidance_full", "full", 4),
                                      ("without_guidance_full_minus_section", "full-minus-section", alone)):
                tree.guidance_arm("sec-one", stamp, arm, mode, passed)
                path = tree.tree / "results" / "guidance" / "sec-one" / stamp / arm / "summary.json"
                path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "cross_model": {"model": model}}),
                                encoding="utf-8")
        doc = tree.build(MANIFEST)
        (pair,) = doc["model_pairs"]["pairs"]
        self.assertEqual((pair["a"], pair["b"], pair["tasks"]), (NEW, OTHER, 1))
        self.assertEqual(pair["share"], {"without": {"a": 0.25, "b": 0.75}, "with": {"a": 1.0, "b": 1.0}})
        self.assertEqual([(r["kind"], r["id"], r["name"]) for r in pair["rows"]], [("guidance", "sec-one", "Section one")])
        explorer_data._finish_contract(doc, frozenset())

    def test_no_digest_or_path_is_published(self):
        text = json.dumps(self.block)
        for private in ('"v1"', '"t1"', '"r1"', "digest", "2026-10-01"):
            self.assertNotIn(private, text)

    def test_a_key_or_a_target_beyond_the_contract_is_refused(self):
        def refused(change) -> None:
            doc = json.loads(json.dumps(self.doc))
            change(doc["model_pairs"]["pairs"][0])
            with self.assertRaises(explorer_data.Refused):
                explorer_data._finish_contract(doc, frozenset())
        refused(lambda p: p.update(path="x"))
        refused(lambda p: p["rows"][0].update(digest="x"))
        refused(lambda p: p["rows"][0]["tasks"][0].update(digest="x"))
        refused(lambda p: p["rows"][0].update(id="a-private-skill"))


if __name__ == "__main__":
    unittest.main()
