"""The system and its pages keep the names docs/terminology.md gives them.

The owner, 2026-12-31: a reader of acsi-kit or the explorer should see that both
belong to ACSI, so a retired name may not come back. Dated records keep the
words they were written with.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]

# docs/terminology.md, "Names", last column. A name split over two lines, or
# over two lines of a comment, is still that name.
RETIRED = [
    "Improvement Loop Explorer", "Evals Explorer", "self-improvement system",
    "self-improvement project", "self-improvement loop", "continuous improvement system",
    "continuous improvement loop", "project dashboard", "evals dashboard",
]
GAP = r"(?:\s|\n\s*(?:#|//|\*))+"
# "skills-evals explorer" is a repo and its page, and "automatic continuous
# self-improvement system" is ACSI spelled out.
PATTERN = re.compile(r"(?<!skills-)(?<!automatic continuous )(?:" + "|".join(GAP.join(map(re.escape, name.split())) for name in RETIRED) + ")", re.I)

# Dated records, files another repo writes, and the two files that list the names.
SKIPPED = ("docs/decisions/", "docs/forecasts/", "docs/terminology.md", "evals/", ".githooks/",
           ".claude/", "vendor/", "test/issues/test_issue_terminology.py")
# evals/ holds frozen fixtures, whose text is part of each eval's digest; its
# own policy files are this repo's words.
CHECKED_EVALS = re.compile(r"evals/[^/]+\.yml$")
TEXT = (".md", ".py", ".js", ".yml", ".yaml", ".json", ".html", ".sh", ".css")


def retired_names(text: str) -> list[str]:
    return [" ".join(re.sub(r"[#*/]", " ", m.group(0)).split()) for m in PATTERN.finditer(text)]


def checked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
    names = [n for n in out.stdout.decode("utf-8").split("\0") if n.endswith(TEXT)]
    return [n for n in names if CHECKED_EVALS.match(n) or not n.startswith(SKIPPED)]


class TerminologyTests(unittest.TestCase):
    def test_no_retired_name_is_used(self):
        found = []
        files = checked_files()
        self.assertGreater(len(files), 200, "git ls-files listed too little to mean anything")
        for name in files:
            path = ROOT / name
            if path.is_file():
                found += [f"{name}: {hit}" for hit in retired_names(path.read_text(encoding="utf-8"))]
        self.assertEqual(found, [], "use the names in docs/terminology.md")

    def test_a_name_over_two_comment_lines_is_found(self):
        self.assertEqual(retired_names("# the continuous improvement\n# system's work"),
                         ["continuous improvement system"])
        self.assertEqual(retired_names("The ACSI Explorer and the skill improvement loop"), [])


if __name__ == "__main__":
    unittest.main()
