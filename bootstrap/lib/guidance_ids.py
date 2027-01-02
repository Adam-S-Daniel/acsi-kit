#!/usr/bin/env python3
"""guidance_ids.py: give a skills-evals tree the section list of your _agent-guidance.

    guidance_ids.py <skills-evals tree> <eval-coverage.yml>

skills-evals' tool/test/guidance-ids.json lists the guidance sections its
explorer page must name, in the order of _agent-guidance's
agents-md/eval-coverage.yml, and its required check compares the two whenever
it can read that manifest. The sections are the ones an adopter chose with
add-content.sh, plus any they wrote, so the list is written from their
manifest: by content.py when the choices change, and by copy-starter.sh from
the repo itself. A section with no sentence in explorer/glosses.yml gets one
that names its heading, since the same check wants a sentence for each.

Changes nothing when both files already agree. Exit 0 on success, 1 with a
one-line reason on a manifest with no rows or a tree without the two files.
Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

IDS = Path("tool/test/guidance-ids.json")
GLOSSES = Path("explorer/glosses.yml")
GLOSS_KEY = re.compile(r"^([a-z0-9-]+):", re.M)


class IdsError(Exception):
    pass


def update(evals: Path, rows: list) -> None:
    """Write `rows` ([{id, heading}], content.coverage_rows' shape) into the tree."""
    if not rows:
        raise IdsError("the eval-coverage.yml lists no section")
    for rel in (IDS, GLOSSES):
        if not (evals / rel).is_file():
            raise IdsError(f"{rel} is not in the skills-evals tree")
    (evals / IDS).write_text(json.dumps([r["id"] for r in rows], indent=2) + "\n", encoding="utf-8")
    text = (evals / GLOSSES).read_text(encoding="utf-8")
    have = set(GLOSS_KEY.findall(text))
    lines = [f"{r['id']}: " + json.dumps(f"Your own section: {r.get('heading', r['id'])}.", ensure_ascii=False) + "\n"
             for r in rows if r["id"] not in have]
    if lines:
        (evals / GLOSSES).write_text(text.rstrip("\n") + "\n" + "".join(lines), encoding="utf-8")


def main(argv: list) -> int:
    if len(argv) != 2:
        print(__doc__.split("\n\n")[1].strip(), file=sys.stderr)
        return 1
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import content
    try:
        update(Path(argv[0]), content.coverage_rows(Path(argv[1]).read_text(encoding="utf-8")))
    except (IdsError, OSError) as e:
        print(f"guidance_ids: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
