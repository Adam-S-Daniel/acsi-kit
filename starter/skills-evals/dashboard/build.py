#!/usr/bin/env python3
"""Build the ACSI Dashboard's snapshot datasets.

Every dataset is computed from three kinds of input, so nothing on the page is
typed by hand that a read could supply:

  --results  an extracted copy of the `persistent/eval-results` branch
             (test runs, the allowance meter, usage counts)
  --inputs   JSON dumps the refresh session collects each run from GitHub and
             the project (threads, scheduled tasks, workflow runs, issues and
             PRs labeled needs-owner, environment reviews, the loop's pull requests);
             see README.md, "Inputs"
  --config   the owner's own lists that no read can supply (the waiting list's
             manual asks, routine descriptions, the roster's reasons);
             kept outside this public repo, see config.example/

The repo's own evals/budget.yml and evals/roster.yml are read directly.

It also uploads the part of the public evals document the page reads as the
`explorer` dataset (page_document), and with --spend writes the weekly cost
totals in the shape of `spend/weekly.json` (explorer/schema.json, `spend_file`)
for the refresh to put on the results branch.

Usage:
  python3 dashboard/build.py --results <dir> --inputs <dir> --config <dir> --out <dir> [--now ISO] [--spend <file>]
"""
import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "harness"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import account_week  # noqa: E402
import allowance_points  # noqa: E402
from eval_facts import (add_costs, arm_model, cli_version, cost, fired_at, iso, judge,  # noqa: E402,F401
                        objective, scored_runs)
import loop_activity  # noqa: E402
import setup_status  # noqa: E402
import store_space  # noqa: E402
from spend_weeks import (API_BILLED, api_billed_usd, eval_rate as measured_eval_rate, eval_run_points,  # noqa: E402,F401
                         fires_wait, label_start, lock_due, locked_rows, parse, run_counts, week_of, week_starts,
                         week_table)

PLACEHOLDER_ID = "none"
HB_FIXED_WINDOW = timedelta(days=7)


def day_text(d):
    """A date as shown on the page: "Oct 19" (no ISO dates in visible text)."""
    if isinstance(d, str):
        d = datetime.fromisoformat(d[:10]).date()
    return f"{d:%b} {d.day}"


def week_text(d):
    """A week key as "week of Mon Nov 2"."""
    if isinstance(d, str):
        d = datetime.fromisoformat(d[:10]).date()
    return f"week of {d:%a} {d:%b} {d.day}"


def load(path, default=None):
    if not os.path.exists(path):
        if default is None:
            sys.exit(f"missing input {path}")
        return default
    with open(path) as f:
        return json.load(f)


def model_name(model_id):
    """claude-sonnet-5-5 -> Sonnet 5.5"""
    parts = (model_id or "").split("-")
    if len(parts) < 3 or parts[0] != "claude":
        return model_id
    return parts[1].capitalize() + " " + ".".join(parts[2:])


# --- Tests tab -----------------------------------------------------------------

def eval_rows(er, report_base):
    """Paired runs (with/without a skill or guidance section) and bare baseline runs
    (scripts/eval_facts.py `scored_runs`), each list given one placeholder row when empty."""
    rows, bare = scored_runs(er, report_base)
    if not bare:
        bare = [{"run_id": PLACEHOLDER_ID, "fired_at": None, "fixture": "No model-alone eval runs yet", "skill": None,
                 "model": None, "trials": None, "bare": None, "checks": None, "bare_share": None,
                 "cost_usd": None, "report_url": None, "paired_at": None, "with_share": None,
                 "without_share": None}]
    if not rows:
        rows = [{"run_id": PLACEHOLDER_ID, "fired_at": None, "fixture": "No scored eval runs yet", "skill": None,
                 "model": None, "trials": None, "with_skill": None, "without_skill": None, "checks": None,
                 "gain": None, "with_judge": None, "without_judge": None, "judge": None, "with_share": None,
                 "without_share": None, "cost_usd": None, "meter_points": None, "account_week_after": None,
                 "cli": None, "report_url": None}]
    return rows, bare


#: Hours between dashboard refreshes (7:29 AM and 7:29 PM ET), the one place the
#: interval is written: a snapshot dataset's `staleAfterHours` in page/datasets.json
#: must exceed it, which test_issue_dashboard_build checks.
REFRESH_INTERVAL_HOURS = 24


def allowance(er, now):
    sys.path.insert(0, str(REPO / "scripts"))
    sys.path.insert(0, str(REPO / "harness"))
    import allowance_guard as g
    limits = g.budget_file.load_budget(REPO / "evals" / "budget.yml")
    # The guard caps spend since the account's last weekly reset (`window_start`; the
    # guard's own reset, or a manual one), not a rolling seven days. Every figure below
    # is the guard's own number for that window, so the page never recomputes it.
    # Fires still waiting for results are unknown here (no fire log), so `pending` is
    # 0 and `room_points` is what the guard would say with no fire in flight.
    since = g.window_start(now)
    runs = g.ingested_runs(Path(er), now, since)
    st = g.account(Path(er), limits, now, (len(runs), 0), since=since, loop_reserve=False)
    # `room_points` also stops at the on-demand limit (evals/on-demand.yml).
    st = g.apply_on_demand(st, REPO, Path(er), limits, now, [])
    found = g.newest_snapshot(runs)
    # The next scheduled reset (Monday 17:00 UTC), even when a manual reset started this window.
    resets = iso(account_week.next_reset(now))
    return [{
        "measure": "eval_spend_since_reset", "window_start": iso(since), "points": st["spent"] * 100, "runs": st["runs"],
        # The on-demand limit and what counts against it, for the page's meter; null in continuous mode.
        "eval_limit_points": st["on_demand"]["limit"] * 100 if st.get("on_demand") else None,
        "eval_used_points": st["on_demand"]["used"] * 100 if st.get("on_demand") else None,
        "account_week_used": None if st["account_used"] is None else st["account_used"] * 100,
        # The part of that figure the guard added back for a meter fall the calendar lacks (0 when none).
        "account_carried_points": (st.get("account_carried") or 0.0) * 100,
        "account_reading_at": iso(found[0]) if found else None, "week_resets_at": resets,
        "week_elapsed": st["week_elapsed"],
        "room_points": g.room(st, "eval") * 100, "committed_points": st["committed"] * 100,
        "pending_points": st["pending"] * 100,
        "stop_left_points": None if st["stop_left"] is None else st["stop_left"] * 100,
        "reservation_points": st["reservation"] * 100, "computed_at": iso(now),
    }]


BUDGET_KEYS = ["weekly_cap", "per_run_cap", "per_run_overrun", "stop_when_account_above"]


def budget():
    import yaml
    b = yaml.safe_load(open(REPO / "evals" / "budget.yml"))
    return [{"setting": k, "value": b[k]} for k in BUDGET_KEYS if k in b]


def roster(cfg):
    """Model list rows from evals/roster.yml; `why` text and dropped models come from config."""
    import yaml
    r = yaml.safe_load(open(REPO / "evals" / "roster.yml"))
    why = cfg.get("why", {})
    link = cfg.get("link")
    rows = [{"model": model_name(a["id"]), "id": a["id"], "role": "Tested", "status": "In use",
             "why": why.get(a["id"], " ".join((a.get("reason") or "").split())), "link": link}
            for a in r.get("arms", [])]
    for key, role in (("judge", "Judge"), ("preflight", "Quick check")):
        m = r.get(key) or {}
        if m.get("id"):
            rows.append({"model": model_name(m["id"]), "id": m["id"], "role": role, "status": "In use",
                         "why": why.get(m["id"], " ".join((m.get("reason") or "").split())), "link": link})
    seen = {x["id"] for x in rows}
    rows += [d for d in cfg.get("dropped", []) if d["id"] not in seen]
    return rows


# --- Impact tab ----------------------------------------------------------------

# Each producer names what it read in its own field: the transcript census counts sessions,
# the local hook log counts git hook runs, the CI report counts repos, the cloud guidance
# records count cloud sessions.
# #562 (2026-11-02): the loaded-copy records count skill uses.
SCANNED_KEYS = [("sessions_scanned", "sessions"), ("runs_scanned", "git hook runs"), ("repos_scanned", "repos"),
                ("records_scanned", "cloud sessions"), ("events_scanned", "skill uses")]


def scanned(s):
    for key, unit in SCANNED_KEYS:
        if s.get(key) is not None:
            return s[key], unit
    return None, None


def usage(er):
    """Concatenate every usage/weekly-*.json (schema 1); counts stay exact.

    Returns (rows, sources, digests). A `skill-digest` row (#562) is a second
    view of the same skill uses, by loaded copy, so it goes to `digests` and
    never to `rows`, where a sum over skills would count every use twice.
    This is the one place it is split off, so the page needs no filter."""
    rows, sources, digests = [], [], []
    for path in sorted(glob.glob(os.path.join(er, "usage", "weekly-*.json"))):
        name = os.path.basename(path)
        d = load(path)
        if d.get("schema") != 1:
            sys.exit(f"{name}: schema {d.get('schema')!r}, expected 1; update build.py and the Impact tab")
        for s in d.get("sources", []):
            count, unit = scanned(s)
            # Scope alone repeats once a scope has a source per surface (#562).
            sources.append({"key": f"{name}|{s.get('scope')}|{s.get('surface')}", "file": name, "surface": s.get("surface"),
                            "scope": s.get("scope"), "from": s.get("from"), "to": s.get("to"),
                            "scanned": count, "scanned_unit": unit, "generated_at": d.get("generated_at")})
        for r in d.get("rows", []):
            if r["kind"] == "skill-digest":
                digests.append({"week": r["week"], "name": r["name"], "repo": r.get("repo") or "(no public repo)",
                                "surface": r.get("surface"), "digest": r.get("digest"),
                                "invocations": r.get("invocations", 0), "sessions": r.get("sessions")})
                continue
            if r["kind"] == "repo":
                continue  # CI pull request outcomes by repo: no panel shows them (they cover every repo, loop or not)
            # A git hook row named "all" is that week's total across checks; its own kind keeps
            # per-check sums from counting it twice.
            kind = "hook_all" if r["kind"] == "hook" and r["name"] == "all" else r["kind"]
            rows.append({"week": r["week"], "kind": kind, "name": r["name"], "repo": r.get("repo") or "(any repo)",
                         "surface": r.get("surface"), "invocations": r.get("invocations", 0),
                         "sessions": r.get("sessions"), "blocked": r.get("blocked"),
                         "overridden": r.get("overridden")})
    if not sources:
        sources = [{"key": PLACEHOLDER_ID, "file": PLACEHOLDER_ID, "surface": None, "scope": None, "from": None,
                    "to": None, "scanned": None, "scanned_unit": None, "generated_at": None}]
    if not rows:
        rows = [{"week": None, "kind": PLACEHOLDER_ID, "name": "No usage counts yet", "repo": None, "surface": None,
                 "invocations": 0, "sessions": None, "blocked": None, "overridden": None}]
    if not digests:
        digests = [{"week": None, "name": "No loaded-copy counts yet", "repo": None, "surface": None,
                    "digest": PLACEHOLDER_ID, "invocations": 0, "sessions": None}]
    return rows, sources, digests


# --- Overview tab: threads, routines, check-ins, waiting -------------------------

THREAD_STATES = {"done": "Done", "working": "Working", "review_ready": "Ready for review",
                 "blocked": "Waiting on you", "failed": "Failed", "stopped": "Stopped"}


def thread_state(s):
    """A thread's label. A resolved thread is done whatever its last state was;
    an unresolved review-ready one waits on the owner."""
    if s.get("resolved"):
        return "Done"
    if s.get("state") == "review_ready":
        return "Ready for your review"
    return THREAD_STATES.get(s.get("state"), s.get("state"))


def threads(dump, site, branches=None):
    """Rows from a list_threads dump (its `sessions` list, all pages joined).

    `session` (the id after `cse_`/`session_`) and `branch` (the thread's own git
    branch, from `thread_branches.json`) let the page tell which thread opened a PR.
    """
    titles = site.get("thread_titles", {})
    branches = branches or {}
    sess = lambda s: re.sub(r"^(cse|session)_", "", s.get("session_id") or "")
    rows = [{"title": titles.get(s["thread_id"], s["title"]),
             "state": thread_state(s),
             "last_active": s.get("last_activity_at"),
             "session": sess(s),
             "branch": branches.get(sess(s), ""),
             "link": site["thread_url"] + s["thread_id"]} for s in dump]
    rows.sort(key=lambda r: r["last_active"] or "", reverse=True)
    return rows or [{"title": "No threads yet", "state": None, "last_active": None, "link": None,
                     "id": PLACEHOLDER_ID}]


def next_cron(expr, after):
    """Next fire time of a five-field UTC cron with numeric minute/hour/day-of-week fields."""
    try:
        minute, hour, dom, month, dow = expr.split()
    except ValueError:
        return None
    if dom != "*" or month != "*":
        return None

    def values(field, lo, hi):
        if field == "*":
            return set(range(lo, hi + 1))
        out = set()
        for part in field.split(","):
            if "-" in part:
                a, b = part.split("-")
                out |= set(range(int(a), int(b) + 1))
            else:
                out.add(int(part))
        return out
    try:
        mins, hours, days = values(minute, 0, 59), values(hour, 0, 23), {d % 7 for d in values(dow, 0, 7)}
    except ValueError:
        return None
    t = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(8 * 24 * 60):
        if t.minute in mins and t.hour in hours and (t.isoweekday() % 7) in days:
            return iso(t)
        t += timedelta(minutes=1)
    return None


TRIGGER_RESULT = {"ROUTINE_RUN_STATUS_SUCCEEDED": "Succeeded", "ROUTINE_RUN_STATUS_FAILED": "Failed",
                  "ROUTINE_RUN_STATUS_ABANDONED": "Abandoned",
                  "ROUTINE_RUN_STATUS_RUNNING": "Running", "ROUTINE_RUN_STATUS_PENDING": "Running"}
RUN_RESULT = {"success": "Succeeded", "failure": "Failed", "cancelled": "Cancelled", "timed_out": "Failed",
              "skipped": "Skipped"}


def repo_drift(expected, attached):
    """Counts of repositories a task's spec expects but it lacks (missing) and that it has beyond
    the spec (extra), compared case-insensitively on owner/name. None unless both lists are known.
    Counts only: a private repository's name never reaches the row."""
    if not isinstance(expected, list) or not isinstance(attached, list):
        return None
    want = {str(x).lower() for x in expected}
    have = {str(x).lower() for x in attached}
    return {"missing": len(want - have), "extra": len(have - want)}


def routines(cfg, triggers, workflow_runs, now, workflow_states=None):
    """One row per routine. Config gives the words (and `added`, the date it started);
    the last and next run and health come from reads."""
    rows = []
    for r in cfg:
        if r.get("retired"):
            continue  # the table and its "N of M healthy" count cover live routines only
        src = r.get("source") or {}
        last_run = last_result = next_run = None
        enabled = True
        t = {}
        if src.get("kind") == "trigger":
            t = (triggers.get(src["id"]) or {}).get("trigger") or triggers.get(src["id"]) or {}
            lr = t.get("last_run") or {}
            last_run = lr.get("fired_at")
            last_result = TRIGGER_RESULT.get(lr.get("status"), lr.get("status")) if lr else None
            next_run = t.get("next_run_at")
            enabled = t.get("enabled", True)
        elif src.get("kind") == "workflow":
            key = src["repo"] + ":" + src["workflow"]
            runs = workflow_runs.get(key) or []
            # A workflow turned off in GitHub (disabled_manually, disabled_inactivity) reads as Paused.
            enabled = (workflow_states or {}).get(key, "active") == "active"
            runs = sorted(runs, key=lambda x: x.get("created_at") or "", reverse=True)
            if runs:
                last_run = runs[0].get("created_at")
                last_result = ("Running" if runs[0].get("status") != "completed"
                               else RUN_RESULT.get(runs[0].get("conclusion"), runs[0].get("conclusion")))
            if src.get("cron"):
                next_run = next_cron(src["cron"], now)
        last_run = iso(parse(last_run)) if last_run else r.get("last_run")
        next_run = iso(parse(next_run)) if next_run else None
        if not enabled:
            health = "Paused"
        elif last_result == "Failed":
            health = "Failing"
        elif last_result in ("Cancelled", "Abandoned"):
            health = "Check"
        elif not last_run:
            # No recorded run is never "OK". It is "Late" once a run was due (its next run
            # is past, or it expects runs, none is scheduled and nothing says when it was
            # added), else "Not run yet".
            # A routine that expects runs and has had twice its interval since `added`
            # (a date in the config) is late too, whatever its next scheduled run says:
            # a workflow that never fired always has a future cron slot.
            wait = timedelta(hours=2 * r["expect_every_hours"]) if r.get("expect_every_hours") else None
            added = parse(r["added"] + "T00:00:00Z" if len(r.get("added") or "") == 10 else r.get("added"))
            due = ((next_run and parse(next_run) <= now) or (r.get("expect_every_hours") and not next_run and not added)
                   or (wait and added and now - added > wait))
            health = "Late" if due else "Not run yet"
        elif r.get("expect_every_hours") and now - parse(last_run) > timedelta(hours=2 * r["expect_every_hours"]):
            health = "Late"
        else:
            health = "OK"
        drift = repo_drift(r.get("repos"), t.get("attached_repos"))
        if drift and drift["missing"] + drift["extra"] and health == "OK":
            health = "Check"
        rows.append({"name": r["name"], "what": r["what"], "schedule": r["schedule"], "last_run": last_run,
                     "last_result": last_result, "next_run": next_run,
                     "health": health, "note": r.get("note", ""), "id": src.get("id") or src.get("workflow"),
                     "link": r.get("link"), "repo_drift": drift})
    return rows


WORKFLOW_STATE = {"queued": "Queued", "waiting": "Queued", "pending": "Queued", "requested": "Queued",
                  "in_progress": "Running"}
CONCLUSION_STATE = {"success": "Succeeded", "failure": "Failed", "timed_out": "Failed",
                    "startup_failure": "Failed", "cancelled": "Cancelled", "skipped": "Skipped",
                    "neutral": "Skipped", "action_required": "Needs approval"}
ROUTINE_STATE = {"SUCCEEDED": "Succeeded", "FAILED": "Failed", "PENDING": "Running", "RUNNING": "Running"}
STREAM_DAYS = 7
STREAM_CAP = 500
#: A cancellation the loop expects (loop_activity.cancel_reason) is not a problem.
CANCEL_STATE = {"replaced": "Replaced by a newer run", "refused": "Held back (eval limit or pause)"}
PROBLEM_STATES = ("Failed", "Cancelled", "Needs approval")


def run_stream(dump, now):
    """The loop's recent workflow runs and scheduled-task runs, newest first, for the
    Activity log (scripts/loop_activity.py decides which runs are the loop's)."""
    cutoff = now - timedelta(days=STREAM_DAYS)
    seen = {}
    names = dump.get("workflow_names") or {}

    def add(key, at, row):
        when = parse(at)
        if key and when and when >= cutoff and key not in seen:
            seen[key] = {"key": key, "at": iso(when), **row}

    for w in dump.get("workflow_runs") or []:
        workflow = names.get(f'{w.get("repo")}:{w.get("path")}')
        if not loop_activity.workflow_in_loop(w.get("repo") or "", w.get("path"), workflow):
            continue
        if w.get("status") == "completed":
            c = w.get("conclusion") or ""
            why = loop_activity.cancel_reason(w, dump["workflow_runs"], w.get("refused") is True)
            state = CANCEL_STATE.get(why) or CONCLUSION_STATE.get(c, c.replace("_", " ").capitalize() or "Done")
            start, end = parse(w.get("created_at")), parse(w.get("updated_at"))
            dur = int((end - start).total_seconds()) if start and end else None
        else:
            state = WORKFLOW_STATE.get(w.get("status"), str(w.get("status") or "").replace("_", " ").capitalize())
            dur = None
        add(w.get("html_url"), w.get("created_at"), {
            "kind": "workflow", "source": (w.get("repo") or "").split("/")[-1], "name": workflow,
            "title": w.get("display_title") or w.get("workflow"), "state": state,
            "duration_s": max(dur, 0) if dur is not None else None, "link": w.get("html_url")})
    for r in dump.get("routine_runs") or []:
        if not loop_activity.task_in_loop(r.get("name")):
            continue
        status = str(r.get("status") or "").replace("ROUTINE_RUN_STATUS_", "")
        done = status not in ("PENDING", "RUNNING") and r.get("finished_at")
        dur = int((parse(r["finished_at"]) - parse(r["fired_at"])).total_seconds()) if done and r.get("fired_at") else None
        add(f"{r.get('trigger_id')}@{r.get('fired_at')}", r.get("fired_at"), {
            "kind": "routine", "source": "scheduled task", "name": r.get("name"), "title": r.get("name"),
            "state": ROUTINE_STATE.get(status, status.replace("_", " ").capitalize()),
            "duration_s": max(dur, 0) if dur is not None else None,
            "link": "https://claude.ai/scheduled-task/" + str(r.get("trigger_id"))})
    # Problems stay for the whole window; the cap trims only the rest, so a busy week cannot hide a failure.
    rows = sorted(seen.values(), key=lambda r: r["at"], reverse=True)
    problems = [r for r in rows if r["state"] in PROBLEM_STATES]
    keep = {id(r) for r in problems} | {id(r) for r in [r for r in rows if r["state"] not in PROBLEM_STATES][:STREAM_CAP]}
    rows = [r for r in rows if id(r) in keep]
    return rows or [{"key": PLACEHOLDER_ID, "at": None, "kind": None, "source": None,
                     "name": "No loop runs in the last 7 days", "title": None, "state": None,
                     "duration_s": None, "link": None}]


def checkins(trigger_list, channel_id, now):
    """Pending one-shot scheduled tasks of this project (list_triggers, recurring=false)."""
    rows = [{"when": t["run_once_at"], "what": t.get("name") or "Check-in", "id": t["id"]}
            for t in trigger_list
            if t.get("run_once_at") and t.get("enabled", True) and parse(t["run_once_at"]) > now
            and (not channel_id or t.get("hearth_channel_id") == channel_id)]
    rows.sort(key=lambda r: r["when"])
    return rows or [{"when": None, "what": "None scheduled right now", "id": PLACEHOLDER_ID}]


STANDING_YES_DAYS = 7
STANDING_YES_ZONE = "UTC"
_SY_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[ T]+(\d{1,2}):(\d{2})(?:\s*([AaPp])[Mm])?)?")
_SY_URL = re.compile(r"https?://[^\s|<>)\]]+")


def _sy_link_label(url):
    """`repo#N` for a pull request or issue URL, else the repository name, else the host."""
    parts = [p for p in url.split("//", 1)[-1].split("/") if p]
    if len(parts) >= 4 and parts[3] in ("pull", "pulls", "issues") and len(parts) >= 5:
        return f"{parts[2]}#{parts[4]}"
    return parts[2] if len(parts) >= 3 else parts[0]


def standing_yes(text, now):
    """The standing-yes panel's rows: the log's table rows from the last STANDING_YES_DAYS days.

    `text` is the log's markdown (None when the file is missing). A row is `date | thread | what
    was done | link`, with or without the outer pipes or a leading `- `; the date is UTC as the writer typed
    it (optionally followed by a time), so it is compared against today's date in that zone and
    never converted. Lines that do not start with a date (prose, header, separator) are skipped.
    A bullet that starts with a date but lacks the four cells is kept whole as what was done, so
    a thread that used commas for pipes does not vanish from the panel.
    Newest first. A missing log reads as one `missing` row and an empty window as one `empty` row;
    neither fails the build."""
    if text is None:
        return [{"id": "missing", "day": None, "date": None, "thread": None, "what": "Log not found", "links": []}]
    from zoneinfo import ZoneInfo
    today = now.astimezone(ZoneInfo(STANDING_YES_ZONE)).date()
    oldest = today - timedelta(days=STANDING_YES_DAYS - 1)
    found = []
    for i, line in enumerate(text.splitlines()):
        line = line.strip()
        bullet = line.startswith("- ")
        if bullet:
            line = line[2:].lstrip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 4 and bullet and (loose := _SY_DATE.match(line)):
            cells = [loose.group(0), "", line[loose.end():].lstrip(" ,:;·|-"), line]
        m = _SY_DATE.match(cells[0]) if len(cells) >= 4 else None
        if not m:
            continue
        try:
            day = datetime.fromisoformat(m.group(1)).date()
        except ValueError:
            continue
        if not oldest <= day <= today:
            continue
        minutes, shown = -1, None
        if m.group(2):
            hour, minute, ap = int(m.group(2)), int(m.group(3)), (m.group(4) or "").lower()
            if ap:
                hour = hour % 12 + (12 if ap == "p" else 0)
            if hour < 24 and minute < 60:
                minutes = hour * 60 + minute
                shown = f"{hour % 12 or 12}:{minute:02d} {'PM' if hour >= 12 else 'AM'}"
        links = [{"url": u, "label": _sy_link_label(u)} for u in _SY_URL.findall(cells[-1])]
        found.append(((day, minutes, i), {"id": f"r{i}", "day": day.isoformat(),
                                          "date": day_text(day) + (f", {shown}" if shown else ""),
                                          "thread": cells[1], "what": "|".join(cells[2:-1]).strip(), "links": links}))
    found.sort(key=lambda f: f[0], reverse=True)
    rows = [r for _, r in found]
    return rows or [{"id": "empty", "day": None, "date": None, "thread": None,
                     "what": "No uses in the last 7 days", "links": []}]


def waiting(snap, needs_owner, reviews, open_heads, thread_dump, link_states, site, store=None):
    """Everything that waits on the owner, from reads first and the manual list last.

    A run waiting on an environment review counts only on the current head of an open
    PR: older runs on the same branch stay `waiting` forever and decide nothing.
    """
    rows = []
    for it in needs_owner:
        labels = {(lb.get("name") if isinstance(lb, dict) else lb) for lb in it.get("labels") or []}
        if "on-hold" in labels or it.get("state", "open") != "open":
            continue
        repo = it.get("repository") or "/".join((it.get("repository_url") or "").split("/")[-2:])
        rows.append({"item": it["title"], "why": "Labeled needs-owner", "since": it.get("created_at"),
                     "link": it["html_url"], "where": repo})
    for rv in reviews:
        if rv.get("head_sha") not in set(open_heads.get(rv["repo"], [])):
            continue
        rows.append({"item": f"Approve the {rv['environment']} review for {rv['name']}",
                     "why": "A required environment review waits on you", "since": rv.get("created_at"),
                     "link": rv["job_url"], "where": rv["repo"]})
    why = {"blocked": "The thread waits on your answer", "review_ready": "Ready for your review"}
    for s in thread_dump:
        if s.get("state") in why and not s.get("resolved"):
            rows.append({"item": site.get("thread_titles", {}).get(s["thread_id"], s["title"]),
                         "why": why[s["state"]], "since": s.get("last_activity_at"),
                         "link": site["thread_url"] + s["thread_id"], "where": "Thread"})
    groups = {}
    for c in snap.get("cleanup", []):
        if c.get("waiting_on_you") and c["status"] != "Done":
            groups.setdefault(c["waiting_on_you"], []).append(c)
    for reason, items in groups.items():
        rows.append({"item": "Cleanup items " + ", ".join(c["id"] for c in items), "why": reason,
                     "since": min((c.get("waiting_since") or "") for c in items) or None,
                     "link": None, "where": "Cleanup list"})
    for m in snap.get("waiting_manual", []):
        if m.get("link") and link_states.get(m["link"]) in ("closed", "merged"):
            continue
        rows.append(m)
    if store:
        rows.append({"item": store, "why": "When it is full, the page can no longer be updated", "since": None,
                     "link": None, "where": "Dashboard"})
    for r in rows:
        r["id"] = r.get("link") or r["item"]
    return rows or [{"item": "Nothing waiting on you", "why": None, "since": None, "link": None,
                     "where": None, "id": PLACEHOLDER_ID}]


# --- Cost and benefit tab --------------------------------------------------------

# A cost week starts at the account's weekly reset (Monday 17:00 UTC) and is labeled by that date;
# the first is `cost_start` in evals/account-week.yml.
WEEK = timedelta(days=7)
#: The rate a run or fire with no token counts is priced at (evals/budget.yml, its one home).
BUDGET_CONFIG = REPO / "evals" / "budget.yml"
BAR_DUE = "2026-12-15"
BAR_JUDGED_AT = datetime(2026, 12, 16, tzinfo=timezone.utc)
BAR_MIN_CHANGES = 3
BAR_MAX_BUILD_POINTS = 10
# Loop PR head-branch prefix -> kind of change.
LOOP_KINDS = {"eval-improve/": "edit", "draft-skill/": "new skill", "retire-skill/": "removal",
              "eval-guidance-improve/": "guidance edit", "retire-guidance/": "guidance removal"}


def load_jsonl(path):
    """Rows of a JSON-lines file; a missing file is empty and a damaged line is skipped."""
    if not os.path.exists(path):
        return []
    rows = []
    with open(path) as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("v", 1) == 1:
                rows.append(row)
    return rows


def spread(amount, a, b, starts):
    """{week index: share} of `amount` spread uniformly over [a, b]; an empty span is one instant (a)."""
    if not amount or amount <= 0:
        return {}
    if b <= a:
        i = week_of(a, starts)
        return {} if i is None else {i: amount}
    out = {}
    for i, s in enumerate(starts):
        overlap = (min(b, s + WEEK) - max(a, s)).total_seconds()
        if overlap > 0:
            out[i] = amount * overlap / (b - a).total_seconds()
    return out


def session_spend(samples, starts):
    """({week index: dollars}, {week indexes holding backfilled spend}) from session_costs rows.

    Per session, spend between two samples is the rise in cumulative cost (never negative), spread over
    the time between them. A session's cost before its first sample is spread from its creation to
    min(last update, first sample), so it is an estimate."""
    usd, estimated = {}, set()
    by = {}
    for r in samples:
        at = parse(r.get("at"))
        if r.get("cost_usd") is None or not r.get("session_id") or at is None:
            continue
        by.setdefault(r["session_id"], []).append((at, float(r["cost_usd"]), r))
    for rows in by.values():
        rows.sort(key=lambda x: x[0])
        at0, cost0, first = rows[0]
        created = parse(first.get("created_at")) or at0
        updated = parse(first.get("updated_at")) or at0
        for i, share in spread(cost0, created, min(updated, at0), starts).items():
            usd[i] = usd.get(i, 0) + share
            if share > 0:
                estimated.add(i)
        for (a, ca, _), (b, cb, _) in zip(rows, rows[1:]):
            for i, share in spread(max(0, cb - ca), a, b, starts).items():
                usd[i] = usd.get(i, 0) + share
    return usd, estimated


def legacy_usd_per_point(path=None):
    """evals/budget.yml `legacy_usd_per_point`: what a run or fire with no token counts by type is priced at.
    Exits with what is wrong when the file or the value is missing: the pages never guess a rate."""
    sys.path.insert(0, str(REPO / "harness"))
    import budget as budget_file
    path = Path(path or BUDGET_CONFIG)
    try:
        limits = budget_file.load_budget(path)
    except (OSError, budget_file.BudgetError) as e:
        sys.exit(f"{path}: cannot read the budget ({type(e).__name__}: {e}); it must set "
                 f"{budget_file.LEGACY_RATE}, dollars per point for calls with no token counts")
    rate = limits.get(budget_file.LEGACY_RATE)
    if rate is None:
        sys.exit(f"{path}: {budget_file.LEGACY_RATE} is missing: dollars per point for calls with no token counts")
    return rate


def budget_allowance_scale(path=None):
    """evals/budget.yml's allowance scale (harness/budget.py ALLOWANCE_SCALE for its `claude_plan`): points of
    the account's own week per point of the Ultra-measured weight table. 1 when the budget cannot be read, as
    the pages' other readers of an optional budget value do."""
    sys.path.insert(0, str(REPO / "harness"))
    import budget as budget_file
    try:
        return budget_file.allowance_scale(budget_file.load_budget(Path(path or BUDGET_CONFIG)))
    except (OSError, budget_file.BudgetError):
        return 1


def lock_columns(locked, starts, columns):
    """`columns`, {key of a week row in spend/weekly.json: {week index: value}}, with each locked week's
    entry (`locked`, spend_weeks.locked_rows) taken from its row: a number replaces it, a null or missing
    value removes it, as the computed columns leave a week without one. Without a locked week they come
    back as they are."""
    if not locked:
        return columns
    out = {}
    for key, values in columns.items():
        merged = dict(values)
        for i, s in enumerate(starts):
            row = locked.get(s.date().isoformat())
            if row is None:
                continue
            value = row.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                merged[i] = value
            else:
                merged.pop(i, None)
        out[key] = {i: merged[i] for i in sorted(merged)}
    return out


def week_share(start, now):
    """The share of the usual rate at which the plan's limits counted use over the week from `start`, so far
    (harness/account_week.py `mean_rate_share`): 1 but in a `rate_periods` row of evals/account-week.yml."""
    return account_week.mean_rate_share(start, max(start, min(now, start + WEEK)))


def current_run_points(er, plan, starts, now, legacy_rate, scale, run_pts):
    """The eval runs' summed points with every week at the current table (skills-evals#1274 section 4.2): a
    figure that compares weeks, as allowance per verdict does, uses one table. A week the current table priced
    keeps its figure in `run_pts` (as charged, a locked week's row included), so with one table in the index
    this is the sum of `run_pts`; only a week of an older table, or one in which the plan's limits counted use
    at a share of the usual rate (`week_share`), is priced again from its runs' token counts."""
    current = allowance_points.charged_table(starts[-1]) if starts else None
    older = {i for i, s in enumerate(starts) if week_table(s, now) != current or week_share(s, now) != 1}
    again = eval_run_points(er, plan, starts, legacy_rate, scale, current)[0] if older else {}
    return sum(again.get(i, 0) for i in older) + sum(v for i, v in run_pts.items() if i not in older)


def thread_usd_per_point(rows, build_usd, starts, now, eval_points, other_points=None):
    """(project-thread dollars per point or None, basis, weeks used), derived from the account meter.

    For each complete cost week with an account reading (the largest `account_week_after`, a percent, so
    points, among the eval runs fired in it): the reading less that week's eval points (`eval_points`,
    {week index: points}) and its `other_points` ({week index: points}, the scheduled tasks') is what the threads
    used. Thread dollars over those points, summed over the weeks. None, with the reason, when no week has a
    reading or the readings leave no points for the threads."""
    points = usd = weeks = 0
    # Each week's residual is brought to the usual rate (`week_share`), so a week the limits counted at half
    # does not read as cheaper threads.
    for i, s in enumerate(starts):
        if s + WEEK > now:
            continue
        mine = [r for r in rows if week_of(parse(r["fired_at"]), starts) == i]
        seen = [r["account_week_after"] for r in mine if r.get("account_week_after") is not None]
        if not seen:
            continue
        points += (max(seen) - (eval_points.get(i) or 0) - ((other_points or {}).get(i) or 0)) / week_share(s, now)
        usd += build_usd.get(i, 0)
        weeks += 1
    if not weeks:
        return None, "no complete week has an account meter reading yet", 0
    if points <= 0 or usd <= 0:
        return None, f"the account meter readings of {weeks} complete weeks leave no points for project threads", weeks
    return usd / points, (f"thread dollars over the account meter's weekly reading less eval and scheduled-task points, {weeks} complete "
                          "weeks; the meter also counts use outside this project, so development points are an upper "
                          "bound"), weeks


def loop_changes(prs):
    """Merged loop PRs: {repo, number, url, kind, subject, merged_at}; unmerged ones are not changes."""
    out, seen = [], set()
    for p in prs:
        ref, merged = p.get("head_ref") or "", parse(p.get("merged_at"))
        kind = next((k for pre, k in LOOP_KINDS.items() if ref.startswith(pre)), None)
        key = (p.get("repo"), p.get("number"))
        if not kind or merged is None or key in seen:
            continue
        seen.add(key)
        out.append({"repo": p.get("repo"), "number": p.get("number"), "url": p.get("url"), "kind": kind,
                    "subject": ref.split("/", 1)[1].split("/")[0], "merged_at": merged})
    return out


def decided_count(explorer):
    """Skills plus guidance sections whose verdict is a decided one (anything but none or insufficient)."""
    rows = list(explorer.get("skills") or []) + list((explorer.get("guidance") or {}).get("sections") or [])
    return sum(1 for r in rows if r.get("verdict") not in (None, "insufficient"))


def removed_with_runs(explorer):
    """Removed skills with recorded eval runs (explorer `removed_skills`, #1306): their dollars are in the spend
    totals but they are in no listed skill's verdict, and their removal was itself a decision."""
    return sum(1 for r in explorer.get("removed_skills") or [] if r.get("discarded_runs"))


def week_uses(change, label, usage_rows):
    """Uses in one cost week of a change's subject: the sessions that used a skill (its invocations, in a row with no
    session count: one session's subagents can call a skill many times, skills-evals#1491), or that loaded guidance."""
    day = datetime.fromisoformat(label).date() + timedelta(days=3)  # usage rows are keyed by ISO Monday,
    label = (day - timedelta(days=day.weekday())).isoformat()  # so take the one most of this cost week is in
    if change["kind"].startswith("guidance"):
        return sum(r.get("sessions") or 0 for r in usage_rows
                   if r["kind"] == "guidance" and r["name"] == "full" and r["week"] == label)
    return sum(r.get("sessions") or r.get("invocations") or 0 for r in usage_rows
               if r["kind"] == "skill" and r["name"] == change["subject"] and r["week"] == label)


def r2(v):
    return None if v is None else round(v, 2)


def approx(value, unit):
    """'≈12.3 points' for allowance spend (approximate: estimated from token counts); '$4.50' for API credit."""
    if value is None:
        return "no value"
    return f"\u2248{value:,.1f} points" if unit == "points" else f"${value:,.2f}"


def scheduled_week_usd(sched, starts, now, key="usd_per_week"):
    """{week index: amount} of scheduled-task runs: `sched[key]` (`usd_per_week` or a `points_per_week`) a week
    from the week holding `since` (the fire ledger's first recorded run; earlier weeks have no measurement), the
    current week only for its elapsed part. An estimate: each task's runs a week times its median run cost.
    Points are as the plan's limits counted them that week (`week_share`); dollars are dollars."""
    if not sched or sched.get(key) is None or sched.get("since") is None:
        return {}
    out = {}
    for i, s in enumerate(starts):
        if s + WEEK <= sched["since"]:
            continue
        out[i] = sched[key] * min(1.0, (now - s) / WEEK) * (1 if key == "usd_per_week" else week_share(s, now))
    return out


def cost_benefit(er, plan_rows, usage_rows, samples, owner_msgs, prs, explorer, now, start=None,
                 raw=None, legacy_rate=None, sched=None, fire_sessions=()):
    """(weeks rows, summary rows) for the Spend and use group's cost panel. `raw`, a
    dict, receives the week rows, the totals and the rates before rounding.

    What the system uses is eval runs and scheduled tasks, both from the weekly Max allowance and shown as
    approximate points estimated from their token counts by type (eval_run_points; scheduled_tasks'
    `points_per_week`; anything with no token counts at `legacy_rate`, evals/budget.yml), plus API-billed eval
    runs, paid from the monthly API credit, kept in dollars and never in a points total. `sched` is
    {usd_per_week, points_per_week, since} from scheduled_tasks (None without the fire ledger: no value, never a
    guess). The rates in `raw` are measured, not set: eval run dollars over their estimated points, scheduled-task
    dollars over theirs; the pages convert a single run's dollars with them.

    Project threads are development (the owner building and refining the system, the owner 2026-11-17): reported
    apart (summary rows with group "development"), at the rate thread_usd_per_point derives from the
    account meter, and never added to a system total. A session in `fire_sessions` (the fire ledger's
    session ids) is a scheduled-task run that a project made, so it is left out of development.
    `run_meter_points`, the meter's movement during skill eval runs, stays in the data for reference only.

    A locked week (spend_weeks.locked_rows over `er`'s `spend/weekly.json`, skills-evals#1274 W4) takes every
    column its row holds from the row, so nothing computed today moves it, the pooled rates included;
    `raw` marks it `locked_row` (the row itself, for `spend_file` to copy) and marks a week this refresh
    locks `lock`. A week with a row but no longer among the weeks (`start` moved) is `raw["kept_rows"]`.
    A degraded refresh locks nothing: with no session cost samples, no fire ledger (`sched` None) or no
    `routine-results/` in `er`, the columns a lock would freeze are missing or empty, so the week waits
    for a healthy refresh."""
    legacy_rate = legacy_usd_per_point() if legacy_rate is None else legacy_rate
    plan = [r for r in plan_rows if r.get("run_id") != PLACEHOLDER_ID]
    usage_rows = [r for r in usage_rows if r["kind"] != PLACEHOLDER_ID]
    start = start or account_week.cost_start()
    starts = week_starts(start, now)
    fire_sessions = set(fire_sessions)
    dev_usd, dev_est = session_spend([r for r in samples if r.get("session_id") not in fire_sessions], starts)
    scale = budget_allowance_scale()
    run_pts, run_usd_week, token_usd, token_points = eval_run_points(er, plan, starts, legacy_rate, scale)
    # Dollars per point of the account's own week: the legacy rate is per Ultra point.
    eval_rate = measured_eval_rate(token_usd, token_points, legacy_rate, scale)
    eval_rate_basis = ("measured: dollars over estimated points of the eval runs priced from token counts"
                       if token_points > 0 else "no eval run has token counts yet: evals/budget.yml legacy_usd_per_point")
    sched_usd = scheduled_week_usd(sched, starts, now)
    sched_pts = scheduled_week_usd(sched, starts, now, "points_per_week")
    run_count, run_meter = run_counts(plan, starts)
    locked = locked_rows(er)
    cols = lock_columns(locked, starts, {
        "run_points": run_pts, "run_usd": run_usd_week, "api_usd": api_billed_usd(er, starts),
        "eval_runs": run_count, "plan_meter_points": run_meter, "thread_spend_usd": dev_usd,
        "scheduled_usd": sched_usd, "scheduled_points": sched_pts,
        "scheduled_loop_points": scheduled_week_usd(sched, starts, now, "loop_points_per_week")})
    run_pts, run_usd_week, api, run_count = cols["run_points"], cols["run_usd"], cols["api_usd"], cols["eval_runs"]
    run_meter, dev_usd, sched_usd, sched_pts = (cols["plan_meter_points"], cols["thread_spend_usd"],
                                                cols["scheduled_usd"], cols["scheduled_points"])
    sched_rate = (sched["usd_per_week"] / sched["points_per_week"]
                  if sched and sched.get("points_per_week") and sched.get("usd_per_week") else None)
    thread_rate, basis, _ = thread_usd_per_point(plan, dev_usd, starts, now, run_pts, sched_pts)
    # No thread dollars is no development points at any rate; any other amount needs the derived rate.
    to_dev_points = lambda usd, share=1: 0.0 if not usd else None if thread_rate is None else usd / thread_rate * share
    changes = [c for c in loop_changes(prs) if week_of(c["merged_at"], starts) is not None]
    verdicts = decided_count(explorer)
    msgs = {m["message_id"]: m for m in owner_msgs if m.get("message_id") and parse(m.get("sent_at"))}
    weeks, run_usd, week_run_usds = [], 0, []
    for i, s in enumerate(starts):
        label, end = s.date().isoformat(), s + WEEK
        run_meter_points = run_meter.get(i, 0)
        week_run_usd = run_usd_week.get(i, 0)
        run_usd += week_run_usd
        week_run_usds.append(week_run_usd)
        run_points_est = run_pts.get(i, 0)
        sched_points = sched_pts.get(i)
        weeks.append({
            "week": label, "run_count": run_count.get(i, 0), "run_points_est": run_points_est, "run_meter_points": run_meter_points,
            "sched_points": sched_points,
            "total_points": None if sched_points is None else run_points_est + sched_points,
            "api_usd": api.get(i, 0), "dev_usd": dev_usd.get(i, 0), "dev_points": to_dev_points(dev_usd.get(i, 0), week_share(s, now)),
            "dev_estimated": i in dev_est,
            "changes": sum(1 for c in changes if week_of(c["merged_at"], starts) == i),
            "real_work_reach": sum(week_uses(c, label, usage_rows) for c in changes if c["merged_at"] < end),
            "owner_messages": sum(1 for m in msgs.values() if week_of(parse(m["sent_at"]), starts) == i),
            "verdicts": verdicts if i == len(starts) - 1 else None})
    complete = [w for w, s in zip(weeks, starts) if s + WEEK <= now]
    last = complete[-1] if complete else None
    thread_usd, api_usd, sched_total = sum(dev_usd.values()), sum(api.values()), sum(sched_usd.values())
    run_points, dev_points = sum(run_pts.values()), [w["dev_points"] for w in weeks]
    dev_points = None if None in dev_points else sum(dev_points)
    cur_run_points = current_run_points(er, plan, starts, now, legacy_rate, scale, run_pts)
    sched_points = sum(sched_pts.values()) if sched_pts else None
    points = None if sched_points is None else run_points + sched_points
    # Allowance per verdict compares every week, so it is priced at one table, the current one, and at
    # the usual rate, so a week the limits counted at half does not make a verdict look cheaper.
    cur_sched_points = None if sched_points is None else sum(v / week_share(starts[i], now) for i, v in sched_pts.items())
    cur_points = None if sched_points is None else cur_run_points + cur_sched_points
    reached = 0
    for c in changes:
        if any(week_uses(c, s.date().isoformat(), usage_rows) for s in starts if c["merged_at"] < s + WEEK):
            reached += 1
    bar_changes = reached >= BAR_MIN_CHANGES
    dev_known = last is not None and last["dev_points"] is not None
    bar_build = dev_known and last["dev_points"] < BAR_MAX_BUILD_POINTS
    due = f"Due {day_text(BAR_DUE)}"
    status = lambda ok: "Met" if ok else "Not met"
    since = day_text(start.date())
    sched_since = day_text(starts[min(sched_pts)].date()) if sched_pts else None
    sched_week = sched.get("points_per_week") if sched else None
    summary = [
        {"key": "points_per_verdict", "label": "Allowance per verdict",
         "value": cur_points / verdicts if verdicts and cur_points is not None else None, "target": None,
         "status": None,
         "note": f"At the usual rate and today's prices, so a week the limits counted at half counts in full; since {since}: "
                 f"{approx(cur_points, 'points')} (eval runs {approx(cur_run_points, 'points')}, scheduled tasks "
                 + (f"{approx(cur_sched_points, 'points')} from {sched_since}" if sched_pts else "no value")
                 + f") over {verdicts} verdicts. Development is not included"},
        {"key": "api_usd_per_verdict", "label": "API credit per verdict",
         "value": api_usd / verdicts if verdicts else None, "target": None, "status": None,
         "note": f"API-billed eval runs, paid from the monthly API credit, not the allowance: {approx(api_usd, 'usd')} "
                 f"since {since} over {verdicts} verdicts"},
        {"key": "sched_points_per_week", "label": "Scheduled tasks a week", "value": sched_week, "target": None,
         "status": None, "note": "Estimated: each task's runs a week times its median run's points, from its token "
                                 "counts by type, on its current model"
                                 + (f"; {len(sched['unmeasured'])} unmeasured" if sched and sched.get("unmeasured") else "")
                                 + ". The eval runner is counted in eval runs"},
        {"key": "decision_yield", "label": "Loop changes and verdicts", "value": f"{len(changes)} of {verdicts}",
         "target": None, "status": None,
         "note": "Loop changes merged since " + since + ", against the keep and remove verdicts reached"
                 + ("" if verdicts else " (none yet)")},
        {"key": "real_work_reach", "label": "Real-work reach, latest complete week",
         "value": last["real_work_reach"] if last else None, "target": None, "status": None,
         "note": "Uses of changed skills and guidance in the " + week_text(last["week"]) if last else "No complete week yet"},
        {"key": "bar_changes", "label": "Changes used in real work", "value": reached,
         "target": f"at least {BAR_MIN_CHANGES}", "status": status(bar_changes),
         "note": f"{due}. Merged loop changes whose target was used at least once after the merge"},
        {"key": "eval_usd_per_point", "label": "Eval run dollars per point", "value": eval_rate, "target": None,
         "status": None, "note": "For reference: " + eval_rate_basis},
        {"key": "sched_usd_per_point", "label": "Scheduled-task dollars per point", "value": sched_rate,
         "target": None, "status": None,
         "note": "For reference: the scheduled tasks' dollars a week over their estimated points a week"
                 if sched_rate is not None else "No scheduled-task estimate yet"},
        {"key": "dev_points", "label": "Development since " + since, "value": dev_points, "target": None,
         "status": None, "group": "development",
         "note": "Approximate. Project threads: you building and refining ACSI, not its own use"},
        {"key": "bar_build", "label": "Development, latest complete week", "group": "development",
         "value": last["dev_points"] if last else None,
         "target": f"< {BAR_MAX_BUILD_POINTS} points a week", "status": status(bar_build) if dev_known else None,
         "note": f"{due}. " + (("Approximate points of project-thread spend in the " + week_text(last["week"])
                               if dev_known else "No development rate yet: " + basis) if last else "No complete week yet")},
        {"key": "thread_usd_per_point", "label": "Development dollars per point", "value": thread_rate,
         "target": None, "status": None, "group": "development", "note": "Derived: " + basis},
    ]
    for row in summary:
        row.setdefault("group", "system")
    if now >= BAR_JUDGED_AT:
        summary.append({"key": "bar_verdict", "label": "Dec 15 goals", "target": None, "status": None, "group": "system",
                        "value": "Met: keep the eval system" if bar_changes and bar_build
                        else "Missed: cut back to guidance-only evals", "note": f"Both goals were due {day_text(BAR_DUE)}"})
    if raw is not None:
        fires, as_of = explorer.get("fires_without_results"), parse(explorer.get("generated_at"))
        healthy = bool(samples) and sched is not None and os.path.isdir(os.path.join(er, "routine-results"))
        raw["weeks"] = [{**w, "run_usd": u, "scheduled_usd": sched_usd.get(i),
                         "sched_loop_points": cols["scheduled_loop_points"].get(i), "locked_row": locked.get(w["week"]),
                         "lock": healthy and w["week"] not in locked and lock_due(starts[i], now, fires_wait(fires, as_of, starts[i]))}
                        for i, (w, u) in enumerate(zip(weeks, week_run_usds))]
        raw["kept_rows"] = [row for label, row in sorted(locked.items())
                            if label not in {s.date().isoformat() for s in starts}]
        # Rates are reference only, for the pages' per-run dollars; totals above are summed points.
        raw["rates"] = {"eval_usd_per_point": eval_rate, "scheduled_task_usd_per_point": sched_rate,
                        "thread_usd_per_point": thread_rate}
        system = run_usd + sched_total + api_usd
        raw["total"] = {"since": start.date().isoformat(), "usd": system, "run_usd": run_usd,
                        "scheduled_usd": sched_total if sched_usd else None,
                        "run_points": run_points, "scheduled_points": sched_points,
                        "scheduled_since": starts[min(sched_pts)].date().isoformat() if sched_pts else None,
                        "api_usd": api_usd, "thread_spend_usd": thread_usd, "verdicts": verdicts,
                        "verdicts_including_removed": verdicts + removed_with_runs(explorer),
                        "cost_per_verdict": system / verdicts if verdicts else None}
    if not weeks:
        weeks = [{"week": PLACEHOLDER_ID, "run_count": None, "run_points_est": None, "run_meter_points": None,
                  "sched_points": None, "total_points": None, "api_usd": None, "dev_usd": None, "dev_points": None,
                  "dev_estimated": None, "changes": None, "real_work_reach": None, "owner_messages": None,
                  "verdicts": None}]
    for w in weeks:
        for k in ("run_points_est", "run_meter_points", "sched_points", "total_points", "api_usd", "dev_usd", "dev_points"):
            w[k] = r2(w[k])
    for row in summary:
        if isinstance(row["value"], float):
            row["value"] = r2(row["value"])
    return weeks, summary


def half_built(dump, now):
    """(issue rows, one check-status row) for Needs attention: open half-built or broken findings, plus those fixed in 7 days."""
    dump = dump if isinstance(dump, dict) else {}
    checked = parse(dump.get("checked_at"))
    order = {"high": 0, "medium": 1, "low": 2, "unknown": 3}
    rows = []
    for it in dump.get("items") or []:
        closed = parse(it.get("closed_at"))
        is_open = it.get("state") == "open"
        if not is_open and (closed is None or now - closed > HB_FIXED_WINDOW):
            continue
        opened = parse(it.get("created_at"))
        rows.append({
            "key": f"{it.get('repo')}#{it.get('number')}", "repo": it.get("repo"), "number": it.get("number"),
            "url": it.get("url"), "title": it.get("title"), "state": "open" if is_open else "closed",
            "kind": it.get("kind") or "unknown", "severity": it.get("severity") or "unknown",
            "finding_id": it.get("finding_id"),
            "needs_owner": "needs you" if "needs-owner" in (it.get("labels") or []) else "", "opened": opened.date().isoformat() if opened else None,
            "age_days": max((now - opened).days, 0) if opened else None, "closed_at": None if is_open else iso(closed)})
    # High severity first, then what needs the owner, then the rest by severity; oldest first within each.
    rows.sort(key=lambda r: (r["state"] != "open", r["severity"] != "high", not r["needs_owner"],
                             order.get(r["severity"], 3), -(r["age_days"] or 0)))
    status = "not-checked" if checked is None else "attention" if any(r["state"] == "open" for r in rows) else "clear"
    # No counts here: the page counts the issue rows themselves, so its line and its table cannot disagree.
    summary = [{"key": "all", "checked_at": iso(checked) if checked else None, "incomplete": bool(dump.get("incomplete")),
                "status": status}]
    return rows or [{"key": PLACEHOLDER_ID, "repo": None, "number": None, "url": None, "title": None, "state": None,
                     "kind": None, "severity": None, "finding_id": None, "needs_owner": "", "opened": None, "age_days": None,
                     "closed_at": None}], summary


#: How the scheduled-task columns (`scheduled_usd`, `scheduled_points`) of spend/weekly.json are made
#: (`scheduled_week_usd`): a model, the same figure every full week since the fire ledger's first run.
SCHEDULED_BASIS = "estimate"
SCHEDULED_MODEL = ("each scheduled task's recorded runs a week times its median run cost, repeated for every "
                   "week from the first recorded run; the current week for its elapsed part")


def spend_file(raw, now, plan=None):
    """The weekly totals in spend/weekly.json's shape (explorer/schema.json,
    `spend_file`), from cost_benefit's unrounded weeks: totals only, never a
    session or thread row. Each week carries the system's allowance use as approximate points
    estimated from token counts (`run_points`, `scheduled_points` and the loop's own part of it,
    `scheduled_loop_points`; null before the fire ledger), its dollar
    parts for reference (`run_usd`, `api_usd`, `scheduled_usd`) and development's `thread_spend_usd`,
    never in a system total; cost per verdict is a total over all weeks, so it lives once in `total`, never on
    a week. `rates` carries measured dollars per point, which the pages convert a single run's dollars
    with (cost_benefit). `plan_meter_points` is reference only (cost_benefit's `run_meter_points`): no page
    reads it, and guidance runs carry no meter reading (eval_facts.scored_runs), so it undercounts; it
    stays because the public document's `spend_week` requires it (explorer/schema.json), which marks it so.
    Each week names the weight table its points are priced with (`table`: the one in force that week,
    spend_weeks.week_table, among those evals/usage-weights.lock accepts).

    A locked week (skills-evals#1274 W4, spend_weeks.py) is the row already on the results branch, copied
    unchanged (`locked_row`, with its own `table` and `locked_at`); a week `cost_benefit` marked `lock` is
    written with `locked_at` = `now`, the one time it is stamped. A locked row of a week no longer among
    the weeks (`kept_rows`) is carried too, since the gate refuses a file that drops it."""
    out = []
    for w in raw.get("weeks") or []:
        if w.get("locked_row"):
            out.append(w["locked_row"])
            continue
        row = {"week": w["week"], "table": week_table(label_start(w["week"]), now), "eval_runs": w["run_count"], "plan_meter_points": w["run_meter_points"],
               "run_usd": w.get("run_usd"), "scheduled_usd": w.get("scheduled_usd"), "api_usd": w["api_usd"],
               "run_points": w.get("run_points_est"), "scheduled_points": w.get("sched_points"),
               "scheduled_loop_points": w.get("sched_loop_points"),
               "thread_spend_usd": w["dev_usd"]}
        if w.get("lock"):
            row["locked_at"] = iso(now)
        out.append(row)
    out = sorted(out + list(raw.get("kept_rows") or []), key=lambda r: r["week"])
    doc = {"schema": 1, "generated_at": iso(now), "weeks": out,
           # The scheduled columns are a flat modeled rate, not a measurement of that week (#1306).
           "scheduled_basis": SCHEDULED_BASIS, "scheduled_model": SCHEDULED_MODEL}
    if raw.get("total"):
        doc["total"] = raw["total"]
    if raw.get("rates"):
        doc["rates"] = raw["rates"]
    if plan:
        doc["plan"] = plan
    return doc


def task_breakdown(inputs, config, workflows_root, now, ledger=None, window_days=14):
    """(scripts/automatic_spend.py `breakdown` doc, the ledger's fires) over the build's `triggers.json`, the
    fire ledger and, for `fired_by`, the scanned workflows; None without a ledger (ROUTINE_FIRES_LEDGER unset
    or missing) or workflows: a task fired through `fired_by` (the fleet worker) would have no rate."""
    import yaml
    import automatic_spend
    if not ledger or not os.path.isfile(ledger) or not workflows_root:
        return None
    wrapped = load(os.path.join(inputs, "triggers.json"), {})
    rows = wrapped.get("data", wrapped) if isinstance(wrapped, dict) else wrapped
    if isinstance(rows, dict):
        rows = [dict(v.get("trigger") or v, id=k) if isinstance(v, dict) else {"id": k}
                for k, v in rows.items()]
    names = {(r.get("source") or {}).get("id"): r.get("name")
             for r in load(os.path.join(config, "routines.json"), [])
             if (r.get("source") or {}).get("kind") == "trigger"}
    triggers = {}
    for row in rows:
        row = {k: v for k, v in row.items() if v not in (None, "")}
        row.setdefault("name", names.get(row.get("id")) or row.get("id"))
        triggers[row["id"]] = row
    cfg = yaml.safe_load(open(REPO / "evals" / "automatic-spend.yml"))
    fires = automatic_spend.load_fires([ledger])
    workflows = automatic_spend.scan_workflows(Path(workflows_root))
    return automatic_spend.breakdown(cfg, triggers, fires, workflows, [], now, window_days,
                                     legacy_usd_per_point(), budget_allowance_scale(),
                                     automatic_spend.allowance_points.current_table(now)), fires


def scheduled_tasks(tb):
    """{usd_per_week, points_per_week, loop_points_per_week, since, unmeasured, sessions} for the cost panel from
    task_breakdown's result: the measured weekly dollars and estimated points of every scheduled task on the
    allowance meter (the eval runner, lane eval_cap, is inside eval runs), the loop's own tasks' part of the
    points, the first recorded run, the unmeasured tasks' names and every recorded run's session id. None
    without a breakdown."""
    if not tb:
        return None
    doc, fires = tb
    tasks = [j for j in doc["jobs"] if j["kind"] == "scheduled task" and j["lane"] == "meter"]
    times = [t for t in (parse(r.get("fired_at")) for r in fires) if t is not None]
    return {"usd_per_week": sum(j["usd_per_week"] or 0 for j in tasks),
            "points_per_week": sum(j["points_per_week"] or 0 for j in tasks),
            "loop_points_per_week": sum(j["points_per_week"] or 0 for j in tasks if j.get("in_loop")),
            "unmeasured": sorted(j["name"] for j in tasks if j["points_per_week"] is None),
            "since": min(times) if times else None,
            "sessions": {r["session_id"] for r in fires if r.get("session_id")}}


def task_costs(rows, tb):
    """Add each scheduled task's cost to its routines row, in approximate points estimated from its fires'
    token counts by type (scripts/automatic_spend.py): `runs_per_week`,
    `points_per_run`, `points_per_week`, `in_loop` and `lane` (`meter`, or `eval_cap` for the eval runner,
    whose spend is in eval runs). A task with no recorded run on its current model reads null, never a guess;
    a row with no scheduled-task cost (a workflow: GitHub Actions minutes use no allowance) gets none of these
    fields, so the page leaves its cells blank."""
    jobs = {j["id"]: j for j in (tb[0]["jobs"] if tb else []) if j["kind"] == "scheduled task"}
    for r in rows:
        j = jobs.get(r["id"])
        if not j:
            continue
        r.update({"runs_per_week": r2(j["fires_per_week"]),
                  "points_per_run": r2(j.get("points_per_fire")),
                  "points_per_week": r2(j.get("points_per_week")),
                  "in_loop": j.get("in_loop"), "lane": j["lane"]})
    rows.sort(key=lambda r: r.get("points_per_week") if r.get("points_per_week") is not None else -1, reverse=True)
    return rows


def unrated_loop_jobs(tb):
    """"<task>: <why>" for each in-loop task on the meter whose fires a week could not be read."""
    return [f"{j['name']}: {j['rate_source']}" for j in tb[0]["jobs"]
            if j.get("in_loop") and j["kind"] == "scheduled task" and j["lane"] == "meter"
            and j["fires_per_week"] is None]


def loop_jobs(inputs, config, workflows_root, now, ledger=None, window_days=14, tb=None, weeks=()):
    """The `loop_jobs` block of spend/weekly.json: the loop's own automatic jobs'
    weekly meter use from task_breakdown's result (`tb`, else read here). None without one, so the
    block is omitted rather than guessed. `points_per_week` is approximate meter
    points (percent of the weekly allowance), each fire priced from its token
    counts by type (scripts/automatic_spend.py `fire_points`); `usd_per_week`
    is the same jobs' dollars, for reference. `big_parts` names the parts (the
    categories of evals/automatic-spend.yml) that use more than its
    `simplest_version` line, never what each uses; the evals' use is the most
    their runs took in one of the newest two of `weeks` (`spend_file` rows)."""
    import yaml
    import automatic_spend
    tb = tb or task_breakdown(inputs, config, workflows_root, now, ledger, window_days)
    if not tb:
        return None
    doc, fires = tb
    usd, points = doc["loop_meter_usd_per_week"], doc["loop_meter_points_per_week"]
    unpriced = []
    legacy = legacy_usd_per_point()
    scale = budget_allowance_scale()
    table_id = automatic_spend.allowance_points.current_table(now)
    # No in-loop job may count as zero. One with a rate but no fire on its current
    # model is priced at its dearest recorded fire on any model; one never costed
    # at all (a new task) at the dearest fire of any in-loop task. A rate that
    # cannot be read (its firing workflow was not scanned) omits the block.
    loop_ids = {j["id"] for j in doc["jobs"] if j.get("in_loop")}
    def dearest(ids, price):
        costs = [c for c in (price(r) for r in fires if r.get("trigger_id") in ids) if c is not None]
        return max(costs) if costs else None
    for j in doc["jobs"]:
        if not (j.get("in_loop") and j["lane"] == "meter" and j["points_per_week"] is None):
            continue
        if j["fires_per_week"] is None:
            return None
        priced = []
        for price in (lambda r: automatic_spend.fire_points(r, legacy, scale, table_id), automatic_spend._cost):
            found = dearest({j["id"]}, price)
            priced.append(found if found is not None else dearest(loop_ids, price))
        if priced[0] is None:
            return None
        points += j["fires_per_week"] * priced[0]
        unpriced.append((j["category"], j["fires_per_week"] * priced[0]))
        usd += j["fires_per_week"] * (priced[1] or 0)
    parts = {c["id"]: c["loop_meter_points_per_week"] for c in doc["categories"]}
    for part, used in unpriced:
        parts[part] += used
    parts["evals"] = max([w.get("run_points") or 0 for w in list(weeks)[-2:]], default=0)
    line = yaml.safe_load((REPO / "evals" / "automatic-spend.yml").read_text(encoding="utf-8"))[
        "simplest_version"]["above_points_per_week"]
    return {"as_of": iso(now), "points_per_week": points, "usd_per_week": usd,
            "big_parts": sorted(part for part, used in parts.items() if used > line)}


def eval_routine(inputs, config, workflows_root, now, ledger=None, window_days=14, tb=None):
    """The `eval_routine` block of spend/weekly.json: what one fire of the eval runner routine
    (lane `eval_cap`) costs in its own session, which no trial summary records. `points_per_fire`
    is the median of its fires in the last `window_days` on its current model, each priced from
    its token counts by type (scripts/automatic_spend.py `fire_points`; dollars at
    `legacy_usd_per_point` when it has none), `usd_per_fire` the same fires' median dollars and
    `fires` how many. scripts/allowance_guard.py charges it once per run priced from its own calls.
    None (the block is left out, and the guard says it falls back) with no breakdown or no such fire."""
    import statistics
    import automatic_spend
    tb = tb or task_breakdown(inputs, config, workflows_root, now, ledger, window_days)
    if not tb:
        return None
    doc, fires = tb
    since = now - timedelta(days=window_days)
    legacy, scale = legacy_usd_per_point(), budget_allowance_scale()
    points, usd = [], []
    for job in doc["jobs"]:
        if job["kind"] != "scheduled task" or job["lane"] != "eval_cap":
            continue
        for row in fires:
            at = parse(row.get("fired_at"))
            if row.get("trigger_id") != job["id"] or at is None or not since <= at <= now:
                continue
            if job.get("model") and row.get("last_served_model") != job["model"]:
                continue
            priced = automatic_spend.fire_points(row, legacy, scale,
                                                 automatic_spend.allowance_points.current_table(now))
            if priced is None:
                continue
            points.append(priced)
            cost = automatic_spend._cost(row)
            if cost is not None:
                usd.append(cost)
    if not points:
        return None
    block = {"as_of": iso(now), "points_per_fire": statistics.median(points), "fires": len(points)}
    if usd:
        block["usd_per_fire"] = statistics.median(usd)
    return block


# --- main ----------------------------------------------------------------------

# Datasets the page reads only when they exist: build() never writes them.
OPTIONAL_DATASETS = {"explorer_private"}

#: The `explorer` dataset is the public document cut to what the private page
#: reads. The public Explorer shows the rest. A new field the page reads needs
#: a line here (test_the_explorer_dataset_is_cut_to_what_the_page_reads).
PAGE_KEEP = ("schema_version", "generated_at", "newest_run", "eval_mode", "alerts", "fires_without_results",
             "calendar", "policy", "removal_policy", "usage", "lessons", "roster")
#: Blocks kept in part: {block: fields}.
PAGE_PARTS = {"spend": ("rates",), "tour": ("words",), "fixture_queue": ("findings",)}
PAGE_TOUR_WORDS = ("sure",)
#: Per skill (keyed by name) and guidance section (keyed by id).
PAGE_SUBJECT = ("status", "verdict")
PAGE_SUBJECT_ROWS = {"run_utility": ("class", "date", "runs", "cost_usd", "cost_unknown"), "decisions": ("decided",)}
PAGE_CONFIDENCE = ("helps", "no_help")


def _pick(row, keys):
    return {k: row[k] for k in keys if k in row}


def page_document(doc):
    """`doc` (explorer/latest.json) with only what the private page reads."""
    def subject(row, key):
        if not isinstance(row, dict):
            return row
        out = _pick(row, (key,) + PAGE_SUBJECT)
        if isinstance(row.get("confidence"), dict):
            out["confidence"] = _pick(row["confidence"], PAGE_CONFIDENCE)
        for name, keys in PAGE_SUBJECT_ROWS.items():
            if isinstance(row.get(name), list):
                out[name] = [_pick(r, keys) for r in row[name] if isinstance(r, dict)]
        return out

    out = _pick(doc, PAGE_KEEP)
    for name, keys in PAGE_PARTS.items():
        if isinstance(doc.get(name), dict):
            out[name] = _pick(doc[name], keys)
    if "tour" in out:
        out["tour"] = {"words": _pick(out["tour"].get("words") or {}, PAGE_TOUR_WORDS)}
    if isinstance(doc.get("skills"), list):
        out["skills"] = [subject(s, "name") for s in doc["skills"]]
    guidance = doc.get("guidance")
    if isinstance(guidance, dict) and isinstance(guidance.get("sections"), list):
        out["guidance"] = {"sections": [subject(s, "id") for s in guidance["sections"]]}
    return out


def explorer_url(site, path):
    """site.json `explorer_url`: the https address of the ACSI Explorer, or null when there is none yet."""
    value = site.get("explorer_url") if "explorer_url" in site else False
    if value is None:
        return None
    parts = urlsplit(value) if isinstance(value, str) and not any(c.isspace() for c in value) else None
    if not parts or parts.scheme != "https" or not parts.netloc:
        sys.exit(f'{path}: "explorer_url" is missing or invalid. Put the https address of your ACSI Explorer '
                 '(the page your results are on), or null if you have none yet.')
    return value


def build(results, inputs, config, now, raw=None, tb=None):
    """Every dataset. `tb` is task_breakdown's result (None: scheduled-task cost reads as no value)."""
    site = load(os.path.join(config, "site.json"))
    link = explorer_url(site, os.path.join(config, "site.json"))
    snap = load(os.path.join(config, "snapshots.json"))
    inp = lambda name, default=None: load(os.path.join(inputs, name), default)
    thread_dump = inp("threads.json", [])
    trigger_dump = inp("triggers.json", {})
    out = {}
    # The page reads test runs from the explorer document; the rows here only
    # feed the cost weeks.
    plan_rows, _ = eval_rows(results, site["report_base"])
    # Always uploaded: the page reads the refresh clock from here, not from a dataset a quiet day leaves unchanged.
    # The page links the Explorer from here too.
    out["refresh"] = [{"refreshed_at": iso(now), "refresh_every_hours": REFRESH_INTERVAL_HOURS, "explorer_url": link}]
    out["eval_allowance"] = allowance(results, now)
    out["budget"] = budget()
    out["roster"] = roster(load(os.path.join(config, "roster.json"), {}))
    out["usage_rows"], out["usage_sources"], _ = usage(results)
    out["setup"] = setup_status.rows(
        setup_status.manifest(), inp(setup_status.PROBE_FILE, {}), now=now, site=site,
        routines=load(os.path.join(config, "routines.json")), triggers=trigger_dump,
        run_watch=inp("run_watch.json", {}), sources=out["usage_sources"],
        mode=setup_status.eval_mode())
    out["threads"] = threads(thread_dump, site, inp("thread_branches.json", {}))
    out["routines"] = routines(load(os.path.join(config, "routines.json")), trigger_dump,
                               inp("workflow_runs.json", {}), now, inp("workflow_states.json", {}))
    task_costs(out["routines"], tb)
    sched = scheduled_tasks(tb)
    out["run_stream"] = run_stream(inp("run_stream.json", {}), now)
    out["checkins"] = checkins(inp("trigger_list.json", []), site.get("project_channel_id"), now)
    out["waiting"] = waiting(snap, inp("needs_owner.json", []), inp("waiting_reviews.json", []),
                             inp("open_pr_heads.json", {}), thread_dump, inp("link_states.json", {}), site,
                             store_space.problem(load_jsonl(os.path.join(inputs, "store_usage.jsonl")), now))
    log = os.path.join(inputs, "standing_yes.md")
    out["standing_yes"] = standing_yes(Path(log).read_text(encoding="utf-8", errors="replace") if os.path.isfile(log) else None, now)
    if not site.get("standing_yes_log") and not os.path.isfile(log):
        out["standing_yes"][0]["what"] = "Nothing logged yet"  # none was ever named, so none is lost
    explorer = load(os.path.join(results, "explorer", "latest.json"), {})
    if not isinstance(explorer, dict) or not isinstance(explorer.get("schema_version"), int):
        sys.exit("explorer: results/explorer/latest.json is missing or not an explorer document")
    out["explorer"] = page_document(explorer)
    out["cost_benefit_weeks"], out["cost_benefit_summary"] = cost_benefit(
        results, plan_rows, out["usage_rows"],
        load_jsonl(os.path.join(inputs, "session_costs.jsonl")),
        load_jsonl(os.path.join(inputs, "owner_messages.jsonl")), inp("loop_prs.json", []), explorer, now,
        raw=raw, sched=sched, fire_sessions=sched["sessions"] if sched else ())
    # The bar_* rows are two goals the source owner set for Dec 15, 2026, and their verdict.
    out["cost_benefit_summary"] = [r for r in out["cost_benefit_summary"] if not r["key"].startswith("bar_")]
    out["half_built_issues"], out["half_built_summary"] = half_built(inp("half_built_issues.json", {}), now)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for name in ("results", "inputs", "config", "out"):
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--now", help="ISO time to build as of (default: now)")
    ap.add_argument("--spend", help="also write the weekly cost totals here, in spend/weekly.json's shape")
    ap.add_argument("--workflows-root", help="a folder holding <repo>/.github/workflows checkouts (_agent-guidance), for "
                    "automatic-spend.yml `fired_by`; scheduled-task cost and the spend file's loop_jobs read it "
                    "with ROUTINE_FIRES_LEDGER")
    a = ap.parse_args(argv)
    now = parse(a.now) if a.now else datetime.now(timezone.utc)
    raw = {}
    tb = task_breakdown(a.inputs, a.config, a.workflows_root, now, os.environ.get("ROUTINE_FIRES_LEDGER"))
    out = build(a.results, a.inputs, a.config, now, raw=raw, tb=tb)
    os.makedirs(a.out, exist_ok=True)
    for name, rows in out.items():
        if not rows:  # the page reads [] as "a source failed to load"
            sys.exit(f"{name}: empty dataset; give it a placeholder row")
        with open(os.path.join(a.out, name + ".json"), "w") as f:
            json.dump(rows, f, indent=1)
    if a.spend:
        site = load(os.path.join(a.config, "site.json"), {})
        # Built whole before the file is opened, so a stop writes nothing.
        doc = spend_file(raw, now, site.get("plan"))
        jobs = loop_jobs(a.inputs, a.config, a.workflows_root, now, tb=tb, weeks=doc["weeks"])
        if jobs:
            doc["loop_jobs"] = jobs
        elif tb:
            # The ledger and the workflows were given, so the block is owed. Without it the allowance guard
            # refuses every eval fire, or falls back to the budget's estimate (2026-12-21: the fire workflow's cron had moved to the scheduler's
            # file, and the build wrote a file without the block). Stop: the file already on the results
            # branch stays good for LOOP_RESERVE_MAX_AGE.
            sys.exit("STOP: spend file not written: loop_jobs cannot be worked out. No rate for: "
                     + ("; ".join(unrated_loop_jobs(tb)) or "(none; no in-loop task has a priced fire)")
                     + ". Fix the rate's source (dashboard/README.md, Refresh step 5); do not push a spend "
                     "file without loop_jobs.")
        routine = eval_routine(a.inputs, a.config, a.workflows_root, now, tb=tb)
        if routine:
            doc["eval_routine"] = routine
        with open(a.spend, "w") as f:
            json.dump(doc, f, indent=1)
    print(" ".join(f"{k}={len(v)}" for k, v in out.items()))


if __name__ == "__main__":
    main()
