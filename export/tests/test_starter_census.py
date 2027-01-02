"""The shipped evals and the shipped skills agree: the real coverage census finds no problem.

skill-coverage.yml refuses a census with an orphaned eval (one whose skill is
in no registry), and then explorer-data.yml has nothing to build from.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

STARTER = Path(__file__).resolve().parents[2] / "starter"


class StarterCensus(unittest.TestCase):

    def test_no_eval_lacks_its_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "census.json")
            with out.open("w", encoding="utf-8") as stream:
                done = subprocess.run(
                    [sys.executable, "scripts/eval_coverage.py", "--json",
                     "--registry", f"acsi-agentskills={STARTER / 'agent-skills'}",
                     "--registry", f"acsi-agentskills-private={STARTER / 'agent-skills-private'}"],
                    cwd=STARTER / "skills-evals", stdout=stream, stderr=subprocess.PIPE, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            census = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(census["problems"], [])
        self.assertGreater(census["totals"]["covered"], 0)


if __name__ == "__main__":
    unittest.main()
