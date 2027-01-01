#!/usr/bin/env python3
"""skills-evals#72: scripts/explorer_data.py and .github/workflows/explorer-data.yml.

The explorer document is public, so the tests pin what it must carry (the
contract's shape, the paired-run counts, the guidance modes, the alerts) and,
above all, what it must never carry: a private registry's skill, a skill with
no census row, a session id or a digest.

Hermetic: a small synthetic results tree of invented data, no network, no
clock.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import shutil
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import explorer_data  # noqa: E402
import plan_week  # noqa: E402
import retire_skill  # noqa: E402
from scheduler_schedules import scheduled_on  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "explorer-data.yml"
SHA_A, SHA_B = "a" * 40, "b" * 40
AS_OF = "2026-10-31T21:00:00Z"
SESSION = "cse_" + "x" * 24  # invented; must never reach the document
DIGEST = "d" * 64
GUIDANCE_DIGESTS = {"section": DIGEST, "rest": "e" * 64}

ROSTER = {"arms": [{"id": "model-a", "reason": "invented reason a"}],
          "judge": {"id": "model-j", "reason": "invented judge reason"}}


def census(public_skills, private_names=()):
    return {"include_private_names": False, "problems": [],
            "publication": {"as_of": "2026-10-31T14:00:00Z"},
            "registries": [
                {"name": "pub", "private": False, "names_withheld": False,
                 "counts": {"covered": len(public_skills), "skipped": 1, "gap": 0,
                            "total": len(public_skills) + 1},
                 "skills": [{"skill": s, "bundle": "bundle-one", "status": "covered",
                             "reason": None, "fixtures": 1} for s in public_skills]
                 + [{"skill": "skipped-skill", "bundle": None, "status": "skipped",
                     "reason": "invented skip reason", "fixtures": 0}]},
                {"name": "priv", "private": True, "names_withheld": True,
                 "counts": {"covered": 1, "skipped": 0, "gap": 0, "total": 1},
                 "skills": [{"skill": s, "status": "covered"} for s in private_names]}]}


class Tree:
    """A results tree on disk, built one arm at a time."""

    def __init__(self, test: unittest.TestCase):
        tmp = tempfile.TemporaryDirectory(prefix="explorer-")
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tree = self.root / "tree"
        self.evals = self.root / "evals"
        self.evals.mkdir()
        self.roster = self.root / "roster.yml"
        self.roster.write_text(yaml.safe_dump(ROSTER))
        self.policy = self.root / "policy.yml"
        self.policy.write_text((ROOT / "evals" / "gate-policy.yml").read_text(encoding="utf-8"))
        self.write_json("coverage/latest.json", census(["alpha", "beta", "gamma"]))

    def write_json(self, rel, doc):
        path = self.tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")

    @staticmethod
    def trial(passed, total, judge, cost, error=None):
        return {"error": error, "agent": {"cost_usd": cost},
                "objective_checks": [{"id": f"c{i}", "passed": i < passed} for i in range(total)],
                "judge": ({"overall": judge, "dimensions": []} if judge is not None
                          else {"status": "skipped"}),
                "harness": {"version": "2.1.300 (Claude Code)"},
                "cross_model": {"model": "model-a"}}

    def skill_arm(self, skill, stamp, arm, trials, fixture=None):
        base = self.tree / "results" / skill / stamp
        arm_dir = base / (f"{fixture}/{arm}" if fixture else arm)
        arm_dir.mkdir(parents=True, exist_ok=True)
        (base / "report.md").write_text("report\n")
        for k, t in enumerate(trials, 1):
            (arm_dir / f"trial-{k}").mkdir(exist_ok=True)
            (arm_dir / f"trial-{k}" / "summary.json").write_text(json.dumps(
                {"skill": skill, **t}))
        (arm_dir / "summary.json").write_text(json.dumps({
            "skill": skill, "n": len(trials), "errors": sum(1 for t in trials if t["error"]),
            "aggregate": {}, "run": {"id": stamp, "session_id": SESSION,
                                     "harness_commit": "f" * 40},
            "harness": {"version": "2.1.300 (Claude Code)"},
            "cross_model": {"model": "model-a"}}))

    def pair(self, skill, stamp, with_trials, without_trials, fixture=None):
        self.skill_arm(skill, stamp, "with_skill", with_trials, fixture)
        self.skill_arm(skill, stamp, "without_skill", without_trials, fixture)

    def guidance_arm(self, section, stamp, arm, mode, passed, total=4):
        run_dir = self.tree / "results" / "guidance" / section / stamp
        (run_dir / arm).mkdir(parents=True, exist_ok=True)
        (run_dir / "report.md").write_text("report\n")
        (run_dir / arm / "summary.json").write_text(json.dumps({
            "subject": "guidance", "section": section, "mode": mode, "arm": arm,
            "error": None, "agent": {"cost_usd": 0.5},
            "objective_checks": [{"id": f"c{i}", "passed": i < passed} for i in range(total)],
            "judge": {"overall": 8.0, "dimensions": []},
            "harness": {"version": "2.1.301 (Claude Code)"},
            "cross_model": {"model": "model-a"},
            "run": {"id": stamp, "session_id": SESSION},
            "fixture_name": "fx", "fixture_digest": DIGEST,
            "guidance_digests": GUIDANCE_DIGESTS, "judge_conditional": False}))

    def build(self, manifest=None, issues=None):
        return explorer_data.build(
            self.tree, self.roster, self.policy, self.evals, AS_OF, SHA_A, SHA_B,
            manifest=manifest or [], issues=issues)


MANIFEST = [
    {"id": "sec-one", "heading": "Section one", "bytes": 100, "status": "covered"},
    {"id": "sec-two", "heading": "Section two", "bytes": 200, "status": "skipped",
     "reason": "invented reason"}]


class ShapeAndMathTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)
        # alpha: 3 trials each arm; one trial per arm has no judge figure.
        self.t.pair("alpha", "20261030T100000Z",
                    [Tree.trial(4, 5, 8.0, 0.25), Tree.trial(5, 5, 9.0, 0.25),
                     Tree.trial(3, 5, None, 0.5)],
                    [Tree.trial(1, 5, 4.0, 0.125), Tree.trial(2, 5, 5.0, 0.125),
                     Tree.trial(0, 5, None, 0.25)])
        self.t.pair("alpha", "20261029T100000Z", [Tree.trial(5, 5, 8.0, 0.25)],
                    [Tree.trial(0, 5, 3.0, 0.25)], fixture="fx-one")
        # beta: a with arm only, so no paired run.
        self.t.skill_arm("beta", "20261030T110000Z", "with_skill", [Tree.trial(5, 5, 8.0, 0.1)])
        self.doc = self.t.build()

    def skill(self, name):
        return next(s for s in self.doc["skills"] if s["name"] == name)

    def test_the_roster_shows_the_computed_reason_dated_not_the_stale_committed_one(self):
        # #1288: seats stay the committed file's; the reason text for the same
        # model is the newest computed one, labeled with its generated_at.
        self.t.write_json("roster/latest.json", {
            "generated_at": "2026-11-15T10:00:00Z",
            "arms": [{"id": "model-a", "reason": "carries 81.6% of usage"},
                     {"id": "model-other", "reason": "not a committed seat"}],
            "judge": {"id": "model-j", "reason": "   "}})
        r = self.t.build()["roster"]
        self.assertEqual(r["arms"], [{"model": "model-a",
                                      "reason": "carries 81.6% of usage (computed 2026-11-15)"}])
        self.assertEqual(r["judge"]["reason"], "invented judge reason")  # blank: committed text
        self.t.write_json("roster/latest.json", {"arms": [{"id": "model-a", "reason": "x"}]})
        self.assertEqual(self.t.build()["roster"]["arms"][0]["reason"], "invented reason a")

    def test_top_level_keys_and_types(self):
        d = self.doc
        # No `broken_unknown`: #544's alert is retired (#559).
        # The public data contract adds evals, hooks, lesson_funnel, activity,
        # spend and account, keeping schema_version 1
        # (test_issue_public_data_contract.py covers them).
        self.assertEqual(sorted(d), ["account", "activity", "alerts", "calendar", "context_drift_held", "context_drift_unknown",
                                     "coverage", "discarded_runs", "evals", "fires_without_results",
                                     "fixture_queue", "generated_at",
                                     "guidance", "guidance_versions", "hooks", "lesson_funnel", "lessons",
                                     "model_pairs", "newest_run", "policy", "removal_policy", "removed_skills",
                                     "roster", "schema_version",
                                     "skills", "source", "spend", "usage"])
        self.assertEqual(d["calendar"], {"anchor": "2026-10-26T17:00:00Z", "manual_resets": ["2026-11-04T18:15:00Z", "2026-12-10T19:46:00Z",
                                                                                              "2026-12-27T00:40:00Z"],
                                         "cost_start": "2026-10-19T17:00:00Z"})
        self.assertIsNone(d["usage"])
        # One model on the roster: nothing to compare (test_issue_model_pairs.py).
        self.assertIsNone(d["model_pairs"])
        # No evals/scheduled.yml, so no fixture is in the #545 scope, nor in
        # #555's: no fire file either, so the summary is unknown.
        self.assertIsNone(d["fires_without_results"])
        # No --fixture-queue report: unknown, not an empty queue.
        self.assertIsNone(d["fixture_queue"])
        # No --lessons directory: unknown, not an empty list.
        self.assertIsNone(d["lessons"])
        self.assertEqual(d["context_drift_unknown"], 0)
        self.assertEqual(d["context_drift_held"], 0)
        self.assertEqual(d["schema_version"], 1)
        self.assertEqual(d["generated_at"], AS_OF)
        self.assertEqual(d["newest_run"], "2026-10-30T10:00:00Z")
        self.assertEqual(d["source"], {"repository": "example-adopter/skills-evals",
                                       "repository_commit": SHA_A, "results_commit": SHA_B})
        self.assertEqual(d["roster"], {"arms": [{"model": "model-a", "reason": "invented reason a"}],
                                       "judge": {"model": "model-j",
                                                 "reason": "invented judge reason"}})
        self.assertEqual(d["policy"], {"benefit_confidence": 0.80, "retire_confidence": 0.90,
                                       "min_cli_versions": 2, "objective_margin": 0.15,
                                       "max_runs_per_cell": 20})
        self.assertIsInstance(d["skills"], list)
        self.assertIsInstance(d["guidance"]["sections"], list)
        self.assertIsInstance(d["alerts"], list)
        self.assertEqual(d["coverage"], {"as_of": "2026-10-31T14:00:00Z", "covered": 3,
                                         "skipped": 1, "gap": 0, "total": 4})
        for s in d["skills"]:
            self.assertEqual(sorted(s), ["bundle", "confidence", "copies", "current_text_runs",
                                         "decisions", "description", "discarded_runs", "name",
                                         "next_test", "registry", "run_utility", "runs",
                                         "skip_reason",
                                         "stakes", "status", "usage", "use_by", "verdict",
                                         "verdict_reason"])
            # Only acsi-agentskills skills carry a deadline, and there is no checkout.
            self.assertIsNone(s["use_by"])
            # No evals/stakes.yml row: normal.
            self.assertEqual(s["stakes"], {"level": "normal"})
            # No usage census in the tree: unknown, not zero. No schedule: no test.
            self.assertIsNone(s["usage"])
            self.assertIsNone(s["copies"])
            self.assertEqual(s["next_test"], {"position": None, "band": None, "due": None,
                                              "scheduled": False})

    def test_with_and_without_are_paired_and_counted(self):
        runs = self.skill("alpha")["runs"]
        self.assertEqual([r["at"] for r in runs],
                         ["2026-10-30T10:00:00Z", "2026-10-29T10:00:00Z"])
        run = runs[0]
        self.assertEqual(run["fixture"], None)
        self.assertEqual(run["model"], "model-a")
        self.assertEqual(run["cli_version"], "2.1.300")
        self.assertEqual(run["with"], {"trials": 3, "checks_passed": 12, "checks_total": 15,
                                       "judge_mean": 8.5, "cost_usd": 1.0})
        self.assertEqual(run["without"], {"trials": 3, "checks_passed": 3, "checks_total": 15,
                                          "judge_mean": 4.5, "cost_usd": 0.5})
        self.assertEqual(run["report_url"],
                         "https://github.com/example-adopter/skills-evals/blob/persistent/"
                         "eval-results/results/alpha/20261030T100000Z/report.md")
        self.assertEqual(runs[1]["fixture"], "fx-one")

    def test_the_description_comes_from_the_registry_skill_md(self):
        reg = self.t.root / "reg"
        md = reg / "plugins" / "bundle-one" / "skills" / "alpha" / "SKILL.md"
        md.parent.mkdir(parents=True)
        md.write_text("---\nname: alpha\ndescription: >-\n  Do the alpha thing\n  with @scope/pkg.\n"
                      "  Use when asked.\n---\nbody\n", encoding="utf-8")
        nested = reg / "plugins" / "bundle-one" / "skills" / "beta" / "SKILL.md"
        nested.parent.mkdir(parents=True)
        nested.write_text("no front matter\n", encoding="utf-8")
        doc = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF,
                                  SHA_A, SHA_B, registries={"pub": {"path": reg}}, manifest=[])
        by = {s["name"]: s for s in doc["skills"]}
        self.assertEqual(by["alpha"]["description"],
                         "Do the alpha thing with scope/pkg. Use when asked.")
        self.assertIsNone(by["beta"]["description"])
        self.assertIsNone(by["gamma"]["description"])
        explorer_data.finish(doc)  # the dropped @ keeps the safety net quiet
        self.assertIsNone(explorer_data.skill_description({"pub": {"path": reg}}, "pub", ".."))
        self.assertIsNone(explorer_data.skill_description(None, "pub", "alpha"))

    def test_use_by_is_null_off_acsi_agentskills_and_an_object_on_it(self):
        import jsonschema
        import skill_usage
        reg = self.t.root / "agentskills"
        for skill in ("alpha", "beta"):
            md = reg / "plugins" / "bundle-one" / "skills" / skill / "SKILL.md"
            md.parent.mkdir(parents=True)
            md.write_text(f"---\nname: {skill}\ndescription: Does the {skill} thing.\n---\nbody\n",
                          encoding="utf-8")
        (reg / "scripts").mkdir()
        (reg / "scripts" / "plugin_layout.json").write_text(
            json.dumps({"plugins": {"bundle-one": {"skills": ["alpha", "beta"]}}}), encoding="utf-8")
        registries = {"acsi-agentskills": {
            "path": reg, "layout": "plugins/*/skills/*/SKILL.md",
            "url": "https://github.com/example-adopter/acsi-agentskills"}}
        # alpha and beta are listed under acsi-agentskills, gamma under another registry.
        doc = census(["alpha", "beta"])
        doc["registries"].insert(1, {**census(["gamma"])["registries"][0]})
        doc["registries"][0]["name"] = "acsi-agentskills"
        doc["registries"][1]["skills"] = doc["registries"][1]["skills"][:1]
        self.t.write_json("coverage/latest.json", doc)

        def built():
            return explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals,
                                       AS_OF, SHA_A, SHA_B, registries=registries, manifest=[])

        def check(document):
            schema = json.loads(explorer_data.SCHEMA_PATH.read_text(encoding="utf-8"))
            jsonschema.validate(document, schema)
            explorer_data.finish(document)
            return {s["name"]: s for s in document["skills"]}

        # No usage census: unknown, never a date.
        by = check(built())
        self.assertEqual(by["alpha"]["use_by"]["state"], "unknown")
        self.assertEqual(sorted(by["alpha"]["use_by"]),
                         ["last_use_week", "projected_usd", "removable_from", "state",
                          "use_by", "why"])
        self.assertIsNone(by["alpha"]["use_by"]["use_by"])
        # gamma is listed under another registry, so it has no deadline.
        self.assertIsNone(by["gamma"]["use_by"])
        self.assertEqual(built()["removal_policy"], {"value_per_use_usd": 10, "floor_weeks": 8})
        # A fresh census, one use in the week of 2026-10-19 and no listings.
        now = plan_week._stamp_time(explorer_data.compute_gates.parse_as_of(AS_OF))
        floor = now - timedelta(weeks=20)
        usage = skill_usage.document(
            [skill_usage.row("2026-W43", "skill", "alpha", 1, 1)], now, floor, sessions_scanned=1,
            cloud_guidance={"from": floor, "records_scanned": 1, "listing_recorded": True},
            skill_keys=["alpha", "beta"])
        skill_usage.add_rows(usage, [], skill_usage.digest_source(
            floor, now, 0, surface=skill_usage.SURFACE_CLOUD))
        self.t.write_json("usage/weekly-local.json", usage)
        by = check(built())
        self.assertEqual(by["alpha"]["use_by"]["last_use_week"], "2026-10-19")
        self.assertEqual(by["alpha"]["use_by"]["state"], "not-at-pace")
        self.assertIsNone(by["gamma"]["use_by"])
        # Without the checkout every skill reads null, and the policy is still shown.
        plain = self.t.build()
        self.assertTrue(all(s["use_by"] is None for s in plain["skills"]))
        self.assertEqual(plain["removal_policy"], {"value_per_use_usd": 10, "floor_weeks": 8})

    def test_use_by_reaches_a_date_and_due_end_to_end_and_validates(self):
        import math
        import jsonschema
        import removal_policy
        import skill_usage
        reg = self.t.root / "agentskills"
        text = "---\nname: alpha\ndescription: Does the alpha thing.\n---\nbody\n"
        md = reg / "plugins" / "bundle-one" / "skills" / "alpha" / "SKILL.md"
        md.parent.mkdir(parents=True)
        md.write_text(text, encoding="utf-8")
        (reg / "scripts").mkdir()
        (reg / "scripts" / "plugin_layout.json").write_text(
            json.dumps({"plugins": {"bundle-one": {"skills": ["alpha"]}}}), encoding="utf-8")
        registries = {"acsi-agentskills": {
            "path": reg, "layout": "plugins/*/skills/*/SKILL.md",
            "url": "https://github.com/example-adopter/acsi-agentskills"}}
        doc = census(["alpha"])
        doc["registries"][0]["name"] = "acsi-agentskills"
        self.t.write_json("coverage/latest.json", doc)
        policy = removal_policy.load()
        d = removal_policy.description_tokens(text)
        # AS_OF is Saturday 2026-10-31, in the week of Monday 2026-10-26. Cloud
        # sessions in each of the 8 weeks before it, none yet in its own week:
        # W36-W43 at `n` a week. The threshold is `full` sessions a week.
        full = (policy["value_per_use_usd"] * policy["prefix_tokens"]
                / (d * policy["reread_usd_per_session"]["cloud"] * policy["floor_weeks"]))
        now = plan_week._stamp_time(explorer_data.compute_gates.parse_as_of(AS_OF))
        floor = now - timedelta(weeks=20)

        def use_by_for(per_week):
            rows = [skill_usage.listing_row(f"2026-W{w}", "full", per_week, skill_usage.SURFACE_CLOUD)
                    for w in range(36, 44)]
            usage = skill_usage.document(
                rows, now, floor, sessions_scanned=1,
                cloud_guidance={"from": floor, "records_scanned": 1, "listing_recorded": True},
                skill_keys=["alpha"])
            skill_usage.add_rows(usage, [], skill_usage.digest_source(
                floor, now, 0, surface=skill_usage.SURFACE_CLOUD))
            self.t.write_json("usage/weekly-local.json", usage)
            built = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals,
                                        AS_OF, SHA_A, SHA_B, registries=registries, manifest=[])
            schema = json.loads(explorer_data.SCHEMA_PATH.read_text(encoding="utf-8"))
            jsonschema.validate(built, schema)
            explorer_data.finish(built)
            return next(s for s in built["skills"] if s["name"] == "alpha")["use_by"]

        # Seven actual weeks plus this one at the pace of 1.05 * `full` costs
        # 9.2 USD so far (not due) and 10.5 USD over the whole week: a date.
        n = math.ceil(full * 1.05)
        cost = d * policy["reread_usd_per_session"]["cloud"] / policy["prefix_tokens"]
        got = use_by_for(n)
        removable = datetime(2026, 10, 26, tzinfo=timezone.utc)
        self.assertEqual(got, {
            "state": "date",
            "use_by": (removable - timedelta(days=1) - skill_usage.CENSUS_MAX_AGE)
            .date().isoformat(),
            "removable_from": "2026-10-26", "last_use_week": None,
            "projected_usd": 8 * n * cost, "why": "projected at today's session pace"})
        self.assertLess(7 * n * cost, policy["value_per_use_usd"])
        # At 1.2 * `full` the seven weeks already cost enough: due now.
        n = math.ceil(full * 1.2)
        got = use_by_for(n)
        self.assertEqual(got["state"], "due")
        self.assertEqual((got["use_by"], got["removable_from"]), (None, "2026-10-26"))
        self.assertEqual(got["projected_usd"], 7 * n * cost)
        self.assertGreaterEqual(got["projected_usd"], policy["value_per_use_usd"])

    def test_stakes_rows_reach_the_document(self):
        (self.t.evals / "alpha").mkdir(parents=True, exist_ok=True)
        (self.t.evals / "stakes.yml").write_text(
            "skills:\n  - {skill: alpha, stakes: high, reason: invented reason}\n",
            encoding="utf-8")
        by = {s["name"]: s for s in self.t.build()["skills"]}
        self.assertEqual(by["alpha"]["stakes"], {"level": "high", "reason": "invented reason",
                                                 "covered_by": None})
        self.assertEqual(by["beta"]["stakes"], {"level": "normal"})

    def test_an_unpaired_run_is_not_listed(self):
        self.assertEqual(self.skill("beta")["runs"], [])
        self.assertEqual(self.skill("gamma")["runs"], [])

    def test_census_fields_ride_along(self):
        s = self.skill("alpha")
        self.assertEqual((s["registry"], s["bundle"], s["status"], s["skip_reason"]),
                         ("pub", "bundle-one", "covered", None))
        skipped = self.skill("skipped-skill")
        self.assertEqual((skipped["status"], skipped["skip_reason"], skipped["verdict"]),
                         ("skipped", "invented skip reason", None))

    def test_errored_and_infrastructure_trials_do_not_count(self):
        t = Tree(self)
        t.pair("alpha", "20261030T100000Z",
               [Tree.trial(5, 5, 8.0, 0.25), Tree.trial(0, 5, None, 0.25,
                                                         error={"type": "timeout"})],
               [Tree.trial(1, 5, 4.0, 0.125), Tree.trial(1, 5, 4.0, 0.125)])
        run = next(s for s in t.build()["skills"] if s["name"] == "alpha")["runs"][0]
        self.assertEqual(run["with"]["trials"], 1)
        self.assertEqual(run["with"]["checks_total"], 5)
        # An arm with no counted trial drops the whole pair.
        t2 = Tree(self)
        t2.pair("alpha", "20261030T100000Z", [Tree.trial(0, 5, None, 0.1, error={"type": "timeout"})],
                [Tree.trial(1, 5, 4.0, 0.125)])
        self.assertEqual(next(s for s in t2.build()["skills"] if s["name"] == "alpha")["runs"], [])

    def test_the_document_serializes_with_full_precision_and_no_nan(self):
        text = explorer_data.finish(self.doc)
        self.assertEqual(json.loads(text), self.doc)
        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(text, json.dumps(self.doc, indent=1, sort_keys=True,
                                          allow_nan=False) + "\n")


class PrivacyTests(unittest.TestCase):

    def test_a_private_registry_skill_with_runs_is_excluded(self):
        t = Tree(self)
        t.write_json("coverage/latest.json", census(["alpha"], private_names=["secret-skill"]))
        for name in ("alpha", "secret-skill"):
            t.pair(name, "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.1)],
                   [Tree.trial(1, 5, 4.0, 0.1)])
        doc = t.build()
        names = [s["name"] for s in doc["skills"]]
        self.assertIn("alpha", names)
        self.assertNotIn("secret-skill", names)
        self.assertNotIn("secret-skill", explorer_data.finish(doc))
        self.assertEqual(doc["coverage"]["total"], 2)  # the private registry is not counted

    def test_a_skill_with_runs_but_no_census_row_is_dropped(self):
        t = Tree(self)
        t.pair("retired-skill", "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.1)],
               [Tree.trial(1, 5, 4.0, 0.1)])
        self.assertNotIn("retired-skill", explorer_data.finish(t.build()))

    def test_no_session_id_or_digest_reaches_the_document(self):
        t = Tree(self)
        t.pair("alpha", "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.1)],
               [Tree.trial(1, 5, 4.0, 0.1)])
        t.guidance_arm("sec-one", "20261030T120000Z", "with_guidance_full", "full", 4)
        text = explorer_data.finish(t.build(manifest=MANIFEST))
        for forbidden in ("cse_", "session", "harness_commit", DIGEST, "e" * 64, "f" * 40):
            self.assertNotIn(forbidden, text)

    def test_the_safety_net_refuses_what_the_contract_forbids(self):
        base = {"a": "fine https://github.com/example-adopter/skills-evals/blob/x@y"}
        explorer_data.finish(base)  # an '@' inside a URL is allowed
        for label, value in (("session id", SESSION), ("session_", "session_01abc"),
                             ("e-mail", "someone@example.com"), ("digest", DIGEST),
                             ("uppercase digest", DIGEST.upper())):
            with self.subTest(label), self.assertRaises(explorer_data.Refused):
                explorer_data.finish({"a": value})
        with self.assertRaises(ValueError):
            explorer_data.finish({"a": float("nan")})

    def test_the_cli_exits_2_and_writes_nothing_when_the_safety_net_trips(self):
        t = Tree(self)
        t.write_json("regressions/latest.json", {"rows": [
            {"subject": "skill", "id": "alpha", "fixture": "fx", "model": "model-a",
             "verdict": "regressed", "reason": f"saw {SESSION} in a log"}]})
        out = t.root / "out" / "latest.json"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = explorer_data.main([
                "--results-tree", str(t.tree), "--roster", str(t.roster),
                "--policy", str(t.policy), "--evals-dir", str(t.evals), "--as-of", AS_OF,
                "--repository-commit", SHA_A, "--results-commit", SHA_B, "--out", str(out)])
        self.assertEqual(code, 2)
        self.assertIn("refusing to publish", err.getvalue())
        self.assertFalse(out.exists())

    def test_the_cli_writes_the_document_and_checks_the_commits(self):
        t = Tree(self)
        out = t.root / "out" / "latest.json"
        args = ["--results-tree", str(t.tree), "--roster", str(t.roster),
                "--policy", str(t.policy), "--evals-dir", str(t.evals), "--as-of", AS_OF,
                "--results-commit", SHA_B, "--out", str(out)]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(explorer_data.main([*args, "--repository-commit", "main"]), 2)
        self.assertEqual(explorer_data.main([*args, "--repository-commit", SHA_A]), 0)
        self.assertEqual(json.loads(out.read_text())["schema_version"], 1)


class RemovedSectionsTests(unittest.TestCase):
    """#557 (the owner, 2026-11-02): the page lists every removed section with its
    date and a link to its removal pull request, whose Revert button
    restores it."""

    def test_remove_entries_are_listed_newest_first(self):
        root = Path(tempfile.mkdtemp(prefix="removed-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "docs").mkdir()
        (root / "docs" / "guidance-impact.md").write_text(
            "# Guidance impact\n\n## Entry format\n\ntext\n\n"
            "## 2026-11-20 — bravo — remove\n- Motivation: m\n\n"
            "## 2026-11-18 — alpha — add\n- Motivation: m\n\n"
            "## 2026-11-10 — charlie — remove\n- Motivation: m\n", encoding="utf-8")
        removed = explorer_data.removed_sections(root)
        self.assertEqual([(r["id"], r["date"]) for r in removed],
                         [("bravo", "2026-11-20"), ("charlie", "2026-11-10")])
        self.assertEqual(removed[0]["reverse_url"],
                         "https://github.com/example-adopter/_agent-guidance/pulls"
                         "?q=is%3Apr+head%3Aretire-guidance%2Fbravo")

    def test_removed_skills_read_every_public_registry_and_carry_the_registry(self):
        def registry(heading, body=""):
            root = Path(tempfile.mkdtemp(prefix="removed-skills-"))
            self.addCleanup(shutil.rmtree, root, True)
            (root / "docs").mkdir()
            (root / "docs" / "skill-impact.md").write_text(
                f"# Skill impact\n\n## {heading} — remove\n\n{body}\n", encoding="utf-8")
            return {"path": root}
        found = explorer_data.removed_skills({
            "acsi-agentskills": registry("2026-11-10 — acsi-coding-anywhere/old-one"),
            # A private registry is never read: the explorer is public.
            "acsi-agentskills-private": registry("2026-11-14 — private-plugin/secret-one")})
        self.assertEqual([(r["name"], r["registry"], r["plugin"]) for r in found],
                         [("old-one", "acsi-agentskills", "acsi-coding-anywhere")])
        self.assertIn("/acsi-agentskills/pulls?q=", found[0]["reverse_url"])

    def test_removed_skills_come_from_the_registrys_impact_file(self):
        root = Path(tempfile.mkdtemp(prefix="removed-skills-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "docs").mkdir()
        (root / "docs" / "skill-impact.md").write_text(
            "# Skill impact\n\n## 2026-11-21 — acsi-coding-anywhere/example-skill — remove\n\n"
            "- Motivation: m\n\n## 2026-11-19 — acsi-coding-anywhere/other — edit\n\n- m\n",
            encoding="utf-8")
        removed = explorer_data.removed_skills({"acsi-agentskills": {"path": root}})
        self.assertEqual([(r["name"], r["plugin"], r["date"]) for r in removed],
                         [("example-skill", "acsi-coding-anywhere", "2026-11-21")])
        self.assertIn("head%3Aretire-skill%2Fexample-skill", removed[0]["reverse_url"])
        self.assertEqual(explorer_data.removed_skills({}), [])
        self.assertEqual(explorer_data.removed_skills({"other-registry": {"path": root}}), [])

    def _skill_urls(self, body: str) -> dict:
        root = Path(tempfile.mkdtemp(prefix="removed-skills-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "docs").mkdir()
        (root / "docs" / "skill-impact.md").write_text(
            "# Skill impact\n\n## 2026-11-21 — plug-one/gamma-skill — remove\n\n" + body +
            "\n## 2026-11-19 — plug-one/other — edit\n\n- See PR #999.\n", encoding="utf-8")
        return {r["name"]: r["reverse_url"]
                for r in explorer_data.removed_skills({"acsi-agentskills": {"path": root}})}

    def _section_urls(self, body: str) -> dict:
        root = Path(tempfile.mkdtemp(prefix="removed-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "docs").mkdir()
        (root / "docs" / "guidance-impact.md").write_text(
            "# Guidance impact\n\n## 2026-11-20 — delta-section — remove\n" + body +
            "\n## 2026-11-18 — alpha — add\n- See PR #999.\n", encoding="utf-8")
        return {r["id"]: r["reverse_url"] for r in explorer_data.removed_sections(root)}

    def test_a_linked_pull_request_beats_an_issue_link(self):
        urls = self._skill_urls(
            "- Motivation: [issue #23](https://github.com/example-adopter/acsi-agentskills/issues/23)"
            " step 2\n- Change: skill deleted ([#34](https://github.com/example-adopter/"
            "acsi-agentskills/pull/34))\n")
        self.assertEqual(urls["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/34")

    def test_a_bare_pr_number_names_the_guidance_pull_request(self):
        urls = self._section_urls(
            "- Change: removed the section and its eval-coverage.yml row (PR #213).\n")
        self.assertEqual(urls["delta-section"],
                         "https://github.com/example-adopter/_agent-guidance/pull/213")
        self.assertEqual(self._skill_urls("- Change: gone (PR #7).\n")["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/7")

    def test_another_repositorys_bare_pr_number_is_not_this_repositorys(self):
        # 2026-12-08: "old-registry PR #172" in bell-schedule's entry opened
        # acsi-agentskills PR #172, an unrelated pull request.
        urls = self._skill_urls("- Change: removed (archived with the old registry in\n"
                                "  old-registry PR #172.\n")
        self.assertIn("head%3Aretire-skill%2Fgamma-skill", urls["gamma-skill"])
        urls = self._skill_urls("- Change: see example-site-platform PR #9, then PR #11.\n")
        self.assertEqual(urls["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/11")
        urls = self._skill_urls("- Change: removed in acsi-agentskills PR #12.\n")
        self.assertEqual(urls["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/12")
        self.assertEqual(self._skill_urls("- PR #14.\n")["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/14")
        urls = self._skill_urls("- Change: the removal PR #13.\n")
        self.assertEqual(urls["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/13")

    def test_the_first_pull_request_in_body_order_wins(self):
        urls = self._skill_urls(
            "- Change: see PR #5, then https://github.com/example-adopter/acsi-agentskills/pull/6\n")
        self.assertEqual(urls["gamma-skill"],
                         "https://github.com/example-adopter/acsi-agentskills/pull/5")

    def test_an_issue_link_only_falls_back_to_the_search(self):
        urls = self._skill_urls(
            "- Motivation: https://github.com/example-adopter/acsi-agentskills/issues/23\n")
        self.assertIn("pulls?q=is%3Apr+head%3Aretire-skill%2Fgamma-skill", urls["gamma-skill"])
        urls = self._section_urls(
            "- Motivation: [#9](https://github.com/example-adopter/_agent-guidance/issues/9)\n")
        self.assertIn("pulls?q=is%3Apr+head%3Aretire-guidance%2Fdelta-section",
                      urls["delta-section"])

    def test_no_link_falls_back_and_the_next_entry_is_not_read(self):
        # The following entry names PR #999; it must not leak into this one.
        self.assertIn("head%3Aretire-skill%2Fgamma-skill",
                      self._skill_urls("- Motivation: m\n")["gamma-skill"])
        self.assertIn("head%3Aretire-guidance%2Fdelta-section",
                      self._section_urls("- Motivation: m\n")["delta-section"])

    def test_no_checkout_or_file_lists_nothing(self):
        self.assertEqual(explorer_data.removed_sections(None), [])
        self.assertEqual(explorer_data.removed_sections(Path("/nonexistent-dir")), [])


class SectionDescriptionTests(unittest.TestCase):
    """A section's plain sentence comes from _agent-guidance's
    agents-md/descriptions.yml beside the manifest, and reaches the section."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.manifest = self.dir / "eval-coverage.yml"
        self.manifest.write_text(yaml.safe_dump(MANIFEST), encoding="utf-8")

    def describe(self, text: str) -> None:
        (self.dir / "descriptions.yml").write_text(text, encoding="utf-8")

    def test_rows_carry_their_description(self):
        self.describe("sections:\n  sec-one: Asks for one.\n  sec-two: '  '\n  gone: Old.\n")
        rows = explorer_data.load_manifest(self.manifest)
        self.assertEqual([(r["id"], r["description"]) for r in rows],
                         [("sec-one", "Asks for one."), ("sec-two", None)])

    def test_no_file_or_a_malformed_one_leaves_none(self):
        for text in (None, "sections: [a]\n", "[unclosed\n", "checks:\n  sec-one: x\n"):
            with self.subTest(text=text):
                path = self.dir / "descriptions.yml"
                if text is None:
                    path.unlink(missing_ok=True)
                else:
                    self.describe(text)
                rows = explorer_data.load_manifest(self.manifest)
                self.assertEqual([r["description"] for r in rows], [None, None])

    def test_the_section_entry_shows_it(self):
        manifest = [dict(MANIFEST[0], description="Asks for one."), MANIFEST[1]]
        one, two = Tree(self).build(manifest=manifest)["guidance"]["sections"]
        self.assertEqual((one["description"], two["description"]), ("Asks for one.", None))


class GuidanceTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)
        stamp = "20261030T120000Z"
        for arm, mode, passed in (("with_guidance_full", "full", 4),
                                  ("without_guidance_full_minus_section",
                                   "full-minus-section", 2),
                                  ("with_guidance_section", "section", 3),
                                  ("without_guidance", "none", 1)):
            self.t.guidance_arm("sec-one", stamp, arm, mode, passed)
        self.doc = self.t.build(manifest=MANIFEST)

    def test_modes_follow_the_arm_names(self):
        one, two = self.doc["guidance"]["sections"]
        self.assertEqual((one["id"], one["heading"], one["bytes"], one["status"]),
                         ("sec-one", "Section one", 100, "covered"))
        self.assertEqual((two["status"], two["skip_reason"], two["runs"]),
                         ("skipped", "invented reason", []))
        run = one["runs"][0]
        # One run decides nothing, so the in-situ verdict is not `retire` and
        # the section-alone arm is left out (owner, 2026-11-03); `none` stays
        # for the whole-guidance headline.
        self.assertEqual(sorted(run["modes"]), ["full", "full_minus_section", "none"])
        passed = {mode: m["checks_passed"] for mode, m in run["modes"].items()}
        self.assertEqual(passed, {"full": 4, "full_minus_section": 2, "none": 1})
        self.assertIsNone(one["alone_verdict"])
        self.assertEqual(run["modes"]["full"], {"trials": 1, "checks_passed": 4,
                                                "checks_total": 4, "judge_mean": 8.0,
                                                "cost_usd": 0.5})
        self.assertEqual((run["fixture"], run["model"], run["cli_version"], run["at"]),
                         ("fx", "model-a", "2.1.301", "2026-10-30T12:00:00Z"))
        self.assertIn("/guidance/sec-one/20261030T120000Z/report.md", run["report_url"])
        for key in ("verdict", "verdict_reason", "alone_verdict"):
            self.assertIn(key, one)

    def gated(self, verdict):
        """The document with sec-one's verdict replaced by `verdict`."""
        real = explorer_data.compute_gates.compute

        def compute(*args, **kwargs):
            doc = real(*args, **kwargs)
            doc["guidance"]["sec-one"] = verdict
            return doc
        with mock.patch.object(explorer_data.compute_gates, "compute", side_effect=compute):
            return self.t.build(manifest=MANIFEST)["guidance"]["sections"][0]

    def test_the_alone_modes_are_published_when_the_in_situ_verdict_is_retire(self):
        alone = {"verdict": "retire", "cells": [cell(1, 1)]}
        for verdict in ({"verdict": "retire", "in_situ_verdict": "retire", "alone": alone,
                         "reason": "flat", "cells": [cell(2, 2)]},
                        {"verdict": "shorten-or-merge", "in_situ_verdict": "retire",
                         "alone": {**alone, "verdict": "keep"}, "cells": [cell(2, 2)]}):
            with self.subTest(verdict=verdict["verdict"]):
                one = self.gated(verdict)
                self.assertEqual(sorted(one["runs"][0]["modes"]),
                                 ["full", "full_minus_section", "none", "section"])
                self.assertEqual(one["alone_verdict"], verdict["alone"]["verdict"])
                self.assertEqual(one["current_text_runs"], 3)

    def test_the_alone_modes_are_left_out_for_any_other_in_situ_verdict(self):
        alone = {"verdict": "keep", "cells": [cell(1, 1)]}
        for in_situ in ("keep", "insufficient", "ceiling"):
            with self.subTest(in_situ=in_situ):
                one = self.gated({"verdict": in_situ, "in_situ_verdict": in_situ,
                                  "alone": alone, "cells": [cell(2, 2)]})
                self.assertEqual(sorted(one["runs"][0]["modes"]),
                                 ["full", "full_minus_section", "none"])
                self.assertIsNone(one["alone_verdict"])
                self.assertEqual(one["current_text_runs"], 2)

    def test_a_run_with_only_the_section_arm_is_not_listed_unless_it_decides(self):
        t = Tree(self)
        t.guidance_arm("sec-one", "20261030T120000Z", "with_guidance_section", "section", 3)
        self.assertEqual(t.build(manifest=MANIFEST)["guidance"]["sections"][0]["runs"], [])
        # A `none` run stays: the whole-guidance headline reads it.
        t = Tree(self)
        t.guidance_arm("sec-one", "20261030T120000Z", "without_guidance", "none", 1)
        runs = t.build(manifest=MANIFEST)["guidance"]["sections"][0]["runs"]
        self.assertEqual([sorted(r["modes"]) for r in runs], [["none"]])

    def test_a_missing_mode_is_absent(self):
        t = Tree(self)
        t.guidance_arm("sec-one", "20261030T120000Z", "with_guidance_full", "full", 4)
        run = t.build(manifest=MANIFEST)["guidance"]["sections"][0]["runs"][0]
        self.assertEqual(list(run["modes"]), ["full"])


def cell(n_with, n_without):
    return {"runs": {"with": [{"run": i} for i in range(n_with)],
                     "without": [{"run": i} for i in range(n_without)]}}


class CurrentTextRunsTests(unittest.TestCase):
    """`current_text_runs` counts with-arm runs only: they are the runs on the
    subject's current text (without-arm runs pool across text changes)."""

    def build_with(self, gates_doc):
        t = Tree(self)
        gates_doc = {"policy": {"benefit_confidence": 0.85, "retire_confidence": 0.95,
                                "min_cli_versions": 2, "objective_margin": 0.05},
                     **gates_doc}
        with mock.patch.object(explorer_data.compute_gates, "compute", return_value=gates_doc):
            return t.build(manifest=MANIFEST)

    def test_a_skill_counts_with_arm_runs_only(self):
        doc = self.build_with({"skills": {"alpha": {"verdict": "retain", "cells": [
            cell(1, 2), cell(1, 1)]}}, "guidance": {}})
        alpha = next(s for s in doc["skills"] if s["name"] == "alpha")
        self.assertEqual(alpha["current_text_runs"], 2)

    def test_a_skill_with_no_verdict_or_no_with_key_reports_zero(self):
        doc = self.build_with({"skills": {"beta": {"verdict": "insufficient", "cells": [
            {"runs": {"without": [{"run": 0}]}}, {"runs": {}}]}}, "guidance": {}})
        counts = {s["name"]: s["current_text_runs"] for s in doc["skills"]}
        self.assertEqual(counts, {"alpha": 0, "beta": 0, "gamma": 0,
                                  "skipped-skill": 0})

    def test_a_guidance_section_counts_in_situ_and_alone_cells(self):
        # The alone cells count when they factor into the decision (an
        # in-situ `retire`), and only then (owner, 2026-11-03).
        doc = self.build_with({"skills": {}, "guidance": {"sec-one": {
            "verdict": "retire", "in_situ_verdict": "retire", "reason": "flat",
            "cells": [cell(2, 5)],
            "alone": {"verdict": "retain", "cells": [cell(1, 4), cell(1, 0)]}}}})
        counts = {s["id"]: s["current_text_runs"] for s in doc["guidance"]["sections"]}
        self.assertEqual(counts, {"sec-one": 4, "sec-two": 0})
        doc = self.build_with({"skills": {}, "guidance": {"sec-one": {
            "verdict": "retain", "in_situ_verdict": "retain", "cells": [cell(2, 5)],
            "alone": {"verdict": "retain", "cells": [cell(1, 4), cell(1, 0)]}}}})
        counts = {s["id"]: s["current_text_runs"] for s in doc["guidance"]["sections"]}
        self.assertEqual(counts, {"sec-one": 2, "sec-two": 0})


class RemovalStateTests(unittest.TestCase):
    """A subject being removed has no re-check, and says where its removal
    stands, from `--removal-state` (never a guessed state without it)."""
    GATES = {"skills": {"alpha": {"verdict": "retire", "reason": "flat"},
                        "beta": {"verdict": "retire-pending", "reason": "flat"},
                        "gamma": {"verdict": "retain", "reason": "y"}},
             "guidance": {"sec-one": {"verdict": "retire", "in_situ_verdict": "retire",
                                      "reason": "flat", "cells": []}}}

    def build_with(self, removal_state=None):
        t = Tree(self)
        gates_doc = {"policy": {"benefit_confidence": 0.85, "retire_confidence": 0.95,
                                "min_cli_versions": 2, "objective_margin": 0.05}, **self.GATES}
        with mock.patch.object(explorer_data.compute_gates, "compute", return_value=gates_doc):
            doc = explorer_data.build(t.tree, t.roster, t.policy, t.evals, AS_OF, SHA_A, SHA_B,
                                      manifest=MANIFEST, removal_state=removal_state)
        explorer_data.validate(doc)  # explorer/schema.json accepts `removal`
        return doc

    @staticmethod
    def load(doc):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "removal-state.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            return explorer_data.load_removal_state(path)

    @staticmethod
    def pr(head, number=1, state="open", merged=False, repo="example-adopter/acsi-agentskills",
           **more):
        return {"repo": repo, "number": number, "head": head, "state": state, "merged": merged,
                "auto_merge": False, **more}

    @staticmethod
    def issue(subject, number=2, state="open", labels=(), kind="proposal", target="skill",
              **more):
        return {"number": number, "state": state, "labels": list(labels), **more,
                "body_markers": {"target": target, "subject": subject, "kind": kind}}

    def status(self, kind, name, verdict, prs=(), issues=()):
        return explorer_data.removal_of(kind, name, verdict,
                                        self.load({"prs": list(prs), "issues": list(issues)}))

    def test_a_worker_removal_waits_on_the_pace_hold_only_while_it_holds(self):
        # #1250: the loop worker is skipped while the pace hold holds, so the
        # fleet worker is not "making" the removal pull request.
        state = self.load({"prs": [], "issues": [self.issue("a", 23, kind="agent",
                                                            labels=["agent-ready"])]})
        run = lambda paced: explorer_data.removal_of("skill", "a", "retire", state, paced)
        self.assertEqual(run(True)["waiting"], "pace-hold")
        self.assertEqual(run(True)["state"], "worker")
        self.assertNotIn("waiting", run(False))
        # Only the worker state waits: a proposal the owner has not taken does not.
        owner = self.load({"prs": [], "issues": [self.issue("a", 24)]})
        self.assertNotIn("waiting", explorer_data.removal_of("skill", "a", "retire", owner, True))
        self.assertNotIn("waiting", explorer_data.removal_of("skill", "a", "retire-pending", None, True))

    def test_the_explorer_reads_the_pace_hold_the_guard_computes(self):
        budget = ROOT / "evals" / "budget.yml"
        t = Tree(self)
        # No account reading in the tree: the guard holds (fail safe), as fixture_queue sees it.
        self.assertTrue(explorer_data.pace_held(t.tree, budget, datetime(2026, 12, 8, tzinfo=timezone.utc)))
        self.assertFalse(explorer_data.pace_held(t.tree, t.root / "missing.yml",
                                                 datetime(2026, 12, 8, tzinfo=timezone.utc)))

    def test_a_skill_removed_in_its_registry_reads_removed_with_no_next_test(self):
        queued = {"position": 2, "band": "near", "due": "2026-12-06T00:00:00Z", "scheduled": True}
        root = Path(tempfile.mkdtemp(prefix="reg-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "skills" / "kept").mkdir(parents=True)
        (root / "skills" / "kept" / "SKILL.md").write_text("x\n", encoding="utf-8")
        removed = [{"name": n, "registry": "example-site-platform", "plugin": "example-site-platform",
                    "date": "2026-11-13", "reverse_url": f"https://github.com/example-adopter/example-site-platform/pull/{i}"}
                   for i, n in ((1016, "gone"), (1017, "kept"))]

        def rows():
            return [{"name": n, "registry": "example-site-platform", "verdict": "insufficient",
                     "next_test": dict(queued)} for n in ("gone", "kept", "never-removed")]
        # Absent from the checkout: removed, pull request linked, no test in line.
        out = rows()
        explorer_data.mark_removed(out, removed, {"example-site-platform": {"path": root}})
        explorer_data.without_test(out)
        self.assertEqual(out[0]["removal"], {"state": "removed", "since": "2026-11-13",
                                             "url": "https://github.com/example-adopter/example-site-platform/pull/1016"})
        self.assertEqual(out[0]["next_test"], {"position": None, "band": None, "due": None,
                                               "scheduled": False})
        # Back in the registry, or never listed: untouched.
        for untouched in out[1:]:
            self.assertNotIn("removal", untouched)
            self.assertEqual(untouched["next_test"], queued)
        # An absent or unreadable checkout is unknown, never "removed".
        for registries in (None, {}, {"example-site-platform": {"path": root / "missing"}}):
            out = rows()
            explorer_data.mark_removed(out, removed, registries)
            self.assertTrue(all("removal" not in r for r in out), registries)
        self.assertTrue(plan_week.removal_frozen("insufficient", "removed"))

    def test_build_marks_a_removed_skill_and_validates(self):
        t = Tree(self)
        reg = t.root / "reg"
        (reg / "docs").mkdir(parents=True)
        (reg / "docs" / "skill-impact.md").write_text(
            "## 2026-11-13 — pub-plugin/alpha — remove\n\n- PR #7.\n", encoding="utf-8")
        (reg / "plugins" / "bundle-one" / "skills" / "beta").mkdir(parents=True)
        (reg / "plugins" / "bundle-one" / "skills" / "beta" / "SKILL.md").write_text(
            "x\n", encoding="utf-8")
        gates_doc = {"policy": {"benefit_confidence": 0.85, "retire_confidence": 0.95,
                                "min_cli_versions": 2, "objective_margin": 0.05},
                     "skills": {"alpha": {"verdict": "insufficient", "reason": "few"}},
                     "guidance": {}}
        public = {"pub": {"repo": "example-adopter/pub-repo", "layout": "plugins/*/skills/*/SKILL.md"}}
        with mock.patch.object(explorer_data.compute_gates, "compute", return_value=gates_doc), \
                mock.patch.object(explorer_data, "public_registry_repos", return_value=public):
            doc = explorer_data.build(t.tree, t.roster, t.policy, t.evals, AS_OF, SHA_A, SHA_B,
                                      registries={"pub": {"path": reg}}, manifest=MANIFEST)
        explorer_data.validate(doc)
        by = {s["name"]: s for s in doc["skills"]}
        self.assertEqual(by["alpha"]["removal"]["state"], "removed")
        self.assertEqual(by["alpha"]["removal"]["url"], "https://github.com/example-adopter/pub-repo/pull/7")
        self.assertEqual(by["alpha"]["next_test"],
                         {"position": None, "band": None, "due": None, "scheduled": False})
        self.assertEqual([(r["name"], r["registry"]) for r in doc["removed_skills"]],
                         [("alpha", "pub")])

    def test_a_subject_being_removed_has_no_place_in_line_and_no_recheck(self):
        rows = [{"verdict": v, "removal": {"state": st} if st else None,
                 "next_test": {"position": 3, "band": "near",
                               "due": "2026-12-06T00:00:00Z", "scheduled": True}}
                for v, st in (("retire", "queued"), ("retire-pending", "waiting-turn"),
                              ("retain", None), (None, None), ("retire", "unknown"),
                              ("retire", None))]
        explorer_data.without_test(rows)
        self.assertEqual([(r["next_test"]["position"], r["next_test"]["due"]) for r in rows],
                         [(None, None), (None, None), (3, "2026-12-06T00:00:00Z"),
                          (3, "2026-12-06T00:00:00Z"), (None, None), (None, None)])
        self.assertEqual(rows[0]["next_test"]["scheduled"], True)

    def test_a_declined_or_owner_held_removal_keeps_its_next_test_as_the_planner_does(self):
        # The planner re-checks these (plan_week.removal_frozen), so the page
        # may show the next test beside "removal declined".
        for state in ("declined", "owner", "blocked"):
            row = {"verdict": "retire", "removal": {"state": state},
                   "next_test": {"position": None, "band": None,
                                 "due": "2026-12-06T00:00:00Z", "scheduled": True}}
            explorer_data.without_test([row])
            self.assertEqual(row["next_test"]["due"], "2026-12-06T00:00:00Z", state)
            self.assertFalse(plan_week.removal_frozen("retire", state), state)
        for state in ("pr-open", "worker", "waiting-turn", "queued", "removed", "unknown", None):
            self.assertTrue(plan_week.removal_frozen("retire-pending", state), state)
        self.assertFalse(plan_week.removal_frozen("keep", "queued"))

    def test_a_pull_request_the_loop_withdrew_is_a_pause_not_a_decline(self):
        # Mirrors retire_skill.loop_withdrawn: the loop opened it, it carries
        # the label, the loop closed it, and it is unmerged.
        bot = retire_skill.LOOP_AUTHOR
        label = retire_skill.WITHDRAWN_LABEL
        base = {"state": "closed", "closed_at": "2026-11-01T00:00:00Z"}
        withdrawn = self.pr("retire-skill/a", 8, author=bot, labels=[label], closed_by=bot, **base)
        self.assertEqual(self.status("skill", "a", "retire", [withdrawn]), {"state": "queued"})
        self.assertEqual(self.status("skill", "a", "retire-pending", [withdrawn]),
                         {"state": "waiting-turn"})
        for more in ({"closed_by": "a-person"}, {"closed_by": None}, {"labels": []},
                     {"author": "a-person"}):
            row = self.pr("retire-skill/a", 8, **{**{"author": bot, "labels": [label],
                                                      "closed_by": bot}, **more}, **base)
            self.assertEqual(self.status("skill", "a", "retire", [row])["state"], "declined", more)
        # A row without the new fields (an older file) is a decline, as before.
        self.assertEqual(self.status("skill", "a", "retire",
                                     [self.pr("retire-skill/a", 8, **base)])["state"], "declined")

    def test_an_issue_with_no_stamp_is_the_owners_and_an_on_hold_one_says_so(self):
        legacy = self.issue("a", 21, kind="legacy")
        self.assertEqual(self.status("skill", "a", "retire", issues=[legacy]),
                         {"state": "owner", "reason": "proposal",
                          "url": "https://github.com/example-adopter/skills-evals/issues/21"})
        held = self.issue("a", 22, kind="agent", labels=["agent-ready", "on-hold"])
        self.assertEqual(self.status("skill", "a", "retire", issues=[held]),
                         {"state": "owner", "reason": "on-hold",
                          "url": "https://github.com/example-adopter/skills-evals/issues/22"})
        self.assertEqual(self.status("skill", "a", "retire", issues=[
            self.issue("a", 23, kind="agent", labels=["agent-ready"])])["state"], "worker")
        # The built document validates against the schema with a reason.
        doc = self.build_with(self.load({"prs": [], "issues": [held]}))
        explorer_data.validate(doc)

    def test_without_the_file_each_removal_is_unknown(self):
        doc = self.build_with()
        by = {s["name"]: s for s in doc["skills"]}
        self.assertEqual(by["alpha"]["removal"], {"state": "unknown"})
        self.assertEqual(by["beta"]["removal"], {"state": "unknown"})
        self.assertNotIn("removal", by["gamma"])
        sec = {s["id"]: s for s in doc["guidance"]["sections"]}
        self.assertEqual(sec["sec-one"]["removal"], {"state": "unknown"})
        self.assertNotIn("removal", sec["sec-two"])
        self.assertIsNone(explorer_data.load_removal_state(Path("/nonexistent/removal.json")))
        self.assertIsNone(self.load({"prs": []}))

    def test_a_built_document_reads_each_state_from_the_file(self):
        state = self.load({"prs": [self.pr("retire-skill/alpha", 7, created_at="2026-11-10T01:02:03Z")],
                           "issues": [self.issue("sec-one", 9, target="guidance",
                                                 labels=["agent-ready"], kind="agent")]})
        doc = self.build_with(state)
        by = {s["name"]: s for s in doc["skills"]}
        self.assertEqual(by["alpha"]["removal"], {
            "state": "pr-open", "url": "https://github.com/example-adopter/acsi-agentskills/pull/7",
            "since": "2026-11-10T01:02:03Z"})
        self.assertEqual(by["beta"]["removal"], {"state": "waiting-turn"})
        sec = {s["id"]: s for s in doc["guidance"]["sections"]}
        self.assertEqual(sec["sec-one"]["removal"]["state"], "worker")
        self.assertEqual(sec["sec-one"]["removal"]["url"],
                         "https://github.com/example-adopter/skills-evals/issues/9")
        for subject in (*by.values(), *sec.values()):
            if subject.get("verdict") in ("retire", "retire-pending"):
                self.assertEqual((subject["next_test"]["position"], subject["next_test"]["due"]),
                                 (None, None))

    def test_each_state_in_order(self):
        s = self.status
        merged = self.pr("retire-skill/a", 5, state="closed", merged=True,
                         merged_at="2026-11-12T12:00:00Z")
        self.assertEqual(s("skill", "a", "retire", [merged]),
                         {"state": "removed", "url": "https://github.com/example-adopter/acsi-agentskills/pull/5",
                          "since": "2026-11-12T12:00:00Z"})
        # A merged removal of a skill whose verdict is no longer retire is not "removed".
        self.assertIsNone(s("skill", "a", "retain", [merged]))
        self.assertEqual(s("skill", "a", "retire", [self.pr("retire-skill/a", 6, repo="example-adopter/example-site-platform")])["state"], "pr-open")
        owner = self.issue("a", 11, labels=["agent-blocked"])
        self.assertEqual(s("skill", "a", "retire", issues=[owner]),
                         {"state": "owner", "reason": "proposal", "url": "https://github.com/example-adopter/skills-evals/issues/11"})
        self.assertEqual(s("skill", "a", "retire", issues=[self.issue("a", 12, labels=["agent-blocked"], kind="agent")])["state"], "blocked")
        for label in ("agent-ready", "agent-working"):
            self.assertEqual(s("skill", "a", "retire", issues=[self.issue("a", 13, labels=[label])])["state"], "worker")
        self.assertEqual(s("skill", "a", "retire", issues=[self.issue("a", 14, kind="agent")])["state"], "worker")
        self.assertEqual(s("skill", "a", "retire-pending"), {"state": "waiting-turn"})
        self.assertEqual(s("skill", "a", "retire"), {"state": "queued"})
        closed_pr = self.pr("retire-skill/a", 8, state="closed", closed_at="2026-11-01T00:00:00Z")
        self.assertEqual(s("skill", "a", "retire", [closed_pr])["state"], "declined")
        closed_issue = self.issue("a", 15, state="closed", closed_at="2026-11-02T00:00:00Z")
        declined = s("skill", "a", "retire", issues=[closed_issue])
        self.assertEqual((declined["state"], declined["since"]), ("declined", "2026-11-02T00:00:00Z"))
        # A retire-pending subject with a closed issue is still waiting its turn.
        self.assertEqual(s("skill", "a", "retire-pending", issues=[closed_issue]), {"state": "waiting-turn"})
        # A kept subject shows only a removal in flight.
        self.assertIsNone(s("skill", "a", "retain", issues=[closed_issue]))
        self.assertEqual(s("skill", "a", "retain", issues=[owner])["state"], "owner")

    def test_rows_off_the_shape_are_ignored(self):
        state = self.load({"prs": [
            self.pr("retire-skill/a", 1, repo="Evil/repo"),            # not a registry
            self.pr("retire-guidance/a", 2),                           # guidance lives in _agent-guidance
            self.pr("improve-skill/a", 3),                             # not a removal head
            self.pr("retire-skill/a", 4, state="open", merged=True),   # contradictory
            self.pr("retire-skill/a", "5")],                           # number is not an int
            "issues": [self.issue("a", 6, kind="withdrawal"),          # the pause cap's notice
                       self.issue("../x", 7), "junk"]})
        self.assertEqual(state, {"prs": {}, "issues": {}})
        guidance = self.load({"prs": [self.pr("retire-guidance/s", 3, repo="example-adopter/_agent-guidance")],
                              "issues": []})
        self.assertEqual(explorer_data.removal_of("guidance", "s", "retire", guidance)["url"],
                         "https://github.com/example-adopter/_agent-guidance/pull/3")


class AlertTests(unittest.TestCase):

    GATES = {"skills": {"alpha": {"verdict": "retire", "reason": "no benefit in any cell"},
                        "hidden": {"verdict": "retire", "reason": "x"},
                        "beta": {"verdict": "retain", "reason": "y"}},
             "guidance": {"sec-one": {"verdict": "retire", "reason": "flat"}}}
    ROWS = {"rows": [
        {"subject": "skill", "id": "alpha", "fixture": "fx", "model": "model-a",
         "verdict": "regressed", "reason": "the pass rate fell"},
        {"subject": "guidance", "id": "sec-one", "fixture": "fx", "model": "model-b",
         "verdict": "lost-delta", "reason": "the gap closed"},
        {"subject": "skill", "id": "beta", "verdict": "improved", "reason": "up"},
        {"subject": "skill", "id": "stable-one", "verdict": "stable"},
        {"subject": "skill", "id": "hidden", "verdict": "regressed", "reason": "private"}]}

    def alerts(self, issues=None):
        return explorer_data.build_alerts(self.GATES, self.ROWS, issues or {},
                                          {"alpha", "beta"}, {"sec-one"})

    def test_retire_verdicts_and_regression_rows_become_alerts(self):
        alerts = self.alerts()
        by = {(a["kind"], a["subject"], a["name"]): a for a in alerts}
        self.assertEqual(set(by), {("retire", "skill", "alpha"), ("retire", "guidance", "sec-one"),
                                   ("regression", "skill", "alpha"),
                                   ("regression", "guidance", "sec-one")})
        self.assertIn("no benefit in any cell", by[("retire", "skill", "alpha")]["text"])
        regression = by[("regression", "guidance", "sec-one")]
        self.assertEqual(regression["model"], "model-b")
        self.assertIn("lost-delta", regression["text"])
        self.assertTrue(all(a["url"] is None for a in alerts))

    def test_regression_alerts_carry_their_figures_as_fields(self):
        policy = {"objective_drop": 0.15, "judge_drop": 1.0}
        regressions = {"policy": {"skills": policy, "guidance": policy}, "rows": [
            {"subject": "skill", "id": "alpha", "fixture": "fx", "model": "model-a", "verdict": "regressed",
             "reason": "r", "numbers": {"judge": {"previous": 8.0, "current": 6.5, "change": -1.5, "noise": 0.5},
                                        "delta": None,
                                        "objective": {"previous": 1.0, "current": 0.5, "change": -0.5000000000000009,
                                                      "noise": 0.072189541352795}}},
            {"subject": "guidance", "id": "sec-one", "fixture": "fy", "model": "model-b", "verdict": "lost-delta",
             "reason": "r", "numbers": {"objective": None, "judge": None,
                                        "delta": {"previous": 0.16666666666666663, "current": 0.0}}}]}
        alerts = explorer_data.build_alerts(self.GATES, regressions, {}, {"alpha"}, {"sec-one"})
        by = {a["name"]: a for a in alerts if a["kind"] == "regression"}
        self.assertEqual((by["alpha"]["verdict"], by["alpha"]["measure"], by["alpha"]["fixture"]),
                         ("regressed", "objective", "fx"))
        self.assertEqual((by["alpha"]["drop"], by["alpha"]["threshold"], by["alpha"]["noise"]),
                         (0.5000000000000009, 0.15, 0.072189541352795))
        self.assertEqual((by["sec-one"]["measure"], by["sec-one"]["previous"], by["sec-one"]["current"]),
                         ("advantage", 0.16666666666666663, 0.0))

    def test_regression_alerts_pass_the_counts_through_and_validate(self):
        window = {"runs": 4, "trials": 12, "checks_passed": 36, "checks_total": 48, "judge_mean": None}
        counts = {"with": {"previous": window, "current": dict(window, checks_passed=12, judge_mean=5.5)},
                  "without": None}
        policy = {"objective_drop": 0.15, "judge_drop": 1.0}
        regressions = {"policy": {"skills": policy, "guidance": policy}, "rows": [
            {"subject": "skill", "id": "alpha", "fixture": "fx", "model": "model-a", "verdict": "regressed",
             "reason": "r", "numbers": {"objective": {"previous": 0.75, "current": 0.25, "change": -0.5, "noise": 0.0},
                                        "judge": None, "delta": None, "counts": counts}}]}
        alerts = explorer_data.build_alerts(self.GATES, regressions, {}, {"alpha"}, {"sec-one"})
        self.assertEqual([a["counts"] for a in alerts if a["kind"] == "regression"], [counts])
        import json, jsonschema
        schema = json.loads(explorer_data.SCHEMA_PATH.read_text(encoding="utf-8"))
        alert = next(a for a in alerts if a["kind"] == "regression")
        jsonschema.validate(alert, {"$defs": schema["$defs"], "$ref": "#/$defs/alert"})
        alert["counts"]["with"]["current"]["checks_total"] = "many"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(alert, {"$defs": schema["$defs"], "$ref": "#/$defs/alert"})

    def test_a_guidance_regression_alert_names_its_pair(self):
        # 2026-12-08: a section's alone and in-situ alerts read as one alert
        # because the pair was dropped. It is carried, worded and validated.
        rows = {"rows": [
            {"subject": "guidance", "id": "sec-one", "fixture": "fx", "model": "model-b",
             "pair": pair, "verdict": "regressed", "reason": "r"}
            for pair in ("in_situ", "alone")] + [
            {"subject": "skill", "id": "alpha", "fixture": "fx", "model": "model-a",
             "pair": "alone", "verdict": "regressed", "reason": "r"}]}
        alerts = [a for a in explorer_data.build_alerts(self.GATES, rows, {}, {"alpha"}, {"sec-one"})
                  if a["kind"] == "regression"]
        by = {(a["name"], a.get("pair")): a for a in alerts}
        self.assertEqual(set(by), {("sec-one", "in_situ"), ("sec-one", "alone"), ("alpha", None)})
        self.assertNotEqual(by[("sec-one", "in_situ")]["text"], by[("sec-one", "alone")]["text"])
        self.assertIn("(section alone)", by[("sec-one", "alone")]["text"])
        self.assertIn("(with the rest of the guidance)", by[("sec-one", "in_situ")]["text"])
        import json, jsonschema
        schema = json.loads(explorer_data.SCHEMA_PATH.read_text(encoding="utf-8"))
        for alert in alerts:
            jsonschema.validate(alert, {"$defs": schema["$defs"], "$ref": "#/$defs/alert"})
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(dict(alerts[0], pair="both"),
                                {"$defs": schema["$defs"], "$ref": "#/$defs/alert"})

    def test_alerts_about_unlisted_subjects_are_dropped(self):
        self.assertFalse([a for a in self.alerts() if a["name"] == "hidden"])

    def test_issue_urls_fill_the_regression_alerts_only(self):
        url = "https://github.com/example-adopter/skills-evals/issues/7"
        guidance_url = "https://github.com/example-adopter/skills-evals/issues/8"
        alerts = self.alerts({"skills-evals:regression:alpha": url,
                              "skills-evals:regression:guidance:sec-one": guidance_url,
                              "skills-evals:regression:beta": "https://example.com/not-github"})
        urls = {(a["kind"], a["subject"]): a["url"] for a in alerts}
        self.assertEqual(urls[("regression", "skill")], url)
        self.assertEqual(urls[("regression", "guidance")], guidance_url)
        self.assertIsNone(urls[("retire", "skill")])

    def test_markers_are_read_from_issue_bodies(self):
        listing = [
            {"url": "https://github.com/o/r/issues/1",
             "body": "text\n<!-- skills-evals:regression:alpha -->"},
            {"url": "https://github.com/o/r/issues/2",
             "body": "<!-- skills-evals:regression:guidance:sec-one -->"},
            {"url": "https://github.com/o/r/issues/3", "body": None}, "junk"]
        self.assertEqual(explorer_data.issue_markers(listing), {
            "skills-evals:regression:alpha": "https://github.com/o/r/issues/1",
            "skills-evals:regression:guidance:sec-one": "https://github.com/o/r/issues/2"})

    def test_regression_rows_in_the_tree_reach_the_document(self):
        t = Tree(self)
        t.pair("alpha", "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.1)],
               [Tree.trial(1, 5, 4.0, 0.1)])
        t.write_json("regressions/latest.json", self.ROWS)
        url = "https://github.com/example-adopter/skills-evals/issues/7"
        doc = t.build(issues={"skills-evals:regression:alpha": url})
        found = [a for a in doc["alerts"] if a["kind"] == "regression"]
        self.assertEqual([(a["name"], a["url"]) for a in found], [("alpha", url)])


def qcell(skill, fixture, cls, newest=None, verdict=None, section=None, runs=1):
    return {"skill": "" if section else skill, "section": section, "fixture": fixture,
            "model": "model-a", "class": cls, "verdict": verdict, "with_runs": runs,
            "without_runs": runs, "newest": newest, "usd_per_fire": None,
            "usd_per_arm_trial": None, "empty_fires": 0}


class NotSchedulableTests(unittest.TestCase):
    """A held scheduled cell is no queue entry; a public one is an alert, a
    private one is never named."""
    NOW = explorer_data.plan_week._stamp_time("20261101T000000Z")

    def held(self, skill, reason):
        return {**qcell(skill, f"evals/{skill}/x", "missing"), "schedulable": False,
                "hold_reason": reason}

    def test_the_queue_skips_held_cells(self):
        cells = [self.held("iso", "no context"), qcell("ok", "evals/ok/x", "missing")]
        q = explorer_data.test_queue(cells, {"model-a": 1.0}, self.NOW)
        self.assertEqual(set(q), {("skill", "ok")})

    def test_a_public_held_cell_is_an_alert_and_a_private_one_is_not(self):
        gates_doc = {"skills": {}}
        cells = [self.held("iso", "no context"), self.held("pin", "null pin"),
                 self.held("hidden", "private, paused"), qcell("ok", "evals/ok/x", "missing")]
        alerts = explorer_data.build_alerts(gates_doc, None, {}, {"iso", "pin", "ok"}, set(),
                                            cells)
        got = {(a["kind"], a["name"], a["model"], a["fixture"], a["reason"]) for a in alerts}
        self.assertEqual(got, {("not-schedulable", "iso", "model-a", "evals/iso/x", "no context"),
                               ("not-schedulable", "pin", "model-a", "evals/pin/x", "null pin")})
        # Even when the private skill is listed, its cell raises nothing.
        alerts = explorer_data.build_alerts(gates_doc, None, {}, {"hidden"}, set(), cells)
        self.assertEqual(alerts, [])


class QueueConfidenceUsageTests(unittest.TestCase):
    """The page's order (next test first), its confidence line and its
    real-use count (the owner, 2026-11-01)."""

    NOW = explorer_data.plan_week._stamp_time("20261101T000000Z")

    def test_queue_follows_the_planner_bands_then_the_recheck_date(self):
        cells = [qcell("near", "evals/near", "insufficient", newest="20261030T000000Z", runs=2),
                 qcell("miss", "evals/miss", "missing"),
                 qcell("", "evals/guidance/sec/fx", "insufficient", runs=1,
                       newest="20261030T000000Z", section="sec"),
                 qcell("kept", "evals/kept", "benefit", newest="20261025T000000Z",
                       verdict="keep"),
                 qcell("open", "evals/open", "insufficient", newest="20261025T000000Z",
                       verdict="keep")]
        q = explorer_data.test_queue(cells, {"model-a": 1.0}, self.NOW)
        self.assertEqual(q[("skill", "miss")]["position"], 1)
        self.assertEqual(q[("skill", "miss")]["band"], "missing")
        # A guidance cell is never near: its section is focused, after near.
        self.assertEqual(q[("skill", "near")]["position"], 2)
        self.assertEqual(q[("guidance", "sec")], {"position": 3, "band": "focus",
                                                  "due": None, "scheduled": True})
        # Kept: no fire now, a re-check eight weeks after the newest run.
        self.assertEqual(q[("skill", "kept")], {"position": None, "band": None,
                                                "due": "2026-12-20T00:00:00Z",
                                                "scheduled": True})
        self.assertEqual(q[("skill", "open")]["due"], "2026-12-20T00:00:00Z")

    def test_renumber_counts_only_listed_subjects(self):
        rows = [{"next_test": {"position": 5}}, {"next_test": {"position": None}},
                {"next_test": {"position": 2}}]
        explorer_data.renumber(rows)
        self.assertEqual([r["next_test"]["position"] for r in rows], [2, None, 1])

    def test_confidence_is_the_family_keep_level_and_the_weakest_no_help(self):
        # 2026-11-03: `helps` is the subject's keep level, 1 - m x the
        # smallest objective keep p (the judge does not vote, so its levels
        # are not read); `no_help` the weakest no-help level over the cells
        # that vote on removal.
        verdict = {"keep_family": 2, "cells": [
            {"objective": {"helps_confidence": 0.4, "no_help_confidence": 0.7},
             "keep_tests": [{"route": "objective", "p": 0.6}],
             "judge": {"helps_confidence": 0.9, "no_help_confidence": 0.1}},
            {"objective": {"helps_confidence": 0.95, "no_help_confidence": 0.3},
             "keep_tests": [{"route": "objective", "p": 0.05}]}]}
        got = explorer_data.subject_confidence(verdict)
        self.assertEqual((got["helps"], got["no_help"]), (0.9, 0.3))
        # A family of one, or none recorded, is m = 1.
        self.assertEqual(explorer_data.subject_confidence(
            {**verdict, "keep_family": None})["helps"], 0.95)
        # A ceiling or broken cell does not vote, so it does not lower no_help.
        verdict["cells"].append({"class": "ceiling", "objective": {"no_help_confidence": 0.0}})
        verdict["cells"].append({"class": "cannot-discriminate"})
        self.assertEqual(explorer_data.subject_confidence(verdict)["no_help"], 0.3)
        # A voting cell with no figure blocks a no-help claim; no figure at all is None.
        verdict["cells"].append({"class": "missing"})
        self.assertEqual(explorer_data.subject_confidence(verdict)["no_help"], 0.0)
        empty = {**{k: None for k in ("helps", "no_help", "keep_pairs", "no_help_pairs",
                                      "max_pairs", "keep_family")}, "cells": []}
        self.assertEqual(explorer_data.subject_confidence({"cells": [{"class": "missing"}]}), empty)
        self.assertEqual(explorer_data.subject_confidence({}), empty)

    def test_confidence_carries_the_pair_counts_behind_each_level(self):
        verdict = {"keep_family": 2, "cells": [
            {"objective": {"no_help_confidence": 0.7, "pairs": 11},
             "keep_tests": [{"route": "objective", "p": 0.6}]},
            {"objective": {"no_help_confidence": 0.3, "pairs": 6},
             "keep_tests": [{"route": "objective", "p": 0.05}]}]}
        got = explorer_data.subject_confidence(verdict)
        # keep comes from the second cell (smallest p), remove from the second
        # (lowest level), and the busiest cell is the first.
        self.assertEqual((got["keep_pairs"], got["no_help_pairs"], got["max_pairs"],
                          got["keep_family"]), (6, 6, 11, 2))
        verdict["cells"][1]["objective"]["pairs"] = "6"
        got = explorer_data.subject_confidence(verdict)
        self.assertEqual((got["keep_pairs"], got["no_help_pairs"], got["max_pairs"]),
                         (None, None, 11))

    def test_confidence_lists_each_figured_cell_for_the_gain_range_chart(self):
        # The page's gain range chart: one row per cell with an objective
        # figure, in percentage points, rounded to one decimal only here.
        verdict = {"keep_family": 2, "cells": [
            {"fixture": "fx-two", "model": "model-b", "class": "benefit",
             "objective": {"delta": 0.22049, "pairs": 5, "benefit_lower": 0.0123456,
                           "retire_upper": 0.61449, "no_help_confidence": 0.0},
             "keep_tests": [{"route": "objective", "p": 0.01}]},
            {"fixture": "fx-one", "model": "model-a", "class": "ceiling",
             "objective": {"delta": -0.05, "pairs": 12, "benefit_lower": -1.7,
                           "retire_upper": 0.04449, "no_help_confidence": 0.95}},
            {"fixture": "fx-three", "model": "model-a", "class": "missing"}]}
        got = explorer_data.subject_confidence(verdict)["cells"]
        self.assertEqual(got, [
            {"model": "model-a", "task": "fx-one", "pairs": 12, "gain": -5.0,
             "low": -100.0, "high": 4.4, "votes": False, "status": "no-room"},
            {"model": "model-b", "task": "fx-two", "pairs": 5, "gain": 22.0,
             "low": 1.2, "high": 61.4, "votes": True, "status": "keeps"}])
        # Each class maps to one status; an unlisted one is open.
        for cls, status in (("no-benefit", "removes-ready"), ("ceiling-unconfirmed", "no-room"),
                            ("paused", "paused"), ("insufficient", "open"),
                            ("cannot-discriminate", "open")):
            verdict["cells"][1]["class"] = cls
            row = explorer_data.subject_confidence(verdict)["cells"][0]
            self.assertEqual(row["status"], status, cls)
            self.assertEqual(row["votes"], cls in ("no-benefit", "insufficient"), cls)
        # A gain that rounds to zero is 0.0, never -0.0.
        verdict["cells"][1]["objective"]["delta"] = -0.0001
        self.assertEqual(str(explorer_data.subject_confidence(verdict)["cells"][0]["gain"]), "0.0")
        # A number that is not finite drops the cell; a fixtureless one has no task.
        verdict["cells"][1]["objective"]["retire_upper"] = float("nan")
        verdict["cells"][0]["fixture"] = None
        got = explorer_data.subject_confidence(verdict)["cells"]
        self.assertEqual([(r["model"], r["task"]) for r in got], [("model-b", None)])
        # The document's last gate holds every row to its fields.
        doc = {"skills": [{"confidence": {"cells": got}}]}
        explorer_data.finish(doc)
        doc["skills"][0]["confidence"]["cells"][0]["extra"] = 1
        with self.assertRaises(explorer_data.Refused):
            explorer_data.finish(doc)

    def test_usage_counts_listed_skills_and_names_its_window(self):
        t = Tree(self)
        t.pair("alpha", "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.25)],
               [Tree.trial(1, 5, 4.0, 0.25)])
        rows = [{"week": w, "kind": "skill", "name": n, "repo": None, "surface": "local",
                 "invocations": k, "sessions": 1, "blocked": None, "overridden": None,
                 "outcome": None}
                for w, n, k in (("2026-10-19", "alpha", 2), ("2026-10-26", "alpha", 3),
                                ("2026-10-26", "other", 7))]
        t.write_json("usage/weekly-local.json", {
            "generated_at": "2026-10-31T16:00:00Z", "schema": 1, "rows": rows,
            "sources": [{"surface": "local", "scope": "transcripts",
                         "from": "2026-10-19T00:00:00Z", "to": "2026-10-31T16:00:00Z",
                         "sessions_scanned": 40}]})
        doc = t.build()
        by = {s["name"]: s for s in doc["skills"]}
        self.assertEqual(by["alpha"]["usage"], {"invocations": 5, "sessions": 2, "reads": 0})
        self.assertEqual(by["beta"]["usage"], {"invocations": 0, "sessions": 0, "reads": 0})
        self.assertEqual(doc["usage"], {"from": "2026-10-19T00:00:00Z",
                                        "to": "2026-10-31T16:00:00Z",
                                        "sessions_scanned": 40, "surface": "local",
                                        "cloud": None})
        explorer_data.finish(doc)

    def test_usage_counts_add_cloud_uses_and_name_the_cloud_window(self):
        t = Tree(self)
        t.pair("alpha", "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.25)],
               [Tree.trial(1, 5, 4.0, 0.25)])
        base = {"repo": None, "blocked": None, "overridden": None, "outcome": None}
        rows = [{**base, "week": "2026-10-26", "kind": "skill", "name": "alpha",
                 "surface": "local", "invocations": 2, "sessions": 1},
                {**base, "week": "2026-10-26", "kind": "skill-digest", "name": "alpha",
                 "surface": "cloud", "invocations": 3, "sessions": 2,
                 "repo": "example/skills", "digest": "0123456789ab"},
                {**base, "week": "2026-10-26", "kind": "skill-digest", "name": "beta",
                 "surface": "local", "invocations": 9, "sessions": 1,
                 "repo": "example/skills", "digest": "0123456789ab"}]
        t.write_json("usage/weekly-local.json", {
            "generated_at": "2026-10-31T16:00:00Z", "schema": 1, "rows": rows,
            "sources": [{"surface": "local", "scope": "transcripts",
                         "from": "2026-10-19T00:00:00Z", "to": "2026-10-31T16:00:00Z",
                         "sessions_scanned": 40},
                        {"surface": "cloud", "scope": "skill-records",
                         "from": "2026-10-26T00:00:00Z", "to": "2026-10-31T16:00:00Z",
                         "events_scanned": 3}]})
        doc = t.build()
        by = {s["name"]: s for s in doc["skills"]}
        # Local 2 calls in 1 session plus cloud 3 in 2; a local digest row repeats a skill row, so it never adds.
        self.assertEqual(by["alpha"]["usage"], {"invocations": 5, "sessions": 3, "reads": 0})
        self.assertEqual(by["beta"]["usage"], {"invocations": 0, "sessions": 0, "reads": 0})
        self.assertEqual(doc["usage"]["cloud"], {"from": "2026-10-26T00:00:00Z",
                                                 "to": "2026-10-31T16:00:00Z",
                                                 "events_scanned": 3})
        explorer_data.finish(doc)

    def test_usage_counts_reads_apart_from_calls_on_every_surface(self):
        # The owner, 2026-11-15: a session that read a skill's installed files used
        # it. Reads stay apart from calls so the page can show both.
        t = Tree(self)
        t.pair("alpha", "20261030T100000Z", [Tree.trial(5, 5, 8.0, 0.25)],
               [Tree.trial(1, 5, 4.0, 0.25)])
        base = {"repo": None, "blocked": None, "overridden": None, "outcome": None}
        rows = [{**base, "week": "2026-10-26", "kind": "skill", "name": "alpha",
                 "surface": "local", "invocations": 2, "sessions": 1},
                {**base, "week": "2026-10-26", "kind": "skill-read", "name": "alpha",
                 "surface": "local", "invocations": 1, "sessions": 1},
                {**base, "week": "2026-10-26", "kind": "skill-read", "name": "alpha",
                 "surface": "cloud", "invocations": 2, "sessions": 2},
                {**base, "week": "2026-10-26", "kind": "skill-read", "name": "gamma",
                 "surface": "local", "invocations": 4, "sessions": 4}]
        t.write_json("usage/weekly-local.json", {
            "generated_at": "2026-10-31T16:00:00Z", "schema": 1, "rows": rows,
            "sources": [{"surface": "local", "scope": "transcripts",
                         "from": "2026-10-19T00:00:00Z", "to": "2026-10-31T16:00:00Z",
                         "sessions_scanned": 40}]})
        doc = t.build()
        by = {s["name"]: s for s in doc["skills"]}
        self.assertEqual(by["alpha"]["usage"], {"invocations": 2, "sessions": 1, "reads": 3})
        self.assertEqual(by["beta"]["usage"], {"invocations": 0, "sessions": 0, "reads": 0})
        explorer_data.finish(doc)
        explorer_data.validate(doc)
        # The contract holds `reads` to a count.
        by["alpha"]["usage"]["reads"] = -1
        with self.assertRaises(explorer_data.Refused):
            explorer_data.validate(doc)


class FixtureQueueFieldTests(unittest.TestCase):
    """the owner, 2026-11-03: the fixture queue's report (scripts/fixture_queue.py)
    is in the document as `fixture_queue`, carried as is, or None."""

    REPORT = {"schema": 1, "generated_at": "2026-11-01T00:00:00Z",
              "requests": [{"issue": 3, "kind": "needs-fixtures", "subject": "alpha",
                            "state": "open", "opened_at": "2026-10-20T00:00:00Z",
                            "closed_at": None, "prs": []}],
              "fixtures": [], "findings": [],
              "totals": {"requests_open": 1, "requests_closed": 0, "prs_merged": 0,
                         "fixtures_real_work": 0, "fixtures_invented": 0,
                         "fixture_runs": 0, "cost_points": 0, "cost_usd": 0}}

    def test_loaded_or_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.json"
            self.assertIsNone(explorer_data.load_fixture_queue(None))
            self.assertIsNone(explorer_data.load_fixture_queue(path))
            for bad in ("{", "[]", json.dumps({**self.REPORT, "schema": 2}),
                        json.dumps({**self.REPORT, "totals": []}),
                        json.dumps({k: v for k, v in self.REPORT.items() if k != "fixtures"})):
                path.write_text(bad, encoding="utf-8")
                with self.subTest(bad=bad[:30]):
                    self.assertIsNone(explorer_data.load_fixture_queue(path))
            path.write_text(json.dumps(self.REPORT), encoding="utf-8")
            self.assertEqual(explorer_data.load_fixture_queue(path), self.REPORT)

    def test_carried_into_the_document_and_through_the_gate(self):
        t = Tree(self)
        doc = explorer_data.build(t.tree, t.roster, t.policy, t.evals, AS_OF, SHA_A, SHA_B,
                                  manifest=[], fixture_queue=self.REPORT)
        self.assertEqual(doc["fixture_queue"], self.REPORT)
        explorer_data.finish(doc)
        # The gate still applies inside it.
        leak = {**self.REPORT, "requests": [{**self.REPORT["requests"][0],
                                             "subject": "someone@example.com"}]}
        with self.assertRaises(explorer_data.Refused):
            explorer_data.finish({**doc, "fixture_queue": leak})

    def test_the_cli_passes_the_file(self):
        t = Tree(self)
        queue, out = t.root / "queue.json", t.root / "out.json"
        queue.write_text(json.dumps(self.REPORT), encoding="utf-8")
        code = explorer_data.main([
            "--results-tree", str(t.tree), "--roster", str(t.roster),
            "--policy", str(t.policy), "--evals-dir", str(t.evals), "--as-of", AS_OF,
            "--repository-commit", SHA_A, "--results-commit", SHA_B,
            "--fixture-queue", str(queue), "--out", str(out)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.read_text())["fixture_queue"], self.REPORT)


class WorkflowTests(unittest.TestCase):

    def setUp(self):
        self.doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        self.on = self.doc.get("on", self.doc.get(True))

    def test_triggers(self):
        on = scheduled_on(self.on, WORKFLOW.name)
        self.assertEqual(sorted(on), ["schedule", "workflow_dispatch", "workflow_run"])
        run = self.on["workflow_run"]
        self.assertEqual(run["types"], ["completed"])
        ingest = yaml.safe_load((ROOT / ".github/workflows/routine-eval-ingest.yml")
                                .read_text(encoding="utf-8"))
        self.assertEqual(run["workflows"], [ingest["name"]])
        self.assertEqual(len(on["schedule"]), 1)

    def test_permissions_are_minimal(self):
        self.assertEqual(self.doc["permissions"], {})
        build, publish = self.doc["jobs"]["build"], self.doc["jobs"]["publish"]
        # #555: `actions: read` lists the fire runs for `fires_without_results`.
        # The fixture queue (2026-11-03): `pull-requests: read` lists the pull
        # requests; `queue-alerts` and `copy-alerts` (2026-11-28) alone write issues.
        self.assertEqual(build["permissions"], {"actions": "read", "contents": "read",
                                                "issues": "read", "pull-requests": "read"})
        self.assertEqual(publish["permissions"], {"contents": "write"})
        self.assertEqual(sorted(self.doc["jobs"]), ["build", "copy-alerts", "cross-checks",
                                                    "publish",
                                                    "queue-alerts", "trace-triggers"])
        for name in ("queue-alerts", "copy-alerts", "cross-checks", "trace-triggers"):
            self.assertEqual(self.doc["jobs"][name]["permissions"],
                             {"contents": "read", "issues": "write"})
        self.assertEqual(publish["needs"], "build")

    def test_nothing_from_the_event_is_interpolated_into_a_run_block(self):
        for name, job in self.doc["jobs"].items():
            for step in job["steps"]:
                for text in (step.get("run") or "",):
                    with self.subTest(job=name, step=step.get("name")):
                        self.assertNotRegex(text, r"\$\{\{\s*(github\.event|inputs)\b")

    def test_it_publishes_only_to_the_results_branch(self):
        steps = self.doc["jobs"]["publish"]["steps"]
        push = next(s for s in steps if s["name"].startswith("Commit to"))["run"]
        self.assertIn("HEAD:refs/heads/persistent/eval-results", push)
        self.assertNotRegex(push, r"origin\s+(HEAD:)?(refs/heads/)?main\b")
        self.assertIn("merge-base --is-ancestor", push)

    def test_every_action_is_locked_and_listed_for_this_workflow(self):
        sys.path.insert(0, str(ROOT / "test"))
        import lockfile_pins
        locked = yaml.safe_load(lockfile_pins.LOCKFILE.read_text(encoding="utf-8"))
        listed = set(locked["workflows"][".github/workflows/explorer-data.yml"])
        used = {s["uses"] for job in self.doc["jobs"].values() for s in job["steps"]
                if "uses" in s}
        self.assertEqual(used, listed)
        for uses in used:
            self.assertIsNone(lockfile_pins.lock_problem(uses, "explorer-data.yml"))

    def test_ci_runs_the_suite_when_the_workflow_changes(self):
        ci = yaml.load((ROOT / ".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader)
        path = ".github/workflows/explorer-data.yml"
        salient = next(s for s in ci["jobs"]["suite"]["steps"] if s.get("id") == "salient")
        self.assertIn(path, salient["env"]["SALIENT_PATHS"].splitlines())


if __name__ == "__main__":
    unittest.main()
