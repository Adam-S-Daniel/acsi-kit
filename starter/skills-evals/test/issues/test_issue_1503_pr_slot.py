#!/usr/bin/env python3
"""#1503: a conflicted bot pull request must not hold its slot for good."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import pr_slot  # noqa: E402

REPO = "example/skills-evals"
WORKFLOWS = {"routine-fixture-supply.yml": "fixture-promotion/",
             "eval-scope.yml": "eval-scope/"}


def pull(number: int, state: str | None, *, login: str = pr_slot.ROSTER_LOGIN,
         head_repo: str = REPO, ref: str = "fixture-promotion/1") -> dict:
    return {"number": number, "mergeable_state": state, "user": {"login": login},
            "head": {"ref": ref, "repo": {"full_name": head_repo}}}


class SlotTests(unittest.TestCase):
    def slot(self, *pulls: dict, states: dict | None = None) -> str:
        self.sleeps: list[float] = []
        by_number = {p["number"]: p for p in pulls}
        later = {n: list(s) for n, s in (states or {}).items()}

        def fetch(path: str) -> object:
            if "?" in path:
                return list(pulls)
            number = int(path.rsplit("/", 1)[1])
            found = dict(by_number[number])
            if later.get(number):
                found["mergeable_state"] = later[number].pop(0)
            return found

        return pr_slot.slot(REPO, "main", "fixture-promotion/", fetch, self.sleeps.append)

    def test_no_open_pull_request_is_free(self):
        self.assertEqual(self.slot(pull(1, "dirty", ref="other/1")), "free")

    def test_a_dirty_one_is_stale(self):
        self.assertEqual(self.slot(pull(7, "dirty")), "stale 7")

    def test_a_clean_or_blocked_one_holds_the_slot(self):
        for state in ("clean", "blocked", "behind", "unstable"):
            with self.subTest(state=state):
                self.assertEqual(self.slot(pull(7, state)), "hold")

    def test_unknown_is_read_again_and_then_holds_the_slot(self):
        for state in ("unknown", None):
            with self.subTest(state=state):
                self.assertEqual(self.slot(pull(7, state)), "hold")
                self.assertEqual(len(self.sleeps), pr_slot.UNKNOWN_TRIES - 1)

    def test_unknown_that_resolves_to_dirty_is_stale(self):
        self.assertEqual(self.slot(pull(7, "unknown"), states={7: ["unknown", "dirty"]}),
                         "stale 7")

    def test_anyone_elses_or_a_forks_dirty_pull_request_holds_the_slot(self):
        self.assertEqual(self.slot(pull(7, "dirty", login="someone")), "hold")
        self.assertEqual(self.slot(pull(7, "dirty", head_repo="someone/fork")), "hold")

    def test_one_live_pull_request_keeps_the_slot_beside_a_stale_one(self):
        self.assertEqual(self.slot(pull(7, "dirty"), pull(8, "clean")), "hold")


class WorkflowTests(unittest.TestCase):
    def test_both_workflows_ask_and_close_only_with_the_app_token(self):
        for name, prefix in WORKFLOWS.items():
            with self.subTest(workflow=name):
                doc = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name)
                                     .read_text(encoding="utf-8"))
                runs = "\n".join(step.get("run", "") for job in doc["jobs"].values()
                                 for step in job["steps"])
                self.assertIn(f"--prefix {prefix}", runs)
                self.assertIn('app_gh pr close "$number"', runs)
                self.assertEqual(runs.count("gh pr close"), runs.count("app_gh pr close"))

    def test_the_slot_check_never_holds_the_app_token(self):
        for name in WORKFLOWS:
            doc = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name)
                                 .read_text(encoding="utf-8"))
            steps = [step for job in doc["jobs"].values() for step in job["steps"]
                     if "scripts/pr_slot.py" in step.get("run", "")]
            self.assertEqual(len(steps), 1, name)
            with self.subTest(workflow=name):
                if "APP_TOKEN" in steps[0].get("env", {}):
                    calls = [line for line in steps[0]["run"].splitlines()
                             if "scripts/pr_slot.py" in line]
                    for call in calls:
                        self.assertIn("env -u APP_TOKEN python3 scripts/pr_slot.py", call)


if __name__ == "__main__":
    unittest.main()
