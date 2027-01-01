"""Which tests a pull request of hand-written words needs.

ci.yml's `salient` step pipes the changed paths in, one per line. The answer is
one line on stdout:

    full        run the whole suite (every shard)
    <targets>   space-separated pytest targets: every changed file is either in
                WORDS below, or a doc under docs/ that nothing outside docs/
                names, so these are all the tests that can see the change

Anything doubtful is `full`: another path, a deleted or renamed file, an empty
list, or a file outside docs/ that names a changed file and is not among its
readers below. So a new reader widens the scope by itself. A test that checks
the text of EVERY tracked file names none of them: add it to ALWAYS.

Who reads what was measured, not guessed: a full run on 2027-01-01 recorded,
from file access times, which tests opened each tracked file. Two modules also
open every file without judging its text (test_issue_local_eval.py and
test_issue_71.py take a snapshot of the tree), so they are not listed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: They check the text of every tracked file.
ALWAYS = ("test/issues/test_issue_terminology.py", "test/issues/test_issue_rules_source_of_truth.py")
#: file: (the tests that read it, the other files outside docs/ that name it).
WORDS: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
    "explorer/tour.yml": (
        ("test/issues/test_issue_explorer_tour.py",),
        frozenset({"README.md", "evals/cross-checks.yml", "explorer/schema.json",
                   "scripts/explorer_data.py", "scripts/explorer_tour.py"})),
    "explorer/evolution.yml": (
        ("test/issues/test_issue_evolution.py",),
        frozenset({"README.md", "explorer/schema.json", "explorer/src/views/evolution.js",
                   "scripts/evolution.py", "scripts/explorer_data.py", "scripts/loop_share.py"})),
    "docs/priced-questions.md": (
        (), frozenset({"evals/cross-checks.yml", "test/issues/test_issue_cross_checks.py"})),
}
#: Read by directory, so no file need name one of these.
READ_BY_DIRECTORY = ("docs/routine/",)
#: They name a words file without reading the committed one.
SELF = frozenset({"test/scope.py", "test/issues/test_issue_ci_scope.py"})


def named_by(path: str, root: Path) -> set[str] | None:
    """The tracked files outside docs/ holding `path`'s file name; None when git cannot say."""
    found = subprocess.run(["git", "grep", "-lzF", "-e", Path(path).name, "--", ".", ":(exclude)docs/"],
                           cwd=root, capture_output=True, text=True, check=False)
    if found.returncode not in (0, 1):
        return None
    return {name for name in found.stdout.split("\0") if name} - {path}


def targets(changed: list[str], root: Path = ROOT) -> list[str] | None:
    """The pytest targets that cover `changed`, or None for the whole suite."""
    wanted = set(ALWAYS)
    for path in changed:
        doc = path.startswith("docs/") and path.endswith(".md") and not path.startswith(READ_BY_DIRECTORY)
        if (path not in WORDS and not doc) or not (root / path).is_file():
            return None
        tests, others = WORDS.get(path, ((), frozenset()))
        names = named_by(path, root)
        if names is None or names - set(tests) - others - SELF - set(ALWAYS):
            return None
        wanted.update(tests)
    return sorted(wanted) if changed else None


if __name__ == "__main__":
    found = targets([line for line in sys.stdin.read().splitlines() if line])
    print("full" if found is None else " ".join(found))
