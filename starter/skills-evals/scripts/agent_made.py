#!/usr/bin/env python3
"""agent_made.py — which checks, skills and guidance sections agents
made, and what they did since (the explorer document's `agent_made`).

The fleet guidance's "Turn lessons into checks, skills and guidance" section
(_agent-guidance#451, 2026-11-04) tells every agent to capture a lesson that
could recur as a check first, else a skill, else a guidance section, and to
name each in a commit trailer, `Captures: check|skill|section <id>`. This
module answers the owner's question that came with it: which of those did
agents make, how many, and what did they do.

For every subject the explorer document already lists (`hooks.checks` whose
`where` is `fleet`, `skills`, `guidance.sections`) it finds the commit that
created it, read from local full-history checkouts with `git log`, no network:

  * the oldest commit that added it: a skill's `SKILL.md`
    (`--diff-filter=A`), a section's `## <heading>` line in its file, a check
    id's first appearance under `templates/agent-checks/` (`git log -S`);
  * a `Captures:` trailer naming the subject only when no such commit is
    found. Agents put the trailer on edits too, so it never dates an item that
    has a first appearance (2027-01-01: two sections and three skills read as
    made on the day of an edit).

A section whose first appearance replaced another heading over mostly the
same text is a rename and dates from the older heading. A skill whose first
add is a copy, a rename or a move (the registry restart, ADR 0013;
example-site-platform's copy from example-site-a; guidance text made a skill) takes the
origin traced by hand past it from `evals/agent-made-origins.yml` (method
`traced`), but only while that first add is still the row's `floor` commit;
otherwise the copy stays the floor. Both kinds carry `arrived`: when the item
took its present name or place, `how`, and a sentence on where it came from,
so a page can say "moved" or "renamed" instead of "new".

`unexplained` lists the items that may be older than they are shown, with the
reason (see `unexplained()`); evals/cross-checks.yml opens an issue on any.

The commit's `origin` is `loop`, `agent` or `person`, tested in that order
(skills-evals#1214), because the loop's own work also carries agent marks:

  * `loop`: a loop commit identity (the draft and improve gates'
    `_LOOP_AUTHORS`, or any `[bot]` author), or a commit that reached the
    default branch through a pull request whose head branch starts with one of
    evals/loop-activity.json's `pull_branch_prefixes` (the Fleet worker's
    lesson-check branches commit as Claude). The branch is read from the
    first-parent merge's "Merge pull request #N from <owner>/<branch>" subject;
    a squash merge names no branch and is judged by its author alone;
  * `agent`: author Claude, Claude Code or Codex, or an `Agent:` /
    `Co-Authored-By: Claude|Codex` trailer;
  * `person`: anything else.

Each item's `loop_edits` counts the loop's later changes to it: distinct loop
pull requests (or direct loop commits) that touched a skill's directory, a
line naming a check under templates/agent-checks/, or a section's current
line range, the creating one excluded. The summary sums it per kind. `under_rule` is true when the commit is no
older than the rule: the older of the first commit carrying the section
heading above and the first carrying its predecessor, the routing sentence
"becomes a check first" in "Finding your unknowns" (2026-10-26).

An agent-made item also says WHO chose to make it (`trigger`: `asked` the owner
asked, `approved` the agent proposed it and the owner agreed, `unasked` the
agent's own call) and WHERE its lesson came from (`source`: `session`, or
`memory` for a Claude memory note moved into the repo). Both come from the
creating commit's own trailer, `Captures: <kind> <id> [asked|approved|unasked] [memory]`,
else from evals/agent-made-causes.yml; neither is null ("not yet
classified"), and a non-agent item never has them.

Impact is copied from the same document, never recomputed: a check's 8-week
`window_totals` (runs, blocks) and verdict, a skill's `usage` (`invocations`,
`sessions`, `reads`) and verdict, a section's verdict and runs on its current text.

Nothing personal leaves this module: no author names, emails or commit
messages, only a short sha, a date, an origin class and the subject's id. A
checkout that is missing or shallow gives `origin: null` (unknown), never a
guess.
"""
from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from datetime import datetime, timezone
from pathlib import Path

import loop_activity
import regression_issue
import yaml

#: How an item can have arrived where it is. `copied` and `renamed`: it was in
#: use before, elsewhere or under another name. `moved`: its text was something
#: else before (a guidance section). `ported`: it was drafted elsewhere but
#: never in use there. The last two were not in place before they arrived.
HOWS = ("copied", "renamed", "moved", "ported")
ARRIVED_LATER = ("moved", "ported")
RULE_HEADING = "## Turn lessons into checks, skills and guidance"
RULE_FALLBACK = "becomes a check first"
BASE_MD = "agents-md/base.md"
CHECKS_DIR = "templates/agent-checks"
KINDS = ("check", "skill", "section")
ORIGINS_FILE = Path(__file__).resolve().parent.parent / "evals" / "agent-made-origins.yml"

# Keep in step with the gates' `user.name` (test_loop_identities_match_the_gates).
_LOOP_AUTHORS = frozenset({"skills-evals draft-gate bot", "skills-evals improve-gate bot"})
_MERGE_SUBJECT = re.compile(r"^Merge pull request #\d+ from [^/\s]+/(\S+)")
_AGENT_AUTHORS = frozenset({"claude", "claude code", "codex"})
_AGENT_EMAILS = frozenset({"noreply@anthropic.com"})
_AGENT_TRAILER = re.compile(r"^(agent:\s*\S|co-authored-by:\s*(claude|codex)\b)", re.I | re.M)
_CAPTURES = re.compile(r"^Captures:\s*(check|skill|section)\s+([A-Za-z0-9][A-Za-z0-9._-]*)"
                       r"(?:[ \t]+(asked|approved|unasked))?(?:[ \t]+(memory))?[ \t\r]*$", re.M)
TRIGGERS = ("asked", "approved", "unasked")
SOURCES = ("session", "memory")
_SEP_FIELD, _SEP_REC = "\x1f", "\x1e"
_FORMAT = f"%H{_SEP_FIELD}%an{_SEP_FIELD}%ae{_SEP_FIELD}%cI{_SEP_FIELD}%B{_SEP_REC}"


def _git(repo: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                             text=True, check=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout


def _commits(text: str | None) -> list[dict]:
    """`git log --format=_FORMAT` output as records, oldest last as git gives them."""
    if not text:
        return []
    out = []
    for rec in text.split(_SEP_REC):
        rec = rec.lstrip("\n")
        if not rec:
            continue
        parts = rec.split(_SEP_FIELD, 4)
        if len(parts) != 5:
            continue
        sha, name, email, date, body = parts
        out.append({"sha": sha, "name": name, "email": email, "date": _utc(date), "body": body})
    return out


def _utc(iso: str) -> str:
    """A git `%cI` date as UTC `YYYY-MM-DDTHH:MM:SSZ`, so dates compare as text."""
    return datetime.fromisoformat(iso.strip()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def origin(commit: dict) -> str:
    """`loop`, `agent` or `person` for one commit record; `commit["branch"]`,
    when present, is the head branch of the pull request that merged it."""
    name = commit["name"].strip().lower()
    if name in _LOOP_AUTHORS or name.endswith("[bot]") or loop_branch(commit.get("branch")):
        return "loop"
    if name in _AGENT_AUTHORS or commit["email"].strip().lower() in _AGENT_EMAILS \
            or _AGENT_TRAILER.search(commit["body"]):
        return "agent"
    return "person"


def loop_branch(branch: str | None) -> bool:
    """A loop pull request's head branch (evals/loop-activity.json)."""
    return bool(branch) and loop_activity.pull_in_loop(branch)


@lru_cache(maxsize=None)
def _mainline(repo: Path) -> tuple[frozenset, tuple]:
    """HEAD's first-parent chain: every commit on it (not merged from a
    branch), and its merges oldest first as (sha, subject)."""
    chain = frozenset((_git(repo, "rev-list", "--first-parent", "HEAD") or "").split())
    merges = []
    for line in (_git(repo, "log", "--first-parent", "--merges", "--reverse",
                      f"--format=%H{_SEP_FIELD}%s", "HEAD") or "").splitlines():
        sha, _, subject = line.partition(_SEP_FIELD)
        merges.append((sha, subject))
    return chain, tuple(merges)


def merged_from(repo: Path, sha: str) -> str | None:
    """The head branch of the pull request whose merge brought `sha` onto
    HEAD's first-parent chain, or None (a direct or squashed commit).

    `--first-parent --ancestry-path` together select nothing on current Git,
    so the merge is the oldest first-parent merge among `sha`'s descendants."""
    chain, merges = _mainline(repo)
    if sha in chain:
        return None
    below = set((_git(repo, "rev-list", "--ancestry-path", "--merges", f"{sha}..HEAD")
                 or "").split())
    subject = next((subj for m, subj in merges if m in below), "")
    found = _MERGE_SUBJECT.match(subject)
    return found.group(1) if found else None


def _with_branch(repo: Path, commit: dict | None) -> dict | None:
    if commit is not None and "branch" not in commit:
        commit["branch"] = merged_from(repo, commit["sha"])
    return commit


def loop_edits(repo: Path, creator: dict | None, *log_args: str) -> int:
    """Distinct loop pull requests (or direct loop commits) among the commits
    `git log <log_args>` selects, not counting the one that created the subject."""
    units = set()
    skip = None
    if creator is not None:
        skip = creator.get("branch") or creator["sha"]
    for c in _commits(_git(repo, "log", "--no-merges", f"--format={_FORMAT}", *log_args)):
        _with_branch(repo, c)
        unit = c["branch"] or c["sha"]
        if unit != skip and origin(c) == "loop":
            units.add(unit)
    return len(units)


def usable(repo: Path | None) -> bool:
    """A full-history git checkout: a shallow one would date everything to its cut."""
    if repo is None or not Path(repo).is_dir():
        return False
    return (_git(repo, "rev-parse", "--is-shallow-repository") or "").strip() == "false"


def captures(repo: Path) -> dict:
    """{(kind, id): oldest commit record} for every `Captures:` trailer in the repo."""
    found: dict = {}
    for c in _commits(_git(repo, "log", "--no-merges", f"--format={_FORMAT}")):
        for kind, ident, trigger, memory in _CAPTURES.findall(c["body"]):
            found[(kind, ident)] = {**c, "trigger": trigger or None, "memory": bool(memory)}  # git lists newest first: the last write is the oldest
    return found


def first(repo: Path, *args: str) -> dict | None:
    """The oldest non-merge commit `git log <args>` selects, or None."""
    found = _commits(_git(repo, "log", "--no-merges", f"--format={_FORMAT}", *args))
    return found[-1] if found else None


def rule_since(guidance: Path) -> str | None:
    """When the guidance first told agents to route a lesson to a check, skill
    or section: the older of the routing sentence and the section heading."""
    dates = [c["date"] for c in (first(guidance, "-S", n, "--", BASE_MD)
                                 for n in (RULE_HEADING, RULE_FALLBACK)) if c]
    return min(dates) if dates else None


def _cause_rows(rows: list | None) -> dict:
    """{(kind, id): (trigger, source)} from the causes file's rows; a row with
    an unknown kind, trigger or source is skipped, never an error."""
    out: dict = {}
    for r in rows or []:
        if isinstance(r, dict) and r.get("kind") in KINDS and isinstance(r.get("id"), str) \
                and r.get("trigger") in TRIGGERS and r.get("source") in SOURCES:
            out[(r["kind"], r["id"])] = (r["trigger"], r["source"])
    return out


def _cause(kind: str, ident: str, commit: dict, causes: dict) -> tuple:
    """(trigger, source) for an agent-made item: a trigger word in the creating
    commit's own trailer (with `memory`, source memory) beats the causes file's
    row. A trailer on a later edit says why the edit was made, so it is not read."""
    for k, i, trigger, memory in _CAPTURES.findall(commit["body"]):
        if (k, i) == (kind, ident) and trigger:
            return trigger, "memory" if memory else "session"
    return causes.get((kind, ident), (None, None))


def _record(kind: str, ident: str, commit: dict | None, method: str, rule: str | None,
            impact: dict, causes: dict | None = None, edits: int | None = None) -> dict:
    if commit is None:
        return {"kind": kind, "id": ident, "origin": None, "created": None, "commit": None,
                "method": None, "under_rule": None, "trigger": None, "source": None,
                "loop_edits": edits, "impact": impact}
    who = origin(commit)
    trigger, source = _cause(kind, ident, commit, causes or {}) if who == "agent" \
        else (None, None)
    return {"kind": kind, "id": ident, "origin": who, "created": commit["date"],
            "commit": commit["sha"][:12], "method": method,
            "under_rule": commit["date"] >= rule if rule else None,
            "trigger": trigger, "source": source, "loop_edits": edits, "impact": impact}


def _section_range(repo: Path, heading: str, path: str) -> str | None:
    """`a,b` lines of `## heading` through the line before the next `## ` in
    HEAD's copy of `path`, for `git log -L`."""
    text = _git(repo, "show", f"HEAD:{path}")
    if text is None:
        return None
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    try:
        start = lines.index(f"## {heading}") + 1
    except ValueError:
        return None
    end = next((n for n in range(start + 1, len(lines) + 1) if lines[n - 1].startswith("## ")),
               len(lines) + 1) - 1
    return f"{start},{end}"


def _sections(text: str | None) -> dict:
    """{heading: body} of a Markdown text's `## ` sections."""
    out: dict = {}
    heading = None
    for line in (text or "").split("\n"):
        if line.startswith("## "):
            heading = line[3:].strip()
            out[heading] = []
        elif heading is not None:
            out[heading].append(line)
    return {h: "\n".join(lines) for h, lines in out.items()}


def _phrases(text: str) -> set:
    """Every run of five words in `text`, lower case."""
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i:i + 5]) for i in range(len(words) - 4)}


#: The share of a new section's five-word runs found under a heading the same
#: commit removed, from which it is that section renamed.
RENAME_SHARE = 0.5


def section_first(repo: Path, heading: str, path: str) -> tuple[dict | None, dict | None]:
    """(creating commit, `arrived`) for a section: the commit where its heading
    first appeared, followed back through renames. `arrived` is None for a
    section that always had its present heading, and carries the newest rename."""
    arrived = None
    seen = {heading}
    while True:
        commit = first(repo, "-S", f"## {heading}", "--", path)
        if commit is None:
            return None, None
        now = _sections(_git(repo, "show", f"{commit['sha']}:{path}"))
        before = _sections(_git(repo, "show", f"{commit['sha']}^:{path}"))
        mine = _phrases(now.get(heading, ""))
        shares = [(len(mine & _phrases(body)) / len(mine), old) for old, body in before.items()
                  if mine and old not in now and old not in seen]
        share, old = max(shares, default=(0, None))
        if old is None or share < RENAME_SHARE:
            return commit, arrived
        arrived = arrived or {"at": commit["date"], "how": "renamed",
                              "why": f'Renamed from "{old}".', "url": None}
        seen.add(old)
        heading = old


def load_traced(path: Path = ORIGINS_FILE) -> dict:
    """{(registry, skill): row} from evals/agent-made-origins.yml."""
    rows = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("skills") or []
    out = {}
    for r in rows:
        if r.get("origin") not in ("agent", "loop", "person", None):
            raise ValueError(f"{path.name}: {r.get('skill')}: bad origin {r.get('origin')!r}")
        if r.get("how", "copied") not in HOWS:
            raise ValueError(f"{path.name}: {r.get('skill')}: bad how {r.get('how')!r}")
        out[(r["registry"], r["skill"])] = r
    return out


def load_confirmed_new(path: Path = ORIGINS_FILE) -> frozenset:
    """{(kind, id)} that evals/agent-made-origins.yml's `confirmed_new` says
    were looked at and are new, whatever `unexplained()` suspects."""
    rows = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("confirmed_new") or []
    return frozenset((r["kind"], r["id"]) for r in rows)


def _apply_traced(item: dict, row: dict | None, rule: str | None,
                  public: frozenset | None) -> None:
    """Replace a skill's first-add answer with its traced origin, when that
    first add is still the copy or rename the row was traced past. A commit
    in a repository not on the `public` list is left out, with its name."""
    if row is None or not item["commit"] or item["commit"] != str(row["floor"])[:12]:
        return
    arrived = {"at": item["created"], "how": row.get("how", "copied"),
               "why": row.get("why"), "url": row.get("url")}
    created = row.get("created")
    shown = row.get("repo") in (public or frozenset())
    item.update({"origin": row.get("origin"), "created": created,
                 "commit": row.get("commit") if shown else None, "method": "traced",
                 "under_rule": created >= rule if created and rule else None,
                 "arrived": arrived})
    if item["origin"] != "agent":
        item.update({"trigger": None, "source": None})
    if shown:
        item["repo"] = row["repo"]


#: A sentence end: . ! or ? before a space and a capital (an opening quote
#: or bracket allowed), unless it closes an abbreviation such as "e.g.".
_SENTENCE_END = re.compile(r"(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bvs)(?<!\bcf)[.!?](?=\s+[\"'(\[]?[A-Z])")


def _known_runs(impact: dict) -> int:
    """A check's runs, or the counted part when CI's runs make the total unknown."""
    runs = impact.get("runs")
    return runs if isinstance(runs, int) else (impact.get("runs_counted") or 0)


def first_sentence(text: str | None) -> str | None:
    """The first sentence of a description (a skill's carries trigger phrases
    after it); None for no text."""
    t = (text or "").strip()
    if not t:
        return None
    m = _SENTENCE_END.search(t)
    return t[:m.end()] if m else t


def build(doc: dict, guidance: Path | None, registries: dict, manifest: list | None,
          causes: list | None = None, traced: dict | None = None,
          public: frozenset | None = None, new: frozenset | None = None) -> dict:
    """The `agent_made` block for an explorer document `doc`.

    `guidance` is the _agent-guidance checkout; `registries` maps a registry
    name to its checkout path; `manifest` is agents-md/eval-coverage.yml's rows.
    Any of them missing or shallow leaves those subjects' origin unknown.
    `causes` is evals/agent-made-causes.yml's rows (kind, id, trigger, source).
    `traced` is load_traced()'s map; None reads the repository's file.
    `public` is the public repositories' names: a traced commit elsewhere is
    published without its sha or repository.
    `new` is load_confirmed_new()'s set; None reads the repository's file.
    Each item's `what` is what it enforces: a check's or section's
    description (_agent-guidance's descriptions files), or the first sentence
    of a skill's, from `doc`.
    `unmatched_captures` is, per repository, how many `Captures:` trailers
    name no subject listed in `doc` (which this block cannot date or count).
    """
    cause = _cause_rows(causes)
    traced = load_traced() if traced is None else traced
    new = load_confirmed_new() if new is None else new
    g_ok = usable(guidance)
    rule = rule_since(guidance) if g_ok else None
    g_caps = captures(guidance) if g_ok else {}
    reg_ok = {name: Path(path) for name, path in registries.items() if usable(Path(path))}
    reg_caps = {name: captures(path) for name, path in reg_ok.items()}
    items: list[dict] = []
    added: dict = {}  # (kind, id): the commit each item was dated from

    for chk in (doc.get("hooks") or {}).get("checks") or []:
        if chk.get("where") != "fleet":
            continue
        ident = chk["name"]
        totals = chk.get("window_totals") or {}
        # `runs` is None when a CI run counts no executions (CI counts only
        # blocks); `runs_counted` is what the counting sources add up to.
        impact = {"runs": totals.get("invocations"), "runs_counted": totals.get("invocations_counted"),
                  "blocked": totals.get("blocked"), "verdict": chk.get("verdict")}
        commit = first(guidance, "-S", ident, "--", CHECKS_DIR) if g_ok else None
        commit, method = (commit, "first-appearance") if commit else (g_caps.get(("check", ident)), "trailer")
        edits = None
        if g_ok:
            _with_branch(guidance, commit)
            edits = loop_edits(guidance, commit, "-G", ident.replace(".", r"\."), "--", CHECKS_DIR)
        items.append(_record("check", ident, commit, method, rule, impact, cause, edits))
        if commit:
            added[("check", ident)] = commit
        items[-1]["what"] = chk.get("description") or None

    for sk in doc.get("skills") or []:
        ident, reg = sk["name"], sk.get("registry")
        usage = sk.get("usage") or {}
        impact = {"invocations": usage.get("invocations"),
                  "sessions": usage.get("sessions"), "reads": usage.get("reads"),
                  "verdict": sk.get("verdict")}
        commit = first(reg_ok[reg], "--diff-filter=A", "--", f"plugins/*/skills/{ident}/SKILL.md",
                       f"skills/{ident}/SKILL.md") if reg in reg_ok else None
        commit, method = (commit, "first-add") if commit else \
            ((reg_caps.get(reg) or {}).get(("skill", ident)), "trailer")
        edits = None
        if reg in reg_ok:
            _with_branch(reg_ok[reg], commit)
            edits = loop_edits(reg_ok[reg], commit, "--",
                               f":(glob)plugins/*/skills/{ident}/**", f"skills/{ident}/")
        items.append(_record("skill", ident, commit, method, rule, impact, cause, edits))
        if commit:
            added[("skill", ident)] = commit
        _apply_traced(items[-1], traced.get((reg, ident)), rule, public)
        items[-1]["what"] = first_sentence(sk.get("description"))
        items[-1]["entry"] = entry(items[-1], sk)

    files = {r["id"]: r.get("file", BASE_MD) for r in (manifest or [])
             if isinstance(r, dict) and "id" in r}
    for sec in (doc.get("guidance") or {}).get("sections") or []:
        ident = sec["id"]
        impact = {"verdict": sec.get("verdict"), "current_text_runs": sec.get("current_text_runs")}
        commit, arrived = section_first(guidance, sec["heading"], files.get(ident, BASE_MD)) \
            if g_ok and sec.get("heading") else (None, None)
        commit, method = (commit, "first-appearance") if commit else (g_caps.get(("section", ident)), "trailer")
        edits = None
        if g_ok:
            _with_branch(guidance, commit)
            path = files.get(ident, BASE_MD)
            span = _section_range(guidance, sec.get("heading") or "", path)
            edits = loop_edits(guidance, commit, "-s", "-L", f"{span}:{path}") if span else 0
        items.append(_record("section", ident, commit, method, rule, impact, cause, edits))
        if commit:
            added[("section", ident)] = commit
        items[-1]["what"] = sec.get("description") or None
        if arrived:
            items[-1]["arrived"] = arrived
        items[-1]["entry"] = entry(items[-1], sec)

    items.sort(key=lambda i: (KINDS.index(i["kind"]), i["id"]))
    # Trailers that name no listed subject are not counted above; say how many
    # there are per repository (#1247). A repository that is unusable is absent.
    listed = {("check", c["name"]) for c in (doc.get("hooks") or {}).get("checks") or []
              if c.get("where") == "fleet"}
    listed |= {("section", sec["id"]) for sec in (doc.get("guidance") or {}).get("sections") or []}
    unmatched = {"guidance": len(set(g_caps) - listed)} if g_ok else {}
    for name, caps in reg_caps.items():
        skills = {("skill", sk["name"]) for sk in doc.get("skills") or [] if sk.get("registry") == name}
        unmatched[name] = len(set(caps) - skills)
    return {"rule_since": rule, "items": items, "summary": summarize(items),
            "unmatched_captures": dict(sorted(unmatched.items())),
            "unexplained": unexplained(items, added, doc, traced, new)}


#: How a changes list names an item that arrived rather than being made there.
_ARRIVED_LABELS = {("moved", "skill"): "Moved into a skill", ("ported", "skill"): "Brought-over skill",
                   ("copied", "skill"): "Copied skill", ("renamed", "skill"): "Renamed skill",
                   ("renamed", "section"): "Renamed guidance section"}


def entry(item: dict, subject: dict) -> dict:
    """{at, label, why, url}: how a list of changes shows a skill or section.
    Every claim is read from the data: one that existed before says where it
    came from, and a new one says who added it and what its evals say."""
    arrived = item.get("arrived")
    if arrived:
        return {"at": arrived["at"], "label": _ARRIVED_LABELS[(arrived["how"], item["kind"])],
                "why": arrived["why"] or "It existed before, in another place.", "url": arrived["url"]}
    if subject.get("verdict") in regression_issue.DECIDED:
        evals = "its evals have decided it"
    elif subject.get("runs") in (0, []):  # a skill counts its runs, a section lists them
        evals = "no eval run is on record yet"
    else:
        evals = "its eval runs have not decided it yet"
    who = {"loop": "the loop", "agent": "an agent", "person": "a person"}.get(item["origin"])
    return {"at": item["created"], "label": "New skill" if item["kind"] == "skill" else "New guidance section",
            "why": f"Added by {who}; {evals}." if who else None, "url": None}


#: A commit title that says its item already existed somewhere.
_ARRIVAL_TITLE = re.compile(r"\b(mov(?:e|es|ed|ing)|port(?:s|ed|ing)?|renam(?:e|es|ed|ing)|cop(?:y|ies|ied)"
                            r"|carr(?:y|ies|ied)|extract(?:s|ed)?|split|retired registry)\b", re.I)
#: The same claim in a commit's text, tied to a skill or the guidance.
_ARRIVAL_BODY = re.compile(r"\b(?:moves?|moved|ports?|ported|renamed?|copied)\b[^.;]{0,80}"
                           r"\b(?:into a skill|from the guidance|retired registry|from \S*agentskills)", re.I)
#: The share of two names' words in common from which they may be one subject.
NAME_SHARE = 0.6


def _alike(a: str, b: str) -> bool:
    x, y = set(a.lower().split("-")), set(b.lower().split("-"))
    return len(x & y) / len(x | y) >= NAME_SHARE


def unexplained(items: list[dict], added: dict, doc: dict, traced: dict,
                confirmed: frozenset) -> list[dict]:
    """The items that may be older than they are shown and have no `arrived`
    to say so: [{kind, id, reason}], where `reason` is the first that holds:

      * `dated-by-trailer`: no first appearance was found, so the date is a
        trailer's, which an edit can carry;
      * `trace-row-unused`: evals/agent-made-origins.yml has a row for it whose
        `floor` is no longer the first add, so the copy's date is shown;
      * `commit-says-moved`: the commit it is dated from says it moved, renamed,
        ported or copied something (skills and sections);
      * `name-seen-before`: a skill named like an older guidance section or a
        removed skill.

    Fix one by adding its row to evals/agent-made-origins.yml, or, when it is
    new after all, listing it under `confirmed_new` there."""
    sections = {i["id"]: i["created"] for i in items if i["kind"] == "section" and i["created"]}
    gone = [r["name"] for r in doc.get("removed_skills") or [] if isinstance(r, dict) and r.get("name")]
    out = []
    for i in items:
        key = (i["kind"], i["id"])
        commit = added.get(key)
        if commit is None or i.get("arrived") or key in confirmed:
            continue
        title, _, body = commit["body"].partition("\n")
        reason = None
        if i["method"] == "trailer":
            reason = "dated-by-trailer"
        elif i["kind"] == "skill" and any(name == i["id"] for _reg, name in traced):
            reason = "trace-row-unused"
        elif i["kind"] != "check" and (_ARRIVAL_TITLE.search(title)
                                       or _ARRIVAL_BODY.search(" ".join(body.split()))):
            reason = "commit-says-moved"
        elif i["kind"] == "skill" and (
                any(_alike(i["id"], s) and when < i["created"] for s, when in sections.items())
                or any(_alike(i["id"], name) for name in gone)):
            reason = "name-seen-before"
        if reason:
            out.append({"kind": i["kind"], "id": i["id"], "reason": reason})
    return out


def summarize(items: list[dict]) -> dict:
    """Counts by kind and origin, and the agent-made items' summed impact."""
    out: dict = {}
    for kind in KINDS:
        mine = [i for i in items if i["kind"] == kind]
        agent = [i for i in mine if i["origin"] == "agent"]
        counts = {o: sum(1 for i in mine if i["origin"] == o) for o in ("agent", "loop", "person")}
        counts["unknown"] = sum(1 for i in mine if i["origin"] is None)
        verdicts: dict = {}
        for i in agent:
            v = i["impact"].get("verdict") or "none"
            verdicts[v] = verdicts.get(v, 0) + 1
        triggers = {t: sum(1 for i in agent if i["trigger"] == t) for t in TRIGGERS}
        triggers["unknown"] = sum(1 for i in agent if i["trigger"] is None)
        row = {"total": len(mine), "by_origin": counts,
               "agent_triggers": triggers,
               "agent_from_memory": sum(1 for i in agent if i["source"] == "memory"),
               "loop_edits": sum(i.get("loop_edits") or 0 for i in mine),
               "agent_under_rule": sum(1 for i in agent if i["under_rule"]),
               "agent_verdicts": dict(sorted(verdicts.items()))}
        if kind == "check":
            # Summed over checks: one hook run runs every check, so this
            # counts check executions, not hook runs; the page says so.
            # A check CI ran has no full count; its counted runs stand in.
            row["agent_runs"] = sum(_known_runs(i["impact"]) for i in agent)
            row["agent_blocked"] = sum(i["impact"].get("blocked") or 0 for i in agent)
        if kind == "skill":
            # Uses, not calls (skills-evals#1491): the sessions that called the
            # skill (its calls, in a document older than `sessions`), plus reads.
            row["agent_invocations"] = sum((i["impact"].get("sessions")
                                            or i["impact"].get("invocations") or 0)
                                           + (i["impact"].get("reads") or 0) for i in agent)
        out[kind] = row
    return out
