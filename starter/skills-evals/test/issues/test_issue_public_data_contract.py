#!/usr/bin/env python3
"""explorer/latest.json as the single public data contract (schema_version 1:
the new sections only add fields, so the live page keeps reading it).

scripts/explorer_public.py builds the new sections (`evals`, `hooks`,
`lesson_funnel`, `activity`, `spend`) from public inputs only, and
scripts/explorer_data.py `finish` and `validate` (explorer/schema.json) are
the last gates. These tests pin each section, the privacy folding of
non-public repositories, the spend flag both ways, the schema and every new
refusal, plus the workflow steps that feed them.

Hermetic: invented data (example-owner style names, fictional repositories
under the fleet owners' names, example.com), no network, no clock.
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "test" / "issues"))
sys.path.insert(0, str(ROOT / "test"))

import eval_facts  # noqa: E402
import spend_weeks  # noqa: E402
import allowance_points  # noqa: E402 - harness/, on sys.path through spend_weeks
import explorer_data  # noqa: E402
import explorer_public as pub  # noqa: E402
from prereqs import require_executable  # noqa: E402
from test_issue_72_explorer_data import AS_OF, SHA_A, SHA_B, Tree  # noqa: E402
from test_issue_spend_weeks import add_routine_runs  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "explorer-data.yml"
NOW = datetime(2026, 10, 31, 21, 0, tzinfo=timezone.utc)
PUBLIC = frozenset({"example-adopter/open-one", "example-adopter/open-two", "example-adopter-two/open-three",
                    "example-adopter/skills-evals"})
POLICY = pub.load_hook_policy()

_spec = importlib.util.spec_from_file_location("dashboard_build_contract", ROOT / "dashboard" / "build.py")
dashboard_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dashboard_build)


def write(path: Path, doc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return path


def summary(arm, passed, total, model="model-a", **extra):
    return {"arm": arm, "n": 3, "cross_model": {"model": model},
            "aggregate": {"objective": {"mean_passed": passed, "mean_total": total},
                          "cost_usd": {"sum": 0.5}},
            "harness": {"version": "2.1.300 (Claude Code)"},
            "usage": {"meter_delta": {"windows": {"seven_day": {"delta": 0.01, "to": 0.4}}}},
            **extra}


def routine_pair(tree: Path, run: str, skill: str, with_passed, without_passed, total=4,
                 model="model-a"):
    base = tree / "routine-results" / run / skill / "20261030T100000Z"
    write(base / "report.md", "report\n")
    write(base / "with_skill" / "summary.json", summary("with_skill", with_passed, total, model))
    write(base / "without_skill" / "summary.json", summary("without_skill", without_passed, total, model))


def routine_bare(tree: Path, run: str, skill: str, passed, total=4):
    base = tree / "routine-results" / run / skill / "20261030T110000Z"
    write(base / "report.md", "report\n")
    write(base / "without_skill" / "summary.json", summary("without_skill", passed, total))


def hook_row(week, name, repo, invocations, blocked, overridden=None, surface="local"):
    return {"week": week, "kind": "hook", "name": name, "repo": repo, "surface": surface,
            "invocations": invocations, "sessions": None, "blocked": blocked,
            "overridden": overridden, "outcome": None, "runner": None}


def usage_file(rows, generated="2026-10-31T12:00:00Z"):
    return {"schema": 1, "generated_at": generated, "sources": [], "rows": rows}


RUNNER = """#!/usr/bin/env bash
note_ran() { :; }
problem() { local id=$1; note_ran "$id"; }
lesson_checks="lesson-alpha lesson-beta"
check_paths() {
  note_ran rules-dir
  note_ran secret-file
  problem runner-error "not a check"
}
run_local() { note_ran repo-local; }
for id in $lesson_checks; do note_ran "$id"; done
"""


class EvalFactsTests(unittest.TestCase):
    """The page's calcs, ported: same numbers, nothing rounded."""

    ROWS = [
        {"skill": "alpha", "fixture": "alpha", "model": "m1", "gain": 1, "with_share": 0.75,
         "without_share": 0.5, "fired_at": "2026-10-30T10:00:00Z", "run_id": "r2",
         "with_skill": 3, "without_skill": 2, "checks": 4},
        {"skill": "alpha", "fixture": "alpha", "model": "m1", "gain": -1, "with_share": 0.25,
         "without_share": 0.5, "fired_at": "2026-10-29T10:00:00Z", "run_id": "r1",
         "with_skill": 1, "without_skill": 2, "checks": 4},
        {"skill": "beta", "fixture": "beta/fx", "model": "m2", "gain": 0, "with_share": None,
         "without_share": None, "fired_at": "2026-10-28T10:00:00Z", "run_id": "r0",
         "with_skill": 0, "without_skill": 0, "checks": 0},
        {"skill": "guidance/sec-one", "fixture": "guidance/sec-one/fx", "model": "m1", "gain": 2,
         "with_share": 1.0, "without_share": 0.5, "fired_at": "2026-10-30T11:00:00Z",
         "run_id": "r3", "with_skill": 4, "without_skill": 2, "checks": 4}]

    def test_skill_vs_no_skill_leaves_guidance_out_and_adds_a_null_share_as_zero(self):
        out = eval_facts.skill_vs_no_skill(self.ROWS)
        self.assertEqual([r["model"] for r in out], ["All", "m1", "m2"])
        every = out[0]
        self.assertEqual((every["runs"], every["helped"], every["tied"], every["hurt"]), (3, 1, 1, 1))
        self.assertEqual(every["with_avg"], (0.75 + 0.25 + 0) / 3)
        self.assertEqual(every["lift"], ((0.75 + 0.25) - (0.5 + 0.5)) / 3)

    def test_latest_summary_counts_each_test_once(self):
        self.assertEqual(eval_facts.latest_summary(self.ROWS),
                         {"tests": 2, "helped": 1, "tied": 1, "hurt": 0})

    def test_latest_per_test_keeps_the_newest_run_including_guidance(self):
        out = eval_facts.latest_per_test(self.ROWS)
        self.assertEqual(sorted(r["run_id"] for r in out), ["r0", "r2", "r3"])
        self.assertEqual(set(out[0]), set(eval_facts.LATEST_KEYS))

    def test_bare_summary(self):
        bare = [{"model": "m1", "bare_share": 0.9, "with_share": 0.8, "without_share": 0.5},
                {"model": "m1", "bare_share": 0.4, "with_share": 0.8, "without_share": 0.6},
                {"model": "m1", "bare_share": 0.4, "with_share": None, "without_share": 0.6}]
        out = eval_facts.bare_summary(bare)
        self.assertEqual(out[0], {"model": "All", "pairs": 2, "bare": 0.65, "without": 0.55,
                                  "with": 0.8, "setup_lift": (1.1 - 1.3) / 2,
                                  "skill_lift": (1.6 - 1.1) / 2, "bare_won": 1})

    def test_the_dashboard_builds_its_runs_from_the_shared_module(self):
        t = Tree(self)
        routine_pair(t.tree, "20261030T100000Z-aaaaaa", "alpha", 3, 2)
        routine_bare(t.tree, "20261030T110000Z-bbbbbb", "alpha", 1)
        write(t.tree / "routine-results" / "not-a-run" / "x" / "report.md", "x\n")
        shared = eval_facts.scored_runs(str(t.tree), "https://example.com/r/")
        self.assertEqual(dashboard_build.eval_rows(str(t.tree), "https://example.com/r/"), shared)
        self.assertIs(dashboard_build.scored_runs, eval_facts.scored_runs)
        self.assertEqual(len(shared[0]), 1)
        self.assertEqual(len(shared[1]), 1)


    def test_a_seven_day_delta_also_reports_its_range_and_estimated_points(self):
        t = Tree(self)
        usage = {"meter_delta": {"windows": {"seven_day": {
                     "delta": 0.02, "from": 0.40, "to": 0.42, "window_reset": False}}},
                 "allowance_estimate": {"points": 1.75}}
        base = t.tree / "routine-results" / "20261030T100000Z-aaaaaa" / "alpha" / "20261030T100000Z"
        write(base / "report.md", "report\n")
        write(base / "with_skill" / "summary.json", summary("with_skill", 3, 4, usage=usage))
        write(base / "without_skill" / "summary.json", summary("without_skill", 2, 4))
        row = eval_facts.scored_runs(str(t.tree), "https://example.com/r/")[0][0]
        self.assertAlmostEqual(row["meter_points"], 2.0)
        # 40 to 42 in the CLI's truncated whole percents: truly 1 to 3 points.
        self.assertAlmostEqual(row["meter_points_low"], 1.0)
        self.assertAlmostEqual(row["meter_points_high"], 3.0)
        self.assertEqual(row["estimated_points"], 1.75)

    def test_a_delta_with_no_readings_has_no_range_or_estimate(self):
        t = Tree(self)
        routine_pair(t.tree, "20261030T100000Z-aaaaaa", "alpha", 3, 2)
        row = eval_facts.scored_runs(str(t.tree), "https://example.com/r/")[0][0]
        self.assertEqual((row["meter_points_low"], row["meter_points_high"],
                          row["estimated_points"]), (None, None, None))


class EvalsSectionTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)  # census: alpha, beta, gamma are public
        routine_pair(self.t.tree, "20261030T100000Z-aaaaaa", "alpha", 3, 2)
        routine_pair(self.t.tree, "20261030T120000Z-cccccc", "secret-skill", 4, 0)
        routine_bare(self.t.tree, "20261030T110000Z-bbbbbb", "alpha", 1)
        routine_bare(self.t.tree, "20261030T130000Z-dddddd", "secret-skill", 4)
        write(self.t.evals / "alpha" / "fixture.yaml", "skill: alpha\n")

    def test_the_newest_result_counts_only_current_fixtures_and_models(self):
        # A retired model and a fixture with no fixture.yaml still show in `runs`
        # but not in the newest-per-test count (#1287).
        routine_pair(self.t.tree, "20261031T100000Z-eeeeee", "alpha", 4, 0, model="retired-model")
        routine_pair(self.t.tree, "20261031T110000Z-ffffff", "beta", 4, 0)
        evals = self.t.build()["evals"]
        self.assertEqual({(r["skill"], r["model"]) for r in evals["runs"]},
                         {("alpha", "model-a"), ("alpha", "retired-model"), ("beta", "model-a")})
        self.assertEqual(evals["latest_summary"], {"tests": 1, "helped": 1, "tied": 0, "hurt": 0})
        self.assertEqual([(r["fixture"], r["model"]) for r in evals["latest"]], [("alpha", "model-a")])

    def test_only_listed_subjects_reach_the_rows_and_the_summaries(self):
        evals = self.t.build()["evals"]
        self.assertEqual([r["skill"] for r in evals["runs"]], ["alpha"])
        self.assertEqual([r["skill"] for r in evals["bare_runs"]], ["alpha"])
        self.assertEqual(evals["summary"][0]["runs"], 1)
        self.assertEqual(evals["latest_summary"], {"tests": 1, "helped": 1, "tied": 0, "hurt": 0})
        self.assertNotIn("secret-skill", json.dumps(evals))
        self.assertEqual(set(evals["runs"][0]), set(pub.RUN_KEYS))
        self.assertTrue(evals["runs"][0]["report_url"].startswith(
            "https://github.com/example-adopter/skills-evals/blob/persistent/eval-results/"
            "routine-results/"))

    def test_the_meter_readings_follow_the_spend_flag(self):
        on = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF,
                                 SHA_A, SHA_B, spend=True)["evals"]["runs"][0]
        off = self.t.build()["evals"]["runs"][0]
        self.assertEqual((on["meter_points"], on["account_week_after"]), (1.0, 40.0))
        self.assertEqual((off["meter_points"], off["account_week_after"]), (None, None))
        self.assertEqual(off["cost_usd"], on["cost_usd"])


class HookCatalogTests(unittest.TestCase):

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_the_catalog_is_parsed_from_the_runner_not_scanned(self):
        write(self.root / "agent-checks" / "agent-checks", RUNNER)
        names = [c["name"] for c in pub.fleet_checks(self.root / "agent-checks")]
        # Literal note_ran ids and the lesson list; `$id` expansions, the
        # runner's own error ids and repo-local (listed per repository) are not.
        self.assertEqual(names, ["lesson-alpha", "lesson-beta", "rules-dir", "secret-file"])
        entry = pub.fleet_checks(self.root / "agent-checks")[0]
        self.assertEqual(entry, {"name": "lesson-alpha", "where": "fleet", "repo": None,
                                 "source_url": pub.RUNNER_URL})

    def test_a_comment_or_string_naming_note_ran_is_not_a_check(self):
        write(self.root / "c" / "agent-checks",
              '# note_ran fake-one\necho "note_ran fake-two"\nnote_ran real-one\n')
        self.assertEqual([c["name"] for c in pub.fleet_checks(self.root / "c")], ["real-one"])

    def test_no_runner_or_bad_bash_is_unknown(self):
        self.assertIsNone(pub.fleet_checks(None))
        self.assertIsNone(pub.fleet_checks(self.root / "missing"))
        write(self.root / "bad" / "agent-checks", "if then fi (\n")
        self.assertIsNone(pub.fleet_checks(self.root / "bad"))

    def test_repo_checks_need_a_public_repository_and_a_local_file(self):
        write(self.root / "one" / ".agent-checks" / "local.sh", "true\n")
        write(self.root / "hidden" / ".agent-checks" / "local.sh", "true\n")
        (self.root / "two").mkdir()
        repos = {"example-adopter/open-one": self.root / "one",
                 "example-adopter/open-two": self.root / "two",
                 "example-adopter/hidden-repo": self.root / "hidden"}
        self.assertEqual(pub.repo_checks(repos, PUBLIC), [{
            "name": "repo-local", "where": "repo", "repo": "example-adopter/open-one",
            "source_url": "https://github.com/example-adopter/open-one/blob/HEAD/.agent-checks/local.sh"}])
        self.assertEqual(pub.repo_checks(repos, None), [])


class HookUseTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)
        write(self.t.root / "ac" / "agent-checks", RUNNER)

    def hooks(self, local_rows, ci_rows=(), public=PUBLIC, policy=None):
        write(self.t.tree / "usage" / "weekly-local.json", usage_file(list(local_rows)))
        write(self.t.tree / "usage" / "weekly-ci.json", usage_file(list(ci_rows)))
        return pub.build_hooks(self.t.tree, NOW, self.t.root / "ac", {}, public,
                               policy or POLICY)

    def check(self, hooks, name, repo=None):
        return next(c for c in hooks["checks"] if c["name"] == name and c["repo"] == repo)

    def test_descriptions_come_from_descriptions_yml_and_default_to_null(self):
        write(self.t.root / "ac" / "descriptions.yml",
              "checks:\n  rules-dir: Refuses a rules directory.\n  secret-file: 7\n"
              "  lesson-alpha: ''\n  repo-local: Runs the repo's own checks.\n")
        h = self.hooks([hook_row("2026-10-26", "repo-local", "example-adopter/open-one", 1, 0)])
        self.assertEqual(self.check(h, "rules-dir")["description"], "Refuses a rules directory.")
        self.assertIsNone(self.check(h, "secret-file")["description"])   # not a string
        self.assertIsNone(self.check(h, "lesson-alpha")["description"])  # empty
        self.assertIsNone(self.check(h, "lesson-beta")["description"])   # no entry

    def test_repo_local_rows_take_the_repo_local_description(self):
        write(self.t.root / "ac" / "descriptions.yml", "checks:\n  repo-local: Runs the repo's own checks.\n")
        write(self.t.root / "one" / ".agent-checks" / "local.sh", "true\n")
        write(self.t.tree / "usage" / "weekly-local.json", usage_file([]))
        h = pub.build_hooks(self.t.tree, NOW, self.t.root / "ac",
                            {"example-adopter/open-one": self.t.root / "one"}, PUBLIC, POLICY)
        self.assertEqual(self.check(h, "repo-local", "example-adopter/open-one")["description"],
                         "Runs the repo's own checks.")

    def test_a_missing_or_unreadable_descriptions_file_gives_null_everywhere(self):
        h = self.hooks([])
        self.assertTrue(h["checks"])
        self.assertTrue(all(c["description"] is None for c in h["checks"]))
        for body in ("checks: [1, 2]\n", "- not a mapping\n", "checks: {a: b\n"):
            write(self.t.root / "ac" / "descriptions.yml", body)
            self.assertIsNone(pub.check_descriptions(self.t.root / "ac"), body)
            self.assertTrue(all(c["description"] is None for c in self.hooks([])["checks"]))
        self.assertIsNone(pub.check_descriptions(None))

    def test_use_is_summed_per_week_surface_and_repository(self):
        h = self.hooks([hook_row("2026-10-26", "rules-dir", "example-adopter/open-one", 5, 1),
                        hook_row("2026-10-26", "rules-dir", "example-adopter/open-one", 2, 0),
                        hook_row("2026-10-26", "all", None, 9, 1)],
                       [hook_row("2026-10-26", "agent-checks", "example-adopter/open-two", 4, 1, 1,
                                 surface="ci")])
        self.assertEqual(self.check(h, "rules-dir")["use"], [
            {"week": "2026-10-26", "surface": "local", "repo": "example-adopter/open-one",
             "invocations": 7, "blocked": 1, "overridden": None}])
        self.assertEqual(h["totals"]["local"][0]["invocations"], 9)
        self.assertEqual(h["totals"]["ci"][0]["repo"], "example-adopter/open-two")
        self.assertEqual(h["unlisted"], 0)

    def test_non_public_repositories_fold_into_one_bucket_hidden_below_three(self):
        rows = [hook_row("2026-10-26", "rules-dir", "example-adopter/hidden-a", 1, 0),
                hook_row("2026-10-26", "rules-dir", "example-adopter-two/hidden-b", 1, 0),
                hook_row("2026-10-26", "rules-dir", "other", 1, 0),
                hook_row("2026-10-26", "repo-local", "example-adopter/hidden-a", 1, 0)]
        h = self.hooks(rows)
        self.assertFalse(h["private_repos_shown"])
        self.assertEqual(self.check(h, "rules-dir")["use"], [])
        self.assertNotIn(("repo-local", pub.PRIVATE_BUCKET),
                         {(c["name"], c["repo"]) for c in h["checks"]})
        self.assertNotIn("hidden", json.dumps(h))
        # A third distinct named non-public repository shows the bucket; the
        # producers' own `other` fold never counts toward it.
        h = self.hooks(rows + [hook_row("2026-10-26", "rules-dir", "example-adopter/hidden-c", 1, 0)])
        self.assertTrue(h["private_repos_shown"])
        self.assertEqual(self.check(h, "rules-dir")["use"][0],
                         {"week": "2026-10-26", "surface": "local", "repo": pub.PRIVATE_BUCKET,
                          "invocations": 4, "blocked": 0, "overridden": None})
        self.assertIn(("repo-local", pub.PRIVATE_BUCKET), {(c["name"], c["repo"]) for c in h["checks"]})
        self.assertNotIn("hidden", json.dumps(h))

    def test_hidden_private_repositories_still_count_in_the_verdict(self):
        # Every block in a private repository, with public runs that blocked
        # nothing: the verdict and totals count the blocks, the rows hide them.
        h = self.hooks([hook_row("2026-10-26", "rules-dir", "other", 1103, 1095),
                        hook_row("2026-10-26", "rules-dir", "example-adopter/open-one", 8, 0)])
        self.assertFalse(h["private_repos_shown"])
        c = self.check(h, "rules-dir")
        self.assertEqual([u["repo"] for u in c["use"]], ["example-adopter/open-one"])
        self.assertEqual((c["window_totals"]["invocations"], c["window_totals"]["blocked"]),
                         (1111, 1095))
        self.assertEqual(c["verdict"], "earning")
        self.assertNotIn(pub.PRIVATE_BUCKET, json.dumps(h))

    def test_without_a_visibility_list_no_repository_is_named(self):
        h = self.hooks([hook_row("2026-10-26", "rules-dir", "example-adopter/open-one", 1, 0)],
                       public=None)
        self.assertNotIn("open-one", json.dumps(h))

    def test_verdicts_follow_the_policy(self):
        # Measured overrides (a local row that counts them).
        local = [hook_row("2026-10-26", "secret-file", "example-adopter/open-one", 10, 10, 1),
                 hook_row("2026-10-26", "lesson-alpha", "example-adopter/open-one", 10, 4, 2),
                 # Blocks with no override count anywhere.
                 hook_row("2026-10-26", "lesson-beta", None, 10, 3),
                 # Outside the 8-week window: its block does not count.
                 hook_row("2026-08-24", "rules-dir", None, 10, 9, 0)]
        h = self.hooks(local)
        secret = self.check(h, "secret-file")
        self.assertEqual((secret["verdict"], secret["overrides_measured"]), ("earning", True))
        self.assertEqual(secret["window_totals"]["override_rate"], 0.1)
        self.assertEqual(self.check(h, "lesson-alpha")["verdict"], "overridden-often")
        beta = self.check(h, "lesson-beta")
        self.assertEqual((beta["verdict"], beta["overrides_measured"]), ("earning", False))
        self.assertEqual(beta["verdict_reason"], "blocked in 8 weeks; no source counts its overrides")
        self.assertIsNone(beta["window_totals"]["override_rate"])
        self.assertEqual(self.check(h, "rules-dir")["verdict"], "never-ran")
        self.assertEqual(h["window"], {"weeks": 8, "from": "2026-09-07", "to": "2026-10-31"})
        stricter = self.hooks(local, policy={**POLICY, "max_override_rate": 0.05})
        self.assertEqual(self.check(stricter, "secret-file")["verdict"], "overridden-often")

    def test_the_ci_files_overridden_is_not_an_override_count(self):
        # The CI file repeats `blocked` as `overridden`; read as a rate it would
        # call every blocking check overridden-often.
        ci = [hook_row("2026-10-26", "secret-file", "example-adopter/open-one", 0, 4, 4, "ci"),
              hook_row("2026-10-26", "agent-checks", "example-adopter/open-one", 9, 3, 3, "ci")]
        h = self.hooks([], ci)
        secret = self.check(h, "secret-file")
        self.assertEqual((secret["verdict"], secret["overrides_measured"]), ("earning", False))
        self.assertIsNone(secret["use"][0]["overridden"])
        # The per-check CI row says which check refused, not how often it
        # ran: published as unknown, never as a count below the blocks.
        self.assertIsNone(secret["use"][0]["invocations"])
        self.assertIsNone(secret["window_totals"]["invocations"])
        self.assertEqual(secret["window_totals"]["blocked"], 4)
        self.assertEqual(h["totals"]["ci"], [
            {"week": "2026-10-26", "surface": "ci", "repo": "example-adopter/open-one",
             "invocations": 9, "blocked": 3, "overridden": None}])

    def test_a_zero_or_null_per_check_ci_count_is_unknown_not_zero(self):
        # What the CI producer writes today (0) and what it may write (null).
        for runs in (0, None):
            h = self.hooks([], [hook_row("2026-10-26", "secret-file", "example-adopter/open-one",
                                         runs, 4, 4, "ci")])
            secret = self.check(h, "secret-file")
            self.assertIsNone(secret["use"][0]["invocations"])
            self.assertIsNone(secret["window_totals"]["invocations"])
            self.assertEqual(secret["verdict"], "earning")

    def test_a_local_row_beside_unknown_ci_runs_keeps_its_own_count(self):
        h = self.hooks([hook_row("2026-10-26", "secret-file", None, 30, 0)],
                       [hook_row("2026-10-26", "secret-file", "example-adopter/open-one", 0, 4, 4, "ci")])
        totals = self.check(h, "secret-file")["window_totals"]
        self.assertEqual((totals["invocations"], totals["invocations_counted"]), (None, 30))

    def test_a_check_that_ran_and_never_blocked_says_how_often(self):
        h = self.hooks([hook_row("2026-10-26", "rules-dir", None, 33, 0),
                        hook_row("2026-10-19", "rules-dir", None, 7, 0)])
        c = self.check(h, "rules-dir")
        self.assertEqual((c["verdict"], c["verdict_reason"]),
                         ("never-blocked", "ran 40 times in 8 weeks, blocked none"))
        self.assertEqual(c["window_totals"]["invocations"], 40)
        one = self.hooks([hook_row("2026-10-26", "rules-dir", None, 1, 0)])
        self.assertEqual(self.check(one, "rules-dir")["verdict_reason"],
                         "ran 1 time in 8 weeks, blocked none")

    def test_a_check_with_no_counted_runs_and_no_block_never_ran(self):
        h = self.hooks([hook_row("2026-10-26", "secret-file", None, 5, 1)])
        c = self.check(h, "rules-dir")
        self.assertEqual(c["verdict"], "never-ran")
        self.assertIn("no recorded runs in 8 weeks", c["verdict_reason"])

    def test_uncounted_runs_with_no_block_say_so(self):
        h = self.hooks([], [hook_row("2026-10-26", "rules-dir", "example-adopter/open-one", None, 0, 0, "ci")])
        c = self.check(h, "rules-dir")
        self.assertEqual((c["verdict"], c["verdict_reason"]),
                         ("never-blocked", "runs not counted; no block in 8 weeks"))

    def test_no_usage_file_is_unknown_and_an_unknown_name_is_only_counted(self):
        h = pub.build_hooks(self.t.tree, NOW, self.t.root / "ac", {}, PUBLIC, POLICY)
        self.assertIsNone(self.check(h, "rules-dir")["use"])
        self.assertIsNone(h["totals"])
        h = self.hooks([hook_row("2026-10-26", "mystery-check", None, 1, 1)])
        self.assertEqual(h["unlisted"], 1)
        self.assertNotIn("mystery", json.dumps(h))
        self.assertIsNone(pub.build_hooks(self.t.tree / "none", NOW, None, {}, PUBLIC, POLICY))

    def test_the_policy_file_is_held_to_its_keys_and_types(self):
        committed = pub.load_hook_policy(ROOT / "evals" / "hook-policy.yml")
        self.assertEqual(committed, {"window_weeks": 8, "max_override_rate": 0.2,
                                     "min_private_repos": 3})
        good = "window_weeks: 8\nmax_override_rate: 0.2\nmin_private_repos: 3\n"
        for text in (good + "surprise: 1\n", good.replace("window_weeks: 8", "window_weeks: eight"),
                     good.replace("max_override_rate: 0.2", "max_override_rate: true"),
                     good.replace("min_private_repos: 3\n", ""),
                     good.replace("window_weeks: 8", "window_weeks: -1")):
            path = write(self.t.root / "p.yml", text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                pub.load_hook_policy(path)
        self.assertEqual(pub.load_hook_policy(write(self.t.root / "p.yml", good)), committed)


class LessonFunnelTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)
        self.funnel = write(self.t.root / "funnel.json", {
            "hook_proposals": [
                {"number": 1, "state": "closed", "state_reason": "completed",
                 "labels": [{"name": "hook-proposal"}]},
                {"number": 2, "state": "closed", "state_reason": "not_planned",
                 "labels": [{"name": "hook-proposal"}]},
                {"number": 3, "state": "open", "labels": [{"name": "hook-proposal"}]},
                {"number": 4, "state": "closed", "state_reason": "completed", "labels": []},
                {"number": 5, "state": "closed", "labels": [{"name": "hook-proposal"}],
                 "pull_request": True}],
            "lesson_check_prs": [
                {"head": "agent/lesson-check-one", "number": 10, "state": "closed", "merged": True,
                 "adds_check": True},
                {"head": "agent/lesson-check-two", "number": 11, "state": "closed", "merged": False},
                {"head": "feature/other", "number": 12, "state": "closed", "merged": True},
                # Only recorded "not checkable"; unknown (no field); and a PR for a
                # lesson its memory issue (#20) already counts.
                {"head": "agent/lesson-check-three", "number": 13, "state": "closed", "merged": True,
                 "adds_check": False},
                {"head": "agent/lesson-check-four", "number": 14, "state": "closed", "merged": True},
                {"head": "agent/lesson-check-memory-20-1", "number": 15, "state": "closed",
                 "merged": True, "adds_check": True}]})
        self.issues = write(self.t.root / "issues.json", {
            "memory": [
                {"repo": "example-adopter/open-one", "number": 20, "state": "closed",
                 "state_reason": "completed", "created_at": "2026-10-20T10:00:00Z",
                 "title": "Memory promotion 2026-10-20: 3 facts for AGENTS.md", "private": False},
                {"repo": "example-adopter/open-one", "number": 21, "state": "closed",
                 "state_reason": "completed", "created_at": "2026-10-21T10:00:00Z",
                 "title": "Memory promotion 2026-10-21: 1 agent-checks", "private": False},
                {"repo": "example-adopter/hidden-a", "number": 22, "state": "closed",
                 "state_reason": "completed", "created_at": "2026-10-21T10:00:00Z",
                 "title": "Memory promotion 2026-10-21: 2 facts for AGENTS.md", "private": True}],
            "proposals": [self.proposal(30, "tool-alpha", "closed", "completed"),
                          self.proposal(31, "tool-beta", "closed", "not_planned"),
                          self.proposal(32, "tool-gamma", "closed", None)]})
        self.drafts = {"tool-alpha": {"number": 40, "state": "merged", "url": "x"},
                       "tool-delta": {"number": 41, "state": "open", "url": "y"}}

    @staticmethod
    def proposal(number, name, state, reason):
        return {"number": number, "state": state, "state_reason": reason,
                "created_at": "2026-10-22T10:00:00Z", "author_association": "OWNER",
                "user": {"login": "example-adopter"}, "labels": [{"name": "skill-proposal"}],
                "body": f"Skill name: `{name}`\n"}

    def build(self, funnel=True, issues=True, drafts=True):
        return pub.build_lesson_funnel(self.funnel if funnel else None,
                                       self.issues if issues else None,
                                       self.drafts if drafts else None,
                                       explorer_data.memory_issue, explorer_data.proposal_issue)

    def test_each_source_counts_by_its_outcome(self):
        f = self.build()
        by = f["by_source"]
        self.assertEqual({k: v for k, v in by["hook-proposal"].items() if v},
                         {"check": 1, "nothing": 1, "open": 1})
        self.assertEqual({k: v for k, v in by["lesson-check"].items() if v},
                         {"check": 1, "nothing": 2, "unknown": 1})
        # The private repository's memory issue is not counted.
        self.assertEqual({k: v for k, v in by["memory"].items() if v}, {"guidance": 1, "check": 1})
        self.assertEqual({k: v for k, v in by["draft-skill"].items() if v}, {"skill": 1, "open": 1})
        # tool-alpha is counted once, by its draft; a reasonless close is unknown.
        self.assertEqual({k: v for k, v in by["skill-proposal"].items() if v},
                         {"nothing": 1, "unknown": 1})
        self.assertEqual((f["check"], f["skill"], f["guidance"], f["nothing"], f["open"], f["unknown"]),
                         (3, 1, 1, 4, 2, 2))
        self.assertEqual(f["sources_missing"], [])

    def test_a_missing_source_is_named_and_none_at_all_is_unknown(self):
        self.assertEqual(self.build(funnel=False)["sources_missing"], ["hook-proposal", "lesson-check"])
        self.assertIsNone(self.build(funnel=False, issues=False, drafts=False))


class ActivityTests(unittest.TestCase):

    def setUp(self):
        self.t = Tree(self)

    def activity(self, doc, public=PUBLIC):
        path = write(self.t.root / "activity.json", doc)
        return pub.build_activity(path, public, NOW, NOW)

    @staticmethod
    def doc(**extra):
        return {"fetched_at": "2026-10-31T20:00:00Z",
                "pulls": [{"repo": "example-adopter/open-one", "number": 7, "title": "Fix @someone's bug",
                           "head_ref": "eval-improve/some-skill",
                           "state": "closed", "created_at": "2026-10-25T10:00:00Z",
                           "updated_at": "2026-10-26T10:00:00Z", "closed_at": "2026-10-26T10:00:00Z",
                           "merged_at": "2026-10-26T10:00:00Z", "body": "never published"},
                          {"repo": "example-adopter/open-one", "number": 8, "title": "Old merge",
                           "head_ref": "retire-skill/old", "state": "closed",
                           "merged_at": "2026-10-01T10:00:00Z"},
                          {"repo": "example-adopter/open-one", "number": 10, "title": "Not the loop's",
                           "head_ref": "dependabot/npm_and_yarn/x", "state": "open"},
                          {"repo": "example-adopter/open-one", "number": 9, "title": "Closed unmerged",
                           "state": "closed", "merged_at": None},
                          {"repo": "example-adopter-two/open-three", "number": 3, "head_ref": "sync/update",
                           "title": "See cmsg_01AbCdEfGh for context", "state": "open"},
                          {"repo": "example-adopter/hidden-a", "number": 1, "title": "Hidden work",
                           "head_ref": "eval-improve/x", "state": "open"}],
                "issues": [{"repo": "example-adopter/open-two", "number": 4,
                            "title": "Memory promotion 2026-10-30: two facts",
                            "state": "open", "created_at": "2026-09-01T10:00:00Z"},
                           {"repo": "example-adopter/open-two", "number": 5, "title": "Not the loop's",
                            "labels": ["bug"], "state": "open"},
                           {"repo": "example-adopter/open-two", "number": 6, "title": "A hook idea",
                            "labels": ["hook-proposal"], "state": "open",
                            "updated_at": "2026-08-01T10:00:00Z"},
                           {"repo": "example-adopter/hidden-a", "number": 2, "title": "Retire skill x: unused",
                            "state": "open"}],
                "workflows": [{"repo": "example-adopter/open-two", "path": ".github/workflows/sync.yml",
                               "name": "Sync AGENTS.md"},
                              {"repo": "example-adopter/skills-evals", "path": ".github/workflows/ci.yml",
                               "name": "CI"},
                              {"repo": "example-adopter/skills-evals", "path": ".github/workflows/eval.yml",
                               "name": "Real eval"}],
                "runs": [{"repo": "example-adopter/open-two", "id": 1234, "workflow": "PR #9 a run title",
                          "path": ".github/workflows/sync.yml",
                          "title": "Merge pull request #4", "event": "push", "status": "completed",
                          "conclusion": "success", "created_at": "2026-10-30T10:00:00Z",
                          "updated_at": "2026-10-30T10:05:00Z"},
                         {"repo": "example-adopter/open-two", "id": 1233, "workflow": "CI",
                          "path": ".github/workflows/sync.yml", "title": "old", "status": "completed", "conclusion": "success",
                          "created_at": "2026-10-10T10:00:00Z"},
                         {"repo": "example-adopter/skills-evals", "id": 1235,
                          "path": ".github/workflows/explorer-data.yml",
                          "workflow": "Publish explorer data", "title": "Publish explorer data",
                          "status": "completed", "conclusion": "success",
                          "created_at": "2026-10-30T11:00:00Z"},
                         {"repo": "example-adopter/skills-evals", "id": 1236,
                          "path": ".github/workflows/ci.yml", "workflow": "CI", "title": "CI",
                          "status": "completed", "conclusion": "success",
                          "created_at": "2026-10-30T09:00:00Z"},
                         {"repo": "example-adopter/skills-evals", "id": 1237,
                          "path": ".github/workflows/eval.yml", "workflow": "fleet sweep improve",
                          "title": "Eval run", "status": "completed", "conclusion": "failure",
                          "created_at": "2026-10-30T08:00:00Z"},
                         {"repo": "example-adopter/open-two", "id": 1238,
                          "path": ".github/workflows/deploy.yml", "workflow": "Fleet improve lesson",
                          "title": "Deploy", "status": "completed", "conclusion": "success",
                          "created_at": "2026-10-30T07:00:00Z"},
                         {"repo": "example-adopter/hidden-a", "id": 99, "workflow": "CI",
                          "path": ".github/workflows/sync.yml",
                          "title": "Hidden run", "status": "completed",
                          "created_at": "2026-10-30T10:00:00Z"}], **extra}

    def test_only_public_repositories_and_the_window_are_kept(self):
        a = self.activity(self.doc())
        self.assertEqual([(p["number"], p["state"]) for p in a["pulls"]], [(7, "merged"), (3, "open")])
        self.assertEqual([i["number"] for i in a["issues"]], [4, 6])
        # explorer-data.yml's own run is left out; another loop workflow here stays.
        self.assertEqual([r["run_id"] for r in a["runs"]], [1234, 1237])
        self.assertNotIn("path", a["runs"][0])
        self.assertEqual(a["since"], "2026-10-17T20:00:00Z")
        self.assertEqual(a["repos"], sorted(PUBLIC))
        text = json.dumps(a)
        for leak in ("hidden", "Hidden", "never published", "body", "@", "cmsg_"):
            self.assertNotIn(leak, text)

    def test_only_the_loops_own_activity_is_kept(self):
        # The owner, 2026-11-18: the Activity log shows the improvement loop's work,
        # not everything in his repos. A pull request by its head branch, an
        # issue by its title or label, a run by its workflow's own definition
        # (a run's title can name anything; 1238's says "Fleet improve lesson").
        a = self.activity(self.doc())
        self.assertNotIn(10, [p["number"] for p in a["pulls"]])
        self.assertNotIn(5, [i["number"] for i in a["issues"]])
        self.assertNotIn(1236, [r["run_id"] for r in a["runs"]])  # skills-evals' CI
        self.assertNotIn(1238, [r["run_id"] for r in a["runs"]])
        self.assertEqual([r["workflow"] for r in a["runs"]], ["Sync AGENTS.md", "Real eval"])
        # Without the definitions, a run is judged by its file alone.
        no_names = self.doc()
        no_names.pop("workflows")
        self.assertEqual([(r["run_id"], r["workflow"]) for r in self.activity(no_names)["runs"]],
                         [(1234, None), (1237, None)])

    def test_the_workflow_reads_labels_and_workflow_names(self):
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / "explorer-data.yml").read_text(encoding="utf-8"))
        run = [st for job in wf["jobs"].values() for st in job["steps"]
               if st.get("name") == "List recent activity in the public repositories"][0]["run"]
        self.assertIn("labels: [.labels[].name]", run)
        self.assertIn('repos/$repo/actions/workflows', run)
        self.assertIn("workflows: $workflows", run)

    def test_the_workflow_reads_each_pulls_head_branch(self):
        # Without head_ref in the reduction the document can never select the
        # loop's pull requests by branch (the lasting rule the page uses).
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / "explorer-data.yml").read_text(encoding="utf-8"))
        steps = [st for job in wf["jobs"].values() for st in job["steps"]
                 if st.get("name") == "List recent activity in the public repositories"]
        self.assertEqual(len(steps), 1)
        self.assertIn("head_ref: .head.ref", steps[0]["run"])

    def test_the_head_branch_is_published_only_when_plain(self):
        ref = pub.safe_head_ref
        self.assertEqual(ref("eval-improve/some-skill"), "eval-improve/some-skill")
        # A long hex run is refused by safe_text; the loop prefix alone is kept.
        self.assertEqual(ref("retire-skill/x-0123456789abcdef0123"), "retire-skill/")
        for bad in (None, 7, "", "has space/x", "a" * 101, "weird@name/x"):
            self.assertIsNone(ref(bad))
        self.assertIsNone(ref("0123456789abcdef0123"))
        a = self.activity(self.doc())
        self.assertEqual([p["head_ref"] for p in a["pulls"]], ["eval-improve/some-skill", "sync/update"])

    def test_titles_are_cleaned_and_urls_built(self):
        a = self.activity(self.doc())
        pull = a["pulls"][0]
        self.assertEqual(pull["title"], "Fix someone's bug")
        self.assertEqual(pull["url"], "https://github.com/example-adopter/open-one/pull/7")
        self.assertIsNone(a["pulls"][1]["title"])  # it carried a message id
        self.assertEqual(set(pull), set(pub.PR_KEYS))
        self.assertEqual(a["runs"][0]["url"], "https://github.com/example-adopter/open-two/actions/runs/1234")
        self.assertEqual(set(a["runs"][0]), set(pub.RUN_ACTIVITY_KEYS))

    def test_a_cancelled_run_says_why_only_when_the_loop_explains_it(self):
        fire, timer = ".github/workflows/routine-eval-fire.yml", ".github/workflows/routine-eval-watchdog.yml"

        def run(number, path, created, ended, conclusion="cancelled", branch="main"):
            return {"repo": "example-adopter/skills-evals", "id": number, "path": path, "title": "T",
                    "head_branch": branch, "status": "completed", "conclusion": conclusion,
                    "created_at": f"2026-10-30T{created}Z", "updated_at": f"2026-10-30T{ended}Z"}
        a = pub.build_activity(write(self.t.root / "cancel.json", self.doc(
            workflows=[{"repo": "example-adopter/skills-evals", "path": fire, "name": "Fire eval routine"},
                       {"repo": "example-adopter/skills-evals", "path": timer, "name": "Routine eval watchdog"}],
            runs=[run(1, timer, "08:22:00", "08:57:22"),  # replaced by run 2, created 18 s before
                  run(2, timer, "08:57:04", "09:30:00"),  # nothing newer: a time limit, or by hand
                  run(3, timer, "09:40:00", "09:50:00"),
                  run(4, timer, "09:49:59", "09:55:00", "success", branch="other"),
                  run(5, timer, "09:49:00", "09:56:00", "success"),  # a minute before 3 ended: not the cause
                  run(6, fire, "09:50:38", "09:51:56"),  # refused by the guard
                  run(7, fire, "10:50:38", "10:55:38")],  # its job's time limit
            refused=[{"repo": "example-adopter/skills-evals", "id": 6},
                     {"repo": "example-adopter/skills-evals", "id": 2}])), PUBLIC | {"example-adopter/skills-evals"}, NOW, NOW)
        self.assertEqual({r["run_id"]: r["cancel_reason"] for r in a["runs"]},
                         {1: "replaced", 2: None, 3: None, 4: None, 5: None, 6: "refused", 7: None})

    def test_unknown_inputs_are_null_never_empty(self):
        self.assertIsNone(self.activity(self.doc(), public=None))
        self.assertIsNone(pub.build_activity(None, PUBLIC, NOW, NOW))
        self.assertIsNone(self.activity({"fetched_at": "2026-10-31T20:00:00Z", "pulls": []}))
        self.assertIsNone(self.activity(self.doc(fetched_at="2026-10-29T10:00:00Z")))  # stale
        self.assertIsNone(self.activity(self.doc(fetched_at="2026-11-01T10:00:00Z")))  # future

    def test_the_visibility_list_keeps_only_public_fleet_repositories(self):
        path = write(self.t.root / "repos.json", {"repos": [
            {"full_name": "example-adopter/open-one", "private": False},
            {"full_name": "example-adopter/hidden-a", "private": True},
            {"full_name": "example-adopter-two/open-three", "private": False},
            {"full_name": "someone-else/open", "private": False},
            {"full_name": "example-adopter/no-flag"}]})
        self.assertEqual(pub.load_public_repos(path),
                         frozenset({"example-adopter/open-one", "example-adopter-two/open-three"}))
        self.assertIsNone(pub.load_public_repos(write(self.t.root / "bad.json", "[")))
        self.assertIsNone(pub.load_public_repos(None))


class SpendTests(unittest.TestCase):

    FILE = {"schema": 1, "generated_at": "2026-10-31T12:00:00Z", "plan": "Max 20x",
            "weeks": [{"week": "2026-10-19", "eval_runs": 12, "plan_meter_points": 30.5,
                       "api_usd": 4.25, "thread_spend_usd": 18.123456789, "cost_per_verdict": None,
                       "sessions": [{"session": "invented", "usd": 1}], "thread_id": "thread-0001"},
                      {"week": "2026-10-26", "eval_runs": 3, "plan_meter_points": 1,
                       "api_usd": 0, "thread_spend_usd": 2, "run_usd": 1.5, "run_points": 0.75, "plan": "Pro"},
                      {"week": "2026-10-12", "eval_runs": -1, "api_usd": 1},
                      {"week": "not-a-week", "eval_runs": 1}]}

    def setUp(self):
        self.t = Tree(self)
        write(self.t.tree / "spend" / "weekly.json", self.FILE)

    def test_weekly_totals_only_when_included(self):
        spend = pub.build_spend(self.t.tree, True)
        self.assertEqual(spend["generated_at"], "2026-10-31T12:00:00Z")
        # skills-evals#1274 W0 golden: the figures are what they were; each week gained its `table`,
        # the one evals/usage-weights.lock pins for a row (these two) that the file gave none.
        table = spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z")
        self.assertEqual(table, allowance_points.read_lock()["tables"][0])
        self.assertEqual(spend["weeks"], [
            {"week": "2026-10-26", "table": table, "eval_runs": 3, "plan_meter_points": 1, "api_usd": 0,
             "thread_spend_usd": 2, "run_usd": 1.5, "scheduled_usd": None, "run_points": 0.75,
             "scheduled_points": None, "plan": "Pro"},
            {"week": "2026-10-19", "table": table, "eval_runs": 12, "plan_meter_points": 30.5, "api_usd": 4.25,
             "thread_spend_usd": 18.123456789, "run_usd": None, "scheduled_usd": None, "run_points": None,
             "scheduled_points": None, "plan": "Max 20x"}])
        self.assertIsNone(spend["total"], "a file without a total publishes none")
        self.assertNotIn("invented", json.dumps(spend))
        self.assertNotIn("thread-0001", json.dumps(spend))

    def test_a_week_keeps_the_table_the_file_names_and_a_malformed_one_drops_the_week(self):
        rows = [{"week": "2026-10-19", "table": "atlas-2026-10-29", "eval_runs": 1},
                {"week": "2026-10-26", "table": "../x", "eval_runs": 2},
                {"week": "2026-11-02", "table": 7, "eval_runs": 3},
                {"week": "2026-11-09", "eval_runs": 4}]
        write(self.t.tree / "spend" / "weekly.json", {**self.FILE, "weeks": rows})
        weeks = pub.build_spend(self.t.tree, True)["weeks"]
        self.assertEqual([(w["week"], w["table"]) for w in weeks],
                         [("2026-11-09", spend_weeks.allowance_points.charged_table("2026-11-01T00:00:00Z")), ("2026-10-19", "atlas-2026-10-29")])

    def test_the_eval_columns_are_pinned_to_the_recomputation_from_the_results_tree(self):
        # With a clock and the tree's routine-results/, the eval columns are the recomputation's, not the
        # file's (skills-evals#1265 section 4.7); the file's other columns stay.
        add_routine_runs(self.t.tree)
        now = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)
        spend = pub.build_spend(self.t.tree, True, now)
        fresh, _rate = spend_weeks.eval_weeks(self.t.tree, now, *spend_weeks.budget_rates())
        by_week = {w["week"]: w for w in spend["weeks"]}
        self.assertEqual(sorted(by_week), ["2026-10-19", "2026-10-26", "2026-11-02"])
        for label, columns in fresh.items():
            self.assertEqual({k: by_week[label][k] for k in ("eval_runs", "run_points", "run_usd", "api_usd")},
                             columns, label)
        self.assertEqual(by_week["2026-10-19"]["thread_spend_usd"], 18.123456789)
        self.assertEqual(by_week["2026-10-19"]["plan_meter_points"], 30.5)
        self.assertEqual(by_week["2026-10-26"]["plan"], "Pro")
        self.assertIsNone(by_week["2026-11-02"]["thread_spend_usd"])

    def test_excluded_or_missing_is_null(self):
        self.assertIsNone(pub.build_spend(self.t.tree, False))
        self.assertIsNone(pub.build_spend(self.t.tree / "elsewhere", True))
        write(self.t.tree / "spend" / "weekly.json", {**self.FILE, "schema": 2})
        self.assertIsNone(pub.build_spend(self.t.tree, True))

    def test_the_since_the_start_total_is_published_in_one_shape(self):
        total = {"since": "2026-10-19", "verdicts": 12, "usd": 5541.65, "run_usd": 991.75,
                 "thread_spend_usd": 4335.49, "api_usd": 214.41, "cost_per_verdict": 461.8,
                 "invented": "never published"}
        write(self.t.tree / "spend" / "weekly.json", {**self.FILE, "total": total})
        spend = pub.build_spend(self.t.tree, True)
        self.assertEqual(set(spend["total"]), set(pub.SPEND_TOTAL_KEYS))
        self.assertNotIn("never published", json.dumps(spend))
        # #1306: a file from before the count with removed skills reads it as unknown, not as `verdicts`.
        self.assertIsNone(spend["total"]["verdicts_including_removed"])
        write(self.t.tree / "spend" / "weekly.json",
              {**self.FILE, "total": {**total, "verdicts_including_removed": 14}})
        self.assertEqual(pub.build_spend(self.t.tree, True)["total"]["verdicts_including_removed"], 14)
        write(self.t.tree / "spend" / "weekly.json",
              {**self.FILE, "total": {**total, "verdicts_including_removed": -1}})
        self.assertIsNone(pub.build_spend(self.t.tree, True)["total"])
        write(self.t.tree / "spend" / "weekly.json", {**self.FILE, "total": total})
        for bad in ({**total, "usd": "5"}, {**total, "verdicts": -1}, {**total, "since": "Oct 19"}):
            write(self.t.tree / "spend" / "weekly.json", {**self.FILE, "total": bad})
            self.assertIsNone(pub.build_spend(self.t.tree, True)["total"])
        on = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF,
                                 SHA_A, SHA_B, spend=True)
        explorer_data.finish(on)
        explorer_data.validate(on)

    def test_the_scheduled_columns_are_published_as_an_estimate(self):
        # #1306: the page labels scheduled_usd and scheduled_points from this, never from the file alone.
        spend = pub.build_spend(self.t.tree, True)
        self.assertEqual(spend["scheduled_basis"], "estimate")
        self.assertIsNone(spend["scheduled_model"])
        write(self.t.tree / "spend" / "weekly.json",
              {**self.FILE, "scheduled_basis": "measured", "scheduled_model": "flat weekly rate"})
        spend = pub.build_spend(self.t.tree, True)
        self.assertEqual((spend["scheduled_basis"], spend["scheduled_model"]), ("estimate", "flat weekly rate"))

    def test_the_flag_reaches_the_document_both_ways(self):
        on = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF,
                                 SHA_A, SHA_B, spend=True)
        self.assertEqual(len(on["spend"]["weeks"]), 2)
        self.assertIsNone(self.t.build()["spend"])
        explorer_data.finish(on)
        explorer_data.validate(on)

    def test_the_account_section_is_the_ratios_and_the_count_under_the_spend_flag(self):
        account = {"schema": 1, "generated_at": "2026-12-08T13:00:00Z",
                   "eval_points": {"week": "2026-11-30", "loop": 8.45, "ai_usage": 8.44},
                   "calendar": {"unlisted_resets": 1},
                   "account_ratio": {"days": 7, "low": 0.80123456789, "high": 0.9},
                   "loop_ratio": {"days": 28, "points": 31.5, "low": None, "high": None}}
        write(self.t.tree / "checks" / "account.json", account)
        got = pub.build_account(self.t.tree, True)
        self.assertEqual(set(got), set(pub.ACCOUNT_KEYS))
        self.assertEqual(got["unlisted_resets"], 1)
        self.assertEqual(got["account_ratio"]["low"], 0.80123456789)
        self.assertNotIn("8.45", json.dumps(got), "the week's own totals are not published")
        self.assertNotIn("2026-11-30", json.dumps(got))
        self.assertIsNone(pub.build_account(self.t.tree, False))
        self.assertIsNone(pub.build_account(self.t.tree / "elsewhere", True))
        for bad in ({**account, "extra": 1}, {**account, "schema": 2},
                    {**account, "calendar": {"unlisted_resets": "1"}}):
            write(self.t.tree / "checks" / "account.json", bad)
            self.assertIsNone(pub.build_account(self.t.tree, True))
        write(self.t.tree / "checks" / "account.json", account)
        on = explorer_data.build(self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF,
                                 SHA_A, SHA_B, spend=True)
        self.assertEqual(on["account"], got)
        explorer_data.finish(on)
        explorer_data.validate(on)
        self.assertIsNone(self.t.build()["account"])
        bad = copy.deepcopy(on)
        bad["account"]["eval_points"] = {"loop": 1}
        with self.assertRaises(explorer_data.Refused):
            explorer_data.finish(bad)

    def test_the_committed_export_policy_leaves_spend_out(self):
        # The adoption kit's default (its export record, Adopter defaults).
        self.assertFalse(pub.include_spend(ROOT / "evals" / "public-export.yml"))
        on = write(self.t.root / "export.yml", "include_spend: true\n")
        self.assertTrue(pub.include_spend(on))
        off = write(self.t.root / "export.yml", "include_spend: false\n")
        self.assertFalse(pub.include_spend(off))
        self.assertFalse(pub.include_spend(None))


class FullDocumentTests(unittest.TestCase):
    """Every section at once, through `finish` and the schema."""

    def setUp(self):
        self.t = Tree(self)
        t = self.t
        routine_pair(t.tree, "20261030T100000Z-aaaaaa", "alpha", 3, 2)
        routine_bare(t.tree, "20261030T110000Z-bbbbbb", "alpha", 1)
        write(t.root / "ac" / "agent-checks", RUNNER)
        write(t.tree / "usage" / "weekly-ci.json", usage_file(
            [hook_row("2026-10-26", "agent-checks", "example-adopter/open-one", 3, 1, 1, "ci")]))
        write(t.tree / "spend" / "weekly.json", SpendTests.FILE)
        self.activity = write(t.root / "activity.json", ActivityTests.doc())
        self.repos = write(t.root / "repos.json", {"repos": [
            {"full_name": r, "private": False} for r in sorted(PUBLIC)]})

    def build(self):
        return explorer_data.build(
            self.t.tree, self.t.roster, self.t.policy, self.t.evals, AS_OF, SHA_A, SHA_B,
            visible_repos=PUBLIC, activity=self.activity, agent_checks_dir=self.t.root / "ac",
            spend=True, wall_clock=datetime(2026, 10, 31, 21, 0, tzinfo=timezone.utc))

    def test_the_document_validates_and_passes_finish(self):
        doc = self.build()
        for key in ("evals", "hooks", "activity", "spend"):
            self.assertIsNotNone(doc[key], key)
        explorer_data.finish(doc, PUBLIC)
        explorer_data.validate(doc)

    def test_the_schema_is_draft_2020_12_and_names_version_1(self):
        import jsonschema
        schema = json.loads(explorer_data.SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        jsonschema.Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["properties"]["schema_version"], {"const": explorer_data.SCHEMA_VERSION})
        self.assertEqual(sorted(schema["required"]), sorted(self.build()))
        self.assertIn("spend_file", schema["$defs"])

    def test_the_schema_refuses_a_document_off_the_contract(self):
        doc = self.build()
        for name, change in (
                ("an extra top-level key", lambda d: d.update(surprise=1)),
                ("another schema version", lambda d: d.update(schema_version=2)),
                ("an extra eval run field", lambda d: d["evals"]["runs"][0].update(session="x")),
                ("a bad verdict", lambda d: d["hooks"]["checks"][0].update(verdict="maybe")),
                ("an activity row with a body", lambda d: d["activity"]["issues"][0].update(body="x")),
                ("a missing section", lambda d: d.pop("spend"))):
            bad = copy.deepcopy(doc)
            change(bad)
            with self.subTest(name), self.assertRaises(explorer_data.Refused):
                explorer_data.validate(bad)

    def test_finish_refuses_ids_private_repositories_and_extra_fields(self):
        doc = self.build()
        cases = (
            ("a message id", lambda d: d["activity"]["pulls"][0].update(title="cmsg_01ABCDEFGH")),
            ("a trigger id", lambda d: d["activity"]["runs"][0].update(title="trig_01ABCDEFGH")),
            ("a thread id", lambda d: d["activity"]["issues"][0].update(title="thread_9a8B7c6D")),
            ("a private repository in activity",
             lambda d: d["activity"]["issues"][0].update(repo="example-adopter/hidden-a",
                                                         url="https://github.com/example-adopter/hidden-a/issues/4")),
            ("a hand-made activity URL",
             lambda d: d["activity"]["runs"][0].update(url="https://example.com/run")),
            ("a private repository in hooks",
             lambda d: d["hooks"]["totals"]["ci"][0].update(repo="example-adopter/hidden-a")),
            ("the bucket below its minimum",
             lambda d: d["hooks"]["totals"]["ci"][0].update(repo=pub.PRIVATE_BUCKET)),
            ("a per-session spend row",
             lambda d: d["spend"]["weeks"][0].update(sessions=[])),
            ("an extra eval field", lambda d: d["evals"]["runs"][0].update(transcript="x")),
            ("a long hex in an eval row",
             lambda d: d["evals"]["runs"][0].update(cli="0123456789abcdef")),
            ("a non-count in the funnel", lambda d: d.update(lesson_funnel={
                **dict.fromkeys(pub.OUTCOMES, 0), "check": "many", "by_source": {},
                "sources_missing": []})))
        for name, change in cases:
            bad = copy.deepcopy(doc)
            change(bad)
            with self.subTest(name), self.assertRaises(explorer_data.Refused):
                explorer_data.finish(bad, PUBLIC)
        # Without the visibility list, activity is refused outright.
        with self.assertRaises(explorer_data.Refused):
            explorer_data.finish(doc)

    def test_a_field_name_is_not_an_id(self):
        # `thread_spend_usd` is a key, not a thread id.
        self.assertIsNone(pub.FORBIDDEN_ID_RE.search('"thread_spend_usd": 2'))
        self.assertIsNotNone(pub.FORBIDDEN_ID_RE.search("thread_9a8B7c6D"))
        self.assertIsNone(pub.safe_text("ok session_01ABCDEFGH"))
        self.assertIsNone(pub.safe_text("sha 0123456789abcdef0"))
        self.assertEqual(pub.safe_text("  ping  @someone \n now "), "ping someone now")

    def test_the_cli_validates_and_writes(self):
        t = self.t
        out = t.root / "out" / "latest.json"
        funnel = write(t.root / "funnel.json", {"hook_proposals": [], "lesson_check_prs": []})
        args = ["--results-tree", str(t.tree), "--roster", str(t.roster), "--policy", str(t.policy),
                "--evals-dir", str(t.evals), "--as-of", AS_OF, "--repository-commit", SHA_A,
                "--results-commit", SHA_B, "--agent-checks", str(t.root / "ac"),
                "--public-repos", str(self.repos), "--lesson-funnel", str(funnel),
                "--out", str(out)]
        self.assertEqual(explorer_data.main(args), 0)
        doc = json.loads(out.read_text())
        self.assertEqual(doc["schema_version"], 1)
        self.assertEqual(doc["lesson_funnel"]["sources_missing"],
                         ["draft-skill", "memory", "skill-proposal"])
        # No --activity file: unknown, not empty.
        self.assertIsNone(doc["activity"])
        off = write(t.root / "export.yml", "include_spend: false\n")
        self.assertEqual(explorer_data.main([*args, "--export-policy", str(off)]), 0)
        self.assertIsNone(json.loads(out.read_text())["spend"])
        broken = write(t.root / "hooks.yml", "window_weeks: soon\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(explorer_data.main([*args, "--hook-policy", str(broken)]), 2)

    def test_the_cli_refuses_when_the_schema_does_not_validate(self):
        t = self.t
        out = t.root / "out2" / "latest.json"
        args = ["--results-tree", str(t.tree), "--roster", str(t.roster), "--policy", str(t.policy),
                "--evals-dir", str(t.evals), "--as-of", AS_OF, "--repository-commit", SHA_A,
                "--results-commit", SHA_B, "--out", str(out)]
        bad = write(t.root / "schema.json", {"$schema": "https://json-schema.org/draft/2020-12/schema",
                                             "type": "object", "required": ["not-there"]})
        err = io.StringIO()
        original = explorer_data.SCHEMA_PATH
        explorer_data.SCHEMA_PATH = bad
        try:
            with contextlib.redirect_stderr(err):
                self.assertEqual(explorer_data.main(args), 2)
        finally:
            explorer_data.SCHEMA_PATH = original
        self.assertIn("does not match explorer/schema.json", err.getvalue())
        self.assertFalse(out.exists())


class WorkflowTests(unittest.TestCase):

    NEW_STEPS = {"List the public repositories": "public repositories unavailable (exit $rc)",
                 "List recent activity in the public repositories": "activity unavailable (exit $rc)",
                 "List the lesson outcomes": "lesson outcomes unavailable (exit $rc)"}

    def setUp(self):
        self.wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        self.steps = {s["name"]: s for s in self.wf["jobs"]["build"]["steps"]}

    def test_the_new_listings_are_soft_hold_the_token_alone_and_print_fixed_lines(self):
        for name, line in self.NEW_STEPS.items():
            step = self.steps[name]
            with self.subTest(name):
                self.assertTrue(step["continue-on-error"])
                self.assertEqual(step["env"], {"GH_TOKEN": "${{ github.token }}"})
                self.assertIn(f'echo "{line}"', step["run"])
                self.assertTrue(step["run"].rstrip().endswith("exit 0"))
                self.assertNotIn("${{", step["run"])
        build = self.steps["Build the explorer data"]
        self.assertNotIn("env", build)
        for flag in ("--agent-checks", "--hook-policy evals/hook-policy.yml",
                     "--export-policy evals/public-export.yml", '"${public[@]}"'):
            self.assertIn(flag, build["run"])
        self.assertIn("for name in public-repos activity lesson-funnel", build["run"])

    def test_only_public_repositories_are_listed_for_activity(self):
        run = self.steps["List recent activity in the public repositories"]["run"]
        self.assertIn("select(.private == false)", run)
        self.assertNotIn(".body", run)
        # The run's path is read so explorer_data.py can leave out this
        # workflow's own runs.
        self.assertIn("{repo: $repo, id, path, workflow: .name", run)
        publish = next(s for s in self.wf["jobs"]["publish"]["steps"]
                       if s["name"].startswith("Commit to"))["run"]
        self.assertIn(".activity.fetched_at, .activity.since)'", publish)
        listing = self.steps["List the public repositories"]["run"]
        self.assertIn("for owner in example-adopter example-adopter-two", listing)

    #: A stand-in `gh` for the activity listing: one recorded page per
    #: listing, named for the repository, a line per call in $CALLS, and
    #: exit 1 for $FAIL_REPO's workflow runs.
    FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
path = next(a for a in sys.argv[1:] if a.startswith("repos/"))
repo = "/".join(path.split("/")[1:3])
kind = path.split("?")[0].rsplit("/", 1)[1]
with open(os.environ["CALLS"], "a") as calls:
    calls.write(f"{repo} {kind}\\n")
if kind == "runs" and repo == os.environ.get("FAIL_REPO"):
    print("a failed call's body", file=sys.stderr)
    sys.exit(1)
if kind == "jobs":
    run = path.split("/")[5]
    if run == "23":
        print("a failed call's body")
        sys.exit(1)
    print(json.dumps({"jobs": [{"name": "fire", "started_at": "x", "conclusion": "success"},
                               {"name": "end-refused", "started_at": "x",
                                "conclusion": "cancelled" if run == "21" else "skipped"}]}))
    sys.exit(0)
at = "2026-12-01T00:00:00Z"
fires = [{"id": n, "path": ".github/workflows/routine-eval-fire.yml", "name": "Fire", "head_branch": "main",
          "display_title": repo, "event": "workflow_dispatch", "status": "completed",
          "conclusion": "cancelled", "created_at": at, "updated_at": at}
         for n in (21, 22, 23) if repo == "example-adopter/skills-evals"]
row = {"number": 7, "title": repo, "state": "open", "created_at": at, "updated_at": at,
       "closed_at": None, "merged_at": None, "body": "never kept"}
print(json.dumps({
    "pulls": [dict(row, head={"ref": "eval-improve/x"})],
    "issues": [dict(row, labels=[{"name": "agent-ready"}]),
               dict(row, number=8, labels=[], pull_request={"url": "x"})],
    "runs": {"workflow_runs": [{"id": 1, "path": ".github/workflows/ci.yml", "name": "CI",
                                "display_title": repo, "event": "push", "status": "completed",
                                "conclusion": "success", "created_at": at, "updated_at": at}] + fires},
    "workflows": {"workflows": [{"path": ".github/workflows/ci.yml", "name": "CI"}]},
}[kind]))
"""

    def list_activity(self, names, fail_repo=""):
        """Run the activity listing step's script over `names` against the
        stand-in `gh`: (the finished process, activity.json or None, the
        calls made, what is left in RUNNER_TEMP)."""
        require_executable("jq")
        script = self.steps["List recent activity in the public repositories"]["run"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "bin").mkdir()
            gh = base / "bin" / "gh"
            gh.write_text(self.FAKE_GH, encoding="utf-8")
            gh.chmod(0o755)
            temp = base / "temp"
            temp.mkdir()
            (temp / "public-repos.json").write_text(json.dumps(
                {"repos": [{"full_name": name, "private": name.startswith("private/")}
                           for name in names]}), encoding="utf-8")
            calls = base / "calls"
            calls.write_text("")
            env = dict(os.environ, PATH=str(base / "bin") + os.pathsep + os.environ["PATH"],
                       RUNNER_TEMP=str(temp), CALLS=str(calls), FAIL_REPO=fail_repo)
            done = subprocess.run(["bash", "-c", script], cwd=base, env=env, text=True,
                                  capture_output=True)
            out = temp / "activity.json"
            doc = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
            return (done, doc, [line.split() for line in calls.read_text().splitlines()],
                    sorted(p.name for p in temp.iterdir()))

    def test_the_listing_names_the_fires_their_own_job_cancelled(self):
        done, doc, calls, _ = self.list_activity(["example-adopter/skills-evals", "example/other"])
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        # 21 was refused, 22 timed out, 23 cannot be read: only 21 is named, and 23 drops nothing.
        self.assertEqual(doc["refused"], [{"repo": "example-adopter/skills-evals", "id": 21}])
        self.assertEqual(sorted(r["id"] for r in doc["runs"]), [1, 1, 21, 22, 23])
        self.assertEqual(calls.count(["example-adopter/skills-evals", "jobs"]), 3)
        self.assertNotIn(["example/other", "jobs"], calls)
        self.assertTrue(all("head_branch" in r for r in doc["runs"]))

    #: Ten public repositories, so three batches of four, four and two.
    LISTED = [f"example/repo-{n}" for n in range(10)]

    def test_the_activity_listing_reads_four_at_a_time_and_keeps_the_list_order(self):
        # The four calls a repository were made one repository after the
        # other (34 to 99 seconds of a 297-second build on 2026-12-14, all of
        # it waiting). Each repository now writes its own directory and the
        # rows are joined in the list's order, whichever call ends first.
        names = self.LISTED[:5] + ["private/hidden", "example/bad;name"] + self.LISTED[5:]
        done, doc, calls, left = self.list_activity(names)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual(left, ["activity.json", "public-repos.json"])
        for kind in ("pulls", "issues", "runs", "workflows"):
            with self.subTest(kind):
                self.assertEqual([row["repo"] for row in doc[kind]], self.LISTED)
        self.assertEqual(doc["pulls"][0], {
            "repo": "example/repo-0", "number": 7, "title": "example/repo-0",
            "head_ref": "eval-improve/x", "state": "open",
            "created_at": "2026-12-01T00:00:00Z", "updated_at": "2026-12-01T00:00:00Z",
            "closed_at": None, "merged_at": None})
        # A pull request among the issues is left out; labels are names.
        self.assertEqual([(row["number"], row["labels"]) for row in doc["issues"]],
                         [(7, ["agent-ready"])] * 10)
        self.assertEqual(sorted(calls), sorted(
            [name, kind] for name in self.LISTED
            for kind in ("pulls", "issues", "runs", "workflows")))
        self.assertRegex(doc["fetched_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_a_failed_activity_call_drops_the_file_and_stops_the_listing(self):
        for fail, batches in ((self.LISTED[1], 1), (self.LISTED[9], 3)):
            done, doc, calls, left = self.list_activity(self.LISTED, fail_repo=fail)
            with self.subTest(fail):
                # Soft: the step ends 0 with its one fixed line and no file,
                # and the failed call's own output is not printed.
                self.assertEqual((done.returncode, done.stdout, done.stderr),
                                 (0, "activity unavailable (exit 1)\n", ""))
                self.assertIsNone(doc)
                self.assertEqual(left, ["public-repos.json"])
                # The batch with the failure is the last one started.
                self.assertEqual({name for name, _ in calls},
                                 set(self.LISTED[:4 * batches]))

    def test_the_install_carries_the_schema_and_parser_pins(self):
        install = self.steps["Install the offline verdict dependency"]["run"].split()
        pins = dict(p.split("==") for p in install if "==" in p)
        setup = (ROOT / "scripts" / "dev_setup.sh").read_text(encoding="utf-8")
        for name in ("jsonschema", "tree-sitter", "tree-sitter-bash", "pyyaml"):
            with self.subTest(name):
                self.assertIn(f"  {name}=={pins[name]}\n", setup)

    def test_the_agents_md_row_names_the_new_inputs(self):
        agents = (ROOT / "docs" / "workflows.md").read_text(encoding="utf-8")
        row = next(line for line in agents.splitlines() if line.startswith("| `explorer-data.yml`"))
        for word in ("schema.json", "activity", "hook-policy.yml", "public-export.yml",
                     "lesson_funnel", "private repos"):
            self.assertIn(word, row)


if __name__ == "__main__":
    unittest.main()
