#!/usr/bin/env python3
"""File, reopen or close one issue per `loaded-copy` alert, and one per held
fixture of the `not-schedulable` alerts, in the explorer document
(scripts/explorer_data.py, #562).

A `loaded-copy` alert says the skill copy real sessions on one surface
loaded most in the last two weeks is none of main's copies in that time:
something delivers a stale copy. Shown only on the dashboard, it went
unacted for days (2026-11-28: platform-release-and-bump's cloud copy came
from a consumer `skills.lock` whose federated pin a held bump had frozen for
ten days), so each one now files an issue in the fleet health audit's
format, as scripts/fixture_queue.py's findings do.

    copy_alert_issues.py --doc explorer/latest.json [--run-url URL] [--dry-run]

One issue per skill and surface, found again by its marker line
`<!-- skills-evals:loaded-copy:<skill>:<surface> -->`, labeled
`half-built-or-broken` (created when missing, never edited). No issue
creates one; a closed one is reopened with a comment; an open one stands.
An open issue whose alert is gone is closed only when the document says the
surface is clean (`copies.alert[surface]` is false) or healed
(`copies.healed[surface]`: the auto-heal, below), no use on that surface is
left in the window, or the skill is no longer listed; any other unknown (null)
reading, such as a stale usage source, leaves it open, since unknown is never
clean. An issue labeled `on-hold` is never closed. Every alert is validated
again before it reaches a title or body, since the document crossed a job
boundary as an artifact. A failed `gh` call for one alert is recorded and the
others still run; the exit code is then 1. Exit 2 is bad input: an
unreadable document files nothing and closes nothing.

AUTO-HEAL (the owner, 2026-11-29: "Ensure auto healing for the loaded copy
warning and consider only displaying if auto healing fails"). The cloud
surface's copies come from consumer `skills.lock` pins, which
_agent-guidance's skills-lock-bump re-pins every six hours and on each
registry change (skills-lock-bump-dispatch.yml); a held re-pin fails that
run after three days (_agent-guidance#663) so the fleet health audit files
it. The alert lags the fix by up to its two-week window, so the explorer
raises it only while healing has failed: the newest week's uses still lead
with a stale copy, and (cloud) the bump's newest run did not succeed in the
last day and a half or a stale copy was loaded this week. A healed alert
files nothing and closes its issue.

NOT-SCHEDULABLE (2026-11-28): a scheduled skill fixture the planner holds
for good, with no `context:` ("no context") or a null `guidance_revision`
("null pin", plan_week.fixture_hold_reason), was a dashboard alert ("Not
being evaluated") that nothing fixed. Each held fixture now files one issue
(the alert is per fixture and model; the hold is the fixture's), marker
`<!-- skills-evals:not-schedulable:<fixture> -->`, labeled
`half-built-or-broken` and `agent-ready`, since giving a fixture its context
is mechanical work in this repository (scripts/contextualize_fixtures.py
does it for drafted fixtures). It is reopened, kept or closed as above,
closed once the document holds no alert for the fixture: the explorer
computes every scheduled cell whenever it builds, so a missing alert is a
fixture that is schedulable again or no longer scheduled.

Each alert's `finding_id` (`finding_id`) is the issue's Finding-ID line, so
the dashboard lists an alert that has its issue once, as the issue.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import retire_skill  # noqa: E402
import work_item_issues  # noqa: E402

EVALS_REPO = work_item_issues.EVALS_REPO
ALERT_LABEL = "half-built-or-broken"
ALERT_LABELS = {ALERT_LABEL: ("b60205", "A half-built or broken feature (fleet health audit)")}
HOLD_LABEL = "on-hold"
#: explorer_data.skill_copies' `healed` readings that clear an alert.
HEALED = ("usage", "delivery")
SURFACES = ("local", "cloud")
_SKILL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_PREFIX = re.compile(r"[0-9a-f]{12}")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_MARKER = re.compile(r"<!-- skills-evals:loaded-copy:(\S+?):(local|cloud) -->")
_HELD_MARKER = re.compile(r"<!-- skills-evals:not-schedulable:(\S+) -->")
_VERSION_MARKER = "<!-- skills-evals:guidance-version -->"
_ENTRYPOINT = re.compile(r"[a-z0-9_-]{1,64}")
_FIXTURE = re.compile(r"evals/[A-Za-z0-9._/-]{1,200}")
#: The holds that last until someone fixes the fixture (plan_week.fixture_hold_reason).
HELD_REASONS = ("no context", "null pin")
READY_LABEL = work_item_issues.READY_LABEL
EXPLORER_URL = "https://example-site-a/tools/evals/#/skills/"


class AlertError(ValueError):
    """Bad input: nothing is filed or closed."""


def marker(name: str, surface: str) -> str:
    return f"<!-- skills-evals:loaded-copy:{name}:{surface} -->"


def held_marker(fixture: str) -> str:
    return f"<!-- skills-evals:not-schedulable:{fixture} -->"


def finding_id(alert: dict) -> str | None:
    """The Finding-ID of the issue an alert files, or None for a kind that
    files none here. The caller has validated the fields it reads."""
    if alert.get("kind") == "loaded-copy":
        return f"skills-evals/loaded-copy-{alert['name']}-{alert['surface']}"
    if alert.get("kind") == "not-schedulable":
        return "skills-evals/not-schedulable-" + alert["fixture"].replace("/", "-")
    if alert.get("kind") == "guidance-version":
        return "skills-evals/guidance-version"
    return None


def checked(alert) -> dict:
    """A `loaded-copy` alert with every field that reaches an issue
    validated, or AlertError."""
    if not isinstance(alert, dict):
        raise AlertError("an alert is not an object")
    name, surface = alert.get("name"), alert.get("surface")
    if not (isinstance(name, str) and _SKILL.fullmatch(name)) or surface not in SURFACES \
            or alert.get("subject") != "skill" \
            or not all(isinstance(alert.get(k), str) and _PREFIX.fullmatch(alert[k])
                       for k in ("loaded", "main")):
        raise AlertError("a loaded-copy alert has a field that is not valid")
    return {"name": name, "surface": surface, "loaded": alert["loaded"], "main": alert["main"]}


def issue_text(alert: dict, generated_at: str, run_url: str | None) -> tuple:
    """(title, body) of an alert's issue: fixed text and validated values."""
    name, surface = alert["name"], alert["surface"]
    title = f"Loaded copy: {surface} sessions load an old copy of {name}"
    fid = finding_id({**alert, "kind": "loaded-copy"})
    if surface == "cloud":
        trace = ("Cloud sessions install skills from each attached repository's "
                 "`skills.lock` (the skills-bootstrap hook). Each use's record on "
                 "acsi-agentskills-private `persistent/usage-events` "
                 "(`events/<YYYY-MM>/cloud-skills/`) names the copy's `base_kind`, "
                 "`registry` and `ref`: find the consumer lock pinning that ref, then why "
                 "_agent-guidance's `skills-lock-bump.yml` has not advanced it (a failed "
                 "run, or a HELD draft bump waiting on a recorded removal review).")
    else:
        trace = ("Local sessions load an installed plugin or a checkout: compare "
                 "`~/.claude/plugins/installed_plugins.json`'s `gitCommitSha` with the "
                 "registry's main, and run `claude plugin update`.")
    lines = [
        "Kind: broken", "Severity: medium", f"Finding-ID: {fid}", marker(name, surface), "",
        f"Most {surface} uses of `{name}` in the last 2 weeks loaded copy `{alert['loaded']}`, "
        f"which main did not have at any point in that time. Main is `{alert['main']}`. "
        f"Explorer: {EXPLORER_URL}{name}",
        f"Checked {generated_at} UTC (scripts/explorer_data.py).", "",
        f"Recommendation: fix: {trace} If the deliverer is already current, the alert "
        "clears once newer uses outnumber the old ones or the old ones leave the window.",
        "", "This issue closes itself once the alert clears. It stays open while the "
        "surface's usage source is stale, since an unknown reading is never clean."]
    if run_url:
        lines += ["", f"{work_item_issues.RUN_PREFIX}{run_url}"]
    lines += ["", "---", "_Filed by explorer-data.yml (scripts/copy_alert_issues.py)._"]
    return title, "\n".join(lines) + "\n"


def clean_surfaces(doc: dict) -> dict:
    """{skill: {surface: True when the document reads it clean or healed}};
    a skill the document no longer lists is clean on every surface."""
    out = {}
    for skill in doc.get("skills") or []:
        if not isinstance(skill, dict) or not isinstance(skill.get("name"), str):
            continue
        copies = skill.get("copies")
        alert = copies.get("alert") if isinstance(copies, dict) else None
        # No use on a surface in the window is clean too: nothing stale was
        # loaded, though the reading itself is null (no known copy).
        used = {e.get("surface") for e in (copies.get("loaded") or [])
                if isinstance(e, dict)} if isinstance(copies, dict) else None
        # A healed surface (explorer_data.skill_copies' `healed`) is clean
        # too: the fix is in and the stale copy is only aging out.
        healed = copies.get("healed") if isinstance(copies, dict) else None
        out[skill["name"]] = {s: (isinstance(alert, dict) and alert.get(s) is False)
                              or (used is not None and s not in used)
                              or (isinstance(healed, dict) and healed.get(s) in HEALED)
                              for s in SURFACES}
    return out


def plan(doc, issues: list, run_url: str | None) -> list:
    """The actions for the document's loaded-copy alerts against
    github-actions[bot]'s issues (work_item_issues.fetch_issues' rows)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("alerts"), list) \
            or not isinstance(doc.get("skills"), list) \
            or not (isinstance(doc.get("generated_at"), str) and _TIME.fullmatch(doc["generated_at"])):
        raise AlertError("the document is not an explorer document")
    stamp = doc["generated_at"]
    alerts = {}
    for raw in doc["alerts"]:
        if isinstance(raw, dict) and raw.get("kind") == "loaded-copy":
            one = checked(raw)
            alerts[(one["name"], one["surface"])] = one
    known: dict = {}
    for issue in sorted(issues, key=lambda i: i["number"]):
        for line in issue["body"].splitlines():
            match = _MARKER.fullmatch(line.strip())
            if match:
                slot = known.setdefault((match.group(1), match.group(2)),
                                        {"open": None, "closed": None})
                if slot[issue["state"]] is None:
                    slot[issue["state"]] = issue
                break
    tail = f"\n\n{work_item_issues.RUN_PREFIX}{run_url}" if run_url else ""
    actions = []
    for key, alert in sorted(alerts.items()):
        fid = f"{key[0]}:{key[1]}"
        slot = known.get(key, {"open": None, "closed": None})
        if slot["open"]:
            actions.append({"alert": fid, "issue": slot["open"]["number"], "action": "none",
                            "reason": "the open issue stands"})
            continue
        if slot["closed"]:
            actions.append({"alert": fid, "issue": slot["closed"]["number"],
                            "action": "reopen-issue", "reason": "the alert is back",
                            "comment": f"The alert is back as of {stamp} UTC: sessions load "
                                       f"copy `{alert['loaded']}`, main is `{alert['main']}`. "
                                       "Reopening." + tail})
            continue
        title, body = issue_text(alert, stamp, run_url)
        actions.append({"alert": fid, "issue": None, "action": "create-issue",
                        "reason": "no issue", "title": title, "body": body})
    clean = clean_surfaces(doc)
    for key, slot in sorted(known.items()):
        found = slot["open"]
        if key in alerts or found is None:
            continue
        fid = f"{key[0]}:{key[1]}"
        if HOLD_LABEL in (found.get("labels") or []):
            actions.append({"alert": fid, "issue": found["number"], "action": "none",
                            "reason": "the owner holds the issue (on-hold)"})
            continue
        listed = key[0] in clean
        if listed and not clean[key[0]][key[1]]:
            actions.append({"alert": fid, "issue": found["number"], "action": "none",
                            "reason": "the surface reads unknown, not clean"})
            continue
        why = ("reads this surface clean, healed (the fix is delivered and the old "
               "copy is aging out of the window) or unused in the window" if listed
               else "no longer lists the skill")
        actions.append({"alert": fid, "issue": found["number"], "action": "close-issue",
                        "reason": "the alert cleared",
                        "comment": f"The explorer document of {stamp} UTC {why}. "
                                   "Closing." + tail})
    return actions


def checked_held(alert) -> dict:
    """A `not-schedulable` alert with every field that reaches an issue
    validated, or AlertError."""
    name, fixture = alert.get("name"), alert.get("fixture")
    if not (isinstance(name, str) and _SKILL.fullmatch(name)) \
            or not (isinstance(fixture, str) and _FIXTURE.fullmatch(fixture)) \
            or ".." in fixture or alert.get("reason") not in HELD_REASONS:
        raise AlertError("a not-schedulable alert has a field that is not valid")
    return {"name": name, "fixture": fixture, "reason": alert["reason"]}


def held_issue_text(alert: dict, generated_at: str, run_url: str | None) -> tuple:
    """(title, body) of a held fixture's issue: fixed text and validated values."""
    fixture, reason = alert["fixture"], alert["reason"]
    if reason == "no context":
        fix = ("give `fixture.yaml` an in-place `context:` mapping as "
               "`scripts/contextualize_fixtures.py` does for a drafted fixture (ADR 0012: the "
               "context repository's pinned HEAD, the newest guidance revision it shipped, and "
               "each budget the larger arm's bytes plus 25%), or move the fixture's row back to "
               "`evals/unscheduled.yml` if it cannot have one.")
    else:
        fix = ("set `context.guidance_revision` in `fixture.yaml` to the newest guidance "
               "revision the context repository shipped, as `scripts/scaffold_real_work.py` "
               "(`_build_context`) does.")
    lines = [
        "Kind: broken", "Severity: medium",
        f"Finding-ID: {finding_id({**alert, 'kind': 'not-schedulable'})}",
        held_marker(fixture), "",
        f"The scheduled fixture `{fixture}` (skill `{alert['name']}`) is held: {reason}. "
        "The planner fires no run of it on any model, so it adds nothing toward the "
        "skill's keep-or-remove verdict (`scripts/plan_week.py`, `fixture_hold_reason`).",
        f"Checked {generated_at} UTC (scripts/explorer_data.py).", "",
        f"Recommendation: fix: {fix}", "",
        "Use `Refs` for this issue in the pull request, not `Closes`: it closes itself once "
        "the explorer no longer holds the fixture."]
    if run_url:
        lines += ["", f"{work_item_issues.RUN_PREFIX}{run_url}"]
    lines += ["", "---", "_Filed by explorer-data.yml (scripts/copy_alert_issues.py)._"]
    return f"Not being evaluated: {fixture} is held ({reason})", "\n".join(lines) + "\n"


def plan_held(doc: dict, issues: list, run_url: str | None) -> list:
    """The actions for the document's not-schedulable alerts, one per fixture.
    `doc` has passed plan()'s shape check."""
    stamp = doc["generated_at"]
    held = {}
    for raw in doc["alerts"]:
        if isinstance(raw, dict) and raw.get("kind") == "not-schedulable":
            one = checked_held(raw)
            held.setdefault(one["fixture"], one)
    known: dict = {}
    for issue in sorted(issues, key=lambda i: i["number"]):
        for line in issue["body"].splitlines():
            match = _HELD_MARKER.fullmatch(line.strip())
            if match:
                slot = known.setdefault(match.group(1), {"open": None, "closed": None})
                if slot[issue["state"]] is None:
                    slot[issue["state"]] = issue
                break
    tail = f"\n\n{work_item_issues.RUN_PREFIX}{run_url}" if run_url else ""
    actions = []
    for fixture, alert in sorted(held.items()):
        slot = known.get(fixture, {"open": None, "closed": None})
        if slot["open"]:
            actions.append({"alert": fixture, "issue": slot["open"]["number"],
                            "action": "none", "reason": "the open issue stands"})
        elif slot["closed"]:
            actions.append({"alert": fixture, "issue": slot["closed"]["number"],
                            "action": "reopen-issue", "reason": "the alert is back",
                            "comment": f"The fixture is held again as of {stamp} UTC "
                                       f"({alert['reason']}). Reopening." + tail})
        else:
            title, body = held_issue_text(alert, stamp, run_url)
            actions.append({"alert": fixture, "issue": None, "action": "create-issue",
                            "reason": "no issue", "title": title, "body": body,
                            "labels": [ALERT_LABEL, READY_LABEL]})
    for fixture, slot in sorted(known.items()):
        found = slot["open"]
        if fixture in held or found is None:
            continue
        if HOLD_LABEL in (found.get("labels") or []):
            actions.append({"alert": fixture, "issue": found["number"], "action": "none",
                            "reason": "the owner holds the issue (on-hold)"})
            continue
        actions.append({"alert": fixture, "issue": found["number"], "action": "close-issue",
                        "reason": "the alert cleared",
                        "comment": f"The explorer document of {stamp} UTC no longer holds "
                                   f"`{fixture}`. Closing." + tail})
    return actions


def checked_version(alert) -> dict:
    """A `guidance-version` alert with every field that reaches an issue
    validated, or AlertError."""
    if not isinstance(alert, dict):
        raise AlertError("an alert is not an object")
    surface, entrypoint, changed = (alert.get("surface"), alert.get("entrypoint"),
                                    alert.get("changed_at"))
    if surface not in SURFACES or not (isinstance(entrypoint, str)
                                       and _ENTRYPOINT.fullmatch(entrypoint)) \
            or not (isinstance(changed, str) and _TIME.fullmatch(changed)):
        raise AlertError("a guidance-version alert has a field that is not valid")
    return {"surface": surface, "entrypoint": entrypoint, "changed_at": changed}


def version_issue_text(alerts: list, generated_at: str, run_url: str | None) -> tuple:
    """(title, body) of the one guidance-version issue: fixed text and
    validated values."""
    changed = alerts[0]["changed_at"]
    listed = [f"- `{a['surface']}` sessions started from `{a['entrypoint']}`" for a in alerts]
    lines = [
        "Kind: broken", "Severity: medium", "Finding-ID: skills-evals/guidance-version",
        _VERSION_MARKER, "",
        f"base.md has been at its current version since {changed} UTC, and the newest "
        "full-guidance session of the last 7 days on each of these surfaces still loaded "
        "an older version, or not the current rules about replies to the owner:", "", *listed, "",
        f"Checked {generated_at} UTC (scripts/explorer_data.py, `guidance_versions`).", "",
        "Recommendation: fix: for a local surface, check that the machine's guidance "
        "installer (the plugin's SessionStart hook, `fleet-memory.sh`) ran and wrote the "
        "current user memory, and that its `acsi-anything-anywhere` plugin, which "
        "prints the reply rules, is the newest version (`claude plugin marketplace update "
        "acsi-agentskills`, then `claude plugin update "
        "acsi-anything-anywhere@acsi-agentskills`), and the same for the private plugin "
        "that records each session; for the cloud, check the environment's setup script and "
        "`skills-bootstrap` hook. The census row is `kind: guidance-version` in "
        "`usage/weekly-local.json`.", "",
        "This issue closes itself once every surface's newest session loads the current "
        "version. It stays open while the usage source is stale or cannot tell the "
        "current version, since an unknown reading is never clean."]
    if run_url:
        lines += ["", f"{work_item_issues.RUN_PREFIX}{run_url}"]
    lines += ["", "---", "_Filed by explorer-data.yml (scripts/copy_alert_issues.py)._"]
    return "Guidance version: a surface still loads an older base.md", "\n".join(lines) + "\n"


def _surface_lines(body: str) -> list:
    """The surface list of a guidance-version issue body, for comparing."""
    return [line for line in body.splitlines()
            if line.startswith("- `") and " sessions started from `" in line]


def plan_version(doc: dict, issues: list, run_url: str | None) -> list:
    """The actions for the document's guidance-version alerts: one issue for
    all of them. `doc` has passed plan()'s shape check."""
    stamp = doc["generated_at"]
    alerts = {}
    for raw in doc["alerts"]:
        if isinstance(raw, dict) and raw.get("kind") == "guidance-version":
            one = checked_version(raw)
            alerts[(one["surface"], one["entrypoint"])] = one
    # Known: the document's own reading is a summary, not an unreadable source.
    summary = doc.get("guidance_versions")
    known = isinstance(summary, dict) and isinstance(summary.get("surfaces"), list)
    # An older surface with no alert is inside the grace period after a change.
    in_grace = known and any(isinstance(e, dict) and e.get("newest") == "older"
                             for e in summary["surfaces"])
    slot = {"open": None, "closed": None}
    for issue in sorted(issues, key=lambda i: i["number"]):
        if any(line.strip() == _VERSION_MARKER for line in issue["body"].splitlines()) \
                and slot[issue["state"]] is None:
            slot[issue["state"]] = issue
    tail = f"\n\n{work_item_issues.RUN_PREFIX}{run_url}" if run_url else ""
    if alerts:
        ordered = [alerts[k] for k in sorted(alerts)]
        title, body = version_issue_text(ordered, stamp, run_url)
        if slot["open"]:
            found = slot["open"]
            if _surface_lines(found["body"]) == _surface_lines(body):
                return [{"alert": "guidance-version", "issue": found["number"],
                         "action": "none", "reason": "the open issue stands"}]
            return [{"alert": "guidance-version", "issue": found["number"],
                     "action": "update-issue", "reason": "the lagging surfaces changed",
                     "body": body}]
        if slot["closed"]:
            return [{"alert": "guidance-version", "issue": slot["closed"]["number"],
                     "action": "reopen-issue", "reason": "the alert is back",
                     "body": body,
                     "comment": f"A surface loads an older base.md again as of {stamp} UTC; "
                                "the issue text now lists the current surfaces. Reopening."
                                + tail}]
        return [{"alert": "guidance-version", "issue": None, "action": "create-issue",
                 "reason": "no issue", "title": title, "body": body}]
    found = slot["open"]
    if found is None:
        return []
    if HOLD_LABEL in (found.get("labels") or []):
        return [{"alert": "guidance-version", "issue": found["number"], "action": "none",
                 "reason": "the owner holds the issue (on-hold)"}]
    if not known:
        return [{"alert": "guidance-version", "issue": found["number"], "action": "none",
                 "reason": "the usage source reads unknown, not clean"}]
    if in_grace:
        return [{"alert": "guidance-version", "issue": found["number"], "action": "none",
                 "reason": "a surface is older but still inside the grace period "
                           "after the latest base.md change"}]
    return [{"alert": "guidance-version", "issue": found["number"], "action": "close-issue",
             "reason": "every surface is current",
             "comment": f"The explorer document of {stamp} UTC reads every surface's newest "
                        "session at the current base.md version. Closing." + tail}]


def commands(action: dict) -> list:
    issue = str(action["issue"])
    if action["action"] == "create-issue":
        labels = [x for label in action.get("labels", [ALERT_LABEL])
                  for x in ("--label", label)]
        return [["gh", "issue", "create", "-R", EVALS_REPO, "--title", action["title"],
                 *labels, "--body-file", "-"]]
    if action["action"] == "reopen-issue":
        # A version issue also rewrites its body, which lists the surfaces.
        edit = [["gh", "issue", "edit", issue, "-R", EVALS_REPO, "--body-file", "-"]] \
            if action.get("body") else []
        return [["gh", "issue", "reopen", issue, "-R", EVALS_REPO], *edit,
                ["gh", "issue", "comment", issue, "-R", EVALS_REPO, "--body-file", "-"]]
    if action["action"] == "update-issue":
        return [["gh", "issue", "edit", issue, "-R", EVALS_REPO, "--body-file", "-"]]
    if action["action"] == "close-issue":
        return [["gh", "issue", "comment", issue, "-R", EVALS_REPO, "--body-file", "-"],
                ["gh", "issue", "close", issue, "-R", EVALS_REPO, "--reason", "completed"]]
    return []


def stdin_for(command: list, action: dict) -> str | None:
    """The text a `--body-file -` command reads: a comment command the
    comment, every other one (create, edit) the body."""
    if command[1:3] == ["issue", "comment"]:
        return action.get("comment")
    return action.get("body") or action.get("comment")


def main(argv: list | None = None, *, gh=retire_skill.default_gh, out=sys.stdout) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--doc", type=Path, required=True)
    parser.add_argument("--run-url", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        doc = json.loads(args.doc.read_text(encoding="utf-8"))
        issues = work_item_issues.fetch_issues(gh)
        actions = plan(doc, issues, args.run_url) + plan_held(doc, issues, args.run_url) \
            + plan_version(doc, issues, args.run_url)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError, KeyError, TypeError) as exc:
        print(f"copy_alert_issues: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except retire_skill.RetireError as exc:
        print(f"copy_alert_issues: {exc}", file=sys.stderr)
        return 1
    if args.dry_run:
        out.write(json.dumps({"dry_run": True, "actions": [
            {**a, "would_run": commands(a)} for a in actions]}, indent=2, sort_keys=True) + "\n")
        return 0
    if any(a["action"] == "create-issue" for a in actions):
        wanted = sorted({x for a in actions for x in a.get("labels", [ALERT_LABEL])})
        try:
            work_item_issues.ensure_labels(gh, wanted, {**ALERT_LABELS, **work_item_issues.LABELS})
        except retire_skill.RetireError as exc:
            print(f"copy_alert_issues: {exc}", file=sys.stderr)
            return 1
    failed = 0
    for action in actions:
        try:
            for command in commands(action):
                gh(command[1:], stdin_for(command, action) if "--body-file" in command
                   else None)
        except retire_skill.RetireError as exc:
            failed += 1
            print(f"copy_alert_issues: {action['alert']}: {exc}", file=sys.stderr)
            continue
        if action["action"] != "none":
            out.write(f"{action['action']}: {action['alert']}"
                      + (f" (#{action['issue']})" if action["issue"] else "") + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
