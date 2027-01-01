#!/usr/bin/env python3
"""A cost week's eval columns: runs, allowance points, dollars and API-billed dollars.

One place computes them, at two moments (skills-evals#1265, section 4.7):

  * the daily dashboard refresh (dashboard/build.py `cost_benefit`), which writes them into
    `spend/weekly.json`, a snapshot;
  * every explorer data build (scripts/explorer_public.py `build_spend`), which recomputes them from
    the results tree it already has, so the explorer's eval figures are current to the last ingest.

A cost week starts at the account's weekly reset (`cost_start` in evals/account-week.yml, Monday 17:00 UTC) and is labeled by that date; a run
belongs to the week it fired in, whole (`week_of`). Nothing here reads the network or the clock: every
function takes the week starts (`week_starts`) it works over.

The scheduled and development columns of a week come from the refresh only (`spend/weekly.json`); this
module never computes them.

A week is locked once (skills-evals#1274, section 4.3, W4): the refresh stamps `locked_at` on its row of
`spend/weekly.json` at the first refresh after the week ended `LOCK_AFTER` ago with no eval fire of it still
waiting for ingest, or after `LOCK_BY` regardless, and from then on copies the row from the results branch
unchanged (the ingest gate refuses a file that edits or drops it). `eval_weeks` takes a locked week's
columns from its row, so no later table, rate, code change or late result moves them.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
import account_week  # noqa: E402
import allowance_points  # noqa: E402
import eval_facts  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ingest_routine_results import is_locked_row  # noqa: E402 (stdlib only: the gate's own test of a locked row)
from eval_facts import cost, fired_at  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
WEEK = timedelta(days=7)
#: The rate a run or fire with no token counts is priced at (evals/budget.yml, its one home).
BUDGET_CONFIG = REPO / "evals" / "budget.yml"
#: The run-level `usage.reasons.meter` of an API-billed summary (harness/run_eval.py `_API_BILLED`);
#: a test holds this copy to the harness's.
API_BILLED = "API-billed run: the subscription's account meter does not apply"


#: A week ended this long ago is locked at the next refresh once no eval fire of it waits for ingest.
LOCK_AFTER = timedelta(days=7)
#: ... and this long after it ended, regardless.
LOCK_BY = timedelta(days=14)
#: The columns `eval_weeks` computes, so the ones a locked row supplies.
EVAL_COLUMNS = ("eval_runs", "run_points", "run_usd", "api_usd")
#: How much of a week's start the fire window may miss and still count as covering it: the refresh
#: runs daily, so the window's far edge is a day or less past the first minute a week can be judged.
FIRE_WINDOW_SLACK = timedelta(days=1)


def week_table(start: datetime, now: datetime | None = None) -> str:
    """The id of the weight table a cost week's points figures are priced with, as charged
    (skills-evals#1274 section 4.2): the accepted table in force at the week's last instant, or at `now`
    while the week is still running (`allowance_points.charged_table`). A table starts at a weekly reset,
    so a week has one; if one does not, the later table names the week. A week row of `spend/weekly.json`
    carries it as `table` (W0)."""
    last = start + WEEK - timedelta(microseconds=1)
    return allowance_points.charged_table(last if now is None else min(last, now))


def label_start(label: str) -> datetime:
    """The start of the cost week a `spend/weekly.json` row labels (`week_label`): its Monday's date at
    the time of day the cost weeks begin (`evals/account-week.yml` `cost_start`)."""
    first = account_week.cost_start()
    return datetime.combine(datetime.fromisoformat(label).date(), first.timetz())


def parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def week_starts(start: datetime, now: datetime) -> list[datetime]:
    return account_week.week_starts(start, now)


def week_of(t: datetime | None, starts: list[datetime]) -> int | None:
    """Index of the week holding instant t, or None outside the weeks."""
    if t is None or not starts or t < starts[0] or t >= starts[-1] + WEEK:
        return None
    return int((t - starts[0]) / WEEK)


def week_label(start: datetime) -> str:
    """A week's label in `spend/weekly.json`: its Monday's date."""
    return start.date().isoformat()


def locked_rows(tree: Path | str) -> dict[str, dict]:
    """{week label: row} of every locked week in `spend/weekly.json` under `tree` (the results branch's
    file): a row of a schema 1 file that the ingest gate counts as locked (`is_locked_row`, the one test
    both share). A missing or unreadable file, or a row of another shape, locks nothing; the gate only
    lets a file through that keeps every locked row, so this is the read side of a rule the gate holds."""
    try:
        doc = json.loads((Path(tree) / "spend" / "weekly.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    weeks = doc.get("weeks") if isinstance(doc, dict) and doc.get("schema") == 1 else None
    out = {}
    for row in weeks if isinstance(weeks, list) else []:
        if is_locked_row(row):
            out[row["week"]] = row
    return out


def fires_wait(fires: dict | None, as_of: datetime | None, start: datetime) -> bool:
    """Whether an eval fire of the week starting at `start` may still be waiting for ingest, read from
    the explorer document's `fires_without_results` block (`fires`, built at `as_of`; scripts/explorer_data.py):
    the successful eval fires of its last `window_days` days that no results came back for, as `sweeps`
    of start, end and count. True unless the block is there, was built after the week ended, reaches
    back to the week's start (to `FIRE_WINDOW_SLACK`) and has no sweep inside the week. There is no
    older record of fires: past that window the 14-day rule (`lock_due`) decides alone."""
    if not isinstance(fires, dict) or as_of is None or as_of < start + WEEK:
        return True
    days = fires.get("window_days")
    if isinstance(days, bool) or not isinstance(days, int) or as_of - timedelta(days=days) > start + FIRE_WINDOW_SLACK:
        return True
    sweeps = fires.get("sweeps")
    if not isinstance(sweeps, list) or not isinstance(fires.get("without_results"), int):
        return True
    for sweep in sweeps:
        try:
            first, last = parse(sweep["start"]), parse(sweep["end"])
        except (KeyError, TypeError, ValueError):
            return True
        if first is None or last is None or (first < start + WEEK and last >= start):
            return True
    return False


def lock_due(start: datetime, now: datetime, fire_waits: bool) -> bool:
    """Whether the refresh at `now` locks the week starting at `start`: it ended at least `LOCK_AFTER`
    ago and no eval fire of it waits for ingest (`fires_wait`), or it ended at least `LOCK_BY` ago."""
    since = now - (start + WEEK)
    return since >= LOCK_BY or (since >= LOCK_AFTER and not fire_waits)


def eval_run_points(er, plan_rows: list[dict], starts: list[datetime], legacy_rate: float,
                    scale: float = 1, table_id: str | None = None, counted: bool = False,
                    place: Callable[[datetime, list[datetime]], int | None] = week_of) -> tuple[dict, dict, float, float]:
    """({week index: points}, {week index: dollars}, token dollars, token points) of the routine eval runs under
    `routine-results/`, each run's approximate allowance points from its trial summaries' token counts by type
    (scripts/allowance_guard.py run_points; a role with none at the table's rate, `legacy_rate` for the newest
    accepted table). A run whose summaries cannot be priced that way is its scored rows' dollars (`plan_rows`,
    eval_facts.scored_runs) at that rate. The last two are summed over runs priced wholly from tokens: their ratio
    is the measured eval dollars per point.

    Two ways to price (skills-evals#1274 section 4.2). The weekly points are as charged: each run at the table in
    force when it fired (`allowance_guard.run_table`), so a table added later never moves an earlier week. The
    last two figures compare runs across weeks, so they are priced at the current table, the one in force at the
    start of the newest week in `starts`. With one table in the index every figure is the same either way.
    `table_id` prices every run at that table instead (the current one, to compare weeks).

    A run's weekly points also take the share of the usual rate the plan's limits counted when it fired
    (`allowance_guard.run_share`); the last two figures and those at a given `table_id` are at the usual rate,
    unless `counted` asks for the weekly points at `table_id` as the limits counted them (scripts/loop_share.py).
    `place` puts a run's time in one of `starts`, whole weeks by default."""
    import allowance_guard
    current = allowance_points.charged_table(starts[-1]) if starts else None
    row_usd = {}
    for r in plan_rows:
        row_usd[r["run_id"]] = row_usd.get(r["run_id"], 0) + (r.get("cost_usd") or 0)
    points, usd, token_usd, token_points = {}, {}, 0.0, 0.0
    for run_dir in allowance_guard.all_runs(Path(er)):
        try:
            i = place(parse(fired_at(run_dir.name)), starts)
        except ValueError:
            continue
        if i is None:
            continue
        charged = table_id or allowance_guard.run_table(run_dir)
        share = 1.0 if table_id and not counted else allowance_guard.run_share(run_dir)
        found = allowance_guard.run_points(run_dir, legacy_rate, scale * share, charged)
        if found is None:
            spent = row_usd.get(run_dir.name, 0)
            found = {"points": spent / allowance_points.table_rate(legacy_rate, charged) * scale * share,
                     "usd": spent, "from_tokens": False}
        points[i] = points.get(i, 0) + found["points"]
        usd[i] = usd.get(i, 0) + found["usd"]
        if found["from_tokens"]:
            pooled = found if charged == current and share == 1 else allowance_guard.run_points(
                run_dir, legacy_rate, scale, current)
            if pooled is not None and pooled["from_tokens"]:
                token_usd += pooled["usd"]
                token_points += pooled["points"]
    return points, usd, token_usd, token_points


def api_billed_usd(er, starts: list[datetime]) -> dict:
    """{week index: dollars} of API-billed eval runs (eval.yml's `results/` tree).

    The marker is the run-level `usage.reasons.meter` that harness/run_eval.py writes into every summary
    of an API-billed run; the week is the summary's `usage.started_at`. Trial summaries are skipped:
    their arm's summary already carries their sum."""
    out = {}
    for path in sorted(glob.glob(os.path.join(er, "results", "**", "summary.json"), recursive=True)):
        if "trial-" in path:
            continue
        try:
            d = json.load(open(path))
        except ValueError:
            continue
        usage_ = d.get("usage") if isinstance(d, dict) else None
        if not isinstance(usage_, dict) or (usage_.get("reasons") or {}).get("meter") != API_BILLED:
            continue
        i = week_of(parse(usage_.get("started_at") or usage_.get("ended_at")), starts)
        spent = cost(d)
        if i is not None and spent:
            out[i] = out.get(i, 0) + spent
    return out


def run_counts(plan_rows: list[dict], starts: list[datetime]) -> tuple[dict, dict]:
    """({week index: scored paired runs fired in it}, {week index: their summed meter points}) from
    `plan_rows` (eval_facts.scored_runs' paired rows). A week with no run has no entry; a run with
    no meter reading adds nothing to the second."""
    counts, meter = {}, {}
    for r in plan_rows:
        i = week_of(parse(r["fired_at"]), starts)
        if i is None:
            continue
        counts[i] = counts.get(i, 0) + 1
        meter[i] = meter.get(i, 0) + (r["meter_points"] or 0)
    return counts, meter


def eval_rate(token_usd: float, token_points: float, legacy_rate: float, scale: float = 1) -> float:
    """Dollars per point of the account's own week: the token-priced runs' dollars over their points
    (measured), else the legacy rate, which is per Ultra point, over `scale`."""
    return token_usd / token_points if token_usd > 0 and token_points > 0 else legacy_rate / scale


def budget_rates(path: Path | str | None = None) -> tuple[float, float] | None:
    """(legacy dollars per point, allowance scale) from evals/budget.yml, or None when the file or either
    value cannot be read: the explorer then keeps the spend file's own eval columns, never a guessed rate."""
    sys.path.insert(0, str(REPO / "harness"))
    import budget as budget_file
    try:
        limits = budget_file.load_budget(Path(path or BUDGET_CONFIG))
        rate = limits.get(budget_file.LEGACY_RATE)
        scale = budget_file.allowance_scale(limits)
    except (OSError, budget_file.BudgetError):
        return None
    return None if rate is None else (rate, scale)


def eval_weeks(tree: Path | str, now: datetime, legacy_rate: float, scale: float = 1,
               start: datetime | None = None) -> tuple[dict, float]:
    """The eval columns of every cost week from `start` to the one holding `now`, from the results tree
    `tree` (the `persistent/eval-results` checkout): ({week label: {"eval_runs", "run_points", "run_usd",
    "api_usd"}}, measured eval dollars per point). The same functions dashboard/build.py `cost_benefit`
    runs, over the same rows (`scored_runs` without guidance results, as the dashboard reads them).

    A locked week (`locked_rows`) takes its four columns from its row of `spend/weekly.json` under `tree`
    and none from the runs. The measured rate still pools every run: it is a display rate of the current
    table, in no week's row."""
    starts = week_starts(start or account_week.cost_start(), now)
    rows, _bare = eval_facts.scored_runs(str(tree), "")
    counts, _meter = run_counts(rows, starts)
    points, usd, token_usd, token_points = eval_run_points(str(tree), rows, starts, legacy_rate, scale)
    api = api_billed_usd(str(tree), starts)
    locked = locked_rows(tree)
    weeks = {week_label(s): ({k: locked[week_label(s)][k] for k in EVAL_COLUMNS} if week_label(s) in locked else
                             {"eval_runs": counts.get(i, 0), "run_points": points.get(i, 0),
                              "run_usd": usd.get(i, 0), "api_usd": api.get(i, 0)})
             for i, s in enumerate(starts)}
    return weeks, eval_rate(token_usd, token_points, legacy_rate, scale)
