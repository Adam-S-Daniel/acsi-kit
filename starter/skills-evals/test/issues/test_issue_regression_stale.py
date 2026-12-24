"""STALE REGRESSIONS (2026-12-11): a regression no run has measured for
`stale_after_days` keeps no issue, because nothing would ever close it
(scripts/regression_issue.py, module docstring). skills-evals #767, #933, #934
and #1078 stayed open for weeks on runs nobody repeated.

The documents are built from synthetic runs by harness/regression.py and
planned by `regression_issue.plan`; `--as-of` is the only clock.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "test"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import regression  # noqa: E402
import regression_issue  # noqa: E402
import yaml  # noqa: E402
import retire_skill  # noqa: E402
from test_issue_69_regression import (  # noqa: E402
    MODELS, POLICIES, FakeGh, fake_git, index_of, record, series)

# `series("alpha", [4, 4, 4, 2, 2, 2])` regresses and its newest run is
# 2026-10-06T00:00:00Z, so 14 days later is the boundary.
REGRESSING = [4, 4, 4, 2, 2, 2]
NEWEST = "20261006T000000Z"
BOUNDARY = "20261020T000000Z"
JUST_PAST = "20261020T000001Z"
MARKER = "<!-- skills-evals:regression:alpha -->\nold\n"


def doc_of(runs, as_of, policies=POLICIES, guidance=False):
    index = index_of(guidance=runs) if guidance else index_of(runs)
    return regression.compute(index, MODELS, policies, as_of)


def planned(doc, issues=(), decided=None, removed=None):
    actions = regression_issue.plan(doc, list(issues), {}, None, fake_git(), None,
                                    decided, removed)
    return {(a["subject"], a["id"]): a for a in actions}


class StaleTests(unittest.TestCase):
    def alpha(self, as_of, **change):
        policies = {name: {**POLICIES[name], **change} for name in POLICIES}
        return doc_of(series("alpha", REGRESSING), as_of, policies)

    def test_a_stale_regression_closes_its_open_issue_naming_the_newest_run(self):
        action = planned(self.alpha(JUST_PAST), [record(7, MARKER)])[("skill", "alpha")]
        self.assertEqual((action["action"], action["issue"]), ("close-issue", 7))
        self.assertEqual(action["close_reason"], "not planned")
        self.assertIn("since 2026-10-06", action["comment"])
        self.assertIn("regressions/latest.json", action["comment"])
        self.assertIn("files a new issue", action["comment"])
        self.assertEqual([c[1:3] for c in regression_issue.commands(action)],
                         [["issue", "comment"], ["issue", "close"]])
        self.assertEqual(regression_issue.commands(action)[1][-2:], ["--reason", "not planned"])

    def test_a_stale_regression_opens_no_issue(self):
        action = planned(self.alpha(JUST_PAST))[("skill", "alpha")]
        self.assertEqual(action["action"], "none")
        self.assertEqual(regression_issue.commands(action), [])

    def test_exactly_the_threshold_is_not_yet_stale(self):
        self.assertEqual(planned(self.alpha(BOUNDARY))[("skill", "alpha")]["action"],
                         "create-issue")
        self.assertEqual(planned(self.alpha(BOUNDARY), [record(7, MARKER)])
                         [("skill", "alpha")]["action"], "update-issue")
        self.assertEqual(planned(self.alpha(JUST_PAST))[("skill", "alpha")]["action"], "none")

    def test_the_threshold_comes_from_the_policy_block_of_the_subject(self):
        self.assertEqual(planned(self.alpha(BOUNDARY, stale_after_days=13))
                         [("skill", "alpha")]["action"], "none")
        skills_only = {"skills": {**POLICIES["skills"], "stale_after_days": 1},
                       "guidance": dict(POLICIES["guidance"])}
        runs = series("alpha", REGRESSING)
        guidance = [{**r, "pair": "in_situ"} for r in runs]
        doc = regression.compute(index_of(runs, guidance), MODELS, skills_only, BOUNDARY)
        actions = planned(doc)
        self.assertEqual(actions[("skill", "alpha")]["action"], "none")
        self.assertEqual(actions[("guidance", "alpha")]["action"], "create-issue")

    def test_one_fresh_cell_keeps_the_normal_lifecycle(self):
        stale = series("alpha", REGRESSING)
        fresh = series("alpha", REGRESSING, first=14, fixture="fx2", fixture_digest="f2")
        doc = doc_of(stale + fresh, "20261025T000000Z")
        self.assertEqual({r["verdict"] for r in doc["rows"]}, {"regressed"})
        self.assertEqual(planned(doc)[("skill", "alpha")]["action"], "create-issue")
        self.assertEqual(planned(doc, [record(7, MARKER)])[("skill", "alpha")]["action"],
                         "update-issue")
        # The same two cells are both stale once the newer one ages out.
        doc = doc_of(stale + fresh, "20261105T000000Z")
        self.assertEqual(planned(doc, [record(7, MARKER)])[("skill", "alpha")]["action"],
                         "close-issue")

    def test_only_regressed_rows_count_toward_staleness(self):
        # A fresh stable cell does not keep a stale regression alive.
        stale = series("alpha", REGRESSING)
        fresh = series("alpha", [3] * 6, first=14, fixture="fx2", fixture_digest="f2")
        doc = doc_of(stale + fresh, "20261025T000000Z")
        self.assertEqual(planned(doc, [record(7, MARKER)])[("skill", "alpha")]["action"],
                         "close-issue")

    def test_decided_and_removed_win_over_stale(self):
        doc = self.alpha(JUST_PAST)
        issues = [record(7, MARKER)]
        decided = planned(doc, issues, decided={("skill", "alpha"): "keep"})
        self.assertIn("verdict `keep`", decided[("skill", "alpha")]["comment"])
        removed = planned(doc, issues, removed={("skill", "alpha")})
        self.assertIn("has been removed", removed[("skill", "alpha")]["comment"])

    def test_a_stale_subject_that_recovered_is_closed_as_recovered(self):
        doc = doc_of(series("alpha", [4] * 6), JUST_PAST)
        action = planned(doc, [record(7, MARKER)])[("skill", "alpha")]
        self.assertEqual(action["action"], "close-issue")
        self.assertIn("no longer a regression", action["comment"])

    def test_a_row_without_a_current_window_run_is_never_stale(self):
        self.assertFalse(regression_issue.is_stale([], JUST_PAST, 14))
        self.assertFalse(regression_issue.is_stale([{"windows": {"current": []}}],
                                                   JUST_PAST, 14))

    def test_the_closing_sentence_names_staleness_and_refreshes_a_body_once(self):
        self.assertIn("stale_after_days", regression_issue.CLOSING)
        doc = self.alpha(BOUNDARY)
        first = planned(doc)[("skill", "alpha")]
        old = first["body"].replace(regression_issue.CLOSING, "This issue is closed by "
                                    "the next measurement that is no longer a regression.")
        refreshed = planned(doc, [record(7, old)])[("skill", "alpha")]
        self.assertEqual(refreshed["action"], "update-issue")
        again = planned(doc, [record(7, refreshed["body"])])[("skill", "alpha")]
        self.assertEqual(again["action"], "none")


class OnHoldTests(unittest.TestCase):
    """ON HOLD: the owner's pause outranks every rule of the lifecycle."""

    def held(self, doc, body=MARKER, **more):
        return planned(doc, [record(7, body, labels=["on-hold"])], **more)[("skill", "alpha")]

    def test_a_stale_regression_does_not_close_a_held_issue(self):
        action = self.held(doc_of(series("alpha", REGRESSING), JUST_PAST))
        self.assertEqual((action["action"], action["issue"]), ("none", 7))
        self.assertIn("on-hold", action["reason"])
        self.assertEqual(regression_issue.commands(action), [])

    def test_a_recovery_a_verdict_or_a_removal_does_not_close_a_held_issue(self):
        recovered = self.held(doc_of(series("alpha", [4] * 6), BOUNDARY))
        self.assertEqual(recovered["action"], "none")
        doc = doc_of(series("alpha", REGRESSING), BOUNDARY)
        self.assertEqual(self.held(doc, decided={("skill", "alpha"): "keep"})["action"], "none")
        self.assertEqual(self.held(doc, removed={("skill", "alpha")})["action"], "none")

    def test_a_held_issue_is_not_edited(self):
        action = self.held(doc_of(series("alpha", REGRESSING), BOUNDARY))
        self.assertEqual(action["action"], "none")
        self.assertNotIn("body", action)

    def test_another_label_changes_nothing(self):
        doc = doc_of(series("alpha", REGRESSING), JUST_PAST)
        action = planned(doc, [record(7, MARKER, labels=["agent-ready"])])[("skill", "alpha")]
        self.assertEqual(action["action"], "close-issue")

    def test_the_listing_carries_each_issues_labels(self):
        issues = regression_issue.fetch_issues(FakeGh([record(7, MARKER, labels=["on-hold"])]))
        self.assertEqual(issues[0]["labels"], ["on-hold"])

    def test_a_record_without_labels_is_malformed(self):
        broken = record(7, MARKER)
        del broken["labels"]
        with self.assertRaises(retire_skill.RetireError):
            regression_issue.fetch_issues(FakeGh([broken]))


class PolicyKeyTests(unittest.TestCase):
    def test_the_committed_policy_sets_it_in_both_blocks(self):
        policy = regression.load_policy(ROOT / "evals" / "regression-policy.yml")
        self.assertEqual([policy[n]["stale_after_days"] for n in ("skills", "guidance")],
                         [14, 14])

    def test_a_policy_without_the_key_is_bad_input(self):
        blocks = {name: dict(POLICIES[name]) for name in POLICIES}
        del blocks["guidance"]["stale_after_days"]
        with self.assertRaises(regression.RegressionPolicyError) as raised:
            regression.parse_policy(yaml.safe_dump(blocks))
        self.assertIn("stale_after_days", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
