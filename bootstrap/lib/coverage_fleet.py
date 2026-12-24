#!/usr/bin/env python3
"""coverage_fleet.py <check|add|attach> <file> <label> <repo name>

`_agent-guidance`'s repos.yml lists, under `cron_coverage.fleet`, the repos
the audits expect to find: the daily Dependabot health check fails on a name
neither owner has, the fleet worker attaches each one, and the prompt-audit
sweep reads each one. The starter's list leaves `skills-evals` out, because a
base-only setup has no such repo (export/DECISIONS.md, "Pro plan values and
small fixes"). regenerate.sh's evals-fleet task puts it there once the evals
track has created the repo:

  check   exit 0 when the list names <repo name>; exit 1 with one
          "NOT DONE: ..." line when it does not.
  add     put `- <repo name>` in the list; a list that already names it is
          left as it is. The starter's list holds the repo's place with a
          comment ("# <repo name> is not listed while ..."): the name
          replaces that comment, so the file does not go on saying the repo
          is not listed. A list without the comment gets the name after its
          last element. The result is parsed again, and nothing is written
          unless the list is the old one plus that name, in that place, and
          the rest of the document is unchanged.
  attach  put `<owner>/<repo name>`, given as <repo name>, last in the
          "Attached repos" block of docs/routines/fleet-worker.md. That repo's
          suite holds the block to cron_coverage.fleet, so the two change in
          one pull request. A block that names it is left as it is.

The list is found by parsing the file with PyYAML (`cron_coverage` must be a
mapping whose `fleet` is a block sequence of plain names); the edit is made
at the line the parser gives for the last element, so comments stay where
they are (but for the one the name replaces). <label> is how messages name the file. A file of another shape is
an error (exit 2, one "ERROR: <label>: ..." line), never a skip.
"""
import copy
import re
import sys

NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")
FULL = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
#: How the comment that holds a repo's place begins, after "# <name> ".
#: export/patches/_agent-guidance/kit_repos.py writes it into the starter.
MARKER = "is not listed while"


class ShapeError(Exception):
    """The file does not hold the list this looks for."""


def _fleet_node(text):
    import yaml
    try:
        root = yaml.compose(text)
    except yaml.YAMLError as e:
        raise ShapeError(f"is not valid YAML ({type(e).__name__})") from None

    def child(node, key):
        if not isinstance(node, yaml.MappingNode):
            return None
        return next((v for k, v in node.value if isinstance(k, yaml.ScalarNode) and k.value == key), None)

    coverage = child(root, "cron_coverage")
    fleet = child(coverage, "fleet")
    if not isinstance(fleet, yaml.SequenceNode) or fleet.flow_style or not fleet.value:
        raise ShapeError("has no cron_coverage.fleet block list with at least one name")
    if not all(isinstance(v, yaml.ScalarNode) and NAME.fullmatch(v.value) for v in fleet.value):
        raise ShapeError("has a cron_coverage.fleet element that is not a plain repo name")
    # The column of the `fleet:` key, which _marker needs to tell a comment
    # inside the list from one that belongs to what follows it.
    fleet.key_column = next(k for k, v in coverage.value if v is fleet).start_mark.column
    return fleet


def names(text):
    """The repo names under cron_coverage.fleet, in order."""
    return [v.value for v in _fleet_node(text).value]


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _marker(lines, fleet, name):
    """(first, last) line indexes of the comment that holds `name`'s place in
    the list, or None. The starter writes it where the source lists the repo:
    a run of comment lines among the elements, or among the comments right
    under the last one at any indent, whose first begins "# <name> is not
    listed while ...". It runs on over the comment lines that follow it at
    least as deep as its first line, so a comment after it that is indented
    less (the next key's, with no blank line before it) is never taken, and
    how the marker's own text is wrapped does not matter.

    Only where the marker sits no deeper than the `fleet:` key itself (a
    compact list, or a marker moved left of the `-`) can the next key's
    comment be exactly as deep as the marker. There, and only there, the
    marker also ends at the line that ends with a period."""
    first, last = fleet.value[0].start_mark.line, fleet.value[-1].start_mark.line
    while last + 1 < len(lines) and lines[last + 1].strip().startswith("#"):
        last += 1                       # comments right under the last element may hold the marker
    for n in range(first, last + 1):
        if lines[n].strip().startswith(f"# {name} {MARKER}"):
            at_key = _indent(lines[n]) <= fleet.key_column
            end = n
            while (end + 1 <= last and lines[end + 1].strip().startswith("#")
                   and _indent(lines[end + 1]) >= _indent(lines[n])
                   and not (at_key and lines[end].rstrip().endswith("."))):
                end += 1
            return n, end
    return None


def add(text, name):
    """The text with `name` in cron_coverage.fleet (unchanged when it is
    there): in place of the comment that marks its place when the list has
    one, else after the last element. Every other line, comments included,
    stays as it is."""
    import yaml
    fleet = _fleet_node(text)
    have = [v.value for v in fleet.value]
    if name in have:
        return text
    last = fleet.value[-1]
    lines = text.split("\n")
    line = lines[last.start_mark.line]
    m = re.fullmatch(r"(\s*)- " + re.escape(last.value) + r"\s*(#.*)?", line)
    if not m:
        raise ShapeError(f"writes the last cron_coverage.fleet element in a form this cannot extend: {line.strip()[:60]!r}")
    entry = f"{m.group(1)}- {name}"
    mark = _marker(lines, fleet, name)
    if mark:
        at = sum(v.start_mark.line < mark[0] for v in fleet.value)   # the elements above the comment
        lines[mark[0]:mark[1] + 1] = [entry]
    else:
        at = len(have)
        lines.insert(last.start_mark.line + 1, entry)
    new = "\n".join(lines)
    want = copy.deepcopy(yaml.safe_load(text))
    want["cron_coverage"]["fleet"] = have[:at] + [name] + have[at:]
    if yaml.safe_load(new) != want:
        raise ShapeError("the edit would change something other than the list, so nothing was written")
    return new


#: The block _agent-guidance's test/test-worker-preflight.js reads.
ATTACHED = re.compile(r"(\*\*Attached repos, the same for the Fleet worker.*?```text\n)(.*?\n)([ \t]*```)", re.S)


def attach(text, full):
    """The worker spec's text with `full` (owner/name) in its attached-repos block."""
    m = ATTACHED.search(text)
    rows = m.group(2).splitlines() if m else []
    if not rows or not all(FULL.fullmatch(r.strip()) for r in rows):
        raise ShapeError("has no attached-repos block of owner/name lines")
    if full.lower() in (r.strip().lower() for r in rows):
        return text
    return text[:m.end(2)] + " " * _indent(rows[-1]) + full + "\n" + text[m.end(2):]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 4 or argv[0] not in ("check", "add", "attach") \
            or not (FULL if argv[0] == "attach" else NAME).fullmatch(argv[3]):
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    cmd, path, label, name = argv
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: {label}: cannot be read ({type(e).__name__})", file=sys.stderr)
        return 2
    try:
        if cmd == "check":
            if name in names(text):
                return 0
            print(f"NOT DONE: {label} cron_coverage.fleet does not name {name}")
            return 1
        new = (attach if cmd == "attach" else add)(text, name)
        if new != text:
            with open(path, "wb") as f:   # in place: the file keeps its mode
                f.write(new.encode("utf-8"))
    except ShapeError as e:
        print(f"ERROR: {label}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
