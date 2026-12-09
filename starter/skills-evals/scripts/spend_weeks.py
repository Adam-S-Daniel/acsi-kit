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
"""
from __future__ import annotations

import glob
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
import account_week  # noqa: E402
import allowance_points  # noqa: E402
import eval_facts  # noqa: E402
from eval_facts import cost, fired_at  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
WEEK = timedelta(days=7)
#: The rate a run or fire with no token counts is priced at (evals/budget.yml, its one home).
BUDGET_CONFIG = REPO / "evals" / "budget.yml"
#: The run-level `usage.reasons.meter` of an API-billed summary (harness/run_eval.py `_API_BILLED`);
#: a test holds this copy to the harness's.
API_BILLED = "API-billed run: the subscription's account meter does not apply"


def points_table() -> str:
    """The id of the weight table every points figure in a cost week is priced with: the one
    `evals/usage-weights.lock` pins (harness/allowance_points.py), read from it and never written here.
    A week row of `spend/weekly.json` carries it as `table` (skills-evals#1274, W0)."""
    return allowance_points.table()["id"]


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


def eval_run_points(er, plan_rows: list[dict], starts: list[datetime], legacy_rate: float,
                    scale: float = 1) -> tuple[dict, dict, float, float]:
    """({week index: points}, {week index: dollars}, token dollars, token points) of the routine eval runs under
    `routine-results/`, each run's approximate allowance points from its trial summaries' token counts by type
    (scripts/allowance_guard.py run_points; a role with none at `legacy_rate`). A run whose summaries cannot be
    priced that way is its scored rows' dollars (`plan_rows`, eval_facts.scored_runs) at `legacy_rate`. The
    last two are summed over runs priced wholly from tokens: their ratio is the measured eval dollars per point."""
    import allowance_guard
    row_usd = {}
    for r in plan_rows:
        row_usd[r["run_id"]] = row_usd.get(r["run_id"], 0) + (r.get("cost_usd") or 0)
    points, usd, token_usd, token_points = {}, {}, 0.0, 0.0
    for run_dir in allowance_guard.all_runs(Path(er)):
        try:
            i = week_of(parse(fired_at(run_dir.name)), starts)
        except ValueError:
            continue
        if i is None:
            continue
        found = allowance_guard.run_points(run_dir, legacy_rate, scale)
        if found is None:
            spent = row_usd.get(run_dir.name, 0)
            found = {"points": spent / legacy_rate * scale, "usd": spent, "from_tokens": False}
        points[i] = points.get(i, 0) + found["points"]
        usd[i] = usd.get(i, 0) + found["usd"]
        if found["from_tokens"]:
            token_usd += found["usd"]
            token_points += found["points"]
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
    runs, over the same rows (`scored_runs` without guidance results, as the dashboard reads them)."""
    starts = week_starts(start or account_week.cost_start(), now)
    rows, _bare = eval_facts.scored_runs(str(tree), "")
    counts, _meter = run_counts(rows, starts)
    points, usd, token_usd, token_points = eval_run_points(str(tree), rows, starts, legacy_rate, scale)
    api = api_billed_usd(str(tree), starts)
    weeks = {week_label(s): {"eval_runs": counts.get(i, 0), "run_points": points.get(i, 0),
                             "run_usd": usd.get(i, 0), "api_usd": api.get(i, 0)}
             for i, s in enumerate(starts)}
    return weeks, eval_rate(token_usd, token_points, legacy_rate, scale)
