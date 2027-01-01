"""test/scope.py: a pull request of hand-written words runs only their tests (#1621)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "test")]

import scope  # noqa: E402


class CommittedTreeTests(unittest.TestCase):
    def test_every_words_file_is_narrowed(self):
        """Full here means a new file names the words file: if it reads it, add its tests."""
        for path, (tests, _others) in scope.WORDS.items():
            with self.subTest(path):
                if not (ROOT / path).is_file():
                    continue  # a words file this copy does not ship
                self.assertEqual(scope.targets([path]), sorted({*scope.ALWAYS, *tests}))

    def test_every_target_exists(self):
        for target in {*scope.ALWAYS, *(t for tests, _ in scope.WORDS.values() for t in tests)}:
            self.assertTrue((ROOT / target).is_file(), target)

    def test_anything_else_runs_the_whole_suite(self):
        for changed in ([], ["harness/budget.py"], ["explorer/tour.yml", "scripts/explorer_tour.py"],
                        ["README.md"], ["docs/rules.md"], ["docs/rules.json"], ["docs/how-it-works.md"],
                        ["docs/routine/modes/draft.md"], ["docs/no-such-doc.md"], ["explorer/src/views/front.js"]):
            with self.subTest(changed):
                self.assertIsNone(scope.targets(changed))


class SmallTreeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.write("docs/note.md", "words")
        self.write("explorer/tour.yml", "words: {}")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", name)

    def test_a_doc_no_code_names_needs_only_the_checks_of_every_file(self):
        self.assertEqual(scope.targets(["docs/note.md"], self.root), sorted(scope.ALWAYS))

    def test_a_new_reader_widens_the_scope(self):
        for changed in ("docs/note.md", "explorer/tour.yml"):
            with self.subTest(changed):
                self.assertIsNotNone(scope.targets([changed], self.root))
                self.write("scripts/new_reader.py", f"open({Path(changed).name!r})")
                self.assertIsNone(scope.targets([changed], self.root))
                self.git("rm", "-qf", "scripts/new_reader.py")

    def test_a_tree_git_cannot_read_runs_the_whole_suite(self):
        with tempfile.TemporaryDirectory() as bare:
            (Path(bare) / "docs").mkdir()
            (Path(bare) / "docs" / "note.md").write_text("words", encoding="utf-8")
            self.assertIsNone(scope.targets(["docs/note.md"], Path(bare)))


class SalientStepTests(unittest.TestCase):
    """ci.yml's own script, on a merge that changes one file."""

    def setUp(self) -> None:
        doc = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
        self.steps = doc["jobs"]["suite"]["steps"]
        self.step = next(s for s in self.steps if s.get("id") == "salient")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.output = Path(tmp.name) / "output"
        (self.repo / "test").mkdir(parents=True)
        (self.repo / "test" / "scope.py").write_bytes((ROOT / "test" / "scope.py").read_bytes())
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def outputs(self, changed: str, shard: str, scope_text: str | None = None) -> dict[str, str]:
        self.git("switch", "-q", "-C", "change", "main")
        path = self.repo / changed
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("words", encoding="utf-8")
        if scope_text is not None:
            (self.repo / "test" / "scope.py").write_text(scope_text, encoding="utf-8")
        self.git("add", changed)
        self.git("commit", "-q", "-m", "change")
        self.output.write_text("", encoding="utf-8")
        env = {**os.environ, "EVENT_NAME": "pull_request", "SHARD": shard, "GITHUB_OUTPUT": str(self.output),
               "SALIENT_PATHS": self.step["env"]["SALIENT_PATHS"]}
        subprocess.run(["bash", "-c", self.step["run"]], cwd=self.repo, env=env, check=True, capture_output=True)
        return dict(line.split("=", 1) for line in self.output.read_text(encoding="utf-8").splitlines())

    def test_words_run_on_shard_one_alone(self):
        first = self.outputs("explorer/tour.yml", "1")
        self.assertEqual(first["run"], "words")
        self.assertIn("test/issues/test_issue_explorer_tour.py", first["tests"].split())
        self.assertEqual(self.outputs("explorer/tour.yml", "2")["run"], "false")

    def test_code_still_runs_every_shard(self):
        for shard in ("1", "2"):
            self.assertEqual(self.outputs("harness/x.py", shard)["run"], "true")

    def test_a_broken_scope_script_runs_every_shard(self):
        self.assertEqual(self.outputs("explorer/tour.yml", "1", "raise SystemExit(1)")["run"], "true")

    def test_the_words_step_runs_the_named_tests(self):
        step = next(s for s in self.steps if s.get("if") == "steps.salient.outputs.run == 'words'")
        self.assertEqual(step["env"], {"TESTS": "${{ steps.salient.outputs.tests }}"})
        needed = {s["name"] for s in self.steps if s.get("if") == "steps.salient.outputs.run != 'false'"}
        self.assertEqual(needed, {"Install dependencies"})


if __name__ == "__main__":
    unittest.main()
