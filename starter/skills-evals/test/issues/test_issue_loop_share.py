#!/usr/bin/env python3
"""scripts/loop_share.py: how much of each weekly allowance the loop used,
under which caps, and what that is on each paid plan (the owner, 2026-12-30).

Builds throwaway git repositories and results trees with fixed dates, so
nothing reads the network or the clock. Figures are invented.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "harness"), str(ROOT / "test" / "issues")]

import budget as budget_file  # noqa: E402
import explorer_data  # noqa: E402
import loop_share  # noqa: E402
import spend_weeks  # noqa: E402
from test_issue_agent_made import PERSON, Repo  # noqa: E402
from test_issue_spend_weeks import add_routine_runs  # noqa: E402

NOW = datetime(2026, 11, 5, 13, tzinfo=timezone.utc)
WEEKS = ("2026-10-19", "2026-10-26", "2026-11-02")
START = spend_weeks.label_start("2026-10-26")
END = START + loop_share.WEEK
RATES = {"tasks_per_week": {}, "session_per_run": {}}
WORDS = {**RATES, "words": {"row": "Share"}}


def hours(n: float) -> datetime:
    return START + timedelta(hours=n)


def version(when: datetime, cap: float, stop: float = 0.95, window: tuple | None = None) -> tuple:
    return when, frozenset({("cap", cap), ("stop", stop)} | ({("window", window)} if window else set()))


class CapTests(unittest.TestCase):
    def caps(self, *versions):
        return loop_share.caps(sorted(versions, key=lambda v: v[0]), START, END)

    def test_the_cap_in_force_when_the_week_began_covers_it(self):
        self.assertEqual(self.caps(version(hours(-400), 0.25)), ([25.0], None))

    def test_every_cap_of_the_week_is_listed_in_order(self):
        self.assertEqual(self.caps(version(hours(-400), 0.3), version(hours(40), 0.55), version(hours(90), 0.6)),
                         ([30.0, 55.0, 60.0], None))

    def test_a_cap_held_for_minutes_after_the_reset_is_left_out(self):
        self.assertEqual(self.caps(version(hours(-400), 0.3), version(hours(0.5), 0.25)), ([25.0], None))

    def test_a_week_just_begun_keeps_the_cap_it_has(self):
        self.assertEqual(loop_share.caps([version(hours(-400), 0.25)], START, hours(1)), ([25.0], None))

    def test_a_cap_no_lower_than_the_accounts_stop_is_no_cap_of_the_loops(self):
        self.assertEqual(self.caps(version(hours(-400), 1.0)), ([], 95.0))

    def test_a_dated_window_lifts_the_cap_only_while_it_is_open(self):
        window = (hours(24), hours(72), 1.0)
        self.assertEqual(self.caps(version(hours(-400), 0.25, window=window)), ([25.0], 100.0))
        past = (hours(-90), hours(-20), 1.0)
        self.assertEqual(self.caps(version(hours(-400), 0.25, window=past)), ([25.0], None))

    def test_weeks_before_the_file_existed_have_no_cap(self):
        self.assertEqual(self.caps(version(hours(400), 0.25)), ([], None))

    def test_the_limit_on_evals_is_the_one_at_the_weeks_end(self):
        rule = frozenset({("points", 5), ("raised", 15)})
        midweek, before = [(hours(50), rule)], [(hours(-50), rule)]
        self.assertEqual(loop_share.eval_limit(midweek, set(), START, END), (5, True))
        self.assertEqual(loop_share.eval_limit(before, set(), START, END), (5, False))
        self.assertEqual(loop_share.eval_limit(before, {START}, START, END), (15, False), "a new model's week")
        self.assertEqual(loop_share.eval_limit([(hours(400), rule)], set(), START, END), (None, False))
        off = [*before, (hours(20), frozenset())]
        self.assertEqual(loop_share.eval_limit(off, set(), START, END), (None, False), "back to continuous evals")


class MarksTests(unittest.TestCase):
    """The caps the chart draws (the owner, 2026-12-30): in a week when one changed, the lowest never passed."""

    def marks(self, use: float, *, evals: float | None = None, late: bool = False, **row) -> list:
        spent = use if evals is None else evals
        return loop_share.marks({"caps": [], "lifted": None, "evals_cap": None, "evals": spent,
                                 "tasks": use - spent or None, **row}, late)

    def test_a_week_when_nothing_changed_shows_every_cap(self):
        self.assertEqual(self.marks(90, caps=[25.0]), [["caps", 25.0]], "passed or not")
        self.assertEqual(self.marks(3, caps=[25.0], evals_cap=5), [["caps", 25.0], ["evals_cap", 5]])
        self.assertEqual(self.marks(43, lifted=95.0), [], "no cap of the loop's own (the owner, 2026-12-31)")
        self.assertEqual(self.marks(3), [])

    def test_a_week_when_one_changed_shows_the_lowest_never_passed(self):
        rising = {"caps": [30.0, 50.0, 60.0], "lifted": 95.0}
        self.assertEqual(self.marks(12, **rising), [["caps", 30.0]])
        self.assertEqual(self.marks(30, **rising), [["caps", 30.0]], "reaching a cap is not passing it")
        self.assertEqual(self.marks(31, evals=29, **rising), [["caps", 50.0]], "the tasks count toward it")
        self.assertEqual(self.marks(68, caps=[25.0], lifted=100.0), [], "only the account-wide stop held")
        self.assertEqual(self.marks(12, caps=[60.0, 30.0]), [["caps", 30.0]], "whichever came first")

    def test_the_evals_own_cap_is_held_against_evals_alone(self):
        row = {"caps": [25.0], "evals_cap": 5, "late": True}
        self.assertEqual(self.marks(9, evals=4, **row), [["evals_cap", 5]])
        self.assertEqual(self.marks(9, evals=6, **row), [["caps", 25.0]])

    def test_a_week_that_passed_them_all_shows_the_highest(self):
        self.assertEqual(self.marks(70, caps=[30.0, 60.0, 50.0]), [["caps", 60.0]])


class WatchTests(unittest.TestCase):
    """What the cross-check loop-share-within-its-cap compares."""

    def passed(self, *rows: tuple[dict, bool], parts: list[tuple[float, float]] | None = None) -> list[str]:
        base = {"week": "2026-12-07", "evals": 0.0, "tasks": None, "caps": [], "lifted": None, "evals_cap": None}
        full = [({**base, **row}, late) for row, late in rows]
        got = loop_share.watch([(row, late, parts or [(row["evals"], row["tasks"] or 0.0)]) for row, late in full])
        self.assertLessEqual(set(got["kept"]), set(got["capped"]))
        return [said for said in got["capped"] if said not in got["kept"]]

    def test_the_loops_cap_is_held_against_evals_and_tasks_together(self):
        row = {"evals": 32.8, "caps": [25.0]}
        self.assertEqual(self.passed(({**row, "tasks": 4.2}, False)), ["week of 2026-12-07, the loop's cap (25%)"])
        self.assertEqual(self.passed(({"evals": 20.0, "tasks": 7.0, "caps": [25.0]}, False)),
                         ["week of 2026-12-07, the loop's cap (25%)"])
        self.assertEqual(self.passed(({"evals": 20.0, "tasks": 6.0, "caps": [25.0]}, False)), [],
                         "a run under way when the cap is reached still finishes")

    def test_a_lifted_or_raised_cap_is_not_passed(self):
        self.assertEqual(self.passed(({"evals": 81.0, "caps": [25.0], "lifted": 100.0}, False)), [])
        self.assertEqual(self.passed(({"evals": 31.0, "caps": [30.0, 60.0]}, False)), [])

    def test_the_evals_limit_is_held_against_evals_alone_from_a_weeks_start(self):
        row = {"evals": 9.0, "caps": [25.0], "evals_cap": 5}
        self.assertEqual(self.passed((row, False)), ["week of 2026-12-07, the evals' limit (5%)"])
        self.assertEqual(self.passed((row, True)), [], "it came after they ran")
        self.assertEqual(self.passed(({**row, "evals": 4.0, "tasks": 6.0}, False)), [])

    def test_each_part_of_a_week_with_a_reset_has_the_limit_to_itself(self):
        row = {"evals": 28.0, "tasks": 4.0, "caps": [25.0], "evals_cap": 15}
        self.assertEqual(self.passed((row, False), parts=[(13.0, 2.0), (15.0, 2.0)]), [])
        self.assertEqual(self.passed((row, False), parts=[(1.0, 2.0), (27.0, 2.0)]),
                         ["week of 2026-12-07, the loop's cap (25%)", "week of 2026-12-07, the evals' limit (15%)"])

    def test_only_the_newest_two_weeks_are_watched(self):
        over = {"evals": 40.0, "caps": [25.0]}
        fine = {"week": "2026-12-14", "caps": [25.0]}
        self.assertEqual(len(self.passed((over, False), (fine, False))), 1)
        self.assertEqual(self.passed((over, False), (fine, False), ({**fine, "week": "2026-12-21"}, False)), [])


class NoteTests(unittest.TestCase):
    def note(self, late=False, reset=False, share=1.0, **row):
        return loop_share.note({"caps": [], "lifted": None, "evals_cap": None, "tasks": 1.0, **row}, late, reset, share)

    def test_the_caps_in_words(self):
        self.assertEqual(self.note(caps=[30.0, 55.5]), "Cap: 30%, then 55.5%.")
        self.assertEqual(self.note(lifted=95.0),
                         "No cap of its own: evals could run until the whole account reached 95%.")
        self.assertEqual(self.note(caps=[25.0], lifted=100.0),
                         "Cap: 25%. Lifted for part of the week: evals could run until the whole account reached 100%.")
        self.assertEqual(self.note(caps=[25.0], evals_cap=5, late=True), "Cap: 25%. Evals alone, from midweek: 5%.")

    def test_what_else_the_figure_needs(self):
        self.assertEqual(self.note(reset=True), "The limit was reset midweek, so more than one week's worth was open.")
        self.assertEqual(self.note(share=0.5), "Use counted at about 50% of the usual rate.")
        self.assertEqual(self.note(tasks=None), "Scheduled tasks were not recorded.")


class TaskTests(unittest.TestCase):
    def tasks(self, row, week="2026-10-26", rates=None, jobs=None, until=END):
        return loop_share._tasks(row, week, rates or {}, jobs, START, until)

    def test_the_weeks_own_recorded_rate_comes_first(self):
        row = {"scheduled_points": 9.0, "scheduled_loop_points": 8.0}
        self.assertEqual(self.tasks(row, rates={"2026-10-26": 4.5}), 4.5)
        self.assertEqual(self.tasks(row, rates={"2026-10-26": 4.5}, until=hours(84)), 2.25, "half the week gone")

    def test_before_the_first_rate_every_scheduled_task_counts(self):
        self.assertEqual(self.tasks({"scheduled_points": 9.0}, rates={"2026-11-16": 4.5}), 9.0)
        self.assertIsNone(self.tasks({}, rates={"2026-11-16": 4.5}))

    def test_then_the_files_own_figure_then_its_rate_then_nothing(self):
        jobs, rates = {"points_per_week": 6.0}, {"2026-10-19": 4.5}
        self.assertEqual(self.tasks({"scheduled_loop_points": 0}, rates=rates, jobs=jobs), 0)
        self.assertEqual(self.tasks({"scheduled_points": 9.0}, rates=rates, jobs=jobs), 6.0)
        self.assertIsNone(self.tasks({"scheduled_points": 9.0}, rates=rates), "never the tasks outside the loop")

    def test_a_half_rate_week_counts_its_tasks_at_half(self):
        with mock.patch.object(loop_share.account_week, "mean_rate_share", return_value=0.5):
            self.assertEqual(self.tasks({}, rates={"2026-10-26": 4.5}), 2.25)


class PlanTests(unittest.TestCase):
    def names(self, plan):
        with mock.patch.object(budget_file, "load_budget", return_value={budget_file.PLAN_KEY: plan}):
            return [(p["name"], p["scale"]) for p in loop_share.plans()]

    def test_the_accounts_own_plan_is_first_and_the_measure(self):
        self.assertEqual(self.names("ultra"), [("Ultra", 1), ("Max", 2), ("Pro", 10)])
        self.assertEqual(self.names("max5x"), [("Max", 1), ("Ultra", 0.5), ("Pro", 5)])

    def test_every_plan_with_a_weekly_size_has_a_name(self):
        self.assertEqual(set(budget_file.PLAN_NAMES), set(budget_file.ALLOWANCE_SCALE))


class BuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.resets = ()
        self.tree = Path(tmp.name) / "results"
        self.tree.mkdir()
        add_routine_runs(self.tree)
        self.repo = Repo(Path(tmp.name) / "repo")
        self.budget = yaml.safe_load((ROOT / "evals" / "budget.yml").read_text(encoding="utf-8"))
        self.budget.pop("evals_past_weekly_cap", None)
        self.commit(hours(-400), weekly_cap=1.0, stop_when_account_above=0.95)
        limits = yaml.safe_load((ROOT / "evals" / "on-demand.yml").read_text(encoding="utf-8"))
        limits.update(mode="on-demand", weekly_points=5)
        self.repo.commit({"evals/on-demand.yml": yaml.safe_dump(limits), "evals/roster.yml": "arms: []\n"},
                         PERSON, "2026-11-04T12:00:00Z")
        self.commit(hours(-3), weekly_cap=0.25)  # three hours before the second week: too brief for the first
        self.file({"loop_jobs": {"as_of": "x", "points_per_week": 6.0}})
        self.doc = {"spend": {"weeks": [{"week": w, "run_points": 999, "scheduled_points": 9.0}
                                        for w in reversed(WEEKS)]}}

    def commit(self, when: datetime, **changes):
        self.budget.update(changes)
        self.repo.commit({"evals/budget.yml": yaml.safe_dump(self.budget)}, PERSON, when.isoformat())

    def file(self, extra: dict):
        path = self.tree / "spend" / "weekly.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"schema": 1, "weeks": [{"week": "2026-10-26", "scheduled_loop_points": 3.5}],
                                    **extra}), encoding="utf-8")

    def build(self, words=WORDS, doc=None):
        # The committed calendar's own resets are not this test's.
        with mock.patch.object(loop_share.account_week, "manual_resets", return_value=self.resets):
            return loop_share.build(doc or self.doc, self.tree, NOW, words, root=self.repo.path)

    def test_each_week_carries_its_use_and_its_caps(self):
        got = self.build()
        weeks = {w["week"]: w for w in got["weeks"]}
        self.assertEqual(tuple(weeks), WEEKS, "oldest first")
        self.assertTrue(all(tuple(w) == loop_share.WEEK_KEYS for w in got["weeks"]))
        starts = [spend_weeks.label_start(w) for w in WEEKS]
        rates = spend_weeks.budget_rates()
        rows = loop_share.eval_facts.scored_runs(str(self.tree), "")[0]
        at_newest = spend_weeks.eval_run_points(self.tree, rows, starts, *rates,
                                                table_id=loop_share.allowance_points.newest_table(), counted=True)[0]
        self.assertGreater(weeks["2026-10-19"]["evals"], 0)
        self.assertEqual(weeks["2026-10-19"]["evals"], at_newest[0], "priced from tokens, not the spend guard's charge")
        self.assertEqual([weeks[w]["caps"] for w in WEEKS], [[], [25.0], [25.0]])
        self.assertEqual([weeks[w]["lifted"] for w in WEEKS], [95.0, None, None])
        self.assertEqual([weeks[w]["evals_cap"] for w in WEEKS], [None, None, 5])
        self.assertEqual([weeks[w]["marks"] for w in WEEKS], [[], [["caps", 25.0]], [["evals_cap", 5]]])
        elapsed = (NOW - starts[2]) / loop_share.WEEK
        self.assertEqual([weeks[w]["tasks"] for w in WEEKS], [6.0, 3.5, 6.0 * elapsed])
        self.assertEqual(weeks["2026-11-02"]["note"], "Cap: 25%. Evals alone, from midweek: 5%.")
        self.assertEqual(got["words"], {"row": "Share"})
        ratios = {"ultra": "One Ultra week holds about as much use as 2 Max weeks or 10 Pro weeks.",
                  "max5x": "One Max week holds about as much use as 5 Pro weeks."}
        self.assertEqual(got["ratio"], ratios[loop_share.budget_file.load_budget()["claude_plan"]])

    def test_the_block_names_the_limits_that_held_and_the_ones_kept(self):
        both = [f"week of {w}, the loop's cap (25%)" for w in WEEKS[1:]]
        with mock.patch.object(loop_share, "_eval_use", return_value={WEEKS[0]: 90.0, WEEKS[1]: 40.0, WEEKS[2]: 9.0}):
            self.assertEqual(self.build()["watch"], {"capped": both, "kept": both[1:]})

    def test_a_reset_splits_the_weeks_use_between_its_limits(self):
        whole = {w["week"]: w for w in self.build()["weeks"]}
        start = spend_weeks.label_start(WEEKS[1])
        runs = sorted(loop_share.spend_weeks.parse(loop_share.eval_facts.fired_at(p.name))
                      for p in loop_share.allowance_guard.all_runs(self.tree))
        first, second = [at for at in runs if start <= at < start + loop_share.WEEK]
        self.assertLess(first, second)
        self.resets = (second, start)  # the second run is the first thing after the reset
        seen = []
        with mock.patch.object(loop_share, "watch", side_effect=lambda rows: seen.extend(rows) or {}):
            self.build(words={**WORDS, "session_per_run": {WEEKS[1]: 2.0}})
        row, _late, parts = seen[0]
        self.assertEqual((row["week"], len(parts), len(seen[1][2])), (WEEKS[1], 2, 1))
        self.assertTrue(all(evals > 2.0 for evals, _tasks in parts), "each part has its run and that run's session")
        self.assertAlmostEqual(sum(evals for evals, _tasks in parts), whole[WEEKS[1]]["evals"] + 2 * 2.0)
        self.assertAlmostEqual(sum(tasks for _evals, tasks in parts), row["tasks"])
        self.assertAlmostEqual(parts[0][1] / row["tasks"], (second - start) / loop_share.WEEK)

    def test_the_session_that_starts_each_run_counts_at_the_weeks_rate_then_the_files(self):
        bare = [w["evals"] for w in self.build()["weeks"]]
        self.file({"loop_jobs": {"points_per_week": 6.0}, "eval_routine": {"points_per_fire": 0.5}})
        words = {**WORDS, "session_per_run": {"2026-10-26": 2.0}}
        got = [w["evals"] for w in self.build(words=words)["weeks"]]
        # Three runs in the first week, two in the second, one in the current (add_routine_runs).
        for value, before, added in zip(got, bare, (3 * 0.5, 2 * 2.0, 1 * 0.5), strict=True):
            self.assertAlmostEqual(value - before, added)
        with mock.patch.object(loop_share.account_week, "rate_share", return_value=0.5):
            half = [w["evals"] for w in self.build(words=words)["weeks"]]
        self.assertAlmostEqual(got[1] - half[1], bare[1] / 2 + 2.0, msg="at the rate the limits counted")
        self.file({"loop_jobs": {"points_per_week": 6.0}})
        last = [w["evals"] for w in self.build(words=words)["weeks"]]
        self.assertAlmostEqual(last[2] - bare[2], 2.0, msg="no figure filed: the last week listed")

    def test_an_improvement_run_counts_at_its_recorded_cost(self):
        bare = [w["evals"] for w in self.build()["weeks"]]
        legacy, scale = spend_weeks.budget_rates()
        records = [{"run_id": "20261028T100000Z-abcdef", "agent_usd": 3.0, "judge_usd": 1.0, "guard_usd": 0,
                    "proposal": None, "trigger_calls": 2, "points": {"points": 0.25, "usd": 3.0}},
                   {"run_id": "20261103T100000Z-abcdef", "agent_usd": 2.0, "judge_usd": 0, "guard_usd": 0,
                    "proposal": {"usd": 1.0}, "trigger_calls": 0, "points": None},
                   {"run_id": "20260901T100000Z-abcdef", "agent_usd": 9.0, "judge_usd": 0, "guard_usd": 0,
                    "proposal": None, "trigger_calls": 0, "points": None}]
        with mock.patch.object(loop_share.allowance_guard, "improve_records", return_value=records):
            got = [w["evals"] for w in self.build()["weeks"]]
        self.assertEqual(got[0], bare[0])
        self.assertAlmostEqual(got[1] - bare[1], (0.25 + 1.0 / legacy) * scale)
        self.assertAlmostEqual(got[2] - bare[2], 3.0 / legacy * scale)

    def test_a_week_with_no_task_record_says_so_instead_of_zero(self):
        self.file({})
        row = self.build()["weeks"][0]
        self.assertIsNone(row["tasks"])
        self.assertIn("not recorded", row["note"])

    def test_a_reset_inside_the_week_is_told_and_one_at_its_edge_is_not(self):
        self.resets = (hours(30), hours(0))
        self.assertEqual(["reset midweek" in w["note"] for w in self.build()["weeks"]], [False, True, False])

    def test_no_words_no_spend_or_no_history_is_no_block(self):
        self.assertIsNone(self.build(words=None))
        self.assertIsNone(self.build(doc={"spend": None}))
        shutil.rmtree(self.repo.path / ".git")
        self.assertIsNone(self.build())

    def test_the_block_matches_the_published_contract(self):
        import jsonschema
        schema = json.loads((ROOT / "explorer" / "schema.json").read_text(encoding="utf-8"))
        words = {"key": {k: "x" for k in ("caps", "evals_cap")}, "rows": ["x"] * 4,
                 **{k: "x" for k in ("row", "missing", "plans", "was", "weeks", "evals", "tasks", "caps", "source",
                                     "how", "plans_how")}}
        story = {"weeks": [], "eras": None, "dropped": [], "decisions": [],
                 "loop": self.build(words={**RATES, "words": words})}
        block = schema["properties"]["evolution"]
        jsonschema.validate(story, {**block, "$defs": schema["$defs"]}, cls=jsonschema.validators.validator_for(schema))
        explorer_data._finish_contract({"evolution": story}, frozenset())
        story["loop"]["weeks"][0]["marks"] = [["threads", 5]]
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(story, {**block, "$defs": schema["$defs"]}, cls=jsonschema.validators.validator_for(schema))
        story["loop"]["weeks"][0]["thread_points"] = 1
        with self.assertRaises(explorer_data.Refused):
            explorer_data._finish_contract({"evolution": story}, frozenset())


if __name__ == "__main__":
    unittest.main()
