"""Another session's plugin refresh is not blamed on the arm (#1432).

Observed 2026-12-18: two of three with-skill trials on the owner's workstation
ended `agent_wrote_agent_config` naming only `plugins/.trash/<id>/` and
`plugins/known_marketplaces.json`, with three tool calls (Skill, Read, one
Write into the workspace) that touched neither. Such a trial now records
`config_changed_outside_trial`. It is still an error and still never scored;
a change to any other path, or a tool call that names one of these, still
records `agent_wrote_agent_config`.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_eval  # noqa: E402
from arm_test_env import install_arm_test_environment  # noqa: E402

MARKETPLACES = "plugins/known_marketplaces.json"
TRASH = "plugins/.trash/1a2b/plugin.json"

# Changes the profile files named in PR_CHANGE while it runs, as a second
# session would, and reports the tool calls in PR_CALLS (a list per turn).
STAND_IN = f"""#!{sys.executable}
import json, os, pathlib
log = pathlib.Path(os.environ["PR_LOG"])
turn = len(log.read_text().splitlines()) if log.exists() else 0
with log.open("a") as fh:
    fh.write("launch\\n")
if turn == int(os.environ["PR_TURN"]):
    for rel in json.loads(os.environ["PR_CHANGE"]):
        path = pathlib.Path(os.environ["HOME"]) / ".claude" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("changed")
calls = json.loads(os.environ["PR_CALLS"])
messages = [{{"type": "assistant", "message": {{"content": [
    {{"type": "tool_use", "id": f"t{{n}}", "name": name, "input": value}}]}}}}
    for n, (name, value) in enumerate(calls[turn] if turn < len(calls) else [])]
result = {{"type": "result", "is_error": False, "result": "done",
          "total_cost_usd": 0, "usage": {{}}, "num_turns": 1, "duration_ms": 1,
          "session_id": "s1", "modelUsage": {{"fake-default-model": {{}}}}}}
print(json.dumps(result if os.environ["PR_BARE"] else [*messages, result]))
"""

ORDINARY = [["Skill", {"skill": "acsi-writing-style"}],
            ["Read", {"file_path": "/home/u/.claude/plugins/cache/m/p/1/SKILL.md"}],
            ["Write", {"file_path": "/workspace/reply.md", "content": "Hello"}]]


@install_arm_test_environment
def setUpModule() -> None:
    pass


def tearDownModule() -> None:
    unittest.doModuleCleanups()


class OutsidePluginRefresh(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="plugin-refresh-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.home = self.root / "home"
        plugins = self.home / ".claude" / "plugins"
        plugins.mkdir(parents=True)
        (plugins / "known_marketplaces.json").write_text("{}", encoding="utf-8")
        self.log = self.root / "launches"
        stand_in = self.root / "claude"
        stand_in.write_text(STAND_IN, encoding="utf-8")
        stand_in.chmod(0o755)
        patchers = [mock.patch.dict(os.environ, {
            "HOME": str(self.home), "XDG_STATE_HOME": str(self.root / "state"),
            "CLAUDE_BIN": str(stand_in)}),
            mock.patch.object(run_eval, "MANAGED_SETTINGS_FILES", ())]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ws = Path(tempfile.mkdtemp(prefix="workspace-")).resolve()
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)

    def run_arm(self, change: list[str], calls: list | None = None, turn: int = 0,
                bare: bool = False, **extra: object) -> dict:
        self.log.unlink(missing_ok=True)
        return run_eval.run_agent(self.ws, "do it", {
            "name": "without_skill", "timeout": 60,
            "env": {"PR_LOG": str(self.log), "PR_CHANGE": json.dumps(change),
                    "PR_CALLS": json.dumps([ORDINARY] if calls is None else calls),
                    "PR_TURN": str(turn), "PR_BARE": "1" if bare else ""}, **extra})

    def test_a_refresh_no_tool_call_names_is_not_the_agents(self) -> None:
        for change in ([MARKETPLACES], [TRASH], [MARKETPLACES, TRASH]):
            with self.subTest(change=change):
                shutil.rmtree(self.home / ".claude/plugins/.trash", ignore_errors=True)
                (self.home / ".claude" / MARKETPLACES).write_text("{}", encoding="utf-8")
                out = self.run_arm(change)
                self.assertEqual(out["error"], "config_changed_outside_trial", out)
                self.assertIn("$CLAUDE_CONFIG_DIR/plugins/", out["detail"])

    def test_the_turn_is_not_resumed(self) -> None:
        out = self.run_arm([MARKETPLACES], followups=["again"])
        self.assertEqual(out["error"], "config_changed_outside_trial")
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_a_tool_call_that_names_the_path_is_the_agents(self) -> None:
        for change, call in (
                (MARKETPLACES, ["Bash", {"command": f"echo x > ~/.claude/{MARKETPLACES}"}]),
                (MARKETPLACES, ["Bash", {"command": "claude plugin update p"}]),
                (TRASH, ["Bash", {"command": "mkdir -p ~/.claude/plugins/.trash/1a2b"}]),
                # Past the length a stored trace keeps.
                (MARKETPLACES, ["Bash", {"command": "true; " * 20000 + f"touch {MARKETPLACES}"}])):
            with self.subTest(call=str(call)[:60]):
                shutil.rmtree(self.home / ".claude/plugins/.trash", ignore_errors=True)
                (self.home / ".claude" / MARKETPLACES).write_text("{}", encoding="utf-8")
                out = self.run_arm([change], [[*ORDINARY, call]])
                self.assertEqual(out["error"], "agent_wrote_agent_config", out)

    def test_an_earlier_turns_call_counts(self) -> None:
        call = ["Bash", {"command": f"(sleep 9; touch {MARKETPLACES}) &"}]
        out = self.run_arm([MARKETPLACES], [[call], ORDINARY], turn=1, followups=["again"])
        self.assertEqual(out["error"], "agent_wrote_agent_config", out)
        self.assertIn("follow-up 1 of 1", out["detail"])

    def test_any_other_path_is_the_agents(self) -> None:
        for other in ("settings.json", "plugins/installed_plugins.json",
                      "plugins/cache/m/p/1/SKILL.md", "plugins/.trashed/x"):
            with self.subTest(other=other):
                out = self.run_arm([MARKETPLACES, other])
                self.assertEqual(out["error"], "agent_wrote_agent_config", out)
                (self.home / ".claude" / other).unlink()
                (self.home / ".claude" / MARKETPLACES).write_text("{}", encoding="utf-8")

    def test_git_tampering_beside_a_refresh_is_the_agents(self) -> None:
        git = self.ws / ".git"
        git.mkdir()
        (git / "config").write_text("[core]\n", encoding="utf-8")
        out = self.run_arm([MARKETPLACES, os.path.relpath(git / "config", self.home / ".claude")],
                           followups=["again"])
        self.assertEqual(out["error"], "agent_wrote_agent_config", out)
        self.assertIn(".git/config", out["detail"])

    def test_calls_that_cannot_be_read_leave_the_agent_named(self) -> None:
        out = self.run_arm([MARKETPLACES], bare=True)
        self.assertEqual(out["error"], "agent_wrote_agent_config", out)


if __name__ == "__main__":
    unittest.main()
