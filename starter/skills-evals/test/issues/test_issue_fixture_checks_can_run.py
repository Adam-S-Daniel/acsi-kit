"""Every fixture's checks can actually be scored (found 2026-12-23).

Two faults made a check fail or stop for every agent, whatever it did: a
`command_succeeds` limit above the scorer's maximum (seven workflow-path-audit
checks failed every run as `command_invalid_timeout`), and an option the check's
type does not take (five scheduled guidance fixtures raised at scoring).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import objective  # noqa: E402
from scorers.commands import MAX_TIMEOUT_S  # noqa: E402

#: Types that only read files, so scoring them needs no sandbox and little time.
LEXICAL = {"file_matches", "file_matches_excluding_comments"}


def fixtures() -> dict[str, tuple[Path, dict]]:
    """Every fixture that has checks, by its path under evals/."""
    found: dict[str, tuple[Path, dict]] = {}
    for path in sorted((REPO / "evals").rglob("fixture.yaml")):
        if "node_modules" in path.parts:
            continue
        fixture = run_eval.load_fixture(path.parent)
        if fixture.get("objective_checks"):
            found[path.parent.relative_to(REPO / "evals").as_posix()] = (path.parent, fixture)
    return found


class EveryCheckCanRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixtures = fixtures()
        if not cls.fixtures:
            raise AssertionError("no fixture found")

    def test_no_command_limit_is_above_the_scorers_maximum(self) -> None:
        over = [f"{name}: {check['id']} asks for {check['timeout_s']}s"
                for name, (_, fixture) in self.fixtures.items()
                for check in fixture["objective_checks"]
                if check["type"] == "command_succeeds"
                and check.get("timeout_s", 0) > MAX_TIMEOUT_S]
        self.assertEqual(over, [], f"the scorer refuses a limit above {MAX_TIMEOUT_S}s, "
                                   "so these checks fail every agent")

    def test_the_scorer_accepts_every_file_checks_options(self) -> None:
        for name, (directory, fixture) in self.fixtures.items():
            checks = [c for c in fixture["objective_checks"] if c["type"] in LEXICAL]
            if not checks:
                continue
            with self.subTest(fixture=name), tempfile.TemporaryDirectory() as empty:
                results = objective.run_checks({**fixture, "objective_checks": checks},
                                               empty, str(directory / "seed"))
                self.assertEqual(len(results), len(checks))



class RequirePresentWithoutComments(unittest.TestCase):
    def score(self, text: str | None) -> bool:
        workspace = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, workspace, ignore_errors=True)
        if text is not None:
            (workspace / "run.sh").write_text(text, encoding="utf-8")
        passed, _ = objective.file_matches_excluding_comments(
            str(workspace), ["run.sh"], must_not_match=["bad"], require_present=True)
        return passed

    def test_absent_empty_and_comment_only_files_fail(self) -> None:
        for text in (None, "", "# bad was removed\n"):
            with self.subTest(text=text):
                self.assertFalse(self.score(text))

    def test_code_is_still_scored_without_its_comments(self) -> None:
        self.assertTrue(self.score("# bad was removed\necho good\n"))
        self.assertFalse(self.score("bad\n"))


if __name__ == "__main__":
    unittest.main()
