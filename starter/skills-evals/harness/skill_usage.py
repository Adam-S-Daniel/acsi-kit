#!/usr/bin/env python3
"""The weekly usage file `usage/weekly-local.json`: its schema, and the reader
the improvement planner calls.

`scripts/model_usage_census.py --weekly-out` writes it and
`scripts/publish_usage_census.sh` publishes it on the `persistent/eval-results`
branch (see `evals/usage/CENSUS.md`). The planner reads it through `load`,
`is_fresh` and `weight`, so a skill used often is improved first.

THE SCHEMA LIVES HERE, and only here: the census builds every row with
`row()` (or `hook_row()`) and every document with `document()`. The file
holds rows of more than one kind, so the reader ignores any kind it is not
asked about.

    {"generated_at": "2026-09-04T12:00:00Z", "schema": 1,
     "sources": [{"surface": "local", "scope": "transcripts",
                  "from": "<window start>Z", "to": "<now>Z",
                  "sessions_scanned": n}],
     "rows": [{"week": "2026-08-31", "kind": "skill", "name": "<name|other>",
               "repo": null, "surface": "local", "invocations": n,
               "sessions": n, "blocked": null, "overridden": null,
               "outcome": null, "runner": null}]}

A `hook` row counts local git-hook runs from the agent-checks log: `name`
is a check id (or `other`, or `all` for every run that week), `repo` an
allowlisted public `owner/name`, `other` or null, `invocations` the runs in
which the check ran and `blocked` the runs in which it failed; `sessions` is
null; `runner` is the first 12 hex of the runner's digest, or null when the
log line had none (an absent `runner` reads as unknown, since rows written
elsewhere omit it). Non-hook rows carry `runner: null`. A `guidance` row
counts sessions per loaded-guidance state (`name` is
`full`, `stub-only`, `neither` or `unknown`; `invocations` is null). A
`listing` row counts local sessions by how their first skill listing read
(`name` is `full`, `truncated` or `unknown`; `invocations` is null):
`truncated` means Claude Code's listing budget cut descriptions, so some
skills were listed by name only and could rarely trigger (#668). A second source, `scope: "hooks"` with `runs_scanned`, is present only
when a hook log was read, so an absent one means unknown, not zero. A hook
source may carry `left_out_runs`, {ISO week: runs}: the runs of listed
automated publishers, which are in no row and not in its count. Absent means
no list was read.

CLOUD HOOK rows (cloud sessions' agent-checks runs) have the shape of the local
`hook` rows above, with `surface: "cloud"`: one row per (week, check id,
repo, runner) and an `all` row per week, `invocations` the runs in which the
check ran and `blocked` the runs in which it failed. They come from the
`events/<YYYY-MM>/cloud-hooks/<16 hex>.jsonl` records a cloud session's Stop
hook uploads to the private `persistent/usage-events` branch, never from a
log read here. Their source, `scope: "hook-records"` with `surface: "cloud"`
and `records_scanned` (the distinct runs counted), is present only when at
least one such record exists; its `from` is the later of the census window's
start and the Monday of the earliest record's week, so coverage before the
first record is unknown, not zero. A reader that finds no such source must
read cloud hook runs as not counted, never as zero.

CLOUD GUIDANCE rows come from the records cloud sessions write to the private
`persistent/usage-events` branch, never from a transcript: a `guidance` row
with `surface: "cloud"` (`name` is the state, or `invalid`) and a
`guidance-check` row with `surface: "cloud"` (`name` is `match`, `mismatch`,
`none`, `absent` or `unknown`), each counting sessions, `invocations` null. A
`guidance-check` row is a second view of the SAME sessions, so a sum of
sessions over week and surface leaves it out. Their source,
`scope: "guidance-records"` with `surface: "cloud"`, `records_scanned` (the
distinct sessions counted) and a `from` that is a week boundary, is present
only when the branch was read; its `from` is the later of the census window's
start and the Monday of the earliest record's week, because the records carry
no promise of coverage before the first one: coverage is unknown, not zero.
The registry commit a session installed is not recorded (`registry_sha` is
always null); a per-source install record is a follow-up.

LOADED SKILL COPIES (#562, 2026-11-02): a `skill-digest` row counts the
local uses of one allowlisted skill, in one week, by which copy the session
loaded: `digest` is the first 12 hex of the lock digest
(`harness/skill_digest.py`) or `unknown:<reason>` (`UNKNOWN_REASONS`, a fixed
list: a new reason is a schema change), `repo` the canonical `owner/repo` of
a `private: false` registry or null, `invocations` the uses and `sessions` the
distinct sessions; `digest` exists on this kind only. A prefix is published
only when the content once existed on a public branch of that registry (see
`scripts/model_usage_census.py`). For every published name and every week on
or after its source's `from`, the `skill-digest` invocations sum to the
`skill` row's. Their source is `scope: "skill-records"` with
`events_scanned` (the uses counted); absent means unknown, not zero.
`check_public` is the last gate before the file is published.

CLOUD `skill-digest` rows (#562 PR B) have `surface: "cloud"` and their own
`skill-records` source with `surface: "cloud"`. They count the uses cloud
sessions uploaded (one per distinct id, a use also recorded locally counted
only as local), so for each name and week their invocations equal the
distinct cloud ids counted. Coverage is records seen, never complete: uses
after a session's last successful upload are lost with the container. There
are no cloud `skill` rows, so no sum rule ties them to one.

SKILL READS (the owner, 2026-11-15): a session that reads `SKILL.md`, or any other
file inside an INSTALLED copy of a skill (`~/.claude/skills/<name>/`, a
project's `.claude/skills/<name>/`, or a plugin copy under `.claude/plugins/`),
used that skill even with no Skill tool call. A `skill-read` row counts those
sessions: `name` keyed as a `skill` row's, `invocations` and `sessions` both
the number of sessions with a read use that week (at most one per session and
skill, in the week of its first read), on `surface` local (transcripts) or
cloud (the shards' `skill-read` lines, under the cloud `skill-records`
source). A session that also called the skill counts only the call, so a
`skill-read` row never repeats a `skill` or cloud `skill-digest` use, and
`weight` adds both. A registry checkout is maintenance, never a read use.

SKILL SURFACES (2026-12-08): a `skill-surface` row, one per (week, surface),
counts local sessions by the surface they ran on (`harness/session_surface.py`
owns the ids and the rules): `name` is a surface id or `scheduled-other`,
`sessions` the sessions that began that week (a subagent transcript joins its
parent and is not a session) and `invocations` the sessions among them that
used a skill, counting only EFFECTIVE Skill tool calls (not the orchestration
skills `launch-top-level-claude-session`, `schedule`, `loop`). A
`skill-surface-raw` row has the same shape but counts every Skill call, so
the orchestration skills too; it is a second view of the same sessions, so
never sum the two kinds. `desktop-scheduled`, `harness` and `scheduled-other`
(a session whose first prompt opens with `<scheduled-task` on any other
surface) are EXCLUDED from rates by default: every reader goes through
`surface_rates`, which leaves them out unless `include_excluded=True`, and
sums sessions and used over any set of weeks before dividing, so rates are
comparable per ISO week and over a period. Typed slash commands are not Skill
tool calls and are not counted here. The names are a fixed vocabulary; no cwd,
prompt or id is published.

`week` is the Monday (UTC) of the ISO week. Rows are sorted by week, kind,
name, repo. `sessions` is the number of distinct sessions that invoked the name
that week (a subagent transcript joins its parent and is not a session);
`sessions_scanned` is how many transcript files were read inside the window.
Neither carries an id.

UNKNOWN IS NOT ZERO. `weight()` returns None when there is no census or it is
stale, and 0 only when a fresh census saw no invocation of the skill. A skill
name is matched by its BASENAME (`skill_basename`): a census row may carry a
plugin prefix (`acsi-coding-anywhere:debug-github-workflows`) and the registry
lists the bare name. A
planner that read a missing census as "nobody uses anything" would rank every
skill last on the strength of a machine that did not run.

Stdlib only, no network; the caller supplies `now`.

`guidance-version` rows (skills-evals#1223) say, per week, surface (`local` or
`cloud`) and entrypoint (`name`: a fixed enum, `other` or `unknown`), how many
full-guidance sessions loaded the current base.md (`outcome: "current"`) or an
older one (`"older"`, a version known to be superseded; a version that cannot
be told from older, such as a surface ahead of the cloud, is left out); the
version id is never published. Their source,
`scope: "guidance-versions"`, carries `changed_at` (when the current version
was first seen in any record) and each surface's `newest` reading over the
last 7 days, which the explorer turns into an alert two days after the change.
"""

from __future__ import annotations

import functools
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from session_surface import EXCLUDED_ROW_NAMES, ROW_NAMES
from timeweeks import parse_ts, week_monday, window_weeks

SCHEMA = 1
SURFACE_LOCAL = "local"
SURFACE_CLOUD = "cloud"
#: Kinds that count sessions: their invocations are always null.
SESSION_KINDS = ("guidance", "guidance-check", "listing", "guidance-version")
#: The session kinds of the cloud `guidance-records` source, which are the only
#: ones `carry` may copy when the private store is unreadable. The
#: `guidance-version` rows belong to their own source (`VERSION_SCOPE`), which
#: is never carried, so carrying them would publish rows with no source.
CARRIED_SESSION_KINDS = ("guidance", "guidance-check", "listing")
#: The source that says whether a base.md change has reached each surface
#: (skills-evals#1223): `changed_at`, and per surface the newest full
#: session's `newest` reading, `current` or `older`.
VERSION_SCOPE = "guidance-versions"
VERSION_OUTCOMES = ("current", "older")
CLOUD_SCOPE = "guidance-records"
#: The source of the cloud `hook` rows: present only when hook records exist.
CLOUD_HOOK_SCOPE = "hook-records"
#: The cloud source's flag: its records say which sessions had the registry
#: installed and a full listing. Absent means cloud exposure is unknown.
LISTING_RECORDED = "listing_recorded"
#: The local transcripts source's list of the skill names the census counts
#: by name; any other skill is counted under `other` and so reads as 0 uses.
TRACKED_FIELD = "skill_keys"
#: #562: the source of the `skill-digest` rows, one per surface.
DIGEST_SCOPE = "skill-records"
DIGEST_KIND = "skill-digest"
#: Sessions that read an installed copy of a skill without calling it.
READ_KIND = "skill-read"
#: Sessions by surface that used a skill (effective calls only), and the same
#: counting every Skill call. Rows of both kinds have `sessions` >= `invocations`.
SURFACE_KIND = "skill-surface"
SURFACE_RAW_KIND = "skill-surface-raw"
#: Why a `skill-digest` row names no prefix. The first eight are the private
#: records' `DIGEST_NULL_REASONS` (scripts/model_usage_census.py; a test keeps
#: them equal); the last three are decided when the rows are built. Fixed: a
#: new reason is a schema change, never a free string from a record.
UNKNOWN_REASONS = ("no-base-dir", "builtin", "outside-known-roots", "gone",
                   "changed-since-load", "refused-by-registry-rules", "too-large",
                   "bad-name", "conflict", "unlisted-registry", "unverified-commit")
_PREFIX_RE = re.compile(r"[0-9a-f]{12}")
#: Any hex run longer than a published prefix: a full digest, a commit, a
#: session id's hex. Nothing in the file may carry one (#562).
_LONG_HEX_RE = re.compile(r"[0-9a-fA-F]{13,}")
ROW_FIELDS = ("week", "kind", "name", "repo", "surface", "invocations",
              "sessions", "blocked", "overridden", "outcome", "runner")
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def row(iso_week_label: str, kind: str, name: str, invocations: int,
        sessions: int) -> dict:
    """One local row; the fields this census does not know are null."""
    return {"week": week_monday(iso_week_label), "kind": kind, "name": name,
            "repo": None, "surface": SURFACE_LOCAL, "invocations": invocations,
            "sessions": sessions, "blocked": None, "overridden": None,
            "outcome": None, "runner": None}


def read_row(week_monday_text: str, name: str, sessions: int,
             surface: str = SURFACE_LOCAL) -> dict:
    """One `skill-read` row: `sessions` sessions in the week starting
    `week_monday_text` used skill `name` only by reading its installed files,
    on `surface`. Each session is one use, so `invocations` equals `sessions`."""
    return {"week": week_monday_text, "kind": READ_KIND, "name": name, "repo": None,
            "surface": surface, "invocations": sessions, "sessions": sessions,
            "blocked": None, "overridden": None, "outcome": None, "runner": None}


def surface_row(iso_week_label: str, name: str, sessions: int, used: int,
                raw: bool = False) -> dict:
    """One `skill-surface` row (`skill-surface-raw` when `raw`): of `sessions`
    sessions on surface `name` that week, `used` called a skill."""
    return {**row(iso_week_label, SURFACE_RAW_KIND if raw else SURFACE_KIND, name,
                  used, sessions)}


def hook_row(iso_week_label: str, name: str, repo: str | None, runs: int,
             blocked: int, runner: str | None = None,
             surface: str = SURFACE_LOCAL) -> dict:
    """One hook row: runs in which check `name` ran, and failed, by the runner
    build `runner` (12 hex of its digest, None when unknown), on `surface`
    (local, or cloud for the records a cloud session uploaded)."""
    return {**row(iso_week_label, "hook", name, runs, None), "repo": repo,
            "blocked": blocked, "runner": runner, "surface": surface}


def guidance_row(iso_week_label: str, state: str, sessions: int,
                 surface: str = SURFACE_LOCAL) -> dict:
    """One guidance row: `sessions` sessions that week whose loaded memory
    was in `state` (full, stub-only, neither or unknown; a cloud row may also
    be `invalid`, or `opted-out`: a stub-only session whose environment set
    FLEET_GUIDANCE_SKIP on purpose), on `surface`."""
    return {**row(iso_week_label, "guidance", state, None, sessions),
            "surface": surface}


def listing_row(iso_week_label: str, state: str, sessions: int,
                surface: str = SURFACE_LOCAL) -> dict:
    """One listing row: `sessions` sessions that week whose first skill
    listing was `state` (full, truncated or unknown), on `surface`. A cloud
    row is written only for the state `full`, and counts the sessions whose
    record shows the acsi-agentskills registry installed AND a full listing
    (see `exposure_by_surface`)."""
    return {**row(iso_week_label, "listing", state, None, sessions), "surface": surface}


def guidance_version_row(iso_week_label: str, surface: str, entrypoint: str,
                         outcome: str, sessions: int) -> dict:
    """One `guidance-version` row: `sessions` full-guidance sessions that week
    on `surface` (local or cloud), started from `entrypoint` (a fixed enum,
    never a free string), whose loaded base.md version was `outcome`
    (`current` or `older` than the current base.md). The version id itself is
    never published."""
    return {**row(iso_week_label, "guidance-version", entrypoint, None, sessions),
            "surface": surface, "outcome": outcome}


def version_source(floor: datetime, now: datetime, changed_at: datetime | None,
                   surfaces: list[dict]) -> dict:
    """The source of the `guidance-version` rows. `changed_at` is when the
    current base.md version was first seen in any record (None: no current
    version could be told). `surfaces` lists {surface, name, newest} for each
    surface and entrypoint with a full session in the last seven days."""
    return {"surface": SURFACE_LOCAL, "scope": VERSION_SCOPE,
            "from": floor.strftime(STAMP), "to": now.strftime(STAMP),
            "changed_at": None if changed_at is None else changed_at.strftime(STAMP),
            "surfaces": surfaces}


def guidance_check_row(iso_week_label: str, result: str, sessions: int) -> dict:
    """One cloud guidance-check row: `sessions` sessions that week whose
    check value report was `result` (match, mismatch, none, absent or unknown)."""
    return {**guidance_row(iso_week_label, result, sessions, SURFACE_CLOUD),
            "kind": "guidance-check"}


def digest_row(week_monday_text: str, name: str, repo: str | None, digest: str,
               invocations: int, sessions: int, surface: str = SURFACE_LOCAL) -> dict:
    """One `skill-digest` row (#562): `invocations` uses of `name` in the week
    starting `week_monday_text` whose session loaded the copy `digest` (12
    hex, or `unknown:<reason>`), in `sessions` distinct sessions."""
    return {"week": week_monday_text, "kind": DIGEST_KIND, "name": name, "repo": repo,
            "surface": surface, "invocations": invocations, "sessions": sessions,
            "digest": digest, "blocked": None, "overridden": None, "outcome": None,
            "runner": None}


def digest_source(floor: datetime, now: datetime, events_scanned: int,
                  surface: str = SURFACE_LOCAL) -> dict:
    """The source of the `skill-digest` rows: `from` is the floor (no week
    before it has rows), `events_scanned` the uses counted on or after it."""
    return {"surface": surface, "scope": DIGEST_SCOPE, "from": floor.strftime(STAMP),
            "to": now.strftime(STAMP), "events_scanned": events_scanned}


def add_rows(doc: dict, rows: list[dict], source: dict) -> None:
    """Add `rows` and their `source` to a built document, keeping the order."""
    doc["sources"].append(source)
    doc["rows"] = sorted(doc["rows"] + rows, key=_sort_key)


def cloud_source(window_from: datetime, now: datetime, records_scanned: int,
                 listing_recorded: bool = False) -> dict:
    """The source of the cloud guidance rows. `to` is when they were read; the
    carry-forward below ages a source by it. `listing_recorded` (published only
    when true) says the records carried the install and listing fields, so the
    cloud `listing` rows are a count and not an absence."""
    out = {"surface": SURFACE_CLOUD, "scope": CLOUD_SCOPE,
           "from": window_from.strftime(STAMP), "to": now.strftime(STAMP),
           "records_scanned": records_scanned}
    if listing_recorded:
        out[LISTING_RECORDED] = True
    return out


#: On a hook source: {ISO week: runs} left out of the rows and the count.
LEFT_OUT_FIELD = "left_out_runs"


def cloud_hook_source(window_from: datetime, now: datetime, records_scanned: int) -> dict:
    """The source of the cloud `hook` rows (see CLOUD_HOOK_SCOPE)."""
    return {"surface": SURFACE_CLOUD, "scope": CLOUD_HOOK_SCOPE,
            "from": window_from.strftime(STAMP), "to": now.strftime(STAMP),
            "records_scanned": records_scanned}


def document(rows: list[dict], now: datetime, window_from: datetime,
             sessions_scanned: int, hook_runs_scanned: int | None = None,
             cloud_guidance: dict | None = None,
             skill_keys: list | None = None,
             cloud_hooks: dict | None = None,
             guidance_versions: dict | None = None) -> dict:
    """The whole file: exactly `generated_at`, `schema`, `sources`, `rows`.

    `cloud_guidance` is {"from": datetime, "records_scanned": n, optionally
    "listing_recorded": bool}, passed only when the private records were read.
    `skill_keys` is the skill names the census counts by name (TRACKED_FIELD
    on the transcripts source); None leaves it out, and a reader then cannot
    tell a skill with no use from one the census never counted.
    `cloud_hooks` is {"from": datetime, "records_scanned": n}, passed only when
    cloud hook records exist."""
    window = {"surface": SURFACE_LOCAL, "from": window_from.strftime(STAMP),
              "to": now.strftime(STAMP)}
    sources = [{**window, "scope": "transcripts", "sessions_scanned": sessions_scanned}]
    if skill_keys is not None:
        sources[0][TRACKED_FIELD] = sorted(set(skill_keys))
    if hook_runs_scanned is not None:
        sources.append({**window, "scope": "hooks", "runs_scanned": hook_runs_scanned})
    if cloud_guidance is not None:
        sources.append(cloud_source(cloud_guidance["from"], now,
                                    cloud_guidance["records_scanned"],
                                    bool(cloud_guidance.get("listing_recorded"))))
    if cloud_hooks is not None:
        sources.append(cloud_hook_source(cloud_hooks["from"], now,
                                         cloud_hooks["records_scanned"]))
    if guidance_versions is not None:
        sources.append(version_source(window_from, now, guidance_versions["changed_at"],
                                      guidance_versions["surfaces"]))
    return {
        "generated_at": now.strftime(STAMP),
        "schema": SCHEMA,
        "sources": sources,
        "rows": sorted(rows, key=_sort_key),
    }


def _sort_key(entry: dict) -> tuple:
    return (entry["week"], entry["kind"], entry["name"], entry["repo"] or "",
            entry["surface"], entry.get("digest") or "", entry["runner"] or "",
            entry.get("outcome") or "")


#: What a publish whose private store could not be read carries forward from
#: the document last published (#562 generalized #536's cloud-only carry):
#: (summary label, source scope, row kinds, surface). Each entry is matched by
#: scope AND surface and aged by its own source's `to`, so a local guidance
#: row is never carried.
CARRIED = (("cloud", CLOUD_SCOPE, CARRIED_SESSION_KINDS, SURFACE_CLOUD),
           ("skill copies", DIGEST_SCOPE, (DIGEST_KIND,), SURFACE_LOCAL),
           ("cloud skill copies", DIGEST_SCOPE, (DIGEST_KIND, READ_KIND), SURFACE_CLOUD),
           ("cloud hooks", CLOUD_HOOK_SCOPE, ("hook",), SURFACE_CLOUD))


def carry(previous, new: dict, max_age_days: int = 14) -> dict:
    """Copy each CARRIED part of `previous` (the document last published)
    into `new`, verbatim, and return {label: rows carried, or None when that
    part was not carried}. For when the private records could not be read
    this run: the rows are already public, and a census older than 14 days
    counts as missing, so a failed fetch must not drop them from a publish
    that goes ahead. A part is not carried when `previous` has no such
    source, `new` already has one, or the source was read more than
    `max_age_days` before `new` was generated: an old count must not look
    current. The carried source keeps its old `to`, so a reader sees it is
    stale; the sum invariant is not re-checked on carried rows."""
    now = parse_ts(new.get("generated_at"))
    out = {}
    for label, scope, kinds, surface in CARRIED:
        out[label] = None
        if not isinstance(previous, dict) or now is None:
            continue
        if any(s.get("scope") == scope and s.get("surface") == surface
               for s in new["sources"]):
            continue
        source = next((s for s in previous.get("sources", [])
                       if isinstance(s, dict) and s.get("surface") == surface
                       and s.get("scope") == scope), None)
        read = parse_ts(source.get("to")) if source else None
        if read is None or read > now or now - read > timedelta(days=max_age_days):
            continue
        carried = [r for r in previous.get("rows", []) if isinstance(r, dict)
                   and r.get("surface") == surface and r.get("kind") in kinds]
        new["sources"].append(source)
        new["rows"] = sorted(new["rows"] + carried, key=_sort_key)
        out[label] = len(carried)
    return out


def check_public(doc, allowlist, public_repos) -> list[str]:
    """Why `doc` must not be published, as fixed phrases (never a value from
    the document); empty when it may. `public_repos` holds the canonical
    `owner/repo` of every `private: false` registry, `allowlist` the skill
    names that may be keys. The publisher calls it last, before `git add`
    (#562): a full digest, a commit, a fork's name or a private skill's name
    must fail here even if every builder above it has a bug."""
    problems = []
    if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
        return ["not a usage document"]
    if _LONG_HEX_RE.search(json.dumps(doc, sort_keys=True)):
        problems.append("a hex run longer than 12")
    unknown = {f"unknown:{reason}" for reason in UNKNOWN_REASONS}
    listed = tracked_skills(doc)
    if listed is not None and not listed <= set(allowlist):
        problems.append("a tracked skill name outside the allowlist")
    for row in doc["rows"]:
        if not isinstance(row, dict):
            problems.append("a row that is not an object")
            continue
        kind = row.get("kind")
        if kind != DIGEST_KIND:
            if "digest" in row:
                problems.append("a digest on a row that is not skill-digest")
            if kind in (SURFACE_KIND, SURFACE_RAW_KIND) and row.get("name") not in ROW_NAMES:
                problems.append("a skill-surface name outside the surface vocabulary")
            if kind in ("skill", READ_KIND) and not (row.get("name") == "other"
                                        or row.get("name") in allowlist):
                problems.append("a skill name outside the allowlist")
            continue
        name, repo, digest = row.get("name"), row.get("repo"), row.get("digest")
        if name not in allowlist:
            problems.append("a skill-digest name outside the allowlist")
        if repo is not None and repo not in public_repos:
            problems.append("a skill-digest repo outside the public registries")
        if isinstance(digest, str) and _PREFIX_RE.fullmatch(digest):
            if repo is None:
                problems.append("a prefix with no public repo")
        elif digest not in unknown:
            problems.append("a digest that is neither a prefix nor a known reason")
    return problems


def _count(value) -> bool:
    return type(value) is int and value >= 0


def load(path) -> dict | None:
    """The document at `path`, or None when it is missing, is not JSON, or
    does not have the published shape."""
    try:
        with open(Path(path), encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return None
    if not isinstance(doc.get("generated_at"), str) or parse_ts(doc["generated_at"]) is None:
        return None
    sources, rows = doc.get("sources"), doc.get("rows")
    if not isinstance(sources, list) or not all(isinstance(s, dict) for s in sources):
        return None
    if not isinstance(rows, list):
        return None
    for entry in rows:
        if not isinstance(entry, dict):
            return None
        if not all(isinstance(entry.get(field), str) for field in ("week", "kind", "name")):
            return None
        # A guidance row counts sessions, so its invocations are null.
        if entry["kind"] in SESSION_KINDS:
            if entry.get("invocations") is not None:
                return None
        elif not _count(entry.get("invocations")):
            return None
    return doc


def is_fresh(doc, now: datetime, max_age_days: int = 14) -> bool:
    """True when `doc` was generated no more than `max_age_days` before `now`.

    A `generated_at` in the future is not fresh: every week of usage would
    fall outside the window (the roster's census check reads it the same way).
    """
    if not isinstance(doc, dict):
        return False
    generated = parse_ts(doc.get("generated_at"))
    if generated is None or generated > now:
        return False
    return now - generated <= timedelta(days=max_age_days)


#: The census's catch-all skill name: never a real skill.
OTHER_NAME = "other"


def skill_basename(name: str) -> str:
    """`name` without any plugin prefix: everything up to the last `:` goes,
    so `acsi-coding-anywhere:debug-github-workflows` is
    `debug-github-workflows` and a bare name is unchanged."""
    return name.rsplit(":", 1)[-1]


def row_uses(entry: dict) -> int:
    """The uses one row stands for: its `sessions`, so a session whose
    subagents each called the skill is one use a week (skills-evals#1491). A
    cloud session that loaded two copies has a digest row for each, so it
    counts once per copy: the rows carry no id to join them by.
    `invocations` when the row has no session count, or a zero one beside
    calls: a recorded call is never read as no use."""
    sessions = entry.get("sessions")
    if _count(sessions) and sessions:
        return sessions
    calls = entry.get("invocations")
    return calls if _count(calls) else 0


def weight(doc, skill: str, now: datetime, weeks: int = 4) -> int | None:
    """Uses of `skill` over the `weeks` ISO weeks ending with `now`'s, summed
    across every surface and repo. A use is one session that used it in a
    week (`row_uses`), however many times it or its subagents called it.

    Local uses come from the `skill` rows. Cloud uses come from the cloud
    `skill-digest` rows, because no cloud `skill` rows are written. There is no
    double count: the census counts a use whose id was also seen locally once,
    as local, so a cloud digest row never repeats a local use, and local
    `skill-digest` rows (which would repeat the `skill` rows) are never added.
    Read uses (`skill-read` rows, every surface) are added too: the census
    writes one only for a session that never called the skill, so it never
    repeats a call.

    None when `doc` is None or stale (unknown); 0 when a fresh census has no
    row for it.
    """
    if doc is None or not is_fresh(doc, now) or not isinstance(doc.get("rows"), list):
        return None
    mondays = {week_monday(label) for label in window_weeks(now, weeks)}
    return sum(n for monday, n in uses_by_week(doc, skill).items() if monday in mondays)


def week_key(text) -> datetime | None:
    """Midnight UTC of the Monday `text` names, when `text` is exactly an ISO
    Monday date (`2026-11-09`), the form `week_monday` writes; None for any
    other value, so a malformed row is skipped as `weight` skips it."""
    if not isinstance(text, str):
        return None
    try:
        day = datetime.fromisoformat(text)
    except ValueError:
        return None
    if day.weekday() != 0 or day.date().isoformat() != text:
        return None
    return day.replace(tzinfo=timezone.utc)


def uses_by_week(doc, skill: str) -> dict:
    """{week Monday: uses of `skill`} over every week `doc` has rows for, the
    rows `weight` sums (calls, reads, cloud digests); a row whose week is not
    an ISO Monday (`week_key`) is skipped. Freshness is the
    caller's question; {} when `doc` has no rows list or `skill` is `other`."""
    if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
        return {}
    wanted = skill_basename(skill)
    if wanted == OTHER_NAME:
        return {}
    out: dict = {}
    for entry in doc["rows"]:
        if (isinstance(entry, dict)
                and (entry.get("kind") in ("skill", READ_KIND)
                     or (entry.get("kind") == DIGEST_KIND
                         and entry.get("surface") == SURFACE_CLOUD))
                and isinstance(entry.get("name"), str)
                and skill_basename(entry["name"]) == wanted
                and week_key(entry.get("week")) is not None
                and _count(entry.get("invocations"))):
            out[entry["week"]] = out.get(entry["week"], 0) + row_uses(entry)
    return out


def counted_from(doc, surface: str) -> datetime | None:
    """The first moment from which `doc` counts skill uses on `surface`.

    Local: the `from` of the local `transcripts` source, the start of the
    census window. Cloud: the `from` of the cloud `skill-records` source plus
    7 days. That `from` is the Monday of the week of the earliest cloud record,
    and the records started mid-week (the hook was new), so that first week is
    only partly covered; counting from the next week is the conservative
    reading.

    None when the source is missing, its `from` is unparseable, or `surface`
    is neither.
    """
    if not isinstance(doc, dict):
        return None
    if surface == SURFACE_LOCAL:
        scope, extra = "transcripts", timedelta(0)
    elif surface == SURFACE_CLOUD:
        scope, extra = DIGEST_SCOPE, timedelta(days=7)
    else:
        return None
    for source in doc.get("sources") or []:
        if (isinstance(source, dict) and source.get("scope") == scope
                and source.get("surface") == surface):
            start = parse_ts(source.get("from"))
            return None if start is None else start + extra
    return None


def tracked_skills(doc) -> frozenset | None:
    """The skill names `doc` says the census counts by name, or None when it
    does not say (a document published before the list existed)."""
    if not isinstance(doc, dict):
        return None
    for source in doc.get("sources") or []:
        if (isinstance(source, dict) and source.get("scope") == "transcripts"
                and source.get("surface") == SURFACE_LOCAL):
            keys = source.get(TRACKED_FIELD)
            if isinstance(keys, list) and all(isinstance(k, str) for k in keys):
                return frozenset(keys)
            return None
    return None


def is_tracked(doc, skill: str) -> bool:
    """True only when `doc` lists `skill` (by basename) among the names the
    census counts. A skill it does not list is counted under `other`, so its
    zero uses prove nothing; a document with no list cannot say."""
    keys = tracked_skills(doc)
    return keys is not None and skill_basename(skill) in keys


#: Sources a surface's counts come from, by scope.
_SURFACE_SCOPES = {SURFACE_LOCAL: ("transcripts",), SURFACE_CLOUD: (CLOUD_SCOPE,)}


#: How old a census `census_current` accepts: an irreversible action reads a
#: census generated at most this long before it runs.
CENSUS_MAX_AGE = timedelta(days=1)


def census_current(doc, surfaces: tuple, now: datetime,
                   max_age: timedelta = CENSUS_MAX_AGE) -> bool:
    """True when `doc`'s `generated_at` and the `to` of every source on each
    of `surfaces` lie within `max_age` before `now` (never after it), and each
    surface has the source its counts come from. `is_fresh` allows 14 days and
    `carry` keeps a cloud source with an old `to`; an irreversible action
    reads this instead, so the census stops where the floor window stops."""
    if not isinstance(doc, dict):
        return False

    def recent(value) -> bool:
        moment = parse_ts(value)
        return moment is not None and timedelta(0) <= now - moment <= max_age

    if not recent(doc.get("generated_at")):
        return False
    for surface in surfaces:
        sources = [s for s in doc.get("sources") or []
                   if isinstance(s, dict) and s.get("surface") == surface]
        if not any(s.get("scope") in _SURFACE_SCOPES.get(surface, ()) for s in sources):
            return False
        if not all(recent(s.get("to")) for s in sources):
            return False
    return True


def _window(weeks: int | None) -> int:
    """`weeks`, or evals/removal-policy.yml's `first_use_weeks` when None:
    the census window the first-use question reads (docs/rules.md)."""
    return weeks if weeks is not None else _first_use_weeks()


@functools.lru_cache(maxsize=1)
def _first_use_weeks() -> int:
    """evals/removal-policy.yml's `first_use_weeks`, read once."""
    import removal_policy  # noqa: PLC0415 - it imports this module
    return removal_policy.load()["first_use_weeks"]


def exposure_by_surface(doc, now: datetime, surfaces: tuple = (SURFACE_LOCAL, SURFACE_CLOUD),
                        weeks: int | None = None) -> dict | None:
    """{surface: sessions, or None when unknown} in which a skill reaching
    that surface was listed in full, over the `weeks` ISO weeks ending with
    `now`'s week. A surface counts only the weeks whose Monday is on or after
    its `counted_from`; a surface with no `counted_from` contributes 0.

    Local: the `listing` rows named `full`. A `truncated` listing cut some
    descriptions and an `unknown` one has no record, so neither counts (they
    are left out, not a veto). Cloud: the `listing` rows named `full` with
    surface cloud, which count only sessions whose record shows the
    acsi-agentskills registry installed AND a full, untruncated listing. A
    cloud listing can be truncated, and a guidance record is written whether
    or not the skills bundle was installed, so the `guidance` rows prove
    neither and are never counted. When the cloud source does not say its
    records carried those fields (`LISTING_RECORDED`), cloud exposure is None:
    unknown, never 0. `guidance-check` rows are a second view of the same
    sessions and are never counted.

    None when `doc` is None or stale (unknown, never 0).
    """
    if doc is None or not is_fresh(doc, now) or not isinstance(doc.get("rows"), list):
        return None
    mondays = {week_monday(label) for label in window_weeks(now, _window(weeks))}
    out = {}
    for surface in surfaces:
        by_week = listing_by_week(doc, surface)
        out[surface] = (None if by_week is None
                        else sum(n for monday, n in by_week.items() if monday in mondays))
    return out


def listing_by_week(doc, surface: str) -> dict | None:
    """{week Monday: full-listing sessions on `surface`} over the weeks whose
    Monday is on or after the surface's `counted_from` (the rows
    `exposure_by_surface` sums); {} when the surface has no `counted_from`,
    None when cloud exposure is unknown (no `LISTING_RECORDED`). Freshness is
    the caller's question."""
    if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
        return {}
    if surface == SURFACE_CLOUD and not any(
            isinstance(s, dict) and s.get("scope") == CLOUD_SCOPE
            and s.get("surface") == SURFACE_CLOUD and s.get(LISTING_RECORDED) is True
            for s in doc.get("sources") or []):
        return None
    counted = counted_from(doc, surface)
    out: dict = {}
    if counted is None:
        return out
    for entry in doc["rows"]:
        if (not isinstance(entry, dict) or entry.get("surface") != surface
                or week_key(entry.get("week")) is None
                or not _count(entry.get("sessions"))
                or entry.get("kind") != "listing" or entry.get("name") != "full"):
            continue
        if week_key(entry["week"]) >= counted:
            out[entry["week"]] = out.get(entry["week"], 0) + entry["sessions"]
    return out


def exposure(doc, now: datetime, surfaces: tuple = (SURFACE_LOCAL, SURFACE_CLOUD),
             weeks: int | None = None) -> int | None:
    """The sum of `exposure_by_surface` over the surfaces whose exposure is
    known (a pause may rest on those); None when `doc` is stale."""
    by_surface = exposure_by_surface(doc, now, surfaces, weeks)
    return None if by_surface is None else sum(n for n in by_surface.values() if n is not None)


def has_recorded_use(doc, skill: str, now: datetime, weeks: int | None = None,
                     surfaces: tuple = (SURFACE_LOCAL, SURFACE_CLOUD)) -> bool | None:
    """The eval-scope question: has `skill` a recorded use in real work over
    the `weeks` ISO weeks ending with `now`'s? True for any use; False when
    the census is fresh, tracks the skill by name (`is_tracked`) and its
    `weight` is 0; None when the census is missing or stale or does not track
    the skill (UNKNOWN IS NOT ZERO: an untracked skill is counted under
    `other` and reads as 0), and None unless the census has current data for
    every one of `surfaces` (`census_current`): a missing or late source for a
    surface the skill reaches reads 0 there, which is not evidence. Pass only
    the surfaces the skill reaches.

    The owner, 2026-11-13: "Do we/should we run evals on skills before they have
    been recorded used in real work? I think we should not." So there is NO
    exposure minimum here: exposure matters for an irreversible removal
    (`harness/removal_policy.py`), not for pausing an eval that resumes on
    the skill's first recorded use.
    """
    if doc is None or not is_fresh(doc, now):
        return None
    used = weight(doc, skill, now, _window(weeks))
    if used is None:
        return None
    if used > 0:
        return True
    if not census_current(doc, surfaces, now):
        return None
    return False if is_tracked(doc, skill) else None


def session_rate(doc, now: datetime, days: int = 28) -> float | None:
    """Transcript sessions scanned, scaled to `days` by the source window
    (`from` to `to`): the expected number of sessions in `days`, and so the
    expected uses of anything every session loads, such as the guidance.

    None when `doc` is None or stale, has no local transcripts source, or its
    window or count is unreadable (unknown, never 0).
    """
    if doc is None or not is_fresh(doc, now):
        return None
    for source in doc.get("sources", []):
        if source.get("scope") != "transcripts" or source.get("surface") != SURFACE_LOCAL:
            continue
        start, end = parse_ts(source.get("from")), parse_ts(source.get("to"))
        scanned = source.get("sessions_scanned")
        if start is None or end is None or end <= start or not _count(scanned):
            return None
        return scanned * (timedelta(days=days) / (end - start))
    return None


def surface_rates(doc, weeks=None, include_excluded: bool = False,
                  raw: bool = False) -> dict:
    """{surface: {"sessions", "used", "rate"}} summed over `weeks` (week Monday
    strings such as `2026-08-31`, or ISO labels such as `2026-W36`; None means
    every week in `doc`). `rate` is used / sessions, None with no sessions.
    `desktop-scheduled`, `harness` and `scheduled-other` are left out unless
    `include_excluded`. `raw` reads the `skill-surface-raw` rows (orchestration
    skills counted). A surface with no row is absent: unknown, not zero."""
    if not isinstance(doc, dict):
        return {}
    wanted = None
    if weeks is not None:
        wanted = {week_monday(w) if re.fullmatch(r"\d{4}-W\d{2}", w) else w for w in weeks}
    kind = SURFACE_RAW_KIND if raw else SURFACE_KIND
    out: dict = {}
    for entry in doc.get("rows", []):
        if not isinstance(entry, dict) or entry.get("kind") != kind:
            continue
        name = entry.get("name")
        if name not in ROW_NAMES or (wanted is not None and entry.get("week") not in wanted):
            continue
        if not include_excluded and name in EXCLUDED_ROW_NAMES:
            continue
        sessions, used = entry.get("sessions"), entry.get("invocations")
        if not (_count(sessions) and _count(used)):
            continue
        bucket = out.setdefault(name, {"sessions": 0, "used": 0, "rate": None})
        bucket["sessions"] += sessions
        bucket["used"] += used
    for bucket in out.values():
        bucket["rate"] = bucket["used"] / bucket["sessions"] if bucket["sessions"] else None
    return out
