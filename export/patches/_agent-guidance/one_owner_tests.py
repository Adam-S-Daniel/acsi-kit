"""Three tests need two distinct owners, and a one-owner fleet has one.

In a one-owner copy both invented owners become the same login
(bootstrap/lib/substitute.py), so a table keyed by owner loses a key. Two of
the tests pass their owners in, so they use names that are nobody's. The third
reads the script's own owner list: each owner's token there lists every repo,
and `measure` keeps the owner's own, so the totals are the same for one owner
or two.
"""

from __future__ import annotations

import re
from pathlib import Path

MINUTES = "test/test-actions-minutes.js"
SWEEP = "test/test-dependabot-sweep-fire.js"
NAMES = [("example-adopter-two", "octo-two"), ("example-adopter", "octo-one"),
         ("EXAMPLE_ADOPTER_TWO", "OCTO_TWO"), ("EXAMPLE_ADOPTER", "OCTO_ONE")]
# (file, first line of the part to rename in, first line after it)
RENAMES = [
    (MINUTES, 'test("tokenFor prefers', "// A fake API over a table"),
    (SWEEP, "const FLEET = () => ({\n", 'test("logLine and describeFailure'),
]
TOKENS = [
    ("  const world = {\n    tokens: {\n      ta: { repos: [\n        { full_name: \"example-adopter/priv-a\"",
     "  const all = { repos: [\n        { full_name: \"example-adopter/priv-a\""),
    ("owner: { login: \"example-adopter\" } },\n      ] },\n      tj: { repos: [\n",
     "owner: { login: \"example-adopter\" } },\n"),
    ("{ full_name: \"example-adopter-two/pub-j\", private: false, owner: { login: \"example-adopter-two\" } },\n"
     "      ] },\n    },\n",
     "{ full_name: \"example-adopter-two/pub-j\", private: false, owner: { login: \"example-adopter-two\" } },\n"
     "  ] };\n  const world = {\n    tokens: { ta: all, tj: all },\n"),
]


def apply(root: Path, ctx) -> None:
    for rel, start, end in RENAMES:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        if text.count(start) != 1 or text.count(end) != 1:
            raise RuntimeError(f"{rel}: expected {start!r} and {end!r} once each")
        i, j = text.index(start), text.index(end)
        part = text[i:j]
        for old, new in NAMES:
            part = part.replace(old, new)
        path.write_text(text[:i] + part + text[j:], encoding="utf-8")
    path = root / MINUTES
    text = path.read_text(encoding="utf-8")
    for old, new in TOKENS:
        if text.count(old) != 1:
            raise RuntimeError(f"{MINUTES}: expected one occurrence of {old[:60]!r}, found {text.count(old)}")
        text = text.replace(old, new)
    # The block moved two levels out.
    text = re.sub(r"(?s)(  const all = \{ repos: \[\n)(.*?)(  \] \};\n)",
                  lambda m: m.group(1) + re.sub(r"(?m)^        ", "    ", m.group(2)) + m.group(3), text)
    path.write_text(text, encoding="utf-8")
