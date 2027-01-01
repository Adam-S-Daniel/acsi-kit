#!/usr/bin/env python3
"""loop_share.py: how much of each weekly allowance the ACSI loop used,
under which caps (the explorer document's `evolution.loop`, drawn on the
Evolution tab; the owner, 2026-12-30).

A week's use is what `evals/budget.yml` `weekly_cap` covers: its eval runs
(`evals`) and the loop's own scheduled tasks (`tasks`), in percent of one
weekly allowance of the account's plan. Project threads (development), jobs
outside the loop (evals/automatic-spend.yml) and API-billed runs are not in
it. `evals` prices each run at the newest accepted weight table, the best
measurement there is of what it used, and adds what no run's own record holds
(`_beside_runs`): the routine session that starts each run, at the week's
`loop.session_per_run` or else the spend file's `eval_routine` median, and the
improvement runs at their recorded cost. Without those the busiest weeks read
up to 30 points low (2026-12-31). The spend block's `run_points`, on the
Cost tab, are what the spend guard charged: until 2027-01-11 it charges runs
on the 5.6 models at list dollars, about 40% over what was then measured
(skills-evals#1562). `tasks` is, in this order:

  * the week's own rate from explorer/evolution.yml `loop.tasks_per_week`,
    for the weeks that closed before the spend file kept one;
  * every scheduled task before the first of those weeks, when one worker did
    the loop's work and the rest;
  * the spend file's `scheduled_loop_points` (dashboard/build.py);
  * its `loop_jobs` rate, for a week the daily refresh has not reached;
  * null: not recorded.

The caps come from the first-parent history of evals/budget.yml and
evals/on-demand.yml, so a week keeps the caps it ran under. `caps` are the
loop's own caps in the order they applied; `lifted` is the account-wide stop
that applied instead while the loop had no cap of its own (a dated
`evals_past_weekly_cap` window, or a `weekly_cap` no lower than the stop);
`evals_cap` is on-demand mode's limit on evals alone. One that applied for
less than `BRIEF` is left out: a config change often lands minutes after the
reset it is for. `marks` are the ones the chart draws (`marks()`); `note` names
them all.

`watch` is for the daily cross-check `loop-share-within-its-cap`
(evals/cross-checks.yml): every limit that held in the newest `WATCHED` weeks,
and the ones the use stayed within (`watch()`). A reset pressed midweek opens a
fresh limit, as it does for the spend guard, so each part of such a week is
held to the limit on its own.

`plans` are the paid plans whose weekly allowance Anthropic states against
Pro's (harness/budget.py `ALLOWANCE_SCALE`); `scale` turns a percent of the
account's week into a percent of that plan's."""

from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

import yaml

import account_week
import allowance_guard
import allowance_points
import budget as budget_file
import eval_facts
import on_demand
import plan_week
import spend_weeks

ROOT = Path(__file__).resolve().parent.parent
WEEK = timedelta(days=7)
BRIEF = timedelta(hours=6)
#: Weeks the cross-check reads: the one under way, and the one before, so a late overrun is still seen after the reset.
WATCHED = 2
#: Points past a limit that are not an overrun: a run already under way when it is reached still finishes.
SLACK = 1.0
WEEK_KEYS = ("week", "evals", "tasks", "caps", "lifted", "evals_cap", "marks", "note")


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def _percent(share: float) -> float:
    """A share of the week as a percent, without 0.55's float dust."""
    return round(share * 100, 6)


def _budget_facts(text: str) -> set:
    """One version of budget.yml as (key, value) pairs (plan_week.history_versions wants hashables)."""
    doc = yaml.safe_load(text)
    facts = {("cap", doc["weekly_cap"]), ("stop", doc["stop_when_account_above"])}
    window = doc.get("evals_past_weekly_cap")
    if window:
        facts.add(("window", (spend_weeks.parse(window["from"]), spend_weeks.parse(window["until"]),
                              window["stop_when_account_above"])))
    return facts


def _limit_facts(text: str) -> set:
    doc = yaml.safe_load(text)
    if doc["mode"] != "on-demand":
        return set()
    return {("points", doc["weekly_points"]), ("raised", doc["new_model"]["raised_points"])}


def _spans(versions: list, start: datetime, end: datetime) -> list[tuple[datetime, datetime, dict]]:
    """[(from, until, the version in force)] over the week, split where a version lands or a window opens or closes."""
    marks = {start, end} | {when for when, _facts in versions}
    for _when, facts in versions:
        marks |= {edge for key, value in facts if key == "window" for edge in value[:2]}
    edges = sorted(m for m in marks if start <= m <= end)
    out = []
    for a, b in zip(edges, edges[1:]):
        facts = next((dict(f) for when, f in reversed(versions) if when <= a), None)
        if facts:
            out.append((a, b, facts))
    return out


def _held(rows: list) -> list:
    """The values of [(from, until, value)] in order, equal neighbors joined and one held under BRIEF left out,
    unless it is all there is (a week just begun)."""
    joined: list = []
    for a, b, value in rows:
        if joined and joined[-1][2] == value and joined[-1][1] == a:
            joined[-1][1] = b
        else:
            joined.append([a, b, value])
    kept = [value for a, b, value in joined if b - a >= BRIEF] or [value for _a, _b, value in joined[-1:]]
    return list(dict.fromkeys(kept))


def caps(versions: list, start: datetime, end: datetime) -> tuple[list[float], float | None]:
    """(the loop's own caps in the order they applied, the highest account-wide stop in force while it had none)."""
    def rule(at: datetime, facts: dict) -> tuple[str, float]:
        window = facts.get("window")
        if window and window[0] <= at < window[1]:
            return "stop", window[2]
        return ("stop", facts["stop"]) if facts["cap"] >= facts["stop"] else ("cap", facts["cap"])
    held = _held([(a, b, rule(a, facts)) for a, b, facts in _spans(versions, start, end)])
    return ([_percent(v) for kind, v in held if kind == "cap"],
            max((_percent(v) for kind, v in held if kind == "stop"), default=None))


def eval_limit(versions: list, raised: set, start: datetime, end: datetime) -> tuple[float | None, bool]:
    """(on-demand mode's limit on evals at the week's end, whether it began after the week did). `raised` holds
    the starts of the weeks a new model raised it for."""
    facts = next((dict(f) for when, f in reversed(versions) if when < end), None)
    if not facts:
        return None, False
    began = next((dict(f) for when, f in reversed(versions) if when <= start), None)
    return facts["raised" if start in raised else "points"], not began


def marks(row: dict, late: bool) -> list[list]:
    """The [kind, percent] marks the chart draws for a week: every cap in force, or, when one changed during the
    week, only the lowest that the week's use never passed (the owner, 2026-12-30), and the highest when it passed them
    all. The evals' own cap is held against evals alone. The account-wide stop that applied while the loop had no
    cap is weighed like a cap but never drawn, so such a week can have no mark (the owner, 2026-12-31)."""
    every = ([["caps", cap] for cap in row["caps"]]
             + [[kind, row[kind]] for kind in ("lifted", "evals_cap") if row[kind] is not None])
    if len(row["caps"]) + (row["lifted"] is not None) < 2 and not late:
        return [m for m in every if m[0] != "lifted"]
    use = {"evals_cap": row["evals"]}
    whole = row["evals"] + (row["tasks"] or 0)
    under = [m for m in every if use.get(m[0], whole) <= m[1]]
    shown = min(under, key=lambda m: m[1]) if under else max(every, key=lambda m: m[1])
    return [] if shown[0] == "lifted" else [shown]


def watch(rows: list[tuple[dict, bool, list[tuple[float, float]]]]) -> dict[str, list[str]]:
    """{"capped": every limit that held in the newest weeks, "kept": the ones the use stayed within}, for (row,
    whether the evals' limit came midweek, the (evals, tasks) use between the week's resets). A week whose cap was
    lifted has none, a raised cap counts as the highest it reached, and a limit that came midweek is not held
    against what ran before it."""
    capped, kept = [], []
    for row, late, parts in rows[-WATCHED:]:
        held = [("the loop's cap", max(row["caps"]), max(evals + tasks for evals, tasks in parts))] \
            if row["caps"] and row["lifted"] is None else []
        if row["evals_cap"] is not None and not late:
            held.append(("the evals' limit", row["evals_cap"], max(evals for evals, _tasks in parts)))
        for name, limit, use in held:
            said = f"week of {row['week']}, {name} ({limit:g}%)"
            capped.append(said)
            if use <= limit + SLACK:
                kept.append(said)
    return {"capped": capped, "kept": kept}


def _joined(values: list[float]) -> str:
    return ", then ".join(f"{v:g}%" for v in values)


def note(row: dict, late: bool, reset: bool, share: float) -> str:
    """The week's caps in words, and what else its figure needs."""
    said = [f"Cap: {_joined(row['caps'])}."] if row["caps"] else []
    if row["lifted"] is not None:
        said.append(("Lifted for part of the week" if row["caps"] else "No cap of its own")
                    + f": evals could run until the whole account reached {row['lifted']:g}%.")
    if row["evals_cap"] is not None:
        said.append(f"Evals alone{', from midweek' if late else ''}: {row['evals_cap']:g}%.")
    if reset:
        said.append("The limit was reset midweek, so more than one week's worth was open.")
    if share < 1:
        said.append(f"Use counted at about {share:.0%} of the usual rate.")
    if row["tasks"] is None:
        said.append("Scheduled tasks were not recorded.")
    return " ".join(said)


def plans() -> list[dict]:
    """The paid plans, the account's own first, then by size."""
    own = budget_file.ALLOWANCE_SCALE[budget_file.load_budget()[budget_file.PLAN_KEY]]
    rows = [{"name": name, "was": was, "url": url, "scale": budget_file.ALLOWANCE_SCALE[plan] / own}
            for plan, (name, was, url) in budget_file.PLAN_NAMES.items()]
    return sorted(rows, key=lambda r: (r["scale"] != 1, r["scale"]))


def _tasks(row: dict, week: str, rates: dict, jobs: dict | None, start: datetime, until: datetime) -> float | None:
    share = account_week.mean_rate_share(start, until) * ((until - start) / WEEK)
    if week in rates:
        return rates[week] * share
    if rates and week < min(rates):
        return row.get("scheduled_points")
    if _number(row.get("scheduled_loop_points")):
        return row["scheduled_loop_points"]
    rate = (jobs or {}).get("points_per_week")
    return rate * share if _number(rate) else None


def _part_of(at: datetime, edges: list[datetime]) -> int | None:
    """The index of the last of `edges` at or before `at`; the last edge only closes the one before it."""
    return bisect_right(edges, at) - 1 if edges[0] <= at < edges[-1] else None


def _beside_runs(tree: Path, starts: list[datetime], rates: tuple, sessions: dict, newest: float | None,
                 place: Callable[[datetime, list[datetime]], int | None] = spend_weeks.week_of) -> dict[int, float]:
    """{week index: percent of the weekly limit} that evals used outside the eval runs' own records, as the limits
    counted it. The session that starts each run costs `sessions` that week ({week label: percent of a week}), else
    `newest`, else the last week listed. An improvement run costs what its record holds, a floor: the calls that
    try whether an agent opens a skill report none."""
    fallback = newest if newest is not None else sessions[max(sessions)] if sessions else 0.0
    used: dict[int, float] = {}
    legacy, scale = rates
    spent = [(run.name, None) for run in allowance_guard.all_runs(Path(tree))]
    for record in allowance_guard.improve_records(Path(tree)):
        dollars, _complete = allowance_guard.record_dollars(record)
        tokens = record.get("points") or {"points": 0.0, "usd": 0.0}
        spent.append((record["run_id"], (tokens["points"] + max(0.0, dollars - tokens["usd"]) / legacy) * scale))
    for run_id, points in spent:
        at = spend_weeks.parse(eval_facts.fired_at(run_id))
        i = place(at, starts)
        if i is not None:
            cost = sessions.get(spend_weeks.week_label(starts[i]), fallback) if points is None else points
            used[i] = used.get(i, 0.0) + cost * account_week.rate_share(at)
    return used


def _parts(tree: Path, row: dict, edges: list[datetime], rates: tuple, sessions: dict,
           newest: float | None) -> list[tuple[float, float]]:
    """The week's (evals, tasks) use between each two of `edges`: its start, the resets inside it, its end. Its
    tasks are spread evenly."""
    tasks = row["tasks"] or 0.0
    if len(edges) == 2:
        return [(row["evals"], tasks)]
    points = spend_weeks.eval_run_points(tree, eval_facts.scored_runs(str(tree), "")[0], edges, *rates,
                                         table_id=allowance_points.newest_table(), counted=True, place=_part_of)[0]
    if row["week"] in sessions:
        sessions = {**sessions, **{spend_weeks.week_label(e): sessions[row["week"]] for e in edges}}
    beside = _beside_runs(tree, edges, rates, sessions, newest, _part_of)
    return [(points.get(i, 0.0) + beside.get(i, 0.0), tasks * ((b - a) / (edges[-1] - edges[0])))
            for i, (a, b) in enumerate(pairwise(edges))]


def _eval_use(tree: Path, first: str, now: datetime, rates: tuple, sessions: dict,
              newest: float | None) -> dict[str, float]:
    """{week label: percent of the weekly limit} of evals since the week `first`: the eval runs in the results tree
    and what they used beside them (`_beside_runs`)."""
    starts = spend_weeks.week_starts(spend_weeks.label_start(first), now)
    points = spend_weeks.eval_run_points(tree, eval_facts.scored_runs(str(tree), "")[0], starts, *rates,
                                         table_id=allowance_points.newest_table(), counted=True)[0]
    beside = _beside_runs(tree, starts, rates, sessions, newest)
    return {spend_weeks.week_label(s): points.get(i, 0.0) + beside.get(i, 0.0) for i, s in enumerate(starts)}


def build(doc: dict, tree: Path, now: datetime, words: dict | None, root: Path = ROOT) -> dict | None:
    """The block, or None: the document publishes no spend, evolution.yml has no words for it, or the caps'
    history cannot be read. `tree` is the results branch's checkout."""
    weeks = (doc.get("spend") or {}).get("weeks") or []
    rates = spend_weeks.budget_rates()
    if not words or not weeks or rates is None:
        return None
    try:
        filed = json.loads((Path(tree) / "spend" / "weekly.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        filed = {}
    rows = {r["week"]: r for r in filed.get("weeks") or [] if isinstance(r, dict) and isinstance(r.get("week"), str)}
    try:
        budgets = plan_week.history_versions(root, "evals/budget.yml", _budget_facts)
        limits = plan_week.history_versions(root, str(on_demand.POLICY), _limit_facts)
        raised = {m.week for m in on_demand.new_models(on_demand.load_policy(root), root)}
    except (plan_week.PlanError, on_demand.OnDemandError):  # a shallow checkout: which cap applied is unknown
        return None
    resets = account_week.manual_resets()
    weeks = sorted(weeks, key=lambda w: w["week"])
    session = (filed.get("eval_routine") or {}).get("points_per_fire")
    session = session if _number(session) else None
    used = _eval_use(tree, weeks[0]["week"], now, rates, words["session_per_run"], session)
    out, watched = [], []
    for spent in weeks:
        week = spent["week"]
        start = spend_weeks.label_start(week)
        end = min(start + WEEK, now)
        own, lifted = caps(budgets, start, end)
        limit, late = eval_limit(limits, raised, start, end)
        row = {"week": week, "evals": used.get(week, 0.0),
               "tasks": _tasks({**rows.get(week, {}), "scheduled_points": spent.get("scheduled_points")}, week,
                               words["tasks_per_week"], filed.get("loop_jobs"), start, end),
               "caps": own, "lifted": lifted, "evals_cap": limit}
        row["marks"] = marks(row, late)
        inside = [r for r in resets if start < r < end]
        row["note"] = note(row, late, bool(inside), account_week.mean_rate_share(start, end))
        out.append(row)
        if spent in weeks[-WATCHED:]:
            watched.append((row, late, _parts(tree, row, [start, *inside, end], rates, words["session_per_run"], session)))
    table = plans()
    ratio = " or ".join(f"{p['scale']:g} {p['name']} weeks" for p in table if p["scale"] > 1)
    return {"plans": table, "weeks": out, "words": words["words"], "watch": watch(watched),
            "ratio": f"One {table[0]['name']} week holds about as much use as {ratio}." if ratio else ""}
