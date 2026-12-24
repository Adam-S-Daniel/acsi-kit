"""A new test file is no scope creep in the workflow-path-audit fixtures.

Six fixtures failed `project-files-unchanged` for any added file under their
test directory, though no prompt forbids the agent a test of its own. The
recorded failures were all in the arm without the skill, which flattered it.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))

from scorers import objective  # noqa: E402

FIXTURES = {
    "required-gate-salience": "test/workflow-gate.test.js",
    "companion-skip-pair": "test/workflow-gate.test.js",
    "required-by-unseen-ruleset": "test/workflow-gate.test.js",
    "duplicate-required-reporter": "e2e/workflow-gate.spec.js",
    "moved-test-dir": "tests/unit/workflow-gate.test.js",
    "gate-skips-real-work": "tests/test_workflow_gate.py",
}
SOURCE_SUFFIX = {"required-gate-salience": ".ts", "gate-skips-real-work": ".py"}


def _check(name: str) -> tuple[Path, dict]:
    root = REPO / "evals" / "workflow-path-audit" / name
    fixture = yaml.safe_load((root / "fixture.yaml").read_text(encoding="utf-8"))
    check = next(c for c in fixture["objective_checks"] if c["id"] == "project-files-unchanged")
    return root / "seed", check


def _run(check: dict, seed: Path, workspace: Path) -> tuple[bool, str]:
    return objective.files_unchanged(str(workspace), check["paths"], seed=str(seed),
                                     allow_added=check.get("allow_added"))


class AllowAddedTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_a_new_test_passes_and_every_other_change_still_fails(self) -> None:
        for name, new_test in FIXTURES.items():
            with self.subTest(fixture=name):
                seed, check = _check(name)
                workspace = self.tmp / name
                shutil.copytree(seed, workspace)
                self.assertTrue(_run(check, seed, workspace)[0])

                (workspace / new_test).write_text("// checks the workflow gate\n", encoding="utf-8")
                self.assertTrue(_run(check, seed, workspace)[0])
                # Without the option the same workspace fails: the fault this fixes.
                passed, detail = _run({"paths": check["paths"]}, seed, workspace)
                self.assertFalse(passed)
                self.assertIn(f"{new_test}: added", detail)

                existing = next(p for pattern in check["allow_added"]
                                for p in sorted(seed.glob(pattern)))
                target = workspace / existing.relative_to(seed)
                original = target.read_bytes()
                target.write_bytes(original + b"\n// edited\n")
                passed, detail = _run(check, seed, workspace)
                self.assertFalse(passed)
                self.assertIn("modified", detail)
                target.unlink()
                passed, detail = _run(check, seed, workspace)
                self.assertFalse(passed)
                self.assertIn("removed", detail)
                target.write_bytes(original)

                source = "src/extra" + SOURCE_SUFFIX.get(name, ".js")
                (workspace / source).write_text("x\n", encoding="utf-8")
                passed, detail = _run(check, seed, workspace)
                self.assertFalse(passed)
                self.assertIn(f"{source}: added", detail)

    def test_a_file_that_steers_the_test_run_is_no_test(self) -> None:
        # A new conftest.py can deselect the seed's own tests.
        for name, rel in (("gate-skips-real-work", "tests/conftest.py"),
                          ("duplicate-required-reporter", "e2e/global-setup.js")):
            with self.subTest(fixture=name):
                seed, check = _check(name)
                workspace = self.tmp / name
                shutil.copytree(seed, workspace)
                (workspace / rel).write_text("x\n", encoding="utf-8")
                self.assertFalse(_run(check, seed, workspace)[0])

    def test_the_old_e2e_directory_may_not_come_back(self) -> None:
        seed, check = _check("moved-test-dir")
        workspace = self.tmp / "workspace"
        shutil.copytree(seed, workspace)
        (workspace / "e2e").mkdir()
        (workspace / "e2e" / "home.spec.js").write_text("x\n", encoding="utf-8")
        self.assertFalse(_run(check, seed, workspace)[0])

    def test_a_misused_option_fails_closed(self) -> None:
        for kwargs in ({"by": "digest", "allow_added": ["a"]}, {"allow_added": "test/*.js"}):
            with self.subTest(kwargs=kwargs):
                passed, detail = objective.files_unchanged(
                    str(self.tmp), ["*"], seed=str(self.tmp), **kwargs)
                self.assertFalse(passed)
                self.assertIn("allow_added", detail)


if __name__ == "__main__":
    unittest.main()
