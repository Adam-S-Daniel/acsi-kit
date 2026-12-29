#!/usr/bin/env python3
"""Diagnose triggers (judgment loop, proposal 4; skills-evals#1296).

A subject that sits stuck needs a cause named before more work is spent on it.
This script, with no model call, picks the subjects whose state matches a
trigger and files one issue each for the fleet worker's issue pass, whose
loop role runs on Sonnet. It reads the explorer document and `gh` only:

    diagnose_triggers.py --doc explorer/latest.json [--config evals/diagnose.yml]
        [--run-url URL] [--summary FILE] [--dry-run]

Triggers (subjects are skills and guidance sections):

* `parked`: verdict `insufficient` for more than `parked_days` days. The state
  began on the earliest `from` (first run day) of the subject's current cell
  versions (`decisions[]` with `current: true`); the document records no
  other start for a verdict. A subject with no current cell (its text or
  fixtures changed and nothing has run on the new version) dates from its
  newest cell's last run day (the latest `to`), so it reads parked once
  nothing has run on it for that long.
* `cannot-discriminate`: verdict `cannot-discriminate` (docs/rules.md, "Broken
  fixture" and "Verdict").
* `unused`: a skill whose `use_by.state` is `due`, the state in which
  `harness/removal_policy.unused_removal` would remove it now (docs/rules.md,
  "Unused skills").

An issue is titled `Diagnose <subject>: <trigger>`, labeled `agent-ready` and
`agent-authored`, and carries `Finding-ID: skills-evals/diagnose-<subject>-<trigger>`
and an HTML marker. Never a second issue for a Finding-ID while one is open,
and a closed one blocks a new issue, except one this script closed because the
subject left the state (its body then ends in a `Left-state:` line). At most
`max_per_week` new issues per ISO week (Monday 00:00 UTC), none before
`start_date`, the oldest-stuck subject first. An open issue whose subject has
left the state gets a comment and is closed as completed, unless it is labeled
`on-hold`, which is never touched.

The log carries only subject names (public) and counts. Exit 0 on success, 1
when a `gh` call failed, 2 on bad input.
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
FINDING_PREFIX = "skills-evals/diagnose-"
TRIGGERS = ("parked", "cannot-discriminate", "unused")
CAUSES = ("broken task", "harness bug", "skill never triggered", "description cut",
          "wrong number", "no real effect")
EASTERN = ZoneInfo("UTC")
CONFIG_KEYS = ("start_date", "max_per_week", "parked_days")
_FINDING = re.compile(r"Finding-ID: " + re.escape(FINDING_PREFIX) + r"(\S+)")
_LEFT = re.compile(r"^Left-state: ", re.MULTILINE)
_SLUG = re.compile(r"[^a-z0-9]+")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class DiagnoseError(ValueError):
    """Bad input: the config or the explorer document is not what is read."""


def load_config(path: Path) -> dict:
    """The three keys of evals/diagnose.yml, checked; no defaults."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as exc:
        raise DiagnoseError(f"{path}: cannot be read ({type(exc).__name__})") from exc
    if not isinstance(data, dict):
        raise DiagnoseError(f"{path}: is not a mapping")
    for key in CONFIG_KEYS:
        if key not in data:
            raise DiagnoseError(f"{path}: the key `{key}` is missing")
    start = data["start_date"]
    if isinstance(start, dt.datetime):
        raise DiagnoseError(f"{path}: `start_date` must be a day")
    if isinstance(start, str) and _DAY.fullmatch(start):
        start = dt.date.fromisoformat(start)
    if not isinstance(start, dt.date):
        raise DiagnoseError(f"{path}: `start_date` must be a YYYY-MM-DD day")
    for key in ("max_per_week", "parked_days"):
        value = data[key]
        if type(value) is not int or value < 1:
            raise DiagnoseError(f"{path}: `{key}` must be a whole number above 0")
    return {"start_date": start, "max_per_week": data["max_per_week"],
            "parked_days": data["parked_days"]}


def slug(text: str) -> str:
    return _SLUG.sub("-", text.lower()).strip("-")[:64]


def week_start(now: dt.datetime) -> dt.datetime:
    """Monday 00:00 UTC of `now`'s week, as an aware datetime."""
    local = now.astimezone(EASTERN)
    monday = (local - dt.timedelta(days=local.weekday())).date()
    return dt.datetime(monday.year, monday.month, monday.day, tzinfo=EASTERN)


def _current_from(entry: dict) -> str | None:
    cells = [d for d in (entry.get("decisions") or []) if isinstance(d, dict)]
    days = [d["from"] for d in cells
            if d.get("current") and isinstance(d.get("from"), str) and _DAY.fullmatch(d["from"])]
    if days:
        return min(days)
    # No current cell: the subject has gone untested since its newest cell's
    # last run day (skills-evals#1296: 23 of 29 `insufficient` subjects on
    # Dec 29 had no current cell and so never read parked).
    if any(d.get("current") for d in cells):
        return None
    last = [d.get("to") or d.get("from") for d in cells]
    last = [x for x in last if isinstance(x, str) and _DAY.fullmatch(x)]
    return max(last) if last else None


def subjects(doc: dict) -> list:
    """[(display name, slug, kind, entry)] of every skill and guidance section."""
    skills, guidance = doc.get("skills"), (doc.get("guidance") or {}).get("sections")
    if not isinstance(skills, list) or not isinstance(guidance, list):
        raise DiagnoseError("the explorer document has no skills or guidance sections list")
    out = []
    for entry in skills:
        if isinstance(entry, dict) and isinstance(entry.get("name"), str):
            out.append((entry["name"], slug(entry["name"]), "skill", entry))
    for entry in guidance:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            out.append((f"guidance section {entry['id']}", slug("guidance-" + entry["id"]),
                        "guidance", entry))
    return out


def matches(doc: dict, now: dt.datetime, parked_days: int) -> dict:
    """{(slug, trigger): {"name", "kind", "since"}} for every subject in a
    trigger's state now; `since` is an ISO day or None."""
    today = now.astimezone(EASTERN).date()
    out: dict = {}
    for name, key, kind, entry in subjects(doc):
        verdict = entry.get("verdict")
        began = _current_from(entry)
        if verdict == "insufficient" and began \
                and (today - dt.date.fromisoformat(began)).days > parked_days:
            out[(key, "parked")] = {"name": name, "kind": kind, "since": began}
        if verdict == "cannot-discriminate":
            out[(key, "cannot-discriminate")] = {"name": name, "kind": kind, "since": began}
        use_by = entry.get("use_by") if kind == "skill" else None
        if isinstance(use_by, dict) and use_by.get("state") == "due":
            since = use_by.get("removable_from")
            out[(key, "unused")] = {"name": name, "kind": kind,
                                    "since": since if isinstance(since, str) else None}
    return out


def finding_id(key: str, trigger: str) -> str:
    return f"{FINDING_PREFIX}{key}-{trigger}"


def marker(key: str, trigger: str) -> str:
    return f"<!-- skills-evals:diagnose:{key}-{trigger} -->"


def issue_text(key: str, trigger: str, info: dict, run_url: str | None) -> tuple:
    """(title, body): the worker's brief. Names public facts only."""
    name = info["name"]
    state = {"parked": "its verdict has been `insufficient` since "
                       f"{info['since']}, past the parked age in `evals/diagnose.yml`",
             "cannot-discriminate": "its verdict is `cannot-discriminate`",
             "unused": "it is unused: the removal policy's state for it is `due`"}[trigger]
    where = ("`explorer/latest.json` on `persistent/eval-results`, under "
             f"`{'skills' if info['kind'] == 'skill' else 'guidance.sections'}`")
    lines = [
        "Kind: diagnose", "Severity: medium", f"Finding-ID: {finding_id(key, trigger)}",
        marker(key, trigger), "",
        f"Diagnose {name}: {state}. Name the cause before any more tasks, runs or "
        "removal work are spent on it.", "",
        "## Brief", "",
        f"Model: Sonnet. Read the subject's entry in {where}, its eval runs and report "
        "links, the scoring code (`harness/scorers/`, `harness/gates.py`) and the usage "
        "data the entry carries. The states and rules are in "
        "[`docs/rules.md`](../blob/main/docs/rules.md); do not restate a number from it.", "",
        "Name exactly one cause:", ""]
    lines += [f"- {cause}" for cause in CAUSES]
    lines += [
        "", "Then route it to a lane that exists:", "",
        "- broken task: open a PR that fixes the task (Refs this issue).",
        "- description cut or skill never triggered: open a PR that rewrites the "
        "description or the trigger set (Refs this issue).",
        "- harness bug or wrong number: file a new issue for the bug, name this one in it.",
        "- no real effect: say so in a comment and close. Removal stays with the existing "
        "retire path; this diagnosis never decides keep or remove, and never proposes it.",
        "", "Report the cause and the evidence in a comment before closing. A subject "
        "under the eval-protected rule follows that rule.", "",
        "This issue closes itself, with a comment, if the subject leaves the state first."]
    if run_url:
        lines += ["", f"{work_item_issues.RUN_PREFIX}{run_url}"]
    lines += ["", "---", "_Filed by explorer-data.yml (scripts/diagnose_triggers.py)._"]
    return f"Diagnose {name}: {trigger}", "\n".join(lines) + "\n"


def fetch_issues(gh) -> list:
    """Every issue the loop's token opened: number, body, state, labels,
    created_at (aware datetime)."""
    text = gh(["api", "--paginate", f"repos/{EVALS_REPO}/issues?state=all&per_page=100",
               "--jq", ".[] | select(.pull_request == null) | "
                       "{number: .number, body: (.body // \"\"), author: .user.login, "
                       "state: .state, created_at: .created_at, labels: [.labels[]?.name]}"])
    out = []
    for item in retire_skill._json_lines(text):
        if item.get("author") != retire_skill.ISSUE_AUTHOR:
            continue
        try:
            made = dt.datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
            ok = type(item["number"]) is int and item["state"] in ("open", "closed") \
                and isinstance(item["body"], str) and isinstance(item["labels"], list)
        except (KeyError, AttributeError, ValueError, TypeError) as exc:
            raise retire_skill.RetireError("an issue record from the API is malformed") from exc
        if not ok:
            raise retire_skill.RetireError("an issue record from the API is malformed")
        out.append({"number": item["number"], "body": item["body"], "state": item["state"],
                    "labels": item["labels"], "created_at": made})
    return out


def finding_of(issue: dict) -> str | None:
    for line in issue["body"].splitlines():
        match = _FINDING.fullmatch(line.strip())
        if match:
            return match.group(1)
    return None


def plan(doc: dict, issues: list, config: dict, now: dt.datetime,
         run_url: str | None) -> list:
    """The actions: closes for subjects that left, creates for new matches."""
    found = matches(doc, now, config["parked_days"])
    wanted = {finding_id(k, t)[len(FINDING_PREFIX):]: (k, t) for k, t in found}
    tail = f"\n\n{work_item_issues.RUN_PREFIX}{run_url}" if run_url else ""
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    actions, by_finding = [], {}
    for issue in sorted(issues, key=lambda i: i["number"]):
        fid = finding_of(issue)
        if fid is None:
            continue
        by_finding.setdefault(fid, []).append(issue)
        if issue["state"] != "open" or fid in wanted:
            continue
        if HOLD_LABEL in issue["labels"]:
            actions.append({"finding": fid, "issue": issue["number"], "action": "none",
                            "reason": "the owner holds the issue (on-hold)"})
            continue
        actions.append({
            "finding": fid, "issue": issue["number"], "action": "close-issue",
            "reason": "the subject left the state",
            "body": issue["body"].rstrip("\n") + f"\n\nLeft-state: {stamp}\n",
            "comment": f"The subject is no longer in this state as of {stamp} UTC. "
                       "Closing." + tail})
    start = week_start(now)
    used = sum(1 for i in issues if finding_of(i) is not None and i["created_at"] >= start)
    room = config["max_per_week"] - used
    if now.astimezone(EASTERN).date() < config["start_date"]:
        room = 0
    ranked = sorted(found, key=lambda kt: (found[kt]["since"] or "9999-12-31", kt))
    for key, trigger in ranked:
        fid = finding_id(key, trigger)[len(FINDING_PREFIX):]
        prior = by_finding.get(fid, [])
        if any(i["state"] == "open" for i in prior):
            continue
        if any(not _LEFT.search(i["body"]) for i in prior):
            continue
        if room <= 0:
            actions.append({"finding": fid, "issue": None, "action": "none",
                            "reason": "the weekly cap or the start date holds it back"})
            continue
        title, body = issue_text(key, trigger, found[(key, trigger)], run_url)
        actions.append({"finding": fid, "issue": None, "action": "create-issue",
                        "title": title, "body": body, "labels": [READY_LABEL, AUTHORED_LABEL]})
        room -= 1
    return actions


def commands(action: dict) -> list:
    if action["action"] == "create-issue":
        labels = [x for label in action["labels"] for x in ("--label", label)]
        return [["gh", "issue", "create", "-R", EVALS_REPO, "--title", action["title"],
                 *labels, "--body-file", "-"]]
    if action["action"] == "close-issue":
        number = str(action["issue"])
        return [["gh", "issue", "edit", number, "-R", EVALS_REPO, "--body-file", "-"],
                ["gh", "issue", "comment", number, "-R", EVALS_REPO, "--body-file", "-"],
                ["gh", "issue", "close", number, "-R", EVALS_REPO, "--reason", "completed"]]
    return []


def main(argv: list | None = None, *, gh=retire_skill.default_gh, out=sys.stdout,
         now: dt.datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--doc", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("evals/diagnose.yml"))
    parser.add_argument("--run-url", default=None)
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        config = load_config(args.config)
        doc = json.loads(args.doc.read_text(encoding="utf-8"))
        subjects(doc)
    except (DiagnoseError, OSError, ValueError, UnicodeDecodeError, RecursionError) as exc:
        print(f"diagnose_triggers: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    try:
        actions = plan(doc, fetch_issues(gh), config, now, args.run_url)
    except retire_skill.RetireError as exc:
        print(f"diagnose_triggers: {exc}", file=sys.stderr)
        return 1
    if args.summary:
        made = [a["finding"] for a in actions if a["action"] == "create-issue"]
        closed = [a["finding"] for a in actions if a["action"] == "close-issue"]
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(f"## Diagnose triggers\n\nFiled {len(made)}, closed {len(closed)}.\n")
    if args.dry_run:
        out.write(json.dumps({"dry_run": True, "actions": [
            {**a, "would_run": commands(a)} for a in actions]}, indent=2, sort_keys=True) + "\n")
        return 0
    try:
        if any(a["action"] == "create-issue" for a in actions):
            work_item_issues.ensure_labels(gh, [READY_LABEL, AUTHORED_LABEL], LABELS)
    except retire_skill.RetireError as exc:
        print(f"diagnose_triggers: {exc}", file=sys.stderr)
        return 1
    failed = 0
    for action in actions:
        bodies = [action.get("body"), action.get("comment"), None]
        try:
            for index, command in enumerate(commands(action)):
                if action["action"] == "create-issue":
                    stdin = action["body"]
                elif "--body-file" in command:
                    stdin = bodies[index]
                else:
                    stdin = None
                gh(command[1:], stdin)
        except retire_skill.RetireError as exc:
            failed += 1
            print(f"diagnose_triggers: {action['finding']}: {exc}", file=sys.stderr)
            continue
        if action["action"] != "none":
            out.write(f"{action['action']}: {action['finding']}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
