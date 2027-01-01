#!/usr/bin/env python3
"""#1503: a conflicted bot pull request must not hold its slot for good."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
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


# Stand-ins for the commands the two steps run. The slot check answers with two
# stale pull requests, and `gh pr close` records the number it was given.
STUBS = {
    "python3": '''case "$*" in *scripts/pr_slot.py*) echo "stale 7 9" ;; esac''',
    "git": '''case "$*" in
  *"rev-parse HEAD:evals") echo tree ;;
  *"rev-parse HEAD") echo sha ;;
  "diff --cached --name-only") echo evals/scheduled.yml ;;
esac''',
    "gh": '''case "$1 $2" in
  "pr close") echo "$3" >> "$CLOSED" ;;
  "pr create") echo https://example.com/pull/12 ;;
  api\\ *) echo sha ;;
esac''',
}


class StaleCloseTests(unittest.TestCase):
    """#1607: the stale numbers reach the close loop of each workflow."""

    def run_step(self, step: dict, env: dict[str, str], tmp: Path) -> None:
        done = subprocess.run(["bash", "-c", step["run"]], cwd=tmp, env=env,
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_close_loop_closes_every_stale_pull_request(self):
        for name in WORKFLOWS:
            with self.subTest(workflow=name), tempfile.TemporaryDirectory() as folder:
                tmp = Path(folder)
                for command, body in STUBS.items():
                    (tmp / command).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
                    (tmp / command).chmod(0o755)
                doc = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name)
                                     .read_text(encoding="utf-8"))
                steps = [step for job in doc["jobs"].values() for step in job["steps"]]
                [slot] = [s for s in steps if "scripts/pr_slot.py" in s.get("run", "")]
                [close] = [s for s in steps if "app_gh pr close" in s.get("run", "")]
                env = {
                    "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                    "CLOSED": str(tmp / "closed"),
                    "GITHUB_OUTPUT": str(tmp / "output"),
                    "RUNNER_TEMP": str(tmp),
                    "APP_TOKEN": "token",
                    "REPO": REPO,
                    "BASE": "main",
                    "RUN_ID": "1",
                    "PLANNED_TREE": "tree",
                    "PROMOTED": "1", "CONTEXTUALIZED": "0", "REPINNED": "0",
                    "PROMOTED_FIXTURES": "evals/a/fixture.yaml",
                    "CONTEXTUALIZED_FIXTURES": "", "REPINNED_FIXTURES": "",
                }
                self.run_step(slot, env, tmp)
                if slot is not close:
                    # Pass on only what the close step reads from the slot step.
                    outputs = dict(line.split("=", 1) for line in
                                   (tmp / "output").read_text(encoding="utf-8").splitlines())
                    prefix = f"${{{{ steps.{slot['id']}.outputs."
                    for key, value in close["env"].items():
                        if str(value).startswith(prefix):
                            output = str(value)[len(prefix):].removesuffix("}}").strip()
                            env[key] = outputs.get(output, "")
                    self.run_step(close, env, tmp)
                self.assertTrue((tmp / "closed").is_file(), "no pull request was closed")
                self.assertEqual((tmp / "closed").read_text(encoding="utf-8").split(),
                                 ["7", "9"])


if __name__ == "__main__":
    unittest.main()
