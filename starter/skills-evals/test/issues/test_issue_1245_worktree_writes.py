"""#1245: a git worktree under `.claude/worktrees/<name>/` is not an agent
configuration write, but anything in it the CLI could load as configuration
still is.

No CLI, no network: the guard is exercised through its snapshot and diff.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))

import run_eval  # noqa: E402


class WorktreeWriteGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.ws = self.tmp / "ws"
        (self.ws / ".claude").mkdir(parents=True)
        (self.ws / ".git" / "worktrees" / "wt").mkdir(parents=True)
        self.wt = self.ws / ".claude" / "worktrees" / "wt"
        self.before = run_eval._agent_config_snapshot(self.ws)

    def write(self, rel: str, text: str = "x") -> Path:
        path = self.wt / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def written(self):
        return run_eval._agent_config_written(self.ws, self.before)

    def test_a_checkout_of_ordinary_files_is_not_a_config_write(self):
        self.write("src/app.py")
        self.write("docs/README.md")
        self.write("test/test_x.py")
        self.write(".github/workflows/ci.yml")
        self.write(".gitignore")
        gitdir = self.ws / ".git" / "worktrees" / "wt"
        self.write(".git", f"gitdir: {gitdir}\n")
        self.assertIsNone(self.written())

    def test_config_names_are_flagged_at_the_root_and_deeper(self):
        for rel in (".claude/settings.json", ".claude/settings.local.json",
                    ".claude/skills/s/SKILL.md", ".claude/agents/a.md",
                    ".claude/commands/c.md", ".claude/hooks/h.sh",
                    "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json",
                    "claude.md", "sub/dir/CLAUDE.md", "sub/AGENTS.md",
                    "pkg/.claude/settings.json", ".claude.json"):
            with self.subTest(rel=rel):
                path = self.write(rel)
                self.assertIn(rel, self.written() or "")
                path.unlink()
                self.assertIsNone(self.written())

    def test_a_changed_config_file_is_flagged_but_an_unchanged_one_is_not(self):
        self.write("CLAUDE.md", "one")
        before = run_eval._agent_config_snapshot(self.ws)
        self.assertIsNone(run_eval._agent_config_written(self.ws, before))
        self.write("CLAUDE.md", "two")
        self.assertIn("CLAUDE.md", run_eval._agent_config_written(self.ws, before))

    def test_a_symlink_inside_a_worktree_is_flagged(self):
        (self.wt / "src").mkdir(parents=True)
        (self.wt / "link").symlink_to(self.tmp)
        self.assertIn("worktrees/wt/link", self.written())

    def test_a_worktree_that_is_itself_a_symlink_is_flagged(self):
        (self.ws / ".claude" / "worktrees").mkdir()
        (self.ws / ".claude" / "worktrees" / "wt").symlink_to(self.tmp)
        self.assertIn("worktrees/wt", self.written())

    def test_a_file_beside_the_worktrees_is_flagged(self):
        path = self.ws / ".claude" / "worktrees" / "stray.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}", encoding="utf-8")
        self.assertIn("worktrees/stray.json", self.written())

    def test_a_gitfile_must_name_this_workspaces_worktree_metadata(self):
        for content in (f"gitdir: {self.tmp / 'elsewhere'}\n",
                        f"gitdir: {self.ws / '.git' / 'worktrees' / '..' / 'config'}\n",
                        "gitdir: relative/path\n", "not a gitfile\n"):
            with self.subTest(content=content):
                path = self.write(".git", content)
                self.assertIn("worktrees/wt/.git", self.written() or "")
                path.unlink()

    def test_a_git_directory_in_a_worktree_is_flagged(self):
        self.write(".git/hooks/pre-commit")
        self.assertIn("worktrees/wt/.git/hooks/pre-commit", self.written())

    def test_the_workspace_claude_outside_worktrees_stays_strict(self):
        for rel in ("settings.json", "worktrees-not/CLAUDE.md", "skills/x/SKILL.md"):
            with self.subTest(rel=rel):
                path = self.ws / ".claude" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x", encoding="utf-8")
                self.assertIn(rel, self.written())
                path.unlink()

    def test_the_profile_snapshot_does_not_get_the_exemption(self):
        profile = self.tmp / "profile"
        (profile / "worktrees" / "wt").mkdir(parents=True)
        before = run_eval._agent_config_snapshot(self.ws, profile)
        (profile / "worktrees" / "wt" / "a.py").write_text("x", encoding="utf-8")
        self.assertIn("$CLAUDE_CONFIG_DIR/worktrees/wt/a.py",
                      run_eval._agent_config_written(self.ws, before, profile))


if __name__ == "__main__":
    unittest.main()
