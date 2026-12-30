#!/usr/bin/env python3
"""example_repos.py <names|drop> <tree> <kit tree name> [<row name>...]

The starters list the source owner's example repos (`example-site-platform`
and two sites), which no adopter has unless they made them:

  repo-settings   repo-settings/fleet.yml: the `repos:` elements named
                  `<owner>/example-site-*`;
  agent-guidance  repos.yml: the `example-site-*` names of
                  `cron_coverage.fleet` and `skills_bootstrap.repos`, and
                  their lines in docs/routines/fleet-worker.md's
                  attached-repos block, which a test holds to the first.

  names   print each such row's name as the file spells it, once, one a line
          (nothing for a tree that lists none).
  drop    remove the named rows, and print each file changed.

regenerate.sh's example-repos task runs it on a clone, after asking GitHub
which of the names one of your owners really has; export/owner_forms.py uses
the same functions to run each suite with the rows gone.

The rows are found by their node positions in the YAML parser's tree, with
the comment lines directly above each, and the result is checked to load to
exactly the original's data minus those rows. A file of another shape is an
error (exit 1, one ERROR line, nothing written). Needs PyYAML.
"""

from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

EXAMPLE_PREFIX = "example-site-"
WORKER_SPEC = "docs/routines/fleet-worker.md"
# kit tree -> [(file in the tree, key path to the list, rows expected)]
DROPS = {
    "repo-settings": [("repo-settings/fleet.yml", ["repos"], 3)],
    "agent-guidance": [("repos.yml", ["cron_coverage", "fleet"], 3),
                       ("repos.yml", ["skills_bootstrap", "repos"], 3)],
}


class FormError(Exception):
    pass


def _row_name(node) -> str | None:
    """The repo name a list element carries: a scalar's value, or a mapping's
    `name`."""
    import yaml
    if isinstance(node, yaml.ScalarNode):
        return node.value
    if isinstance(node, yaml.MappingNode):
        for k, v in node.value:
            if isinstance(k, yaml.ScalarNode) and k.value == "name" and isinstance(v, yaml.ScalarNode):
                return v.value
    return None


def _list_node(text: str, key_path: list):
    """The block list at `key_path`, as PyYAML's node; FormError otherwise."""
    import yaml
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    node = root
    for key in key_path:
        nxt = None
        if isinstance(node, yaml.MappingNode):
            for k, v in node.value:
                if isinstance(k, yaml.ScalarNode) and k.value == key:
                    nxt = v
        if nxt is None:
            raise FormError(f"no `{'.'.join(key_path)}` in the file")
        node = nxt
    if (isinstance(node, yaml.SequenceNode) and not node.value) or \
            (isinstance(node, yaml.ScalarNode) and node.tag == "tag:yaml.org,2002:null"):
        return yaml.SequenceNode("tag:yaml.org,2002:seq", [])   # every name was removed
    if not isinstance(node, yaml.SequenceNode) or node.flow_style:
        raise FormError(f"`{'.'.join(key_path)}` is not a block list")
    return node


def drop_example_rows(text: str, key_path: list, expected: int | None, only=None) -> str:
    """`text` without the elements of the list at `key_path` whose repo name
    (the part after any `owner/`) starts with `example-site-`, each with the
    comment lines directly above it. `only`, a set of row names as the file
    spells them, limits it to those rows. Raises FormError unless exactly
    `expected` rows are found (None: any number) and the result loads to the
    original's data minus them."""
    import yaml
    node = _list_node(text, key_path)
    lines = text.splitlines(keepends=True)
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln))

    def line_of(index):
        # the 0-based line holding character `index`
        lo, hi = 0, len(lines)
        while lo < hi:
            mid = (lo + hi) // 2
            if starts[mid + 1] <= index:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def last_line(item):
        # The line of the item's last leaf: a collection's own end mark sits at
        # the start of whatever follows it.
        leaf = item
        while isinstance(leaf, (yaml.MappingNode, yaml.SequenceNode)) and leaf.value:
            leaf = leaf.value[-1][1] if isinstance(leaf, yaml.MappingNode) else leaf.value[-1]
        return line_of(max(leaf.end_mark.index - 1, 0))

    drop_ranges, gone = [], []
    for n, item in enumerate(node.value):
        name = _row_name(item)
        if name is None or not name.rsplit("/", 1)[-1].startswith(EXAMPLE_PREFIX):
            continue
        if only is not None and name not in only:
            continue
        first, last = line_of(item.start_mark.index), last_line(item)
        while first > 0 and lines[first - 1].lstrip().startswith("#"):
            first -= 1
        drop_ranges.append((first, last))
        gone.append(n)
    if expected is not None and len(gone) != expected:
        raise FormError(f"expected {expected} `{EXAMPLE_PREFIX}*` row(s) in `{'.'.join(key_path)}`, found {len(gone)}")

    if not gone:
        return text
    drop = set()
    for first, last in drop_ranges:
        drop.update(range(first, last + 1))
    # A blank line that the cut would leave doubled, or at the end of the file,
    # goes with each run of removed lines.
    runs, run = [], None
    for i in sorted(drop):
        if run and i == run[1] + 1:
            run[1] = i
        else:
            run = [i, i]
            runs.append(run)
    for first, last in runs:
        if last + 1 >= len(lines):
            while first > 0 and not lines[first - 1].strip():
                first -= 1
                drop.add(first)
        elif first > 0 and not lines[first - 1].strip() and not lines[last + 1].strip():
            drop.add(first - 1)
    kept = [ln for i, ln in enumerate(lines) if i not in drop]
    result = "".join(kept)

    want = copy.deepcopy(yaml.safe_load(text))
    target = want
    for key in key_path:
        target = target[key]
    for n in reversed(gone):
        target.pop(n)
    if yaml.safe_load(result) != want:
        raise FormError("the edited YAML does not load to the original's data minus the example rows")
    return result


def drop_example_repos(tree: Path, kit_name: str) -> list:
    """Apply DROPS[kit_name] to the files of the tree at `tree`; the paths
    changed. A tree with no entry is left alone."""
    changed = []
    for rel, key_path, expected in DROPS.get(kit_name, []):
        path = Path(tree) / rel
        if not path.is_file():
            raise FormError(f"{kit_name}: {rel} is not in the tree")
        text = path.read_text(encoding="utf-8")
        path.write_text(drop_example_rows(text, key_path, expected), encoding="utf-8", newline="")
        changed.append(rel)
    if kit_name == "agent-guidance":
        path = Path(tree) / WORKER_SPEC
        text = path.read_text(encoding="utf-8")
        new, n = re.subn(rf"(?m)^  [A-Za-z0-9-]+/{EXAMPLE_PREFIX}\S+\n", "", text)
        if n != 3:
            raise FormError(f"expected 3 `{EXAMPLE_PREFIX}*` lines in {WORKER_SPEC}, found {n}")
        path.write_text(new, encoding="utf-8", newline="")
        changed.append(WORKER_SPEC)
    return changed


def example_names(tree: Path, kit_name: str) -> list:
    """The example rows' names in the tree's lists, as the files spell them."""
    names = []
    for rel, key_path, _ in DROPS.get(kit_name, []):
        for item in _list_node((Path(tree) / rel).read_text(encoding="utf-8"), key_path).value:
            name = _row_name(item)
            if name and name.rsplit("/", 1)[-1].startswith(EXAMPLE_PREFIX) and name not in names:
                names.append(name)
    return names


def drop_named(tree: Path, kit_name: str, only: set) -> list:
    """Remove the rows named in `only`; the paths changed. Every new text is
    made before the first is written."""
    texts = {}
    for rel, key_path, _ in DROPS.get(kit_name, []):
        old = texts.get(rel) or (Path(tree) / rel).read_text(encoding="utf-8")
        texts[rel] = drop_example_rows(old, key_path, None, only)
    spec = Path(tree) / WORKER_SPEC
    if kit_name == "agent-guidance" and spec.is_file():   # an older kit's copy may have none
        bare = "|".join(re.escape(n) for n in sorted(only))
        texts[WORKER_SPEC] = re.sub(rf"(?m)^  [A-Za-z0-9-]+/(?:{bare})\n", "", spec.read_text(encoding="utf-8"))
    changed = []
    for rel, text in texts.items():
        path = Path(tree) / rel
        if path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8", newline="")
            changed.append(rel)
    return changed


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 3 or argv[0] not in ("names", "drop") or argv[2] not in DROPS \
            or (argv[0] == "drop") != (len(argv) > 3):
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    import yaml
    try:
        out = example_names(argv[1], argv[2]) if argv[0] == "names" else drop_named(argv[1], argv[2], set(argv[3:]))
    except (FormError, OSError, yaml.YAMLError) as e:
        print(f"ERROR: {str(e).splitlines()[0]}", file=sys.stderr)
        return 1
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
