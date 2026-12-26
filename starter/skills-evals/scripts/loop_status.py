#!/usr/bin/env python3
"""The loop's guard, pace, spend and forecast as one JSON status document.

The owner, 2026-11-20: "Give me observability on the loop guards, pace, usage".
His AI Usage dashboard (example-adopter/ai-usage-dashboard) runs a collector on
the owner's machine every 5 minutes with no model involved; it runs `collect` and shows the
document this prints. Every figure is the guard's or the forecast's own
number, computed by their code, never recomputed here:

  * guard: `allowance_guard.live_state`, exactly what `check` and `fits`
    read (fires counted live from the GitHub API), and the verdict `check`
    gives an eval fire: open, refresh (one fire to bring a reading), pace
    probe, pace hold, 5-hour stop, or cap full.
  * pace: the account's weekly reading against the pace line
    (`stop_when_account_above` times the share of the week gone), through
    `allowance_guard.ahead_of_pace`. The guard reads the newest snapshot
    in ingested eval results, which can be hours old; the collector's own
    reading (`--week-used`, `--week-at`, `--week-resets`, at most
    `LIVE_MAX_AGE` old) is minutes old, so the page shows both and says
    which the guard used. When the guard added back the use before a meter
    fall the calendar lacks (an unlisted pressed reset), `guard_pace` also
    carries `carried_pct`, the part of its `used_pct` that is that add-back
    (skills-evals#1276); the key is absent otherwise. Additive: schema stays 1.
  * loop spend: points (percent of the weekly allowance) in two figures.
    `estimated_points` is what the loop has used since the account's weekly
    reset: each ingested eval run priced from its token counts with no
    overrun (`allowance_guard.run_points`, what the pages show), matched
    improve runs at their measured charge, and the loop's scheduled jobs
    (`loop_reserve`, spend/weekly.json `loop_jobs`) for the share of the
    week gone. `used_points` is what the guard books against the configured
    cap: its `committed` (measured cost since 2026-11-25; before that with
    every run's `per_run_overrun` safety margin; never more than the account
    reading's `bound`, which holds the whole account's use) plus the jobs' WHOLE week up front. The booked
    figure is a guard's safe upper bound, not spend: on 2026-11-24 it read
    17.6 while the whole account had used 13% (the owner: "Loop spend is shown
    as higher than all usage"). Project threads are development, not loop
    spend: no figure here counts them.
  * forecast: `forecast_catch_up.py`'s catch-up weeks and dates and keep-up
    per week, read from its output document, with the pace-hold replay
    behind the eval capacity (`pace_replay`: weeks replayed, their range,
    the flat stop-less-other figure it replaced, and when evals had spent
    half their week), and the catch-up arithmetic step by step
    (`calculation`: each open subject's pairs and points, the backlog, the
    capacity from the weekly cap down, the keep-up items, the room and the
    weeks). `collect` runs it at most every
    `--forecast-every-minutes` (15 by default since 2026-11-25, was 60:
    The owner, "make the forecast update for all the factors more often"; it
    costs no allowance) from the newest `gates` artifact of
    loop-pr-refresh.yml, the results branch (fetched every
    `--results-every-minutes`, with the loop jobs' reserve and the eval
    routine session's measured cost in its spend file) and the account's
    meter history.
    Its per-task rows need the scheduled tasks' fire ledger, which only the
    daily dashboard refresh holds, so they are listed only when the
    forecast's input carries them.
    Each measured rate is averaged over a basis window (evals/forecast.yml,
    the owner 2026-11-26: "Keep-up and eval capacity are too jumpy"): `collect`
    runs the forecast once per `basis_window_choices` entry, the `forecast`
    block is the default `basis_window_days`, and `forecast.by_window` holds
    every choice's figures, keyed by days, so the static page can switch.

Usage:
  python3 scripts/loop_status.py status --results-tree <checkout> [--forecast f.json]
      [--week-used 76 --week-at <ISO> --week-resets <ISO> | --meter-latest meter-latest.json]
  python3 scripts/loop_status.py collect --work <dir> [--meter-history <csv>]
      [--week-used ... --week-at ... --week-resets ...]

`collect` keeps its own checkouts under `--work` (the results branch and
_agent-guidance, both shallow) and reads them as data. It needs `git`, and
`gh` logged in for the gates artifact and, when GH_TOKEN is unset, the token
the guard counts fires with. The token is never printed. Output is numbers,
times and fixed text only; an error is a fixed message, never a body.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import account_week  # noqa: E402
import allowance_guard as guard  # noqa: E402
import budget as budget_file  # noqa: E402
import cache_ttl  # noqa: E402

SCHEMA = 1
REPO = "example-adopter/skills-evals"
RESULTS_BRANCH = "persistent/eval-results"
GATES_WORKFLOW = "loop-pr-refresh.yml"
GATES_ARTIFACT = "gates"
GUIDANCE_REPO = "https://github.com/example-adopter/_agent-guidance"
#: The collector's reading is used for the live pace only while it is this
#: fresh; an older one says too little about the account now.
LIVE_MAX_AGE = timedelta(hours=1)
#: The collector passes the usage endpoint's `seven_day.utilization`
#: unchanged (ai-usage-dashboard collector/AiUsage.psm1), and that endpoint
#: rounds to a whole percent; the guard's own snapshot is the CLI's, which
#: truncates.
LIVE_READER = guard.allowance_points.USAGE_ENDPOINT
#: The id of the weekly meter in AI Usage's meter-latest.json: the usage
#: endpoint's `seven_day` window, the one the collector maps to `--week-used`.
METER_WEEK_WINDOW = "seven_day"
#: How long a subprocess (git, gh) may take before `collect` gives up on it.
STEP_TIMEOUT = 120


def iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str | None) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def points(fraction) -> float | None:
    return None if fraction is None else fraction * 100


def next_reset(now: datetime) -> datetime:
    """The account's next scheduled weekly reset after `now`."""
    return account_week.next_reset(now)


def live_reading(used_pct, at: datetime | None, resets: datetime | None,
                 now: datetime) -> dict | None:
    """The collector's weekly reading as {used, at, elapsed}, or None when it
    is missing, out of range, older than `LIVE_MAX_AGE`, ahead of the clock,
    or its reset is past or more than a week out."""
    if used_pct is None or at is None or resets is None:
        return None
    if not 0 <= used_pct <= 100:
        return None
    if not now - LIVE_MAX_AGE <= at <= now + guard.PACE_CLOCK_SKEW:
        return None
    left = (resets - now).total_seconds()
    if left <= 0 or (resets - at) > guard.WINDOW:
        return None
    elapsed = min(1.0, max(0.0, 1 - left / guard.WINDOW.total_seconds()))
    return {"used": used_pct / 100, "at": at, "elapsed": elapsed}


def read_meter_latest(path: Path | None) -> tuple[tuple | None, str | None]:
    """AI Usage's `meter-latest.json` as the (used, at, resets) triple the
    collector passes as `--week-used/--week-at/--week-resets`: the
    `seven_day` window's `used_pct` and `resets_at`, and the file's
    `fetched_at` (the collector's own mapping, AiUsage.psm1 Get-LoopSource).
    Returns (None, reason) with a fixed reason for a missing file, bad JSON,
    an unknown schema or no usable weekly window, and (None, None) for no
    path. Whether the reading is fresh enough is `live_reading`'s call."""
    if path is None:
        return None, None
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "the meter-latest file could not be read"
    if not isinstance(doc, dict) or doc.get("schema") != 1:
        return None, "the meter-latest file is not a schema 1 document"
    week = next((w for w in doc.get("windows") or []
                 if isinstance(w, dict) and w.get("id") == METER_WEEK_WINDOW), None)
    used = week.get("used_pct") if week else None
    if (not week or isinstance(used, bool) or not isinstance(used, (int, float))
            or not week.get("resets_at") or not doc.get("fetched_at")):
        return None, "the meter-latest file has no weekly window"
    return (float(used), str(doc["fetched_at"]), str(week["resets_at"])), None


def apply_meter_latest(args) -> str | None:
    """Fold `--meter-latest` into `args.week_*`. The file wins over the
    `--week-*` arguments when it holds a weekly reading (the collector's
    config rule); a file that does not leaves them as given, so it behaves
    as an absent file. Returns the reason it was not used, else None."""
    reading, why = read_meter_latest(getattr(args, "meter_latest", None))
    if reading:
        args.week_used, args.week_at, args.week_resets = reading
    return why


def verdict(state: dict) -> tuple[str, str]:
    """What the guard does with an eval run now, as (code, why)."""
    if state.get("session_hold"):
        return "session_hold", ("The 5-hour usage limit is nearly reached, so no evals start. "
                                "They start again once that usage drops back down.")
    if guard.pace_held(state, "eval"):
        if state.get("pace_probe"):
            return "pace_probe", ("The latest weekly usage reading is too old to trust, so evals are "
                                  "paused. One eval run may start anyway, because every run brings "
                                  "back a fresh reading. After it, the guard checks your pace again.")
        if state.get("account_used") is None:
            return "pace_hold", ("The latest weekly usage reading is too old to trust, so evals are "
                                 "paused. One eval run may start about every six hours, if the "
                                 "loop's weekly share has room for it, to get a fresh reading. "
                                 "None can start now.")
        if state.get("account_carried"):
            return "pace_hold", ("The weekly meter fell without a reset on the calendar (a pressed "
                                 "reset that is not listed), so the use before the fall still counts "
                                 "and your weekly usage is ahead of the pace line: no evals start. "
                                 "They start again at the calendar's next weekly reset.")
        return "pace_hold", ("Your weekly usage is ahead of the pace line, so no evals start. "
                             "They start again once the pace line catches up.")
    fits = guard.fits(state, "eval")
    if fits >= 1 and state.get("cap_exception"):
        return "open", (f"There is room for {fits} more eval run(s). For now evals may pass the "
                        "loop's weekly share, until you press your reset or the account's weekly "
                        f"usage nears {state['eval_stop'] * 100:.0f}%.")
    if fits >= 1:
        return "open", f"There is room for {fits} more eval run(s) in the loop's weekly share."
    if guard.refresh(state):
        return "refresh", ("The loop's weekly share is used up, but one eval run may start so the "
                           "guard gets a newer usage reading.")
    return "cap_full", ("The loop's weekly share is used up, so no evals start until the weekly "
                        "reset.")


def pace_block(reading: dict | None, limits: dict, source: str) -> dict | None:
    if reading is None:
        return None
    stop = limits["stop_when_account_above"]
    line = stop * reading["elapsed"]
    return {"source": source, "used_pct": points(reading["used"]), "at": iso(reading["at"]),
            "elapsed_pct": points(reading["elapsed"]), "line_pct": points(line),
            "stop_pct": points(stop),
            "ahead": guard.ahead_of_pace(reading["used"], reading["elapsed"], limits,
                                         LIVE_READER if source == "live" else
                                         guard.allowance_points.CLI),
            "under_line_points": points(line - reading["used"])}


def _median(values: list) -> float | None:
    numbers = sorted(v for v in values
                     if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not numbers:
        return None
    mid = len(numbers) // 2
    return numbers[mid] if len(numbers) % 2 else (numbers[mid - 1] + numbers[mid]) / 2


#: The most subject rows the status document carries.
CALC_MAX_SUBJECTS = 60


def _points(usd, mid):
    return usd / mid if isinstance(usd, (int, float)) and mid else None


def _calculation(doc: dict, inputs: dict, scenario: dict, mid: float) -> dict:
    """The catch-up arithmetic step by step, in points (the owner, 2026-11-23:
    "have the forecast show the catch-up calculation in detail"): the open
    subjects with the pairs and points each still needs, the backlog they
    add to, the eval capacity from the weekly cap down, the keep-up items,
    the room left and the weeks the backlog takes at that room."""
    backlog = doc.get("backlog_usd") or {}
    capacity = (doc.get("capacity_usd_per_week") or {}).get("plan_central")
    keep_up = doc.get("keep_up_usd_per_week")
    subjects = sorted((r for r in doc.get("subjects") or [] if isinstance(r, dict)),
                      key=lambda r: -(r.get("usd_central") or 0.0))
    steps = inputs.get("cap_steps") if isinstance(inputs.get("cap_steps"), dict) else {}
    room = None
    if isinstance(capacity, (int, float)) and isinstance(keep_up, (int, float)) and mid:
        room = (capacity - keep_up) / mid
    return {
        "subjects": [{"kind": r.get("kind"), "subject": r.get("subject"), "route": r.get("route"),
                      "open_cells": r.get("open_cells"), "pairs": r.get("pairs_central"),
                      "points": _points(r.get("usd_central"), mid)}
                     for r in subjects[:CALC_MAX_SUBJECTS]],
        "subjects_total": len(subjects),
        "backlog_points": {k: _points(backlog.get(k), mid) for k in ("central", "low", "high")},
        "backlog_pairs": (doc.get("backlog_pairs") or {}).get("central"),
        "usd_per_point": mid,
        "weekly_cap_points": steps.get("weekly_cap_points"),
        "loop_jobs_points": inputs.get("loop_jobs_points_per_week"),
        "after_loop_jobs_points": steps.get("after_loop_jobs_points"),
        "improve_points": steps.get("improve_points"),
        "after_improve_points": steps.get("after_improve_points"),
        "capacity_points": _points(capacity, mid),
        "capacity_basis": steps.get("account_stop_basis"),
        "account_stop_points": steps.get("account_stop_points"),
        "keep_up_items": [{"item": k, "points": _points(v, mid)}
                          for k, v in (doc.get("keep_up_items") or {}).items()
                          if isinstance(v, (int, float)) and v > 0],
        "keep_up_points": _points(keep_up, mid),
        "room_points": room,
        "weeks_central": scenario.get("weeks_central")
        if scenario.get("weeks_central") != float("inf") else None,
        "start": (inputs.get("assumptions") or {}).get("start"),
    }


def forecast_block(doc) -> dict | None:
    """The forecast figures the page shows, from forecast_catch_up.py's
    output; None for a document without them."""
    if not isinstance(doc, dict):
        return None
    try:
        scenario = doc["scenarios"]["plan_cap_only"]
        inputs = doc["inputs"]
        low, high = inputs["usd_per_point"]
        mid = (low + high) / 2
        keep_up_usd = doc["keep_up_usd_per_week"]
        capacity = doc["capacity_usd_per_week"]["plan_central"]
    except (KeyError, TypeError, ValueError):
        return None
    def weeks(key):
        value = scenario.get(key)
        return None if not isinstance(value, (int, float)) or value == float("inf") else value
    replay = inputs.get("pace_replay")
    replay = {"weeks": len(replay.get("weeks") or []), "low_points": replay.get("low"),
              "high_points": replay.get("high"), "flat_points": replay.get("flat_points"),
              # When the median week had spent half its eval points, in
              # hours after the reset: evals get their room early.
              "half_spent_by_hours": _median([w.get("half_spent_by_hours")
                                              for w in replay.get("weeks") or []
                                              if isinstance(w, dict)])} \
        if isinstance(replay, dict) else None
    try:
        calculation = _calculation(doc, inputs, scenario, mid)
    except (AttributeError, TypeError, ValueError):
        calculation = None
    tasks = [{"task": t.get("task"), "in_loop": t.get("in_loop"), "model": t.get("model"),
              "fires_per_week": t.get("fires_per_week"), "points_per_week": t.get("points_per_week")}
             for t in inputs.get("scheduled_tasks") or [] if isinstance(t, dict)]
    basis = inputs.get("basis_window") if isinstance(inputs.get("basis_window"), dict) else {}
    return {
        "as_of": doc.get("as_of"),
        "basis_window_days": basis.get("days"),
        # Days over which old data leaves the window (0: a hard edge; None
        # in a document from before the fade).
        "basis_fade_days": basis.get("fade_days"),
        "basis_meter_days": basis.get("meter_days_covered"),
        "open_subjects": len(doc.get("subjects") or []),
        "backlog_points": doc.get("backlog_points_central"),
        "catch_up_weeks": {k: weeks(f"weeks_{k}") for k in ("central", "fast", "slow")},
        "catch_up_date": {k: scenario.get(f"done_{k}") for k in ("central", "fast", "slow")},
        "keep_up_points_per_week": keep_up_usd / mid if mid else None,
        "capacity_points_per_week": capacity / mid if mid else None,
        "eval_cap_points_per_week": inputs.get("weekly_cap_points"),
        "loop_jobs_points_per_week": inputs.get("loop_jobs_points_per_week"),
        "improve_points_per_week": (inputs.get("improve") or {}).get("points_per_week")
        if isinstance(inputs.get("improve"), dict) else None,
        "non_eval_points_per_week": (inputs.get("assumptions") or {}).get("non_eval_points_per_week"),
        "pace_hold_modeled": bool((inputs.get("assumptions") or {}).get("pace_hold")),
        "pace_replay": replay,
        "calculation": calculation,
        "tasks": tasks,
    }


def forecast_section(doc) -> dict | None:
    """The status document's `forecast`: the default window's block plus
    `by_window`, {days: block} for every window `run_forecast` computed (a
    document from before the basis window has none)."""
    block = forecast_block(doc)
    if block is None:
        return None
    windows = doc.get("by_window") if isinstance(doc.get("by_window"), dict) else {}
    block["by_window"] = {str(days): found for days, sub in sorted(
        windows.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0)
        if (found := forecast_block(sub)) is not None}
    return block


def estimated_spend(tree: Path, limits: dict, now: datetime, since: datetime,
                    state: dict) -> dict:
    """What the loop has used since `since`, as fractions of the week:
    `evals` (each ingested run's token-priced `run_points` plus its
    routine session's measured charge, the guard's `eval_routine_per_fire`,
    or the guard's `run_cost` when it cannot be priced, never zero; each run priced as charged, at
    the table in force when it fired and the rate the limits counted it at), `improve` (matched
    improve fires at their measured charge), and `jobs` (the scheduled
    jobs' weekly reserve times the share of the week gone)."""
    legacy = limits.get(budget_file.LEGACY_RATE)
    scale = budget_file.allowance_scale(limits)
    evals = 0.0
    for run_dir in guard.ingested_runs(tree, now, since):
        share = guard.run_share(run_dir)
        found = guard.run_points(run_dir, legacy, scale * share, guard.run_table(run_dir))
        evals += (found["points"] / 100 + state.get(guard.ROUTINE_CHARGE, 0.0) * share) if found \
            else guard.run_cost(run_dir, limits)
    gone = min(1.0, max(0.0, (now - since) / guard.WINDOW))
    jobs = state.get("loop_reserve", 0.0) * gone
    improve = state.get("improve_matched_cost", 0.0)
    return {"evals": evals, "improve": improve, "jobs": jobs, "total": evals + improve + jobs}


def status(tree: Path, limits: dict, now: datetime, state: dict | None,
           error: str | None = None, live: dict | None = None,
           forecast_doc=None, forecast_error: str | None = None) -> dict:
    """The status document. `state` is `allowance_guard.live_state`'s result
    (None with `error` when the guard could not read the spend: it refuses
    every fire then, and so does the page)."""
    since = guard.window_start(now)
    session_limit = budget_file.session_limit(limits, now)
    doc = {
        "schema": SCHEMA, "computed_at": iso(now),
        "week": {"window_start": iso(since), "resets_at": iso(next_reset(now))},
        "session": {"plan": limits.get(budget_file.PLAN_KEY),
                    "stop_pct": points(session_limit),
                    "hold": bool(state and state.get("session_hold"))},
        "guard": None, "pace": None, "guard_pace": None, "loop": None,
        "forecast": forecast_section(forecast_doc), "forecast_error": forecast_error,
    }
    if state is None:
        doc["guard"] = {"ok": False, "verdict": "error", "why": error or "the guard could not run",
                        "fits": 0}
    else:
        code, why = verdict(state)
        doc["guard"] = {"ok": True, "verdict": code, "why": why, "fits": guard.fits(state, "eval"),
                        "pace_hold": guard.pace_held(state, "eval"),
                        "pace_probe": bool(state.get("pace_probe")),
                        "session_hold": bool(state.get("session_hold"))}
        found = guard.newest_snapshot(guard.ingested_runs(tree, now, since))
        if state.get("account_used") is not None:
            doc["guard_pace"] = pace_block(
                {"used": state["account_used"], "at": found[0] if found else None,
                 "elapsed": state["week_elapsed"]}, limits, "guard")
            if state.get("account_carried"):
                # The part of `used_pct` that is not a reading: the use before a meter
                # fall the calendar lacks, added back (allowance_guard.reset_carry).
                # Same unit as `used_pct`; absent when there is none.
                doc["guard_pace"]["carried_pct"] = points(state["account_carried"])
        committed = state["committed"]
        spend = estimated_spend(tree, limits, now, since, state)
        doc["loop"] = {
            "estimated_points": points(spend["total"]),
            "eval_estimated_points": points(spend["evals"]),
            "improve_estimated_points": points(spend["improve"]),
            "loop_jobs_so_far_points": points(spend["jobs"]),
            "eval_spent_points": points(state["spent"]),
            "eval_pending_points": points(state["pending"]),
            "eval_committed_points": points(committed),
            "loop_jobs_points": points(state.get("loop_reserve", 0.0)),
            "used_points": points(committed + state.get("loop_reserve", 0.0)),
            "cap_points": points(state.get("cap_configured", state["cap"])),
            "eval_cap_points": points(state["cap"]),
            "room_points": points(guard.room(state, "eval")),
            "eval_runs": state["runs"], "fires": state["fires"],
            "eval_routine_points_per_run": points(state.get(guard.ROUTINE_CHARGE)),
            "eval_routine_source": state.get("eval_routine_source"),
        }
    doc["pace"] = pace_block(live, limits, "live") or doc["guard_pace"]
    return doc


# --- collect: the checkouts and the forecast, then `status` -----------------

def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> str:
    """Run a step; raise RuntimeError naming only the program on failure."""
    try:
        out = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                             timeout=STEP_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(f"{cmd[0]} {cmd[1]} did not finish") from None
    if out.returncode != 0:
        raise RuntimeError(f"{cmd[0]} {cmd[1]} failed ({out.returncode})")
    return out.stdout


def stale(marker: Path, every: timedelta, now: datetime) -> bool:
    try:
        made = datetime.fromtimestamp(marker.stat().st_mtime, timezone.utc)
    except OSError:
        return True
    return now - made >= every


def shallow(dest: Path, url: str, branch: str, every: timedelta, now: datetime) -> None:
    """A shallow checkout of `branch` at `dest`, refreshed when older than `every`."""
    marker = dest / ".git" / "loop-status-fetched"
    if not (dest / ".git").is_dir():
        if dest.exists():
            shutil.rmtree(dest)
        run(["git", "clone", "-q", "--depth", "1", "--single-branch", "--branch", branch,
             url, str(dest)])
    elif stale(marker, every, now):
        run(["git", "fetch", "-q", "--depth", "1", "origin", branch], cwd=dest)
        run(["git", "reset", "-q", "--hard", "FETCH_HEAD"], cwd=dest)
    else:
        return
    marker.touch()


def fetch_gates(work: Path) -> Path:
    """The newest successful loop-pr-refresh run's verdict document, downloaded
    into a new empty directory (it is data from a bot-written artifact)."""
    listed = run(["gh", "run", "list", "-R", REPO, "-w", GATES_WORKFLOW, "-s", "success",
                  "-L", "1", "--json", "databaseId", "--jq", ".[0].databaseId"])
    run_id = listed.strip()
    if not run_id.isdigit():
        raise RuntimeError("no successful loop-pr-refresh run")
    fresh = work / "gates-new"
    if fresh.exists():
        shutil.rmtree(fresh)
    fresh.mkdir()
    run(["gh", "run", "download", run_id, "-R", REPO, "-n", GATES_ARTIFACT, "-D", str(fresh)])
    found = fresh / "latest.json"
    if found.is_symlink() or not found.is_file():
        raise RuntimeError("the gates artifact has no latest.json")
    target = work / "gates"
    if target.exists():
        shutil.rmtree(target)
    fresh.rename(target)
    return target / "latest.json"


def loop_jobs_input(tree: Path, out: Path) -> Path | None:
    """forecast_catch_up.py's `--automatic-spend` input carrying only the loop
    jobs' weekly points (spend/weekly.json `loop_jobs`), so the forecast takes
    them out of the eval cap as the guard does; None without them. With no
    categories, the meter history's measured non-eval total is all of it."""
    try:
        jobs = json.loads((tree / guard.LOOP_RESERVE_FILE).read_text(encoding="utf-8"))["loop_jobs"]
        value = float(jobs["points_per_week"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    out.write_text(json.dumps({"as_of": jobs.get("as_of"), "categories": [], "jobs": [],
                               "unmeasured": [], "loop_meter_points_per_week": value}),
                   encoding="utf-8")
    return out


def run_forecast(work: Path, tree: Path, meter_history: Path | None, now: datetime) -> Path:
    """forecast_catch_up.py once per basis window in evals/forecast.yml,
    written as one document: the default window's, with every window's
    under `by_window` (keyed by days)."""
    import forecast_catch_up  # noqa: PLC0415 - only collect needs it (and PyYAML)
    try:
        basis = forecast_catch_up.load_basis(forecast_catch_up.REPO_ROOT / "evals")
    except forecast_catch_up.BasisError as exc:
        raise RuntimeError(str(exc)) from exc
    gates = fetch_gates(work)
    guidance = work / "agent-guidance"
    shallow(guidance, GUIDANCE_REPO, "main", timedelta(0), now)
    out = work / "forecast.json"
    tmp = work / "forecast.tmp.json"
    argv = ["--gates", str(gates), "--results-tree", str(tree), "--as-of", iso(now),
            "--guidance", str(guidance), "--set", f"start={iso(now)}", "--out-json", str(tmp)]
    jobs = loop_jobs_input(tree, work / "loop-jobs.json")
    if jobs:
        argv += ["--automatic-spend", str(jobs)]
    if meter_history and meter_history.is_file():
        argv += ["--meter-history", str(meter_history)]
    windows = {}
    for days in basis["choices"]:
        # Its summary lines go to stderr: stdout carries only the status document.
        try:
            with contextlib.redirect_stdout(sys.stderr):
                code = forecast_catch_up.main(argv + ["--basis-days", str(days)])
        except SystemExit as exc:
            code = exc.code
        if code not in (0, None) or not tmp.is_file():
            raise RuntimeError(f"forecast_catch_up.py failed for the {days}-day basis window")
        windows[str(days)] = json.loads(tmp.read_text(encoding="utf-8"))
        windows[str(days)]["as_of"] = iso(now)
        tmp.unlink()
    doc = dict(windows[str(basis["days"])])
    doc["by_window"] = windows
    out.write_text(json.dumps(doc), encoding="utf-8")
    return out


def collect(args, now: datetime) -> dict:
    work = args.work
    work.mkdir(parents=True, exist_ok=True)
    tree = work / "eval-results"
    limits = budget_file.load_budget(args.budget)
    shallow(tree, f"https://github.com/{REPO}", RESULTS_BRANCH,
            timedelta(minutes=args.results_every_minutes), now)
    forecast_path, forecast_error = work / "forecast.json", None
    if stale(forecast_path, timedelta(minutes=args.forecast_every_minutes), now):
        try:
            run_forecast(work, tree, args.meter_history, now)
        except (RuntimeError, OSError, ValueError, KeyError, ImportError) as exc:
            # Keep the previous forecast; say it is not fresh.
            forecast_error = f"forecast not refreshed: {exc}"
    env_token = os.environ.get("GH_TOKEN")
    if not env_token:
        os.environ["GH_TOKEN"] = run(["gh", "auth", "token"]).strip()
    os.environ.setdefault("GITHUB_REPOSITORY", REPO)
    doc = status_from_tree(tree, limits, now, args, forecast_path, forecast_error)
    doc["cache_ttl"] = cache_ttl_block(args.claude_settings, args.claude_projects)
    return doc


def cache_ttl_block(settings: Path | None = None, projects: Path | None = None) -> dict:
    """The `cache_ttl` section: the locked table's verdict, the result of
    applying it to `settings` (only with a path) and the observed cache writes
    under `projects` (only with a path). An error is a fixed message."""
    try:
        doc = cache_ttl.locked_weights()
        verdict = cache_ttl.subscription_ttl(doc)[0]
        block = {"table": doc.get("id"), "subscription_ttl": verdict,
                 "per_model": {m: v["ttl"] for m, v in
                               cache_ttl.model_verdicts(doc).items()},
                 "settings": "skipped", "verify": None}
    except (ValueError, OSError, ImportError):
        return {"table": None, "subscription_ttl": "5m", "per_model": {},
                "settings": "error", "verify": None,
                "error": "the weight table could not be read"}
    if settings is not None:
        try:
            block["settings"] = cache_ttl.apply_settings(settings, verdict)
        except (ValueError, OSError):
            block["settings"] = "error"
    if projects is not None:
        try:
            block["verify"] = cache_ttl.verify(projects, weights_doc=doc)
        except (ValueError, OSError):
            block["verify"] = {"ok": False, "reason": "the transcripts could not be read"}
    return block


def status_from_tree(tree: Path, limits: dict, now: datetime, args, forecast_path,
                     forecast_error=None, **stand_ins) -> dict:
    try:
        state, error = guard.live_state(tree, limits, now, **stand_ins), None
    except guard.GuardError as exc:
        state, error = None, f"the guard refuses every fire: {exc}"
    live = live_reading(args.week_used, parse_iso(args.week_at), parse_iso(args.week_resets), now)
    try:
        forecast_doc = json.loads(Path(forecast_path).read_text(encoding="utf-8")) \
            if forecast_path else None
    except (OSError, ValueError):
        forecast_doc = None
    return status(tree, limits, now, state, error, live, forecast_doc, forecast_error)


def main(argv: list[str] | None = None, now: datetime | None = None, **stand_ins) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", choices=("status", "collect"))
    p.add_argument("--results-tree", type=Path, help="status: a checkout of persistent/eval-results")
    p.add_argument("--work", type=Path, help="collect: the folder its checkouts and forecast live in")
    p.add_argument("--budget", type=Path, default=None)
    p.add_argument("--forecast", type=Path, default=None,
                   help="status: forecast_catch_up.py output to show")
    p.add_argument("--meter-history", type=Path, default=None,
                   help="collect: the meter history CSV forecast_catch_up.py measures non-eval use from")
    p.add_argument("--meter-latest", type=Path, default=None,
                   help="AI Usage's meter-latest.json; its seven_day window stands in for "
                        "--week-used/--week-at/--week-resets and wins over them when valid")
    p.add_argument("--week-used", type=float, default=None,
                   help="the collector's weekly reading, in percent")
    p.add_argument("--week-at", default=None, help="when it was read (ISO)")
    p.add_argument("--week-resets", default=None, help="when that week resets (ISO)")
    p.add_argument("--results-every-minutes", type=float, default=10)
    p.add_argument("--forecast-every-minutes", type=float, default=15)
    p.add_argument("--claude-settings", type=Path, default=None,
                   help="collect: a Claude Code settings.json to set subagentPromptCacheTtl in")
    p.add_argument("--claude-projects", type=Path, default=None,
                   help="collect: ~/.claude/projects, to tally observed cache writes from")
    p.add_argument("--now", default=None, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    now = now or parse_iso(args.now) or datetime.now(timezone.utc)
    why = apply_meter_latest(args)
    if why:
        print(f"loop status: {why}", file=sys.stderr)
    try:
        if args.command == "collect":
            if not args.work:
                p.error("collect needs --work")
            doc = collect(args, now)
        else:
            if not args.results_tree:
                p.error("status needs --results-tree")
            limits = budget_file.load_budget(args.budget)
            doc = status_from_tree(args.results_tree, limits, now, args, args.forecast,
                                   **stand_ins)
    except (RuntimeError, budget_file.BudgetError) as exc:
        print(f"loop status: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(doc, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
