#!/usr/bin/env python3
"""three_way.py: bring a repo filled from an older kit up to a newer starter.

    three_way.py --repo <clone> --ref <origin/main> --stage <dir> --name <starter folder> [--base <dir>]

For each file it compares three versions: what the kit gave the repo (the
base), what the repo's default branch holds now (ours), and the staged new
starter (theirs). copy-starter.sh --update runs it and turns the result into
a pull request.

The base comes from the repo's own history, which copy-starter.sh's pull
requests leave there when they are merged with a merge commit: commits titled
"Add the <name> starter files" hold the files that run copied, and commits
titled "Kit files of <name>" hold a whole starter (an earlier update records
one). The newest commit that says something about a path wins. --base gives a
folder instead, for a repo whose history was squashed.

  repo's copy    kit's copy          result
  unchanged      changed             the new version
  unchanged      gone                removed
  changed        unchanged           left alone
  changed        changed elsewhere   both changes, merged line by line
  changed        changed there too   the side that holds both changes, with the
                                     higher of two releases; else left alone,
                                     listed
  changed        gone                left alone, listed
  deleted        changed             stays deleted, listed
  not the kit's  there, different    left alone, listed

Some cases have a rule of their own. What bootstrap/regenerate.sh wrote stays:
the commits and checksums of the adopter's own repos, and the schedule that
starts with them (keep_setup). A plugin.json whose version both sides
raised gets the higher version plus one patch step, because plugin content
then changed again. A skills.lock the repo rebuilt is listed: it holds hashes,
so lines from two versions never fit together. So is an actions.lock whose
lines clash (copy-starter.sh rebuilds that one). The lists the setup edits
(regenerate.sh example-repos and evals-fleet) get the same edits on the base
and the new version first, so a list changed by both still merges
(replay_setup).

It writes git objects to the clone and changes no branch, index or working
tree. It prints one JSON object: `tree` (the result), `kit` (a commit holding
the whole new starter, to be merged in as the next run's base; its author is
git's own environment), the lists `added`, `replaced`, `merged`, `removed`,
and `listed` ({path, why}). Exit 3 means no base was found, 1 any other
refusal. Needs git, and PyYAML for replay_setup.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves it out

NO_BASE = 3
LINK = "120000"
PIN = re.compile(rb"\b(?:[0-9a-f]{64}|[0-9a-f]{40})\b")
MARK = re.compile(rb"^  # schedule-starts-with-the-pin: (- cron: .*)$", re.M)
# A pinned release: `==1.2.3`, `@v1.2.3`, `@v4`. Never a commit sha.
RELEASE = re.compile(rb"(?<===)\d+(?:\.\d+)+(?![\w.])|(?<=@v)\d+(?:\.\d+)*(?![\w.])")
VERSION = re.compile(r'("version"\s*:\s*")(\d+)\.(\d+)\.(\d+)(")')


class Refused(Exception):
    pass


class Git:
    def __init__(self, repo: Path) -> None:
        self.repo = repo

    def run(self, *args: str, data: bytes | None = None, env: dict | None = None) -> bytes:
        p = subprocess.run(["git", "-C", str(self.repo), *args], input=data, capture_output=True,
                           env={**os.environ, **(env or {})}, check=False)
        if p.returncode != 0:
            raise Refused(f"git {args[0]} failed: {p.stderr.decode(errors='replace').strip()}")
        return p.stdout

    def tree(self, commit: str) -> dict:
        """{path: (mode, blob)} of a commit, without submodules."""
        out = {}
        for rec in self.run("ls-tree", "-r", "-z", commit).split(b"\0"):
            if rec:
                meta, path = rec.split(b"\t", 1)
                mode, kind, sha = meta.decode().split()
                if kind == "blob":
                    out[os.fsdecode(path)] = (mode, sha)
        return out

    def store(self, root: Path) -> dict:
        """{path: (mode, blob)} of a folder, its bytes written as blobs unfiltered."""
        out, files = {}, []
        for d, dirs, names in os.walk(root):
            dirs.sort()
            for n in sorted(names) + [x for x in dirs if (Path(d) / x).is_symlink()]:
                p = Path(d) / n
                rel = str(p.relative_to(root))
                if p.is_symlink():
                    out[rel] = (LINK, self.blob(os.fsencode(os.readlink(p))))
                elif "\n" in rel:
                    raise Refused(f"a file name holds a line break: {rel!r}")
                else:
                    files.append((rel, "100755" if p.stat().st_mode & 0o100 else "100644"))
        listing = "".join(f"{(root / rel).absolute()}\n" for rel, _ in files)
        shas = self.run("hash-object", "-w", "--no-filters", "--stdin-paths", data=os.fsencode(listing)).split()
        for (rel, mode), sha in zip(files, shas, strict=True):
            out[rel] = (mode, sha.decode())
        return out

    def blob(self, data: bytes) -> str:
        return self.run("hash-object", "-w", "--no-filters", "--stdin", data=data).decode().strip()

    def read(self, sha: str) -> bytes:
        return self.run("cat-file", "blob", sha)

    def write_tree(self, files: dict, start: str | None = None, gone: list | None = None) -> str:
        """A tree of `files`, on top of the commit `start` when given."""
        with tempfile.TemporaryDirectory() as d:
            env = {"GIT_INDEX_FILE": str(Path(d) / "index")}
            self.run("read-tree", *([start] if start else ["--empty"]), env=env)
            recs = [f"0 {'0' * 40}\t".encode() + os.fsencode(p) for p in gone or []]
            recs += [f"{m} {s}\t".encode() + os.fsencode(p) for p, (m, s) in files.items()]
            self.run("update-index", "-z", "--index-info", data=b"".join(r + b"\0" for r in recs), env=env)
            return self.run("write-tree", env=env).decode().strip()


def history_base(git: Git, ref: str, name: str) -> tuple[dict, str | None]:
    """({path: entry}, the newest kit commit) from the repo's history."""
    add, whole = f"Add the {name} starter files", f"Kit files of {name}"
    base: dict = {}
    newest = None
    log = git.run("log", "--topo-order", "--format=%H%x00%P%x00%s", ref).decode("utf-8", "replace")
    for line in log.splitlines():
        sha, parents, subject = line.split("\0", 2)
        if subject == whole:
            for path, entry in git.tree(sha).items():
                base.setdefault(path, entry)
            newest = newest or sha
            break
        if subject != add or len(parents.split()) > 1:
            continue
        newest = newest or sha
        recs = git.run("diff-tree", "-r", "-z", "--root", "--no-commit-id", "--no-renames", sha).split(b"\0")
        for meta, path in zip(recs[0::2], recs[1::2]):
            _, mode, _, blob, status = meta.decode().split()
            base.setdefault(os.fsdecode(path), None if status == "D" else (mode, blob))
    return {p: e for p, e in base.items() if e is not None}, newest


def level_versions(texts: list) -> list:
    """plugin.json's three texts with one version, when both sides raised it."""
    found = [VERSION.findall(t) for t in texts]
    if any(len(f) != 1 for f in found):
        return texts
    b, o, t = (tuple(int(x) for x in f[0][1:4]) for f in found)
    if o == b or t == b:
        return texts
    top = max(o, t)
    v = f"{top[0]}.{top[1]}.{top[2] + 1}"
    return [VERSION.sub(lambda m: m[1] + v + m[5], x) for x in texts]


def keep_setup(b: bytes, o: bytes, t: bytes) -> tuple[bytes, bytes]:
    """The base and the new version, holding what regenerate.sh wrote into ours.

    That is the daily schedule behind its marker (lib/run_health.sh), and the
    commits and checksums that name the adopter's own repos. Once one of them
    differs from the kit's, all in the file are the repo's: a commit and the
    checksum of a file at that commit only work as a pair. A `uses:` line the
    repo did not change is a third party's and follows the kit.
    """
    if MARK.search(b) and not MARK.search(o):
        b, t = (MARK.sub(rb"  schedule:\n    \1", x) for x in (b, t))

    def pins(text: bytes) -> dict:
        found: dict = {}
        for line in text.split(b"\n"):
            if PIN.search(line):
                found.setdefault(PIN.sub(b"#", line), []).append(line)
        return {shape: lines[0] for shape, lines in found.items() if len(lines) == 1}

    pb, po, pt = pins(b), pins(o), pins(t)
    shared = [s for s in pb if s in po and s in pt]
    mine = {s for s in shared if po[s] != pb[s]}
    if mine:
        mine |= {s for s in shared if b"uses:" not in s}

    def put(text: bytes) -> bytes:
        return b"\n".join(po[s] if (s := PIN.sub(b"#", line)) in mine else line for line in text.split(b"\n"))
    return put(b), put(t)


FLEET, FRAGMENT = "repo-settings/fleet.yml", "repo-settings/fleet.evals.yml"
REPOS, SPEC = "repos.yml", "docs/routines/fleet-worker.md"
EVALS = "skills-evals"


def _fleet_edits(b: dict, o: dict, t: dict) -> None:
    """repo-settings: the example rows dropped, the evals fragment merged in."""
    import example_repos as ex
    import fleet_fragment as ff
    keys = ["repos"]

    def names(text: str) -> list:
        return [n for n in map(ex._row_name, ex._list_node(text, keys).value) if n]

    have = {n.lower() for n in names(o[FLEET])}
    gone = {n for n in names(b[FLEET]) if n.lower() not in have}
    for side in (b, t):
        side[FLEET] = ex.drop_example_rows(side[FLEET], keys, None, gone)
    if FRAGMENT in o or FRAGMENT not in b or not {n.lower() for n in names(b[FRAGMENT])} <= have:
        return
    for side in (b, t):
        if FRAGMENT in side:
            side[FLEET] = ff.merged(side[FLEET], side.pop(FRAGMENT))[0]


def _coverage_edits(b: dict, o: dict, t: dict) -> None:
    """_agent-guidance: the example rows dropped and skills-evals added, in
    repos.yml's lists and in the worker spec a test holds to them."""
    import coverage_fleet as cf
    import example_repos as ex
    have = cf.names(o[REPOS])
    gone = {n for n in cf.names(b[REPOS]) if n.startswith(ex.EXAMPLE_PREFIX) and n not in have}
    row = re.compile(rf"(?m)^  [A-Za-z0-9-]+/({ex.EXAMPLE_PREFIX}\S+)\n")
    for side in (b, t):
        for _, keys, _ in ex.DROPS["agent-guidance"]:
            side[REPOS] = ex.drop_example_rows(side[REPOS], keys, None, gone)
        if EVALS in have:
            side[REPOS] = cf.add(side[REPOS], EVALS)
    # The new spec follows repos.yml. The base's gets only what ours shows: an
    # older setup edited repos.yml alone.
    spec = o.get(SPEC, "")
    for side in (b, t):
        if SPEC in side:
            side[SPEC] = row.sub(lambda m: m[0] if m[1] not in gone or (side is b and m[0] in spec) else "", side[SPEC])
    owner = re.search(rf"(?m)^  ([A-Za-z0-9-]+)/{re.escape('_agent-guidance')}$", t.get(SPEC, ""))
    if EVALS in have and owner:
        full = f"{owner[1]}/{EVALS}"
        t[SPEC] = cf.attach(t[SPEC], full)
        if f"  {full}\n" in spec and cf.ATTACHED.search(b.get(SPEC, "")):
            b[SPEC] = cf.attach(b[SPEC], full)


def replay_setup(git: Git, name: str, base: dict, ours: dict, theirs: dict) -> tuple[dict, dict]:
    """The base and the new version with the edits regenerate.sh's example-repos
    and evals-fleet made in ours, so that they are not taken for the
    adopter's own. A file in another shape is compared as it is."""
    edits, paths = {"repo-settings": (_fleet_edits, (FLEET, FRAGMENT)),
                    "agent-guidance": (_coverage_edits, (REPOS, SPEC))}.get(name, (None, ()))
    trees = (base, ours, theirs)
    if edits is None or any(paths[0] not in x for x in trees):
        return base, theirs
    import yaml
    from coverage_fleet import ShapeError
    from example_repos import FormError
    from fleet_fragment import Refused as FragmentRefused
    try:
        texts = [{p: git.read(x[p][1]).decode() for p in paths if p in x} for x in trees]
        edits(*texts)
    except (UnicodeDecodeError, yaml.YAMLError, ShapeError, FormError, FragmentRefused):
        return base, theirs
    out = []
    for tree, text in ((base, texts[0]), (theirs, texts[2])):
        tree = {p: e for p, e in tree.items() if p not in paths or p in text}
        for p, x in text.items():
            tree[p] = (tree[p][0], git.blob(x.encode()))
        out.append(tree)
    return out[0], out[1]


def changes(base: list, side: list) -> tuple[Counter, Counter] | None:
    """The lines a side added to and removed from the base; None when it also
    moved lines, which counting cannot tell."""
    added, gone = Counter(side) - Counter(base), Counter(base) - Counter(side)
    moved = sum(j2 - j1 for op, _, _, j1, j2 in
                difflib.SequenceMatcher(None, base, side, autojunk=False).get_opcodes() if op != "equal")
    return None if moved != added.total() else (added, gone)


def level_releases(ours: list, base: list, theirs: list) -> tuple[list, list]:
    """Both sides with the higher release on each line where that is all that
    differs and neither side went below the base."""
    def found(side: list) -> dict:
        out: dict = {}
        for line in side:
            if len(m := RELEASE.findall(line)) == 1:
                out.setdefault(RELEASE.sub(b"#", line), []).append((tuple(int(x) for x in m[0].split(b".")), line))
        return {shape: pins[0] for shape, pins in out.items() if len(pins) == 1}

    o, b, t = found(ours), found(base), found(theirs)
    top = {s: max(o[s], t[s]) for s in o if s in b and s in t and min(o[s][0], t[s][0]) >= b[s][0]}

    def put(side: list) -> list:
        return [top[s][1] if (s := RELEASE.sub(b"#", line)) in top else line for line in side]
    return put(ours), put(theirs)


def settle(ours: list, base: list, theirs: list) -> list | None:
    """One clash: the side that already holds every change the other made there
    (Dependabot raised a version the kit raised too, say), else None."""
    ours, theirs = level_releases(ours, base, theirs)
    o, t = changes(base, ours), changes(base, theirs)
    if o is None or t is None:
        return None
    if o[0] <= t[0] and o[1] <= t[1]:
        return theirs
    if t[0] <= o[0] and t[1] <= o[1]:
        return ours
    return None


def settle_all(text: bytes, size: int) -> bytes | None:
    """git merge-file --diff3's output with each clash settled, or None when
    one is not."""
    out: list = []
    part: dict | None = None
    at = ""
    for line in text.split(b"\n"):
        head = line[:size]
        if part is None:
            if head == b"<" * size:
                part, at = {"o": [], "b": [], "t": []}, "o"
            else:
                out.append(line)
        elif head == b"|" * size:
            at = "b"
        elif line == b"=" * size:
            at = "t"
        elif head == b">" * size:
            side = settle(part["o"], part["b"], part["t"])
            if side is None:
                return None
            out += side
            part = None
        else:
            part[at].append(line)
    return None if part is not None else b"\n".join(out)


def merge(git: Git, path: str, b: tuple, o: tuple, t: tuple) -> tuple | None:
    """The merged entry, or None when it needs a person."""
    if LINK in (b[0], o[0], t[0]):
        return None
    texts = [git.read(e[1]) for e in (b, o, t)]
    if path.rsplit("/", 1)[-1] == "plugin.json":
        try:
            texts = [x.encode() for x in level_versions([x.decode() for x in texts])]
        except UnicodeDecodeError:
            return None
    elif path.rsplit("/", 1)[-1] != "actions.lock":
        texts[0], texts[2] = keep_setup(*texts)
    with tempfile.TemporaryDirectory() as d:
        names = []
        for n, x in zip(("base", "ours", "theirs"), texts):
            (Path(d) / n).write_bytes(x)
            names.append(str(Path(d) / n))
        size = 60   # longer than any line of marks a file would hold itself
        p = subprocess.run(["git", "merge-file", "-p", "-q", "--diff3", f"--marker-size={size}", names[1], names[0], names[2]],
                           capture_output=True, check=False)
    # The exit code is the number of clashes; 128 and up is a refusal (a binary file).
    if p.returncode < 0 or p.returncode >= 128:
        return None
    result = p.stdout if p.returncode == 0 else settle_all(p.stdout, size)
    return None if result is None else (t[0] if o[0] == b[0] else o[0], git.blob(result))


def update(git: Git, ref: str, name: str, stage: Path, base_dir: Path | None) -> dict:
    ours, theirs = git.tree(ref), git.store(stage)
    base, last = history_base(git, ref, name)
    if base_dir is not None:
        base = git.store(base_dir)
    if not base:
        raise LookupError
    pristine = theirs
    base, theirs = replay_setup(git, name, base, ours, theirs)
    res: dict = {"added": [], "replaced": [], "merged": [], "removed": [], "listed": []}
    new: dict = {}

    def listed(path: str, why: str) -> None:
        res["listed"].append({"path": path, "why": why})

    for path in sorted(set(base) | set(theirs)):
        b, o, t = base.get(path), ours.get(path), theirs.get(path)
        if o == t:
            continue
        if t is None:
            if o == b:
                res["removed"].append(path)
            else:
                listed(path, "you changed it and the kit removed it")
        elif b is None and o is None:
            res["added"].append(path)
            new[path] = t
        elif b is None:
            listed(path, "it is not from the kit's setup, and the kit now ships a file there")
        elif o is None:
            if t != b:
                listed(path, "you deleted it and the kit changed it; it stays deleted")
        elif o == b:
            res["replaced"].append(path)
            new[path] = t
        elif t == b:
            continue
        elif path.rsplit("/", 1)[-1] == "skills.lock":
            listed(path, "both changed it; rebuild it with bootstrap/regenerate.sh skills-locks")
        else:
            m = merge(git, path, b, o, t)
            if m is None and path.rsplit("/", 1)[-1] == "actions.lock":
                listed(path, "both changed it; once this is merged, rebuild it with bootstrap/regenerate.sh actions-lock")
            elif m is None:
                listed(path, "you and the kit changed the same lines" if LINK not in (b[0], o[0], t[0])
                       else "you and the kit changed the same link")
            elif m != o:
                res["merged"].append(path)
                new[path] = m
    # A new file can't sit where the repo has a folder, or under one of its files.
    kept = (set(ours) - set(res["removed"])) | set(new)
    for path in res["added"]:
        parents = {str(p) for p in Path(path).parents}
        if parents & kept or any(k.startswith(path + "/") for k in kept):
            raise Refused(f"{path} is a file in the kit and a folder in the repo, or the reverse: move yours first")
    res["tree"] = git.write_tree(new, ref, res["removed"])
    parent = ["-p", last] if last else []
    res["kit"] = git.run("commit-tree", *parent, "-m", f"Kit files of {name}", "-m",
                         "The kit's files with your names, before they are merged with yours. The next "
                         "update reads them to tell your changes from the kit's.",
                         git.write_tree(pristine)).decode().strip()
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--stage", required=True, type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--base", type=Path)
    a = ap.parse_args()
    try:
        print(json.dumps(update(Git(a.repo), a.ref, a.name, a.stage.resolve(), a.base)))
    except LookupError:
        return NO_BASE
    except Refused as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
