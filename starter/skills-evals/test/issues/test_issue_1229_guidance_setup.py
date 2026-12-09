#!/usr/bin/env python3
"""An isolation guidance arm runs the fixture's `setup:` before the agent (#1229).

`_run_guidance_arm` built its workspace by hand and never called `run_setup`,
so a guidance fixture whose state comes from `setup:` (a stand-in origin, a
hook, a branch) was scored against a workspace that was never built. These
tests run the arm with the agent stubbed: no network, no sleeps, no real
`claude`.

Discovered and run by test/run_tests.py; also runnable on its own with
`python3 test/issues/test_issue_1229_guidance_setup.py`.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))

import run_eval  # noqa: E402

SETUP_SH = """#!/usr/bin/env bash
# Builds state a checked-in seed cannot hold, then deletes its own machinery.
set -e
mkdir -p .remote
echo built > .remote/marker.txt
rm -- "$0"
"""


class GuidanceArmSetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.seed = self.tmp / "seed"
        self.seed.mkdir()
        self.args = types.SimpleNamespace(
            results_dir=self.tmp / "results", model="fake-model-a",
            timeout=30, no_judge=True, harness_version=None)
        self.ctx = {"delivery": "user", "decoys": {}, "token": "TOK",
                    "guidance_dir": self.tmp, "row": {}, "section": "s",
                    "key": "guidance/s"}
        self.arm = {"name": "treatment", "mode": "section", "objective_checks": []}
        self.seen = {}

    def _fixture(self, setup_body: str) -> dict:
        (self.seed / "setup.sh").write_text(setup_body, encoding="utf-8")
        return {"prompt": "do it", "setup": "bash $WORKSPACE/setup.sh"}

    def _run(self, fixture: dict):
        info = {"bytes": 1, "verdict": "installed", "installed": True,
                "returncode": 0, "dest": "x"}
        guard = {"ok": True, "expected": True, "observed": True, "detail": "d"}

        def agent(workspace, *_a, **_k):
            ws = Path(workspace)
            self.seen["marker"] = (ws / ".remote" / "marker.txt").is_file()
            self.seen["setup_sh"] = (ws / "setup.sh").exists()
            return {"transcript": "t", "usage": {}, "cost_usd": 0.0,
                    "num_turns": 1, "duration_ms": 1,
                    "raw": {"modelUsage": {"fake-model-a": {}}}}

        agent_mock = mock.Mock(side_effect=agent)
        receipt = {"proof": "transcript", "ok": True, "reason": None,
                   "detail": None, "files": []}
        with mock.patch.object(run_eval.guidance, "assemble", return_value="p"), \
             mock.patch.object(run_eval.guidance, "deliver", return_value=info), \
             mock.patch.object(run_eval.guidance, "agent_env", return_value={}), \
             mock.patch.object(run_eval.guidance, "run_guard", return_value=guard), \
             mock.patch.object(run_eval, "run_agent", agent_mock), \
             mock.patch.object(run_eval.guidance, "receipt_verdict", return_value=receipt):
            result = run_eval._run_guidance_arm(
                self.arm, fixture, self.seed, self.ctx, self.args, "T")
        return result, agent_mock

    def test_setup_has_run_before_the_agent_and_its_machinery_is_gone(self):
        result, agent_mock = self._run(self._fixture(SETUP_SH))
        self.assertIsNone(result["error"], result)
        agent_mock.assert_called_once()
        self.assertTrue(self.seen["marker"], "setup did not run before the agent")
        self.assertFalse(self.seen["setup_sh"], "setup.sh survived into the workspace")

    def test_a_failing_setup_is_the_arms_setup_failed_error(self):
        result, agent_mock = self._run(
            self._fixture("#!/usr/bin/env bash\necho nope >&2\nexit 3\n"))
        self.assertEqual(result["error"]["type"], "setup_failed")
        self.assertIn("nope", result["error"]["detail"])
        agent_mock.assert_not_called()
        path = (self.args.results_dir / "guidance" / "s" / "T" / "treatment"
                / "summary.json")
        summary = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(summary["error"]["type"], "setup_failed")

    def test_a_fixture_without_setup_is_unchanged(self):
        result, agent_mock = self._run({"prompt": "do it"})
        self.assertIsNone(result["error"], result)
        agent_mock.assert_called_once()
        self.assertFalse(self.seen["marker"])


if __name__ == "__main__":
    unittest.main()
