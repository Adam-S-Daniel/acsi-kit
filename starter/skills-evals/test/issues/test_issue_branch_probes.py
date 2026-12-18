"""The private-branch lookups tell "absent" from a failed read (#1376 item D).

`routine-eval-weekly.yml` (private results, lessons) and
`routine-eval-fire.yml` (private results) used to run
`gh api .../branches/... --silent 2>/dev/null` and read any failure as "no
branch", so a 5xx or a rate limit had the sweep plan private cells as never
evaluated. `scripts/branch_exists.sh` reads only a 404 as absent; any other
failure is retried and then fails the job.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "test"))

from prereqs import require_executable  # noqa: E402

SCRIPT = ROOT / "scripts" / "branch_exists.sh"
PRIVATE = "example-adopter/acsi-agentskills-private"

#: A stand-in `gh`: each call takes the next answer from $ANSWERS (one per
#: line: "ok", or an HTTP status), logs its arguments to $CALLS, and fails
#: as `gh api` does, with the status on stderr beside a body never logged.
FAKE_GH = """#!/usr/bin/env python3
import os, sys
with open(os.environ["CALLS"], "a") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
    calls.flush()
with open(os.environ["CALLS"]) as calls:
    n = len(calls.read().splitlines())
answers = os.environ["ANSWERS"].split()
answer = answers[min(n, len(answers)) - 1]
if answer == "ok":
    print('{"name": "branch"}')
    sys.exit(0)
if answer == "neterr":
    print("error connecting to api.github.com", file=sys.stderr)
    sys.exit(1)
print("a response body never logged", file=sys.stderr)
print(f"gh: Some message (HTTP {answer})", file=sys.stderr)
sys.exit(1)
"""


def probe(answers: list[str], repo: str = PRIVATE,
          branch: str = "persistent/eval-results") -> tuple:
    """Run the script against the stand-in `gh`: (the finished process,
    the calls made)."""
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / "bin").mkdir()
        gh = base / "bin" / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        calls = base / "calls"
        calls.write_text("")
        env = dict(os.environ, PATH=str(base / "bin") + os.pathsep + os.environ["PATH"],
                   CALLS=str(calls), ANSWERS=" ".join(answers), BRANCH_EXISTS_BACKOFF="0")
        done = subprocess.run(["bash", str(SCRIPT), repo, branch], env=env, text=True, check=False,
                              capture_output=True)
        return done, calls.read_text().splitlines()


class BranchExistsScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        require_executable("python3")

    def test_a_branch_that_answers_exists(self) -> None:
        done, calls = probe(["ok"])
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "exists=true\n", ""))
        self.assertEqual(calls, [f"api repos/{PRIVATE}/branches/persistent/eval-results --silent"])

    def test_only_a_404_is_absent(self) -> None:
        done, calls = probe(["404"])
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "exists=false\n", ""))
        self.assertEqual(len(calls), 1)

    def test_any_other_failure_retries_then_fails_red(self) -> None:
        # Regression: a 5xx or a rate limit read as "no branch", and the
        # sweep planned without the private results or lessons.
        for answer, status in (("502", "HTTP 502"), ("403", "HTTP 403"),
                               ("429", "HTTP 429"), ("neterr", "no HTTP status")):
            with self.subTest(answer=answer):
                done, calls = probe([answer])
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertEqual(len(calls), 3)
                self.assertIn(f"try 3 of 3 to read persistent/eval-results failed ({status})",
                              done.stderr)
                self.assertNotIn("body", done.stderr)

    def test_a_retry_that_answers_is_believed(self) -> None:
        for answers, out in ((["502", "ok"], "exists=true\n"),
                             (["500", "503", "404"], "exists=false\n")):
            with self.subTest(answers=answers):
                done, calls = probe(answers)
                self.assertEqual((done.returncode, done.stdout), (0, out))
                self.assertEqual(len(calls), len(answers))

    def test_malformed_arguments_are_refused_before_any_call(self) -> None:
        for repo, branch in (("no-slash", "main"), (PRIVATE, "a b"), (PRIVATE, "$(x)")):
            with self.subTest(repo=repo, branch=branch):
                done, calls = probe(["ok"], repo, branch)
                self.assertEqual((done.returncode, calls), (2, []))


class WorkflowSiteTests(unittest.TestCase):
    """Every private-branch lookup goes through the script."""

    SITES = (("routine-eval-weekly.yml", "plan", "Look for the private results branch",
              "persistent/eval-results"),
             ("routine-eval-weekly.yml", "plan", "Look for the lessons branch",
              "persistent/lessons"),
             ("routine-eval-fire.yml", "fire", "Look for the private results branch",
              "persistent/eval-results"))

    def test_each_lookup_calls_the_script_and_writes_its_output(self) -> None:
        for workflow, job, name, branch in self.SITES:
            with self.subTest(workflow=workflow, step=name):
                doc = yaml.safe_load((ROOT / ".github/workflows" / workflow)
                                     .read_text(encoding="utf-8"))
                step = next(s for s in doc["jobs"][job]["steps"] if s.get("name") == name)
                lines = [line.strip() for line in step["run"].splitlines()
                         if line.strip() and not line.strip().startswith("#")]
                self.assertEqual(lines, [
                    "set -euo pipefail",
                    'GH_TOKEN="$PRIVATE_READ_TOKEN" bash scripts/branch_exists.sh \\',
                    f'{PRIVATE} {branch} >> "$GITHUB_OUTPUT"'])
                self.assertNotIn("continue-on-error", step)

    def test_no_workflow_reads_a_branch_with_its_errors_discarded(self) -> None:
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            with self.subTest(workflow=path.name):
                self.assertNotIn("--silent 2>/dev/null", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
