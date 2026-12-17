"""compute_gates parses each fixture file once per content (#1376 item A).

The gate index asked `_fixture_class` once per arm run and parsed the
fixture's YAML every time: 7,919 parses of 144 files, most of the plan
step's CPU on 2026-12-14. The answer depends only on the file's bytes, so it
is kept by their hash; a rewritten file is parsed again.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "harness"))

import compute_gates  # noqa: E402

PAIRWISE = "judge:\n  mode: pairwise\nobjective_checks:\n  - name: a\n"
ABSOLUTE = "judge:\n  mode: absolute\nobjective_checks:\n  - name: a\n"


class FixtureParseOnceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.evals = Path(self.tmp.name)
        self.fixture = self.evals / "skill-a" / "fix-1" / "fixture.yaml"
        self.fixture.parent.mkdir(parents=True)
        patcher = mock.patch.dict(compute_gates._FIXTURE_KINDS, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.parse = mock.patch.object(compute_gates.yaml, "safe_load",
                                       wraps=compute_gates.yaml.safe_load)

    def classify(self, trials: list | None = None) -> tuple:
        return compute_gates._fixture_class(self.evals, "skill-a", "fix-1", trials or [])

    def test_a_fixture_is_parsed_once_for_every_run_that_asks(self) -> None:
        self.fixture.write_text(ABSOLUTE, encoding="utf-8")
        with self.parse as parse:
            answers = {self.classify() for _ in range(50)}
        self.assertEqual(answers, {(False, True)})
        self.assertEqual(parse.call_count, 1)

    def test_a_rewritten_fixture_is_parsed_again(self) -> None:
        # Same size, written back to back: a stat-keyed cache could miss it.
        self.fixture.write_text(ABSOLUTE, encoding="utf-8")
        before = self.classify()
        self.fixture.write_text(PAIRWISE.replace("pairwise", "pairwis2"), encoding="utf-8")
        self.assertEqual((before, self.classify()), ((False, True), (True, True)))

    def test_two_fixtures_with_the_same_content_share_one_parse(self) -> None:
        other = self.evals / "skill-a" / "fix-2" / "fixture.yaml"
        other.parent.mkdir()
        for path in (self.fixture, other):
            path.write_text(PAIRWISE, encoding="utf-8")
        with self.parse as parse:
            first = self.classify()
            second = compute_gates._fixture_class(self.evals, "skill-a", "fix-2", [])
        self.assertEqual((first, second, parse.call_count), ((True, True), (True, True), 1))

    def test_a_missing_or_unreadable_fixture_falls_back_to_the_trials(self) -> None:
        trials = [{"pairwise": True}]
        self.assertEqual(self.classify(trials), (True, None))
        for text in ("- a list\n", "a: [unclosed\n"):
            with self.subTest(text=text):
                self.fixture.write_text(text, encoding="utf-8")
                self.assertEqual(self.classify(trials), (True, None))
                self.assertEqual(self.classify([{}]), (False, None))


if __name__ == "__main__":
    unittest.main()
