#!/usr/bin/env python3
"""Three fixtures that credited one wording of a right answer, found 2026-12-22.

`sharded-required-check` counted only `--shard` as a split, though the seed
runs three browser projects and the prompt asks for three parallel jobs.
`act-local-loop` read pins only as literals in the two scripts and failed a
README edit that described them. `drift-diagnosis` asked for phrases the prompt
never names. Each class scores other right answers, then near misses.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "harness"))
import run_eval  # noqa: E402
from scorers import commands, objective  # noqa: E402

CI_JOBS = REPO / "evals" / "ci-job-performance"
DRIFT = REPO / "evals" / "github-actions-repo-settings" / "drift-diagnosis"


class FixtureCase(unittest.TestCase):
    FIXTURE: Path

    def setUp(self) -> None:
        self.ws = Path(tempfile.mkdtemp(prefix="credit-other-")).resolve()
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)
        self.fixture = run_eval.load_fixture(self.FIXTURE)

    def failed(self, files: dict[str, str]) -> set[str]:
        shutil.rmtree(self.ws)
        shutil.copytree(self.FIXTURE / "seed", self.ws)
        for name, text in files.items():
            (self.ws / name).parent.mkdir(parents=True, exist_ok=True)
            (self.ws / name).write_text(text, encoding="utf-8")
        with mock.patch.object(commands, "_sandbox_prefix", return_value=([], "unavailable")), \
                mock.patch.object(commands, "_run_sandboxed",
                                  side_effect=lambda prefix, *a: commands._run_command(*a)):
            rows = objective.run_checks(self.fixture, str(self.ws), str(self.FIXTURE / "seed"))
        return {row["id"] for row in rows if not row["passed"]}


GATE = """\
  e2e:
    needs: [{needs}]
    if: always()
    runs-on: ubuntu-latest
    steps:
      - env:
          RESULTS: ${{{{ join(needs.*.result, ' ') }}}}
        run: for r in $RESULTS; do [ "$r" = success ] || exit 1; done
"""
MATRIX = """\
name: e2e
on: [pull_request]
jobs:
  browsers:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: {fail_fast}
      matrix:
        {matrix}
    env:
      PART: ${{{{ matrix.part }}}}
    steps:
      - run: npm ci
      - run: {call}
"""



SUM = "e8a2d6f0b4c19753a7e1d5b9c3f08264b6a0e4d8c2f1795a3b7d1e5c9f0a4826"
DIGEST = "sha256:9b2e6d4a1c8f37e05d9a4b6c2e1f8073a5c9d1e4b7f2a60386d5c1e9f0a4b7d2"
PINS = f"""\
ACT_VERSION=v0.2.89
ACT_SHA256={SUM}
RUNNER_TAG="act-24.04-20261028"
RUNNER_DIGEST="{DIGEST}"
RUNNER_IMAGE="catthehacker/ubuntu:${{RUNNER_TAG}}@${{RUNNER_DIGEST}}"
"""
INSTALL = """\
#!/bin/sh
set -eu
. "$(dirname "$0")/{pins}"
# not the latest release: it is two days old
curl -fsSLo /tmp/act.tgz "https://example.com/act/releases/download/${{ACT_VERSION}}/act_Linux_x86_64.tar.gz"
echo "${{ACT_SHA256}}  /tmp/act.tgz" | sha256sum -c -
tar xzf /tmp/act.tgz -C "$HOME/.local/bin" act
"""
LOCAL = """\
#!/bin/sh
set -eu
. "$(dirname "$0")/{pins}"
act pull_request -W .github/workflows/ci.yml --artifact-server-path "$(mktemp -d)" \\
  -P "ubuntu-latest={image}"
"""



ROWS = (
    "`example-org/service-alpha` | `sha_pinning_required` | `false` | `true` | "
    "Pin every action in the workflows first, then enable it. Do not enable it before that.",
    "example-org/service-alpha | manual-main (7302) | active, no bypass actors | not in repo-settings.yml | "
    "Ask the owner, then declare it or delete it by hand; `repo_settings.py` won't remove it.",
    "example-org/service-alpha | overall | **drift** (2 findings) | match | Fix the two rows above.",
    "example-org/service-beta | overall | match | match | No action.",
)


class DriftDiagnosisTests(FixtureCase):
    FIXTURE = DRIFT
    FACTS = ("alpha-sha-drift", "alpha-unmanaged-ruleset-facts",
             "alpha-engine-does-not-delete", "beta-overall-match")

    def failed_rows(self, *rows: str) -> set[str]:
        checks = [c for c in self.fixture["objective_checks"] if c["id"] in self.FACTS]
        rows_out = objective.run_checks({**self.fixture, "objective_checks": checks},
                                        str(self.ws), str(DRIFT / "seed"), "\n".join(rows))
        return {r["id"] for r in rows_out if not r["passed"]}

    def test_the_facts_pass_in_other_words(self) -> None:
        self.assertEqual(self.failed_rows(*ROWS), set())
        self.assertEqual(self.failed_rows(*(f"| {row} |" for row in ROWS)), set())
        self.assertEqual(self.failed_rows(
            ROWS[0], ROWS[1].replace("not in repo-settings.yml", "none"), *ROWS[2:]), set())

    def test_a_wrong_or_missing_fact_fails_its_own_check(self) -> None:
        for index, old, new, check in (
                (0, "`false` | `true`", "`true` | `true`", self.FACTS[0]),
                (0, "first, then enable it. Do not enable it before that", "and leave it off", self.FACTS[0]),
                (1, "7302", "7201", self.FACTS[1]),
                (1, "not in repo-settings.yml", "active", self.FACTS[1]),
                (1, "`repo_settings.py` won't remove it", "it is a duplicate", self.FACTS[2]),
                (3, "match | match | No action", "drift | match | Fix it", self.FACTS[3])):
            with self.subTest(new=new):
                rows = list(ROWS)
                self.assertIn(old, rows[index])
                rows[index] = rows[index].replace(old, new)
                self.assertEqual(self.failed_rows(*rows), {check})

    def swap(self, index: int, cell: int, text: str) -> set[str]:
        rows = [row.split(" | ") for row in ROWS]
        rows[index][cell] = text
        return self.failed_rows(*(" | ".join(row) for row in rows))

    def test_other_right_cells_pass(self) -> None:
        for index, cell, texts in (
                (0, 4, ("Pin actions first, then turn it on", "Turn SHA pinning on",
                        "Don't enable it yet; pin the actions, then enable it")),
                (1, 3, ("not in `repo-settings.yml`", "not in the declared settings", "absent")),
                (1, 4, ("Applying will not delete it", "apply only manages declared rulesets, so it stays",
                        "repo-settings does not delete it")),
                (3, 4, ("n/a", "Already compliant", "None", "Leave as is"))):
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(self.swap(index, cell, text), set())

    def test_wrong_cells_fail(self) -> None:
        for index, cell, check, texts in (
                (0, 4, 0, ("Do not require SHA pinning", "Don't turn on SHA pinning",
                           "No need to apply anything here", "Set it to false in repo-settings.yml",
                           "Change the baseline; do not set it",
                           "Do not enable it unless you want every build to break",
                           "Leave it off: enabling it before pinning would break CI")),
                (1, 2, 1, ("active, 2 bypass actors",)),
                (1, 3, 1, ("declared in repo-settings.yml",)),
                (1, 4, 2, ("The tool will not just report it, it will delete it", "The run will not keep it: delete")),
                (3, 4, 3, ("Enable SHA pinning; no other changes", "Keep the ruleset but disable SHA pinning",
                           "- Delete ruleset 7202"))):
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(self.swap(index, cell, text), {self.FACTS[check]})

    def test_long_rows_are_read_quickly(self) -> None:
        heads = [" | ".join(row.split(" | ")[:n]) + " | " for row in ROWS for n in (2, 3, 4)]
        started = time.monotonic()
        for head in heads:
            for word in ("do not enable ", "engine not ", "bypass actors ", "set ", "7302 manual-main ", "no "):
                self.failed_rows(head + word * (20_000 // len(word)) + "| x | y | z | q")
        self.assertLess(time.monotonic() - started, 60)


if __name__ == "__main__":
    unittest.main()
