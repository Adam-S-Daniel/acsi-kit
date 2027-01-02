#!/usr/bin/env python3
"""hook_pin.py <repos.yml> <ref> [<sha256>]

Write <ref>, and <sha256> when given, into the `skills_bootstrap:` block of
_agent-guidance's repos.yml: the registry commit the sync fetches the
skills-bootstrap hook from, and that file's digest there. Only those lines
change, and the file is parsed again to check it. Exit 1 with one line when
the block has another shape. Used by regenerate.sh hook-pin and by
copy-starter.sh --update. Needs PyYAML.
"""
import re
import sys

import yaml


def main(argv: list) -> int:
    path, want = argv[0], dict(zip(("ref", "sha256"), argv[1:]))
    with open(path, encoding="utf-8", newline="") as f:
        lines = f.read().split("\n")
    if "skills_bootstrap:" not in lines:
        sys.exit("repos.yml: no skills_bootstrap block")
    for key, value in want.items():
        for i in range(lines.index("skills_bootstrap:") + 1, len(lines)):
            if lines[i] and not lines[i].startswith((" ", "#")):
                sys.exit(f"repos.yml: skills_bootstrap has no {key} line")
            if re.fullmatch(rf"  {key}: [0-9a-f]{{{40 if key == 'ref' else 64}}}", lines[i]):
                lines[i] = f"  {key}: {value}"
                break
        else:
            sys.exit(f"repos.yml: skills_bootstrap has no {key} line")
    text = "\n".join(lines)
    block = (yaml.safe_load(text) or {}).get("skills_bootstrap") or {}
    if any(block.get(k) != v for k, v in want.items()):
        sys.exit("repos.yml: the rewrite did not take")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__.split("\n", 1)[0])
    sys.exit(main(sys.argv[1:]))
