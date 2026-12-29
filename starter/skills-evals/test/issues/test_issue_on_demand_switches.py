"""The parts switched off while evals run only when needed (the owner, 2026-12-29;
evals/on-demand.yml, docs/decisions/0020). Pinned here:

  * each gated workflow reads the switch (scripts/on_demand.py) after PyYAML
    is installed and gates its later steps on it, with the full history
    where `idle` needs it;
  * `eval_scope.py plan --only-removed` acts on the `removed` rule alone;
  * loop_status shows no forecast.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
for folder in ("scripts", "harness", "test"):
    sys.path.insert(0, str(ROOT / folder))

import eval_scope  # noqa: E402
import loop_status  # noqa: E402
import on_demand  # noqa: E402
from scheduler_schedules import schedule  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


def load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def switch_of(steps: list, command: str) -> int:
    """The index of the step that reads the switch, checked: it is `switch`,
    runs `command`, is unconditional and follows the PyYAML install."""
    ids = [s.get("id") for s in steps]
    at = ids.index("switch")
    step = steps[at]
    assert step["run"] == f"python3 scripts/on_demand.py {command}", step["run"]
    assert "if" not in step and "continue-on-error" not in step
    assert any("pip install pyyaml" in s.get("run", "") for s in steps[:at])
    return at


class WorkflowGateTests(unittest.TestCase):


    def test_the_scope_pass_runs_only_the_removed_rule(self):
        steps = load("eval-scope.yml")["jobs"]["plan"]["steps"]
        at = switch_of(steps, "mode")
        plan = next(s for s in steps if s.get("id") == "plan")
        self.assertGreater(steps.index(plan), at)
        self.assertEqual(plan["env"], {"CONTINUOUS": "${{ steps.switch.outputs.continuous }}"})
        self.assertIn('if [ "$CONTINUOUS" != true ]; then\n  only=(--only-removed)', plan["run"])
        self.assertIn('"${only[@]}"', plan["run"])

    def full_history(self, steps: list) -> None:
        self.assertEqual(steps[0]["with"]["fetch-depth"], 0)

    def test_fixture_supply_does_nothing_while_idle(self):
        jobs = load("routine-fixture-supply.yml")["jobs"]
        self.assertEqual(list(jobs), ["promote"])
        steps = jobs["promote"]["steps"]
        self.full_history(steps)
        later = steps[switch_of(steps, "idle") + 1:]
        self.assertTrue(later)
        for step in later:
            with self.subTest(step=step["name"]):
                condition = step.get("if", "")
                if condition == "steps.repin.outputs.over_budget != ''":
                    continue  # a skipped re-pin leaves it empty
                # An empty `idle` (no answer) runs nothing either.
                self.assertTrue(condition == "steps.switch.outputs.idle == 'false'"
                                or condition.startswith("steps.switch.outputs.idle == 'false' && ("),
                                condition)

    def test_the_watchdog_neither_sleeps_nor_dispatches_while_idle(self):
        steps = load("routine-eval-watchdog.yml")["jobs"]["watch"]["steps"]
        self.full_history(steps)
        at = switch_of(steps, "idle")
        wait = next(s for s in steps if s.get("id") == "watch")
        self.assertEqual(steps.index(wait), at + 1)
        self.assertEqual(wait["if"], "steps.switch.outputs.idle == 'false'")
        self.assertEqual(steps[-1]["if"], "steps.watch.outputs.dispatch == 'true'")

    def test_the_sweep_arms_no_timer_while_idle(self):
        jobs = load("routine-eval-weekly.yml")["jobs"]
        steps = jobs["plan"]["steps"]
        self.full_history(steps)
        switch_of(steps, "idle")
        self.assertEqual(jobs["plan"]["outputs"]["idle"], "${{ steps.switch.outputs.idle }}")
        self.assertTrue(jobs["watchdog"]["if"].endswith(" && needs.plan.outputs.idle != 'true'"))

    def test_a_push_of_the_requests_roster_or_switch_starts_a_sweep(self):
        doc = load("routine-eval-weekly.yml")
        push = doc.get("on", doc.get(True))["push"]
        self.assertEqual(push["branches"], ["main"])
        self.assertEqual(push["paths"],
                         ["evals/requests.yml", "evals/roster.yml", "evals/on-demand.yml"])
        for path in push["paths"]:
            self.assertTrue((ROOT / path).is_file(), path)

    def test_the_schedules(self):
        self.assertEqual(schedule("roster-refresh.yml"), [{"cron": "0 7 * * *"}])
        self.assertEqual(schedule("routine-eval-watchdog.yml"), [{"cron": "11 */6 * * *"}])
        self.assertEqual(schedule("site-freshness.yml"), [{"cron": "23 */6 * * *"}])


class OnlyRemovedTests(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.checkout = Path(tmp.name) / "registry"
        (self.checkout / "skills" / "other").mkdir(parents=True)
        (self.checkout / "skills" / "other" / "SKILL.md").write_text("x", encoding="utf-8")

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def plan(self, scheduled: list, paused: list, only_removed: bool) -> dict:
        """`paused` is [(skill, rule)]; a skill named `gone*` has no SKILL.md."""
        url = "https://github.com/example-adopter/acsi-agentskills"
        for skill in [*scheduled, *(s for s, _ in paused)]:
            self.write(f"evals/{skill}/fixture.yaml", f"skill: {skill}\nregistry: {url}\n")
            if not skill.startswith("gone"):
                made = self.checkout / "skills" / skill
                made.mkdir(exist_ok=True)
                (made / "SKILL.md").write_text("x", encoding="utf-8")
        self.write("evals/scheduled.yml", yaml.safe_dump(
            {"fixtures": [{"path": f"evals/{s}", "readiness": "r"} for s in scheduled]}))
        self.write("evals/scope-auto.yml", yaml.safe_dump(
            {"rows": [{"path": f"evals/{s}", "rule": rule, "fixture_digest": "0" * 64}
                      for s, rule in paused]}))
        self.write("evals/stakes.yml", (ROOT / "evals" / "stakes.yml").read_text(encoding="utf-8"))
        with mock.patch.object(eval_scope.stakes_file, "load", return_value={}), \
             mock.patch.object(eval_scope.stakes_file, "level_of", return_value="low"), \
             mock.patch.object(eval_scope.skill_usage, "has_recorded_use", return_value=False):
            return eval_scope.build_plan(
                self.root, {}, {}, {}, NOW, {"acsi-agentskills": self.checkout},
                {"acsi-agentskills": "skills/*/SKILL.md"}, only_removed=only_removed)

    def test_only_removed_pauses_and_resumes_removed_skills_alone(self):
        scheduled = ["unused", "gone-now"]
        paused = [("back", "removed"), ("old-ceiling", "ceiling"), ("old-floor", "floor"),
                  ("old-unused", "zero-use"), ("gone-still", "removed")]
        got = self.plan(scheduled, paused, only_removed=True)
        self.assertEqual([(r["subject"], r["rule"]) for r in got["pause"]],
                         [("gone-now", "removed")])
        self.assertEqual([(r["subject"], r["rule"]) for r in got["resume"]],
                         [("back", "removed")])

    def test_without_the_flag_the_other_rules_still_act(self):
        got = self.plan(["unused"], [("old-ceiling", "ceiling")], only_removed=False)
        self.assertEqual([r["rule"] for r in got["pause"]], ["zero-use"])
        # Its digest no longer matches the recorded one.
        self.assertEqual([r["rule"] for r in got["resume"]], ["ceiling"])

    def test_the_command_line_takes_the_flag(self):
        with mock.patch.object(eval_scope, "build_plan",
                               return_value={"pause": [], "resume": []}) as build, \
             tempfile.TemporaryDirectory() as tmp:
            explorer = Path(tmp) / "e.json"
            explorer.write_text("{}", encoding="utf-8")
            base = ["plan", "--explorer", str(explorer), "--now", "2026-12-29T12:00:00Z",
                    "--out", str(Path(tmp) / "plan.json")]
            with mock.patch("sys.stdout"):
                self.assertEqual(eval_scope.main(base + ["--only-removed"]), 0)
                self.assertIs(build.call_args.kwargs["only_removed"], True)
                self.assertEqual(eval_scope.main(base), 0)
                self.assertIs(build.call_args.kwargs["only_removed"], False)


class ForecastTests(unittest.TestCase):

    def policy(self, mode: str):
        real = on_demand.load_policy(ROOT)
        return mock.patch.object(on_demand, "load_policy",
                                 return_value=real.__class__(mode, real.weekly_points,
                                                             real.request_days,
                                                             real.credit_first_days,
                                                             real.new_model))

    def test_off_in_on_demand_mode_only(self):
        with self.policy("on-demand"):
            self.assertEqual(loop_status.forecast_off(),
                             "No forecast: evals run only when needed.")
        with self.policy("continuous"):
            self.assertIsNone(loop_status.forecast_off())

    def status(self, mode: str) -> dict:
        args = mock.Mock(week_used=None, week_at=None, week_resets=None)
        with self.policy(mode), \
             mock.patch.object(loop_status.guard, "live_state",
                               side_effect=loop_status.guard.GuardError("x")), \
             mock.patch.object(loop_status, "forecast_section", side_effect=lambda doc: doc), \
             tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "forecast.json"
            old.write_text(json.dumps({"as_of": "2026-12-01T00:00:00Z"}), encoding="utf-8")
            limits = loop_status.budget_file.load_budget(None)
            return loop_status.status_from_tree(Path(tmp), limits, NOW, args, old)

    def test_an_earlier_forecast_is_not_shown(self):
        doc = self.status("on-demand")
        self.assertIsNone(doc["forecast"])
        self.assertEqual(doc["forecast_error"], loop_status.NO_FORECAST)
        kept = self.status("continuous")
        self.assertEqual(kept["forecast"], {"as_of": "2026-12-01T00:00:00Z"})
        self.assertIsNone(kept["forecast_error"])


if __name__ == "__main__":
    unittest.main()
