"""A Python script an arm runs from a plugin under its profile must not void it (#1323).

Observed 2026-12-09: a local `evals/scheduled-task-setup` exhibit lost its
`with_skill` arm to `agent_wrote_agent_config`. The arm ran a `skill-creator`
script cached under `$CLAUDE_CONFIG_DIR/plugins/cache/...`, Python wrote
`__pycache__/*.pyc` beside it, and the config snapshot counted that as the
agent editing its own configuration.

The fix forces `PYTHONDONTWRITEBYTECODE=1` on every CLI child
(`guidance.CLI_FORCED_ENV`), which the CLI's Bash tool passes on to the
scripts it runs. The snapshot stays strict: a real edit under `plugins/` still
fails the trial, and so does bytecode written without the variable, which is
what shows the test can fail.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))

import guidance  # noqa: E402
import run_eval  # noqa: E402

PLUGIN = Path("plugins/cache/claude-plugins-official/skill-creator/0123abcd/scripts")


class PluginScriptBytecode(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.workspace = base / "ws"
        self.workspace.mkdir()
        self.config = base / "profile"
        self.scripts = self.config / PLUGIN
        self.scripts.mkdir(parents=True)
        (self.scripts / "helper.py").write_text("VALUE = 1\n")
        # Run through its shebang, as an agent runs a plugin's script.
        script = self.scripts / "run.py"
        script.write_text(f"#!{sys.executable}\nimport helper\nprint(helper.VALUE)\n")
        script.chmod(0o755)

    def snapshot(self, shared: bool) -> dict:
        return run_eval._agent_config_snapshot(self.workspace, self.config,
                                               shared=shared)

    def written(self, before: dict, shared: bool) -> str | None:
        return run_eval._agent_config_written(self.workspace, before,
                                              self.config, shared=shared)

    def run_script(self, env: dict) -> None:
        # The way an arm's Bash tool runs it: a script that imports a sibling
        # module, so Python would cache `helper` in `__pycache__/`.
        subprocess.run([str(self.scripts / "run.py")],
                       env=env, cwd=self.workspace, check=True,
                       capture_output=True, timeout=60)

    def arm_env(self) -> dict:
        env = guidance.cli_child_env(run_eval.agent_env(
            self.workspace, None, source={"PATH": os.environ.get("PATH", "")}))
        env.pop("PYTHONPYCACHEPREFIX", None)
        return env

    def test_forced_env_turns_bytecode_off(self):
        self.assertEqual(guidance.CLI_FORCED_ENV.get("PYTHONDONTWRITEBYTECODE"), "1")
        env = guidance.cli_child_env({"PYTHONDONTWRITEBYTECODE": ""})
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")

    def test_arm_env_script_leaves_the_profile_unchanged(self):
        for shared in (False, True):
            with self.subTest(shared=shared):
                before = self.snapshot(shared)
                self.run_script(self.arm_env())
                self.assertFalse((self.scripts / "__pycache__").exists())
                self.assertIsNone(self.written(before, shared))

    def test_bytecode_written_without_the_variable_still_fails(self):
        # The control: the snapshot is not loosened, so the same script run
        # without the variable trips the check. If this ever passes, the test
        # above proves nothing.
        env = {"PATH": os.environ.get("PATH", "")}
        for shared in (False, True):
            with self.subTest(shared=shared):
                before = self.snapshot(shared)
                self.run_script(env)
                self.assertTrue((self.scripts / "__pycache__").is_dir())
                changed = self.written(before, shared)
                self.assertIsNotNone(changed)
                self.assertIn("__pycache__", changed)
                for pyc in (self.scripts / "__pycache__").iterdir():
                    pyc.unlink()
                (self.scripts / "__pycache__").rmdir()

    def test_a_real_plugin_edit_still_fails(self):
        for shared in (False, True):
            with self.subTest(shared=shared):
                before = self.snapshot(shared)
                hooks = self.config / PLUGIN.parent / "hooks"
                hooks.mkdir(exist_ok=True)
                (hooks / "hooks.json").write_text(f'{{"shared": {str(shared).lower()}}}')
                self.assertIn("hooks.json", self.written(before, shared) or "")


if __name__ == "__main__":
    unittest.main()
