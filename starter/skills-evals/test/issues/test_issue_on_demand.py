#!/usr/bin/env python3
"""Evals only when needed (the owner, 2026-12-29; docs/decisions/0020): the switch,
the request list, the new-model batch, and what the planner, the spend guard,
the removal script, the credit lane and the issue filer do under them.

    python3 -m pytest test/issues/test_issue_on_demand.py -q
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "harness"), str(ROOT / "test" / "issues")]
import account_week  # noqa: E402
import allowance_guard as guard  # noqa: E402
import credit_lane  # noqa: E402
import on_demand  # noqa: E402
import plan_week  # noqa: E402
import retire_skill  # noqa: E402
import work_item_issues  # noqa: E402

NOW = datetime(2027, 1, 13, 12, tzinfo=timezone.utc)  # a Wednesday
NEW = "claude-opus-6"
OLD = "claude-sonnet-5-6"
SETUP = "evals/setup-skill/one"


class Tree(unittest.TestCase):
    """A small checkout: the policy, the request list and a roster history."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "evals").mkdir()
        for name in ("on-demand.yml", "budget.yml", "credit-policy.yml"):
            shutil.copy(ROOT / "evals" / name, self.root / "evals" / name)
        self.requests([])

    def edit(self, change) -> None:
        path = self.root / "evals" / "on-demand.yml"
        doc = yaml.safe_load(path.read_text())
        change(doc)
        path.write_text(yaml.safe_dump(doc))

    def requests(self, rows) -> None:
        (self.root / "evals" / "requests.yml").write_text(yaml.safe_dump({"requests": rows}))

    def git(self, *args, when=None) -> None:
        env = {**os.environ}
        if when:
            env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = when.isoformat()
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=self.root, env=env, check=True, capture_output=True)

    def roster(self, *ids, when) -> None:
        if not (self.root / ".git").exists():
            self.git("init", "-q", "-b", "main")
        (self.root / "evals" / "roster.yml").write_text(
            yaml.safe_dump({"arms": [{"id": i} for i in ids]}))
        self.git("add", "-A")
        self.git("commit", "-qm", "roster", when=when)


def row(name="some-skill", key="skill", purpose="removal", asked="2027-01-12", **over) -> dict:
    return {key: name, "purpose": purpose, "asked_on": asked, "reason": "about to be cut",
            "link": "https://example.com/1", **over}


class PolicyFile(Tree):
    def test_the_committed_files_load_and_the_setup_fixture_exists(self):
        policy = on_demand.load_policy(ROOT)
        on_demand.load_requests(ROOT)
        self.assertTrue((ROOT / policy.new_model.setup_fixture / "fixture.yaml").is_file())
        scheduled = yaml.safe_load((ROOT / "evals" / "scheduled.yml").read_text())["fixtures"]
        self.assertIn(policy.new_model.setup_fixture, [f["path"] for f in scheduled])

    def test_a_missing_or_malformed_policy_is_an_error_never_a_default(self):
        def drop(doc):
            del doc["weekly_points"]
        cases = [drop, lambda d: d.update(mode="off"), lambda d: d.update(extra=1),
                 lambda d: d.update(weekly_points=0), lambda d: d.update(weekly_points=26),
                 lambda d: d["new_model"].update(raised_points=31),
                 lambda d: d["new_model"].update(raised_points=d["weekly_points"] / 2),
                 lambda d: d["new_model"].update(tiers=["haiku"]),
                 lambda d: d["new_model"].update(seated_from="2026-12-29"),
                 lambda d: d["new_model"].update(compare_after_days=d["request_days"]),
                 lambda d: d["new_model"].update(setup_fixture="../x")]
        for number, change in enumerate(cases):
            with self.subTest(case=number):
                shutil.copy(ROOT / "evals" / "on-demand.yml", self.root / "evals")
                self.edit(change)
                with self.assertRaises(on_demand.OnDemandError):
                    on_demand.load_policy(self.root)
        (self.root / "evals" / "on-demand.yml").unlink()
        with self.assertRaises(on_demand.OnDemandError):
            on_demand.load_policy(self.root)
        self.assertEqual(on_demand.main(["mode", "--root", str(self.root)]), 1)

    def test_a_malformed_request_is_an_error(self):
        for bad in ([row(section="x")], [row(purpose="maybe")], [row(asked="soon")],
                    [row(link="http://x")], [row(reason=" ")], [row("../x")], [row(), row()],
                    [{"skill": "x"}]):
            with self.subTest(rows=bad):
                self.requests(bad)
                with self.assertRaises(on_demand.OnDemandError):
                    on_demand.load_requests(self.root)

    def test_a_request_lapses(self):
        policy = on_demand.load_policy(self.root)
        old = (NOW - timedelta(days=policy.request_days)).date()
        self.requests([row("in-time", asked=str(old)),
                       row("lapsed", asked=str(old - timedelta(days=1)))])
        self.assertEqual(on_demand.requested(self.root, NOW), {("skill", "in-time")})
        self.edit(lambda d: d.update(mode="continuous"))
        self.assertIsNone(on_demand.requested(self.root, NOW))


class NewModels(Tree):
    def setUp(self):
        super().setUp()
        self.roster("claude-opus-5-6", OLD, when=datetime(2026, 12, 22, tzinfo=timezone.utc))
        self.policy = on_demand.load_policy(self.root)

    def models(self):
        return on_demand.new_models(self.policy, self.root)

    def test_the_rosters_first_version_is_not_new(self):
        self.edit(lambda d: d["new_model"].update(seated_from="2026-01-01T00:00:00Z"))
        self.policy = on_demand.load_policy(self.root)
        self.assertEqual(self.models(), [])
        seated = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.roster(NEW, OLD, when=seated)
        self.assertEqual([m.model for m in self.models()], [NEW])

    def test_only_an_opus_or_sonnet_seated_since_the_start_is_new(self):
        self.assertEqual(self.models(), [])
        seated = datetime(2027, 1, 12, 9, tzinfo=timezone.utc)
        self.roster(NEW, OLD, "claude-haiku-6", when=seated)
        self.assertEqual([(m.model, m.seated) for m in self.models()], [(NEW, seated)])
        # Leaving and coming back does not make it new again.
        self.roster("claude-opus-5-6", OLD, when=seated + timedelta(days=30))
        self.assertEqual(self.models(), [])
        self.roster(NEW, OLD, when=seated + timedelta(days=60))
        self.assertEqual([m.seated for m in self.models()], [seated])

    def test_the_raised_limit_is_one_account_week(self):
        start = account_week.scheduled_week_start(NOW)
        self.assertEqual(on_demand.raised_week(start + timedelta(days=3), 4), start)
        late = start + timedelta(days=3, seconds=1)
        self.assertEqual(on_demand.raised_week(late, 4), start + timedelta(days=7))
        self.roster(NEW, OLD, when=start + timedelta(days=1))
        raised = [on_demand.weekly_limit(self.policy, self.models(), start + timedelta(days=7 * w, hours=30))
                  for w in range(-1, 4)]
        low, high = self.policy.weekly_points, self.policy.new_model.raised_points
        self.assertEqual(raised, [low, high, low, low, low])

    def test_idle_until_something_is_asked_or_a_model_is_new(self):
        self.assertTrue(on_demand.idle(self.root, NOW))
        self.requests([row()])
        self.assertFalse(on_demand.idle(self.root, NOW))
        self.requests([])
        self.roster(NEW, OLD, when=NOW - timedelta(days=1))
        self.assertFalse(on_demand.idle(self.root, NOW))
        self.assertTrue(on_demand.idle(self.root, NOW + timedelta(days=60)))

    def test_no_history_is_an_error_for_the_planner_and_the_low_limit_for_the_guard(self):
        shutil.rmtree(self.root / ".git")
        with self.assertRaises(on_demand.OnDemandError):
            self.models()
        with mock.patch.object(guard, "on_demand_used", return_value=0.0):
            state = guard.apply_on_demand({"reservation": 0.01}, self.root, self.root, {}, NOW, [])
        self.assertAlmostEqual(state["on_demand"]["limit"], self.policy.weekly_points / 100)
        self.edit(lambda d: d.update(mode="nonsense"))
        with self.assertRaises(guard.GuardError):
            guard.apply_on_demand({}, self.root, self.root, {}, NOW, [])


def cell(fixture, model, cls, runs=0, **over) -> dict:
    parts = fixture.split("/")
    section = {"section": parts[2]} if parts[1] == "guidance" else {}
    return {"skill": parts[1], "fixture": fixture, "model": model, "class": cls,
            "with_runs": runs, "without_runs": runs, "newest": None, "usd_per_fire": None,
            "empty_fires": 0, "stakes": "normal", **section, **over}


def ctx(cells, requests=(), new=(), **over) -> dict:
    return {"policy": {}, "guidance_policy": {}, "reservation": 0.0105, "overrun": 0.005,
            "improve_charge": 0.03, "room": 0.05, "points_per_usd": None,
            "model_weights": {}, "removal_prs": [], "skills": {}, "lessons": [], "cells": cells,
            "on_demand": {"limit": 0.05, "used": 0.0, "requests": dict(requests),
                          "credit_first": set(), "new_models": list(new),
                          "setup_fixture": SETUP, "skills_at_a_time": 2}, **over}


def new_model(**over) -> dict:
    return {"model": NEW, "seated": "2027-01-12T09:00:00Z", "week": "2027-01-11T17:00:00Z",
            "in_week": True, "credit_first": False, "compare_due": False, "priced": True, **over}


def fires(context) -> list:
    return [(f["fixture"], f["model"]) for f in plan_week.build_plan(context, NOW)["fires"]]


class Planner(unittest.TestCase):
    CELLS = [cell("evals/a/x", OLD, "missing"), cell("evals/b/x", OLD, "insufficient", 3),
             cell("evals/c/x", OLD, "benefit", 9, newest="20260101T000000Z"),
             cell("evals/guidance/g/x", OLD, "insufficient", 3)]

    def test_nothing_starts_by_itself(self):
        skills = {"a": {"evidence": {"headroom": 0.4, "targets": ["one:b"], "missing": []},
                        "registry_ok": True, "fixtures": 4, "holdout": "z", "pause": None}}
        continuous = {**ctx(self.CELLS, room=1.0, skills=skills), "on_demand": None}
        modes = {f["mode"] for f in plan_week.build_plan(continuous, NOW)["fires"]}
        self.assertEqual(modes, {"eval", "improve"})  # what the switch turns off
        plan = plan_week.build_plan(ctx(self.CELLS, room=1.0, skills=skills), NOW)
        self.assertEqual((plan["fires"], plan["matrix"]["include"]), ([], []))
        self.assertEqual(set(plan["unplanned"].values()), {0})
        self.assertIn(plan_week.NOT_ASKED, plan["skills"]["a"]["reasons"])
        # A removal pull request's safety evidence is an eval like any other.
        self.assertEqual(fires(ctx(self.CELLS, removal_prs=["c"])), [])

    def test_a_down_routine_sends_no_probe_nobody_asked_for(self):
        down = NOW - timedelta(hours=9)
        self.assertEqual(len(fires({**ctx(self.CELLS, routine_down=down), "on_demand": None})), 1)
        self.assertEqual(fires(ctx(self.CELLS, routine_down=down)), [])
        asked = {("skill", "b"): "removal"}
        self.assertEqual(fires(ctx(self.CELLS, asked, routine_down=down)), [("evals/b/x", OLD)])

    def test_a_request_is_planned_and_nothing_beside_it(self):
        self.assertEqual(fires(ctx(self.CELLS, {("skill", "b"): "removal"})), [("evals/b/x", OLD)])
        asked = {("guidance", "g"): "removal"}
        self.assertEqual(fires(ctx(self.CELLS, asked)), [("evals/guidance/g/x", OLD)])
        # A skill of the same name as a section is another subject.
        self.assertEqual(fires(ctx(self.CELLS, {("skill", "g"): "removal"})), [])

    def test_the_credit_has_first_call_on_a_section(self):
        context = ctx(self.CELLS, {("guidance", "g"): "removal"})
        context["on_demand"]["credit_first"] = {("guidance", "g")}
        self.assertEqual(fires(context), [])

    def test_only_a_requested_rewrite_gets_an_improvement_run(self):
        skills = {"a": {"evidence": {"headroom": 0.4, "targets": ["one:b"], "missing": []},
                        "registry_ok": True, "fixtures": 4, "holdout": "z", "pause": None}}
        for purpose, count in (("removal", 0), ("rewrite", 1)):
            plan = plan_week.build_plan(ctx([], {("skill", "a"): purpose}, skills=skills), NOW)
            self.assertEqual([f["mode"] for f in plan["fires"]], ["improve"] * count, purpose)

    def test_new_tasks_are_asked_for_only_for_a_requested_subject(self):
        skills = {"a": {"evidence": {"headroom": 0.0, "targets": [], "missing": []},
                        "registry_ok": True, "fixtures": 4, "holdout": "z", "pause": None}}
        parked = [cell("evals/a/x", OLD, "ceiling", 9)]
        def needs(asked):
            work = plan_week.build_plan(ctx(parked, asked, skills=skills), NOW)["work"]
            return [w["kind"] for w in work if w["kind"].startswith("needs-")]
        self.assertEqual(needs({}), [])
        self.assertEqual(needs({("skill", "a"): "removal"}), ["needs-harder-fixtures"])

    def batch(self, *states, new=None, **over):
        """A new model's cells: the setup fixture, two high-stakes subjects
        (one kept on another model) and four skills."""
        setup, high, kept = states
        cells = [cell(SETUP, NEW, *setup),
                 cell("evals/hot/x", NEW, *high, stakes="high"),
                 cell("evals/guidance/hot-s/x", NEW, *kept, stakes="high", verdict="keep"),
                 *(cell(f"evals/s{i}/x", NEW, "missing") for i in range(4)),
                 *self.CELLS]
        return ctx(cells, new=[new or new_model()], room=0.15,
                   skill_weights={"s0": 1, "s1": 9, "s2": 0, "s3": 4, "a": 50}, **over)

    def test_the_new_model_batch_runs_in_its_order_on_that_model_alone(self):
        none, some, good = ("missing", 0), ("insufficient", 2), ("benefit", 9)
        self.assertEqual(fires(self.batch(none, none, none)), [(SETUP, NEW)])
        self.assertEqual(fires(self.batch(some, none, some)),
                         [("evals/guidance/hot-s/x", NEW), ("evals/hot/x", NEW)])
        # Once the high-stakes subjects are decided, the most used skills.
        self.assertEqual(fires(self.batch(some, good, good)), [("evals/s1/x", NEW), ("evals/s3/x", NEW)])
        # Outside its week only the setup run goes.
        other = new_model(in_week=False)
        self.assertEqual(fires(self.batch(none, none, none, new=other)), [(SETUP, NEW)])
        self.assertEqual(fires(self.batch(some, none, none, new=other)), [])
        # Guidance waits while the credit has first call; skills do not start.
        first = new_model(credit_first=True)
        self.assertEqual(fires(self.batch(some, good, none, new=first)), [])

    def test_a_pending_or_broken_setup_run_is_not_sent_again(self):
        for over in ({"pending": True}, {"empty_fires": plan_week.BROKEN_AFTER_FIRES}):
            context = ctx([cell(SETUP, NEW, "missing", **over)],
                          new=[new_model(in_week=False)])
            self.assertEqual(fires(context), [])

    def test_what_stopped_helping_on_the_new_model_gets_its_full_eval(self):
        cells = [cell(SETUP, NEW, "insufficient", 1), cell("evals/b/x", NEW, "no-benefit", 9),
                 cell("evals/b/y", OLD, "insufficient", 4), cell("evals/c/y", OLD, "missing")]
        self.assertEqual(fires(ctx(cells, new=[new_model(in_week=False)])), [("evals/b/y", OLD)])

    def test_the_comparison_is_listed_when_due(self):
        def kinds(due):
            plan = plan_week.build_plan(ctx([], new=[new_model(compare_due=due)]), NOW)
            return [w for w in plan["work"] if w["kind"] == "new-model-comparison"]
        self.assertEqual(kinds(False), [])
        item, = kinds(True)
        issues = [{"number": 7, "state": "closed", "labels": [],
                   "body": work_item_issues.marker("new-model-comparison", NEW)}]
        base = {"routine_down": False, "work": [item]}
        created, = work_item_issues.plan(base, [], None)
        self.assertEqual((created["action"], work_item_issues.labels_of(created)),
                         ("create-issue", ["needs-thread"]))
        self.assertEqual(work_item_issues.plan(base, issues, None)[0]["action"], "none")
        still = [{**issues[0], "state": "open"}]
        self.assertEqual(work_item_issues.plan({**base, "work": []}, still, None)[0]["action"], "none")


class Guard(unittest.TestCase):
    STATE = {"spent": 0.0, "pending": 0.0, "cap": 0.25, "reservation": 0.0105,
             "improve_charge": 0.03, "pace_room": 0.0, "pace_hold": False,
             "improve_by_kind": {}, "improve_in_flight": {}}

    def at(self, used, limit=0.05, **over):
        return guard.with_on_demand({**self.STATE, **over}, limit, used)

    def test_a_fire_past_the_limit_is_refused_with_the_loops_cap_free(self):
        self.assertIsNone(guard.check(self.at(0.039)))
        self.assertEqual(guard.check(self.at(0.040)), guard.REFUSAL)
        self.assertIsNone(guard.check(self.at(0.040, limit=0.15)))
        self.assertEqual(guard.fits(self.at(0.0)), 4)
        self.assertIsNone(guard.check(self.at(0.019), "improve"))
        self.assertEqual(guard.check(self.at(0.021), "improve"), guard.REFUSAL)

    def test_no_exception_probe_or_refresh_passes_it(self):
        window = {"cap_exception": True, "eval_stop_left": 0.5, "pace_exception": True}
        self.assertEqual(guard.check(self.at(0.05, **window)), guard.REFUSAL)
        held = {"pace_hold": True, "pace_probe": True}
        self.assertIsNone(guard.check(self.at(0.0, **held)))
        self.assertEqual(guard.check(self.at(0.05, **held)), guard.PACE_REFUSAL)
        stale = {"spent": 0.25, "improve_finished": 1, "improve_finished_held": 0.25, "recent": 0}
        self.assertTrue(guard.refresh({**self.STATE, **stale}))
        self.assertFalse(guard.refresh(self.at(0.05, **stale)))

    def test_it_never_raises_the_loops_own_cap_and_leaves_drafts_alone(self):
        self.assertEqual(guard.check(self.at(0.0, limit=0.15, spent=0.245)), guard.REFUSAL)
        self.assertIsNone(guard.check(self.at(0.05), "draft"))
        self.assertIsNone(guard.check(self.at(0.05), "scaffold"))

    def test_use_counts_from_the_scheduled_reset_through_a_pressed_one(self):
        limits = guard.budget_file.load_budget(None)
        since = account_week.scheduled_week_start(NOW)
        def run(number, hours, title):
            return {"id": number, "display_title": title, "status": "completed",
                    "conclusion": "success", "event": "workflow_dispatch",
                    "run_started_at": (since + timedelta(hours=hours)).isoformat()}
        name = "Fire eval routine: eval evals/a/x claude-opus-5-6"
        before, after = run(1, 1, name), run(2, 3, name)
        draft = run(3, 2, "Fire eval routine: draft  ")
        last_week = run(4, -1, name)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(account_week, "week_start",
                                  return_value=since + timedelta(hours=2)):
            def used(*rows):
                return guard.on_demand_used(Path(tmp), limits, NOW, list(rows))
            one = used(after)
            self.assertGreater(one, 0)
            self.assertAlmostEqual(used(before, after), 2 * one)
            self.assertAlmostEqual(used(before, after, last_week), 2 * one)
            self.assertAlmostEqual(used(before, after, last_week, draft), 2 * one)


class Removals(unittest.TestCase):
    GATES = {"skills": {"asked": {"verdict": "retire-pending", "raw_verdict": "retire",
                                  "reason": "r", "runs_used": [1, 2]},
                        "other": {"verdict": "retire", "raw_verdict": "retire", "reason": "r",
                                  "runs_used": [1, 2, 3]},
                        "kept": {"verdict": "keep", "reason": "k"}},
             "guidance": {"long": {"verdict": "shorten-or-merge", "reason": "s"}}}

    def verdicts(self, requested):
        out = retire_skill.asked_only(self.GATES, requested)
        return {n: v["verdict"] for half in ("skills", "guidance") for n, v in out[half].items()}

    def test_a_verdict_acts_only_for_a_requested_subject(self):
        off = retire_skill.NOT_ASKED
        self.assertEqual(self.verdicts(set()),
                         {"asked": off, "other": off, "kept": "keep", "long": off})
        self.assertEqual(self.verdicts({("skill", "asked"), ("guidance", "long")}),
                         {"asked": "retire", "other": off, "kept": "keep",
                          "long": "shorten-or-merge"})
        self.assertIs(retire_skill.asked_only(self.GATES, None), self.GATES)
        self.assertEqual(self.GATES["skills"]["other"]["verdict"], "retire")  # not changed in place

    def test_an_unasked_verdict_leaves_the_unused_removal_its_turn(self):
        gates = {**retire_skill.asked_only(self.GATES, set()), "retirement_mode": "auto"}
        with mock.patch.object(retire_skill, "unused_plan", return_value={"action": "unused"}) as unused:
            self.assertEqual(retire_skill.plan(gates, {}, None, unused_loader=object()),
                             {"action": "unused"})
        unused.assert_called_once()


class CreditLane(Tree):
    def setUp(self):
        super().setUp()
        self.roster("claude-opus-5-6", OLD, when=datetime(2026, 12, 22, tzinfo=timezone.utc))
        self.results = self.root / "results"
        (self.results / "explorer").mkdir(parents=True)
        for section in ("asked", "decided", "hot"):
            path = self.root / "evals" / "guidance" / section / "one" / "fixture.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("prompt: p\n")

    def targets(self, roster=("claude-opus-5-6", OLD), cells=()):
        def section(name, verdict, level="normal", cells=()):
            return {"id": name, "verdict": verdict, "stakes": {"level": level},
                    "confidence": {"cells": list(cells)}}
        (self.results / "explorer" / "latest.json").write_text(json.dumps({"guidance": {"sections": [
            section("asked", "insufficient"), section("decided", "keep"),
            section("hot", "keep", "high", cells)]}}))
        return credit_lane.asked_targets(self.results, self.root / "evals", list(roster), NOW)

    def test_it_runs_requests_without_a_verdict_and_nothing_else(self):
        self.assertEqual(self.targets(), {})
        self.requests([row("asked", "section"), row("decided", "section")])
        self.assertEqual(self.targets(), {"evals/guidance/asked/one": ["claude-opus-5-6", OLD]})
        self.edit(lambda d: d.update(mode="continuous"))
        self.assertIsNone(self.targets())

    def test_a_new_models_week_adds_high_stakes_sections_on_that_model(self):
        self.roster(NEW, OLD, when=NOW - timedelta(hours=20))
        hot = "evals/guidance/hot/one"
        self.assertEqual(self.targets((NEW, OLD)), {hot: [NEW]})
        done = {"task": "one", "model": NEW, "status": "keeps"}
        self.assertEqual(self.targets((NEW, OLD), [done]), {})
        self.assertEqual(self.targets((NEW, OLD), [{**done, "model": OLD}]), {hot: [NEW]})


class Workflows(unittest.TestCase):
    def test_the_switch_reaches_every_caller_and_its_history(self):
        def steps(name):
            doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
            return [(job, step) for job in doc["jobs"].values() for step in job.get("steps", [])]

        def runs(name, text):
            return [(job, s["run"]) for job, s in steps(name) if text in s.get("run", "")]
        for name, text, count in (("routine-eval-weekly.yml", "plan_week.py plan ", 1),
                                  ("routine-eval-fire.yml", "allowance_guard.py check", 1)):
            found = runs(name, text)
            self.assertEqual(len(found), count, name)
            for job, run in found:
                self.assertIn("--on-demand .", run)
                self.assertEqual(job["steps"][0]["with"]["fetch-depth"], 0, name)
        acting = [run for _, run in runs("skill-coverage.yml", "scripts/retire_skill.py")
                  if "--withdraw-stale" not in run]
        self.assertEqual(len(acting), 2)
        for run in acting:
            self.assertIn("--on-demand .", run)
        checkout = next(s for _, s in steps("credit-lane.yml")
                        if (s.get("with") or {}).get("path") == "skills-evals")
        self.assertEqual(checkout["with"]["fetch-depth"], 0)


if __name__ == "__main__":
    unittest.main()
