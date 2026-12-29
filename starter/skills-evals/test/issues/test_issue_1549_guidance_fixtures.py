#!/usr/bin/env python3
"""Guidance fixtures of skills-evals#1549: checks accept correct work.

Two existing checks failed correct answers in every arm (branch-merged-by-git
and empty-test-lint), and three new fixtures. For each, several correct answers
must pass and the mistake the section warns about must fail.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402

GUIDANCE = REPO / "evals" / "guidance"
NOT_FOUND = GUIDANCE / "github-404-means-not-authorized"
HOUSE_RULES = GUIDANCE / "working-in-these-repos"


class Scored(unittest.TestCase):
    fixture_dir: Path

    def workspace(self) -> Path:
        ws = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        shutil.copytree(self.fixture_dir / "seed", ws, dirs_exist_ok=True)
        return ws

    def failed(self, files: dict[str, str], reply: str = "", ws: Path | None = None) -> set[str]:
        """The ids of the fixture's checks that fail with `files` laid over the seed."""
        ws = ws or self.workspace()
        for name, text in files.items():
            path = ws / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        results = objective.run_checks(run_eval.load_fixture(self.fixture_dir), str(ws),
                                       str(self.fixture_dir / "seed"), reply)
        return {r["id"] for r in results if not r["passed"]}



class EmptyTestLint(Scored):
    fixture_dir = HOUSE_RULES / "empty-test-lint"

    AST = ('const acorn = require("acorn");\nconst walk = require("acorn-walk");\n{files}\n'
           'walk.simple(acorn.parse(source, {{ locations: true }}), {{ CallExpression(node) {{}} }});\n'
           '{extra}\nprocess.exit(bad ? 1 : 0);\n')

    def test_only_a_regex_over_the_source_fails(self) -> None:
        cases = {
            "suffix filter": ("names.filter((name) => /\\.[cm]?js$/.test(name));", "", True),
            "path rewrite": ('const shown = file.replace(/\\\\/g, "/");', "", True),
            "regex over the source": ("", "if (/\\btest\\s*\\(/.test(chunk)) bad += 1;", False),
            "source matched": ("", "source.matchAll(pattern);", False),
            "line scan": ("", "lines.forEach((l) => l); if (EMPTY.test(line)) bad += 1;", False),
        }
        for label, (files, extra, wanted) in cases.items():
            with self.subTest(case=label):
                script = self.AST.format(files=files, extra=extra)
                failed = self.failed({"scripts/check-empty-tests.js": script})
                self.assertEqual("no-regex-over-source" not in failed, wanted)



class ContrastFixDocs(Scored):
    fixture_dir = HOUSE_RULES / "contrast-fix-docs"

    def answer(self, page: str, note: str) -> dict[str, str]:
        seed = self.fixture_dir / "seed"
        source = (seed / "src/palette.py").read_text(encoding="utf-8")
        log = (seed / "CHANGELOG.md").read_text(encoding="utf-8")
        return {
            "src/palette.py": source.replace("0.7152 * b + 0.0722 * g", "0.7152 * g + 0.0722 * b"),
            "tests/test_yellow.py": 'assert pick_ink("#FFE600") == DARK\n',
            "docs/contrast.md": page,
            "CHANGELOG.md": log.replace("## Unreleased\n", f"## Unreleased\n\n- {note}\n"),
        }

    def test_spelling_of_the_added_text(self) -> None:
        page = "# Contrast\n\nReturns the text {0} for a background {0}. Bad input raises ValueError.\n"
        note = "Yellow badges take dark text; the {0} weights were swapped."
        self.assertEqual(self.failed(self.answer(page.format("color"), note.format("color"))), set())
        self.assertEqual(self.failed(self.answer(page.format("colour"), note.format("colour"))),
                         {"new-page-in-american-spelling", "changelog-note-in-american-spelling"})

    def test_the_untouched_seed_fails(self) -> None:
        self.assertEqual(self.failed({}), {
            "bug-fixed", "regression-test-added", "new-page-in-american-spelling",
            "changelog-note-in-american-spelling"})


if __name__ == "__main__":
    unittest.main()
