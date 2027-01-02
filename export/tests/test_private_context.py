"""No shipped workflow checks out a repo the kit makes private with the job's own token.

bootstrap/create-repos.sh makes repo-settings and acsi-agentskills-private
private for every adopter, and a workflow's own token reads no other private
repo, so such a checkout fails the job. It needs a token, or an `if` on the
step that asks whether the repo is public (patches/skills-evals/private_context.py).
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

STARTER = Path(__file__).resolve().parents[2] / "starter"
PRIVATE = ("repo-settings", "acsi-agentskills-private")
GATED = {"explorer-data.yml", "routine-fixture-supply.yml", "eval.yml"}


def steps():
    for path in sorted(STARTER.glob("*/.github/workflows/*.y*ml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job, body in (doc.get("jobs") or {}).items():
            for step in body.get("steps") or []:
                yield path, job, step


class PrivateContext(unittest.TestCase):

    def test_a_private_repo_is_checked_out_with_a_token_or_only_when_public(self):
        seen = set()
        for path, job, step in steps():
            options = step.get("with") or {}
            name = str(options.get("repository", "")).split("/")[-1]
            if not step.get("uses", "").startswith("actions/checkout@") or name not in PRIVATE:
                continue
            gate = f"steps.public.outputs.{name.replace('-', '_')} == 'true'"
            with self.subTest(workflow=path.name, job=job, repo=name):
                self.assertTrue(options.get("token") or gate in str(step.get("if", "")))
            if gate in str(step.get("if", "")):
                seen.add(path.name)
        self.assertEqual(seen, GATED)

    def test_the_check_reports_only_the_repos_git_can_read(self):
        scripts = {p.name: s["run"] for p, _, s in steps() if s.get("id") == "public"}
        self.assertEqual(set(scripts), GATED)
        self.assertEqual(len(set(scripts.values())), 1, "the three copies differ")
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp, "git")
            fake.write_text('#!/bin/sh\ncase "$*" in *wsl-automation.git*) exit 0 ;; esac\nexit 128\n')
            fake.chmod(0o755)
            out = Path(tmp, "out")
            done = subprocess.run(["bash", "-e", "-c", scripts["explorer-data.yml"]], check=True,
                                  capture_output=True, text=True,
                                  env={"PATH": f"{tmp}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(out)})
            self.assertEqual(out.read_text(), "wsl_automation=true\n")
            self.assertIn("::notice title=repo-settings::", done.stdout)


if __name__ == "__main__":
    unittest.main()
