#!/usr/bin/env python3
"""Trace triggers (judgment loop, proposal 5; skills-evals#1297).

A part of the loop that keeps changing, or whose cross-check keeps failing,
is traced again: real items followed through it, read-only, by an Opus
subagent and a separate Sonnet checker. This script, with no model call, files
one issue per part that earned a trace, for the fleet worker's issue pass
(loop role, Sonnet), which runs the two subagents from `docs/judgment/`.

    trace_triggers.py [--config evals/trace-parts.yml] [--run-url URL]
        [--summary FILE] [--dry-run]

Triggers, per part (parts and their paths and cross-checks: evals/trace-parts.yml):

* `merged-prs`: at least `merged_prs_threshold` pull requests, merged since the
  part's last trace issue closed (or since `start_date`) and not opened by a
  `[bot]` account, touched a file the part's globs name (REST pulls listing
  and each pull request's file list; a pull request counts once per part).
* `cross-check-repeat`: the issue of one of the part's cross-checks (`Finding-ID:
  skills-evals/cross-check-<id>`) was opened or reopened `cross_check_repeat`
  times since then: one check firing again, not two checks firing once.

An owner's ask landing in a part is a third trigger in the proposal. A script
cannot read it, so it is not here (skills-evals#1297).

An issue is titled `Trace <part-id>: <trigger>`, labeled `agent-ready` and
`agent-authored`, and carries `Finding-ID: skills-evals/trace-<part-id>` and an
HTML marker. One issue per part while one is open (an `on-hold` one included,
which is never touched); a new one only once the last closed at least
`min_days_between_traces` days ago. At most `max_per_week` new issues per ISO
week (Monday 00:00 UTC), none before `start_date`, the part whose
trigger came first first. A repository the token cannot read counts as no
merged pull requests (named on stderr), so a gap can only delay a trace.

The log carries part ids, repository names and counts. Exit 0 on success, 1
when a `gh` call for the issue list or a write failed, 2 on bad input.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import retire_skill  # noqa: E402
import work_item_issues  # noqa: E402

EVALS_REPO = work_item_issues.EVALS_REPO
READY_LABEL = work_item_issues.READY_LABEL
AUTHORED_LABEL = "agent-authored"
HOLD_LABEL = "on-hold"
LABELS = {**work_item_issues.LABELS,
          AUTHORED_LABEL: ("ededed", "Opened by an agent on the owner's behalf")}
ZONE = ZoneInfo("UTC")
FINDING_PREFIX = "skills-evals/trace-"
TRIGGERS = ("merged-prs", "cross-check-repeat")
CONFIG_KEYS = ("start_date", "max_per_week", "merged_prs_threshold", "cross_check_repeat",
               "min_days_between_traces", "parts")
INT_KEYS = CONFIG_KEYS[1:5]
PAGE = 100
MAX_PRS_NAMED = 25
_PART = re.compile(r"[a-z][a-z0-9-]{0,31}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_FINDING = re.compile(r"Finding-ID: (skills-evals/(?:trace|cross-check)-)(\S+)")


def week_start(now: dt.datetime) -> dt.datetime:
    """Monday 00:00 UTC of `now`'s week, as an aware datetime."""
    local = now.astimezone(ZONE)
    monday = (local - dt.timedelta(days=local.weekday())).date()
    return dt.datetime(monday.year, monday.month, monday.day, tzinfo=ZONE)


class TraceError(ValueError):
    """Bad input: the config is not what is read."""


def load_config(path: Path) -> dict:
    """The keys of evals/trace-parts.yml, checked; no defaults."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as exc:
        raise TraceError(f"{path}: cannot be read ({type(exc).__name__})") from exc
    if not isinstance(data, dict):
        raise TraceError(f"{path}: is not a mapping")
    for key in CONFIG_KEYS:
        if key not in data:
            raise TraceError(f"{path}: the key `{key}` is missing")
    start = data["start_date"]
    if isinstance(start, str) and _DAY.fullmatch(start):
        start = dt.date.fromisoformat(start)
    if isinstance(start, dt.datetime) or not isinstance(start, dt.date):
        raise TraceError(f"{path}: `start_date` must be a YYYY-MM-DD day")
    for key in INT_KEYS:
        if type(data[key]) is not int or data[key] < 1:
            raise TraceError(f"{path}: `{key}` must be a whole number above 0")
    raw = data["parts"]
    if not isinstance(raw, dict) or not raw:
        raise TraceError(f"{path}: `parts` must be a mapping of part ids")
    parts, owner_of = {}, {}
    for pid, part in raw.items():
        if not isinstance(pid, str) or not _PART.fullmatch(pid):
            raise TraceError(f"{path}: part id {pid!r} is not a lowercase slug")
        if not isinstance(part, dict):
            raise TraceError(f"{path}: part `{pid}` is not a mapping")
        for key in ("name", "paths", "cross_checks"):
            if key not in part:
                raise TraceError(f"{path}: part `{pid}` is missing `{key}`")
        if not isinstance(part["name"], str) or not part["name"].strip():
            raise TraceError(f"{path}: part `{pid}` needs a `name`")
        paths = part["paths"]
        if not isinstance(paths, dict) or not paths:
            raise TraceError(f"{path}: part `{pid}` needs a `paths` mapping of repositories")
        for repo, globs in paths.items():
            if not isinstance(repo, str) or not _REPO.fullmatch(repo):
                raise TraceError(f"{path}: part `{pid}` names a bad repository {repo!r}")
            if not isinstance(globs, list) or not all(
                    isinstance(g, str) and g and not g.startswith("/") for g in globs):
                raise TraceError(f"{path}: part `{pid}`, `{repo}`: globs must be a list of "
                                 "non-empty relative strings")
        if not any(paths.values()):
            raise TraceError(f"{path}: part `{pid}` names no path at all")
        ids = part["cross_checks"]
        if not isinstance(ids, list) or not all(
                isinstance(i, str) and _ID.fullmatch(i) for i in ids):
            raise TraceError(f"{path}: part `{pid}`: `cross_checks` must be a list of check ids")
        for cid in ids:
            if cid in owner_of:
                raise TraceError(f"{path}: cross-check `{cid}` is in both `{owner_of[cid]}` "
                                 f"and `{pid}`")
            owner_of[cid] = pid
        parts[pid] = {"name": part["name"].strip(), "paths": paths, "cross_checks": ids}
    return {"start_date": start, **{k: data[k] for k in INT_KEYS}, "parts": parts}


def glob_regex(glob: str) -> re.Pattern:
    """`**` crosses path segments (`a/**` is everything under `a/`), `*` and `?`
    stay in one segment, all else is literal."""
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out))


def path_in_part(part: dict, repo: str, filename: str) -> bool:
    return any(glob_regex(g).fullmatch(filename) for g in part["paths"].get(repo, []))


def slug_time(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def fetch_issues(gh) -> list:
    """Every issue the loop's token opened that carries a trace or cross-check
    Finding-ID: number, kind, id, state, labels, created_at, closed_at."""
    text = gh(["api", "--paginate", f"repos/{EVALS_REPO}/issues?state=all&per_page=100",
               "--jq", ".[] | select(.pull_request == null) | "
                       "{number: .number, body: (.body // \"\"), author: .user.login, "
                       "state: .state, created_at: .created_at, closed_at: .closed_at, "
                       "labels: [.labels[]?.name]}"])
    out = []
    for item in retire_skill._json_lines(text):
        if item.get("author") != retire_skill.ISSUE_AUTHOR:
            continue
        try:
            body = item["body"]
            found = next((m for line in body.splitlines()
                          if (m := _FINDING.fullmatch(line.strip()))), None)
            if found is None:
                continue
            made = slug_time(item["created_at"])
            closed = slug_time(item["closed_at"]) if item.get("closed_at") else None
            ok = type(item["number"]) is int and item["state"] in ("open", "closed") \
                and isinstance(item["labels"], list)
        except (KeyError, AttributeError, ValueError, TypeError) as exc:
            raise retire_skill.RetireError("an issue record from the API is malformed") from exc
        if not ok:
            raise retire_skill.RetireError("an issue record from the API is malformed")
        out.append({"number": item["number"], "kind": "trace" if "trace-" in found.group(1)
                    else "cross-check", "id": found.group(2), "state": item["state"],
                    "labels": item["labels"], "created_at": made, "closed_at": closed})
    return out


class Reader:
    """Pull request and issue-event reads through `gh`, each fetched once."""

    def __init__(self, gh):
        self.gh, self._listing, self._files, self._events = gh, {}, {}, {}
        self.unreadable: set = set()

    def merged(self, repo: str, since: dt.datetime) -> list | None:
        """[{number, merged_at}] of pull requests merged at or after `since`,
        none by a bot; None when the repository cannot be read."""
        if repo in self.unreadable:
            return None
        have = self._listing.get(repo)
        if have is None or have["since"] > since:
            try:
                rows = self._list_merged(repo, since)
            except retire_skill.RetireError:
                self.unreadable.add(repo)
                return None
            have = self._listing[repo] = {"since": since, "rows": rows}
        return [r for r in have["rows"] if r["merged_at"] >= since]

    def _list_merged(self, repo: str, since: dt.datetime) -> list:
        rows, page = [], 1
        while True:
            text = self.gh(["api", f"repos/{repo}/pulls?state=closed&sort=updated"
                                   f"&direction=desc&per_page={PAGE}&page={page}",
                            "--jq", ".[] | {number: .number, merged_at: .merged_at, "
                                    "updated_at: .updated_at, login: .user.login, "
                                    "type: .user.type}"])
            items = retire_skill._json_lines(text)
            for item in items:
                try:
                    slug_time(item["updated_at"])  # malformed means an error, not a skip
                    merged = slug_time(item["merged_at"]) if item.get("merged_at") else None
                    number, login = item["number"], item.get("login") or ""
                except (KeyError, AttributeError, ValueError, TypeError) as exc:
                    raise retire_skill.RetireError("a pull request record is malformed") from exc
                if merged is None or merged < since or item.get("type") == "Bot" \
                        or login.endswith("[bot]"):
                    continue
                rows.append({"number": number, "merged_at": merged})
            if len(items) < PAGE or all(slug_time(i["updated_at"]) < since for i in items):
                return rows
            page += 1

    def files(self, repo: str, number: int) -> list:
        key = (repo, number)
        if key not in self._files:
            text = self.gh(["api", "--paginate", f"repos/{repo}/pulls/{number}/files?per_page=100",
                            "--jq", ".[] | {name: .filename, was: (.previous_filename // null)}"])
            names = []
            for item in retire_skill._json_lines(text):
                names += [n for n in (item.get("name"), item.get("was")) if isinstance(n, str)]
            self._files[key] = names
        return self._files[key]

    def reopened(self, number: int) -> list:
        if number not in self._events:
            text = self.gh(["api", "--paginate",
                            f"repos/{EVALS_REPO}/issues/{number}/events?per_page=100",
                            "--jq", '.[] | select(.event == "reopened") | {at: .created_at}'])
            self._events[number] = [slug_time(i["at"]) for i in retire_skill._json_lines(text)
                                    if isinstance(i.get("at"), str)]
        return self._events[number]


def merged_pr_trigger(part: dict, since: dt.datetime, threshold: int, reader: Reader):
    """(when, [numbers by repo]) once `threshold` pull requests touching the part
    merged since `since`; `when` is the merge time of the one that reached it."""
    hits = []
    for repo, globs in part["paths"].items():
        if not globs:
            continue
        rows = reader.merged(repo, since)
        for row in rows or []:
            if any(path_in_part(part, repo, f) for f in reader.files(repo, row["number"])):
                hits.append((row["merged_at"], repo, row["number"]))
    hits.sort()
    if len(hits) < threshold:
        return None
    return hits[threshold - 1][0], [f"{repo}#{n}" for _, repo, n in hits]


def cross_check_trigger(part: dict, issues: list, since: dt.datetime, repeat: int,
                        reader: Reader):
    """(when, [(check id, issue number)]) once one of the part's cross-checks had
    its issue opened or reopened `repeat` times since `since`: the same check
    firing again, not two checks each firing once. `when` is the earliest time
    any check reached the count; the list holds that check's events."""
    by_check: dict = {}
    for issue in issues:
        if issue["kind"] != "cross-check" or issue["id"] not in part["cross_checks"]:
            continue
        if issue["created_at"] >= since:
            by_check.setdefault(issue["id"], []).append((issue["created_at"], issue["number"]))
        by_check.setdefault(issue["id"], []).extend(
            (at, issue["number"]) for at in reader.reopened(issue["number"]) if at >= since)
    best = None
    for cid, events in by_check.items():
        events.sort()
        if len(events) >= repeat and (best is None or events[repeat - 1][0] < best[0]):
            best = (events[repeat - 1][0], [(cid, n) for _, n in events])
    return best


def finding_id(part_id: str) -> str:
    return f"{FINDING_PREFIX}{part_id}"


def marker(part_id: str) -> str:
    return f"<!-- skills-evals:trace:{part_id} -->"


def issue_text(part_id: str, part: dict, triggers: dict, run_url: str | None) -> tuple:
    """(title, body): the worker's brief. Names public facts only."""
    first = min(triggers, key=lambda t: triggers[t]["when"])
    facts = []
    if "merged-prs" in triggers:
        prs = triggers["merged-prs"]["items"]
        named = ", ".join(prs[:MAX_PRS_NAMED]) + (f" and {len(prs) - MAX_PRS_NAMED} more"
                                                  if len(prs) > MAX_PRS_NAMED else "")
        facts.append(f"- {len(prs)} merged pull requests touched this part's files since "
                     f"its last trace: {named}.")
    if "cross-check-repeat" in triggers:
        rows = triggers["cross-check-repeat"]["items"]
        named = ", ".join(f"`{cid}` (#{n})" for cid, n in rows)
        facts.append(f"- A cross-check's issue was opened or reopened {len(rows)} times "
                     f"since the part's last trace: {named}.")
    lines = [
        "Kind: trace", "Severity: medium", f"Finding-ID: {finding_id(part_id)}",
        marker(part_id), "",
        f"Trace part {part_id}, {part['name']}: it earned a trace again. Follow real items "
        "through it on today's code and data, read-only, and fix what is confirmed.", "",
        "## Why now", ""] + facts + [
        "", "The part's paths and cross-checks are in "
        "[`evals/trace-parts.yml`](../blob/main/evals/trace-parts.yml); the rules for "
        "when a part is traced are in the same file's header.", "",
        "## Brief", "",
        "Model: Sonnet (the loop worker), running two subagents. Each gets one brief from "
        "this repository, read and filled in by you, with its repositories cloned fresh:", "",
        "1. **Tracer**: one Opus subagent, medium effort, read-only. Brief: "
        "[`docs/judgment/trace-brief.md`](../blob/main/docs/judgment/trace-brief.md), with "
        f"the part name (`{part['name']}`), its paths from `evals/trace-parts.yml`, the "
        "current issue and pull request lists and the owner decisions on record (the "
        "decisions list plus [`docs/rules.md`](../blob/main/docs/rules.md)).",
        "2. **Checker**: a separate Sonnet subagent, medium effort, read-only, started "
        "after the tracer finished. Brief: "
        "[`docs/judgment/check-brief.md`](../blob/main/docs/judgment/check-brief.md), with "
        "the tracer's report.", "",
        "Then, yourself:", "",
        "- Fix each finding the checker marks real and new and that one pull request of "
        "under about 50 lines can close, as a PR that says `Refs` this issue (never a "
        "closing keyword). A change that touches a threshold, a guard, a permission, a "
        "review step, a plugin's runtime, a guidance section or anything that changes what "
        "a session loads is not small: file it as an issue instead and follow the existing "
        "eval and merge-window rules.",
        "- File every other real and new finding as its own issue, with the evidence.",
        "- Comment the counts on this issue: findings, real and new, already on record, "
        "wrong (the checker's own words), the PRs and issues made, then close it as completed.",
        "", "A trace is a one-time audit with a cost of about a tenth of a point: never "
        "start a second tracer, and never trace again from inside this issue."]
    if run_url:
        lines += ["", f"{work_item_issues.RUN_PREFIX}{run_url}"]
    lines += ["", "---", "_Filed by explorer-data.yml (scripts/trace_triggers.py)._"]
    return f"Trace {part_id}: {first}", "\n".join(lines) + "\n"


def plan(config: dict, issues: list, reader: Reader, now: dt.datetime,
         run_url: str | None) -> list:
    """The actions: one create per part that earned a trace, within the cap."""
    local_today = now.astimezone(ZONE).date()
    start_day = dt.datetime(config["start_date"].year, config["start_date"].month,
                            config["start_date"].day, tzinfo=ZONE)
    start = week_start(now)
    used = sum(1 for i in issues if i["kind"] == "trace" and i["created_at"] >= start)
    room = config["max_per_week"] - used
    if local_today < config["start_date"]:
        return [{"finding": None, "issue": None, "action": "none",
                 "reason": "before the start date"}]
    if room <= 0:
        return [{"finding": None, "issue": None, "action": "none",
                 "reason": "the weekly cap is used up"}]
    wait = dt.timedelta(days=config["min_days_between_traces"])
    actions, ready = [], []
    for pid, part in config["parts"].items():
        traces = [i for i in issues if i["kind"] == "trace" and i["id"] == pid]
        held = [i for i in traces if i["state"] == "open"]
        if held:
            if any(HOLD_LABEL in i["labels"] for i in held):
                actions.append({"finding": finding_id(pid), "issue": held[0]["number"],
                                "action": "none", "reason": "the owner holds the issue (on-hold)"})
            continue
        closed = [i["closed_at"] for i in traces if i["closed_at"]]
        last = max(closed, default=None)
        if last is not None and now - last < wait:
            continue
        since = last if last is not None else start_day
        triggers = {}
        found = merged_pr_trigger(part, since, config["merged_prs_threshold"], reader)
        if found:
            triggers["merged-prs"] = {"when": found[0], "items": found[1]}
        found = cross_check_trigger(part, issues, since, config["cross_check_repeat"], reader)
        if found:
            triggers["cross-check-repeat"] = {"when": found[0], "items": found[1]}
        if triggers:
            ready.append((min(t["when"] for t in triggers.values()), pid, triggers))
    for _, pid, triggers in sorted(ready, key=lambda r: (r[0], r[1])):
        if room <= 0:
            actions.append({"finding": finding_id(pid), "issue": None, "action": "none",
                            "reason": "the weekly cap holds it back"})
            continue
        title, body = issue_text(pid, config["parts"][pid], triggers, run_url)
        actions.append({"finding": finding_id(pid), "issue": None, "action": "create-issue",
                        "title": title, "body": body, "labels": [READY_LABEL, AUTHORED_LABEL],
                        "triggers": sorted(triggers)})
        room -= 1
    return actions


def commands(action: dict) -> list:
    if action["action"] != "create-issue":
        return []
    labels = [x for label in action["labels"] for x in ("--label", label)]
    return [["gh", "issue", "create", "-R", EVALS_REPO, "--title", action["title"],
             *labels, "--body-file", "-"]]


def main(argv: list | None = None, *, gh=retire_skill.default_gh, out=sys.stdout,
         now: dt.datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("evals/trace-parts.yml"))
    parser.add_argument("--run-url", default=None)
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        config = load_config(args.config)
    except TraceError as exc:
        print(f"trace_triggers: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    reader = Reader(gh)
    try:
        actions = plan(config, fetch_issues(gh), reader, now, args.run_url)
    except retire_skill.RetireError as exc:
        print(f"trace_triggers: {exc}", file=sys.stderr)
        return 1
    for repo in sorted(reader.unreadable):
        print(f"trace_triggers: {repo}: pull requests unreadable, counted as none",
              file=sys.stderr)
    if args.summary:
        made = [a["finding"] for a in actions if a["action"] == "create-issue"]
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(f"## Trace triggers\n\nFiled {len(made)}.\n")
    if args.dry_run:
        out.write(json.dumps({"dry_run": True, "unreadable_repos": sorted(reader.unreadable),
                              "actions": [{**a, "would_run": commands(a)} for a in actions]},
                             indent=2, sort_keys=True) + "\n")
        return 0
    try:
        if any(a["action"] == "create-issue" for a in actions):
            work_item_issues.ensure_labels(gh, [READY_LABEL, AUTHORED_LABEL], LABELS)
    except retire_skill.RetireError as exc:
        print(f"trace_triggers: {exc}", file=sys.stderr)
        return 1
    failed = 0
    for action in actions:
        try:
            for command in commands(action):
                gh(command[1:], action["body"])
        except retire_skill.RetireError as exc:
            failed += 1
            print(f"trace_triggers: {action['finding']}: {exc}", file=sys.stderr)
            continue
        if action["action"] != "none":
            out.write(f"{action['action']}: {action['finding']}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
