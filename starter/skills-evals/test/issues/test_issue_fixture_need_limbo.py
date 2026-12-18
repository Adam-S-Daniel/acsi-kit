"""A fixture-need issue must not wait forever on a subject no plan can judge.

The weekly plan judges a subject only when it measured its headroom, so a
subject whose fixtures are paused, unscheduled or unscored, or that the plan no
longer has, kept an open `needs-*` issue with no label and no actor
(skills-evals#679, #680, #681, #696, #848 on 2026-12-11). `plan()` now closes
it once the plan measured some other subject of its kind (so a partial plan
never closes and refiles the queue), never an `on-hold` one.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "test"))

import prereqs  # noqa: E402
import work_item_issues  # noqa: E402

SKILL = "<!-- skills-evals:needs-fixtures:paused-skill -->\n"
SECTION = "<!-- skills-evals:needs-harder-fixtures:guidance/paused-section -->\n"
JUDGED = {"skills": ["measured-skill"], "guidance": ["measured-section"]}


def issue(body: str, labels: list | None = None, number: int = 7) -> dict:
    found = {"number": number, "state": "open", "body": body}
    if labels is not None:
        found["labels"] = labels
    return found


def items(**extra) -> dict:
    return {"routine_down": False, "work": [], **extra}


def acted(items_: dict, found: dict) -> dict:
    # Drop the kind-label catch-up (`add-label`), which is not under test.
    [action] = [a for a in work_item_issues.plan(items_, [found], None)
                if a["action"] != "add-label"]
    return action


class LimboTests(unittest.TestCase):
    def test_a_seen_but_unmeasured_skill_closes(self):
        action = acted(items(subjects=JUDGED,
                             seen={"skills": ["measured-skill", "paused-skill"], "guidance": []}),
                       issue(SKILL, ["needs-fixtures"]))
        self.assertEqual(action["action"], "close-issue")
        self.assertIn("could not measure its headroom", action["reason"])
        self.assertIn("files the request again", action["comment"])

    def test_a_skill_the_plan_no_longer_has_closes(self):
        action = acted(items(subjects=JUDGED, seen={"skills": ["measured-skill"], "guidance": []}),
                       issue(SKILL))
        self.assertEqual(action["action"], "close-issue")
        self.assertIn("no longer has this subject", action["reason"])
        self.assertIn("files the request again", action["comment"])

    def test_a_guidance_section_closes_both_ways(self):
        for seen, text in (({"skills": [], "guidance": ["measured-section", "paused-section"]},
                            "could not measure"),
                           ({"skills": [], "guidance": ["measured-section"]}, "no longer has")):
            with self.subTest(text=text):
                action = acted(items(subjects=JUDGED, seen=seen), issue(SECTION))
                self.assertEqual(action["action"], "close-issue")
                self.assertIn(text, action["reason"])

    def test_no_judged_subject_of_its_kind_keeps_the_issue(self):
        # A plan that lacked its results measures nothing: never close on it.
        seen = {"skills": ["paused-skill"], "guidance": ["paused-section"]}
        for subjects, body in (({"skills": [], "guidance": ["measured-section"]}, SKILL),
                               ({"skills": ["measured-skill"], "guidance": []}, SECTION),
                               ({"skills": [], "guidance": []}, SKILL)):
            with self.subTest(body=body, subjects=subjects):
                action = acted(items(subjects=subjects, seen=seen), issue(body))
                self.assertEqual(action["action"], "none")
                self.assertIn("measured no subject of this kind", action["reason"])

    def test_an_items_file_without_seen_keeps_the_issue(self):
        action = acted(items(subjects=JUDGED), issue(SKILL))
        self.assertEqual(action["action"], "none")
        self.assertEqual(action["reason"], "the plan did not judge this subject")

    def test_a_withheld_working_or_held_issue_is_not_closed(self):
        seen = {"skills": ["paused-skill"], "guidance": []}
        base = items(subjects=JUDGED, seen=seen)
        withheld = [{"kind": "needs-fixtures", "skill": "paused-skill", "section": ""}]
        self.assertEqual(acted({**base, "withheld": withheld}, issue(SKILL))["action"], "none")
        self.assertEqual(acted(base, issue(SKILL, ["agent-working"]))["action"], "none")
        held = acted(base, issue(SKILL, ["agent-ready", "on-hold"]))
        self.assertEqual((held["action"], held["reason"]), ("none", "on hold"))

    def test_an_on_hold_issue_is_never_closed_for_any_kind(self):
        outage = "<!-- skills-evals:routine-outage:2026-12-01T00:00:00Z -->\n"
        trigger = "<!-- skills-evals:needs-trigger-set:paused-skill -->\n"
        for body in (outage, trigger, SKILL):
            with self.subTest(body=body):
                action = acted(items(subjects={"triggers": ["paused-skill"]}),
                               issue(body, ["on-hold"]))
                self.assertEqual(action["action"], "none")

    def test_the_trigger_set_kind_is_unchanged(self):
        trigger = "<!-- skills-evals:needs-trigger-set:paused-skill -->\n"
        seen = {"skills": ["paused-skill"], "guidance": []}
        action = acted(items(subjects={"skills": ["measured-skill"], "triggers": ["other"]},
                             seen=seen), issue(trigger))
        self.assertEqual(action["action"], "none")

    def test_a_malformed_seen_is_bad_input(self):
        for bad in ("x", {"skills": "x"}, {"guidance": [1]}, []):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    work_item_issues.plan(items(seen=bad), [], None)


class SweepExtractTests(unittest.TestCase):
    def test_the_workflow_jq_sends_seen_and_only_measured_subjects(self):
        import yaml
        prereqs.require_executable("jq")
        doc = yaml.safe_load((ROOT / ".github/workflows/routine-eval-weekly.yml")
                             .read_text(encoding="utf-8"))
        step = next(s for s in doc["jobs"]["plan"]["steps"]
                    if s.get("name") == "Extract the issue-routed work items")
        program = step["run"].split("jq '", 1)[1].split("' \\", 1)[0]
        plan = {"routine_down": False,
                "skills": {"measured-skill": {"headroom": 0.1}, "paused-skill": {"headroom": None}},
                "guidance": {"measured-section": {"headroom": 0.2},
                             "paused-section": {"headroom": None}},
                "work": []}
        out = json.loads(subprocess.run(["jq", program], input=json.dumps(plan), text=True,
                                        capture_output=True, check=True).stdout)
        self.assertEqual(out["subjects"]["skills"], ["measured-skill"])
        self.assertEqual(out["subjects"]["guidance"], ["measured-section"])
        self.assertEqual(out["seen"], {"skills": ["measured-skill", "paused-skill"],
                                       "guidance": ["measured-section", "paused-section"]})
        del plan["skills"], plan["guidance"]
        out = json.loads(subprocess.run(["jq", program], input=json.dumps(plan), text=True,
                                        capture_output=True, check=True).stdout)
        self.assertEqual(out["seen"], {"skills": [], "guidance": []})


if __name__ == "__main__":
    unittest.main()
