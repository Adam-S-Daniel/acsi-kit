#!/usr/bin/env python3
"""plan_shares.py [--rows]

The model behind the "which plan" table in docs/before-you-start.md: what
the kit's base routines and evals cost in a week of each Claude plan.

The first model (2026-11-09) is a simulation in the owner's project files,
not in any repo: it drew each fire's cost from an assumed range (the fleet
worker $0.60 to $1.10) and $20 to $35 a point, so the table could not be
re-run from the kit when the eval budget's rate moved (acsi-kit#43). This
one is arithmetic over measured inputs, below, and
export/tests/test_plan_shares.py fails when the table and the model part.

Read from the kit, so the model follows them:
- each plan's allowance scale (`ALLOWANCE_SCALE` in the starter's
  harness/budget.py: Pro 10, Max 5x 2, Ultra 1), the budget's
  `legacy_usd_per_point` (dollars per Ultra point), and the two limits evals
  run under (evals/on-demand.yml: an ordinary week, and a new model's week);
- how often the fleet worker and the Loop worker fire on each plan
  (`fleet_worker_hours` and `loop_worker_hours` in bootstrap/lib/common.sh).

Measured or assumed, below: dollars per fire, fires a week, and the two
unknowns that give every share a range (dollars per meter point, and how
the plans' weeks compare).

Prints the per-plan figures; --rows prints the table's modeled rows as
markdown. Keeps full precision until it prints.
"""

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "bootstrap" / "lib"))
import plan_sizing  # noqa: E402

PLANS = ("pro", "max5x", "max20x")


def _allowance_scale() -> dict[str, int]:
    """The starter's own `ALLOWANCE_SCALE`, read from its harness/budget.py
    so the numbers are not repeated here."""
    path = KIT / "starter" / "skills-evals" / "harness" / "budget.py"
    spec = importlib.util.spec_from_file_location("starter_budget", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return dict(module.ALLOWANCE_SCALE)

#: Dollars per fire, API-equivalent at list prices: the mean of each task's
#: recorded sessions on the owner's Ultra account and fleet (FLEET_SIZE), all on
#: Sonnet 5.5 or 5.6, 2026-12-16 to 2026-12-31. The owner's fire ledger keeps
#: about one fire a day per task. Replaced the single fires of 2026-11-13.
USD_PER_FIRE = {
    "fleet_worker": 1.74,      # 13 fires, $1.13 to $3.49
    "changelog": 1.47,         # 16 fires, $0.82 to $3.53
    "memory": 1.83,            # 15 fires of the project task, $1.42 to $3.25
    # The machine task's sessions are not in the ledger: 7 daily runs used 0.370
    # points (2026-12-19 to 12-25), priced at what the project task's 7 runs
    # came to in the same days ($11.12 for 0.541 points).
    "memory_machine": 0.370 / 7 * 11.12 / 0.541,
    "promotion": 1.37,         # 11 fires, $0.52 (nothing waiting) to $2.52
    "sweep": 1.81,             # the parent session only, 9 fires since 2026-11-10; see FLEET_SIZE
    "loop_worker": 1.20,       # 4 fires, $0.92 to $1.74; with evals only
    "dashboard_refresh": 4.85, # 15 fires, $3.37 to $10.73, an Opus thread with Haiku and Sonnet helpers; optional
}
#: An eval run: the mean of one round (one task, one model, with and without)
#: over 1,489 runs from 2026-12-16 to 2026-12-31, nearly all on Opus 5.6 and
#: Sonnet 5.6 ($0.92), plus the routine session that starts it ($0.25).
USD_PER_EVAL_FIRE = 0.92 + 0.25

#: Fires a week that do not come from the kit's code. The changelog watcher's
#: schedule is set by hand (docs/routines.md: daily on Ultra only); both memory
#: curation tasks (one machine) and memory promotion run daily; the dashboard
#: refresh as often as plan_sizing.REFRESH_HOURS says; the sweep fires when the changelog watcher asks, taken as weekly (the
#: owner's record holds 9 fires in the 7 weeks to 2026-12-28).
CHANGELOG_PER_WEEK = {"pro": 1, "max5x": 1, "max20x": 7}
DAILY = 7
SWEEP_PER_WEEK = 1

#: Dollars per point of the Ultra (Max 20x) weekly meter. The cautious end is
#: the exported budget's `legacy_usd_per_point` ($12.35, a controlled quiet
#: night on Sonnet 5.5), which the guard books a call at when its weight table
#: does not price the model. Middle: $19.70, the 1,489 eval runs above priced
#: from their token counts at weight table 2026-12-27. Favorable: $22.00, what
#: the owner's own sessions came to against the account's meter by 2026-12-31.
#: Until 2026-12-31 these were $14 and $17, from Opus 5.5 and Sonnet 5.5.
USD_PER_POINT_MIDDLE = 19.70
USD_PER_POINT_FAVORABLE = 22.00

#: A plan's week as a fraction of Ultra's. The cautious end is skills-evals'
#: own scale (`1 / ALLOWANCE_SCALE`: Ultra is 10 times Pro's week and Max 5x
#: is 5 times Pro's, per Anthropic, so Pro is 1/10 and Max 5x 1/2). The
#: favorable end is the weekly hours Anthropic gave in 2025 (40-80, 140-280,
#: 240-480), which make Max 5x 0.58 of Ultra's week and Pro a sixth.
WEEK_RATIO_FAVORABLE = {"pro": 1 / 6, "max5x": 0.58, "max20x": 1.0}

#: How two routines grow with the number of repos in the fleet. Bounds read
#: from one fire's tool calls and context sizes (2026-11-13), not a measured
#: slope; one small repo's sweep child session cost $0.46. measured_repos is
#: the owner's fleet while USD_PER_FIRE was measured (`cron_coverage.fleet` in
#: _agent-guidance's repos.yml), so it changes only with those figures; the
#: docs quote it and export/tests/test_plan_shares.py holds them to it.
FLEET_SIZE = {"measured_repos": 19, "fleet_worker_usd_per_repo": (0.02, 0.09),
              "sweep_child_usd_per_repo": 0.46}


def _worker_hours(function: str, plan: str) -> int:
    out = subprocess.run(
        ["bash", "-c", '. "$1"; "$2" "$3"', "_",
         str(KIT / "bootstrap" / "lib" / "common.sh"), function, plan],
        check=True, capture_output=True, text=True).stdout
    return int(out)


def fleet_worker_hours(plan: str) -> int:
    return _worker_hours("fleet_worker_hours", plan)


def loop_worker_hours(plan: str) -> int:
    return _worker_hours("loop_worker_hours", plan)


def refresh_hours(plan: str) -> int:
    """Hours between dashboard refreshes. Pro has no evals, so no refresh; its
    unprinted figure is counted daily."""
    return plan_sizing.REFRESH_HOURS.get(plan_sizing.PLAN_NAMES[plan], 168 // DAILY)


def model() -> dict[str, dict[str, float]]:
    budget = yaml.safe_load(
        (KIT / "starter/skills-evals/evals/budget.yml").read_text(encoding="utf-8"))
    on_demand = yaml.safe_load(
        (KIT / "starter/skills-evals/evals/on-demand.yml").read_text(encoding="utf-8"))
    scale = _allowance_scale()
    legacy = budget["legacy_usd_per_point"]  # dollars per Ultra point
    out = {}
    for plan in PLANS:
        ratio = 1 / scale[plan_sizing.PLAN_NAMES[plan]]
        usd_per_point = legacy * ratio  # dollars per point of this plan's week
        fires = 168 / fleet_worker_hours(plan)
        base = (fires * USD_PER_FIRE["fleet_worker"]
                + CHANGELOG_PER_WEEK[plan] * USD_PER_FIRE["changelog"]
                + DAILY * (USD_PER_FIRE["memory"] + USD_PER_FIRE["memory_machine"]
                           + USD_PER_FIRE["promotion"])
                + SWEEP_PER_WEEK * USD_PER_FIRE["sweep"])
        loop_worker = 168 / loop_worker_hours(plan) * USD_PER_FIRE["loop_worker"]
        refresh = 168 / refresh_hours(plan) * USD_PER_FIRE["dashboard_refresh"]
        # The cloud tasks evals/automatic-spend.yml counts inside the loop,
        # which the guard takes out of `weekly_cap` before any eval. The
        # dashboard refresh is left out: it is optional, and an account that
        # runs it has a measured figure instead (plan_sizing.LOOP_JOBS_ESTIMATE).
        loop_tasks = (loop_worker + CHANGELOG_PER_WEEK[plan] * USD_PER_FIRE["changelog"]
                   + DAILY * (USD_PER_FIRE["memory"] + USD_PER_FIRE["promotion"]))
        week = {"cautious": 100 * usd_per_point,
                "middle": 100 * USD_PER_POINT_MIDDLE * ratio,
                "favorable": 100 * USD_PER_POINT_FAVORABLE * WEEK_RATIO_FAVORABLE[plan]}
        points = {"ordinary": on_demand["weekly_points"],
                  "new_model": on_demand["new_model"]["raised_points"]}
        evals = {f"{k}_{end}": v * week[end] / 100
                 for k, v in points.items() for end in ("cautious", "middle")}
        out[plan] = {
            "fleet_worker_fires": fires, "base_usd": base,
            "loop_worker_usd": loop_worker, "refresh_usd": refresh,
            "loop_tasks_points": loop_tasks / usd_per_point,
            **{f"week_usd_{k}": v for k, v in week.items()},
            **{f"base_share_{k}": base / v for k, v in week.items()},
            **{f"{name}_share_{k}": cost / v for k, v in week.items()
               for name, cost in (("loop_worker", loop_worker), ("refresh", refresh))},
            **{f"eval_usd_{k}": v for k, v in evals.items()},
            **{f"eval_runs_{k}": v / USD_PER_EVAL_FIRE for k, v in evals.items()},
        }
    return out


def usd(value: float) -> str:
    """Two significant figures, as the table prints a modeled dollar figure."""
    digits = len(str(int(value)))
    return f"${round(value, 2 - digits):,.0f}"


def pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def estimate_points(plan: str) -> float | None:
    """What setup writes for the plan, in points of its week (None: no evals)."""
    estimate = plan_sizing.LOOP_JOBS_ESTIMATE.get(plan_sizing.PLAN_NAMES[plan])
    return None if estimate is None else estimate * 100


def rows() -> list[str]:
    m = model()
    def row(label, cell, evals=False):
        # Evals need Max 5x or Ultra: the plans setup writes an estimate for.
        return f"| {label} | " + " | ".join(
            "no evals" if evals and estimate_points(p) is None else cell(m[p])
            for p in PLANS) + " |"
    return [
        row("One week of the plan, in API-equivalent dollars (model)",
            lambda r: f"about {usd(r['week_usd_middle'])} ({usd(r['week_usd_cautious'])} to "
                      f"{usd(r['week_usd_favorable'])})"),
        row("Base routines, a week", lambda r: f"about ${r['base_usd']:.0f}"),
        row("Base routines, share of the week (model)",
            lambda r: f"~{pct(r['base_share_middle'])} ({pct(r['base_share_favorable'])} to "
                      f"{pct(r['base_share_cautious'])})"),
        row("With evals, the Loop worker, a week",
            lambda r: f"about ${r['loop_worker_usd']:.0f}: ~{r['loop_worker_share_middle'] * 100:.1f}%",
            evals=True),
        row("With evals, the optional dashboard refresh, a week",
            lambda r: f"about ${r['refresh_usd']:.0f}: ~{r['refresh_share_middle'] * 100:.1f}%", evals=True),
        *(row(label, lambda r, k=key: f"about {usd(r[f'eval_usd_{k}_cautious'])} to "
                                      f"{usd(r[f'eval_usd_{k}_middle'])}: "
                                      f"{r[f'eval_runs_{k}_cautious']:.0f} to {r[f'eval_runs_{k}_middle']:.0f} runs", evals=True)
          for key, label in (("ordinary", "Evals, at most, in an ordinary week"),
                             ("new_model", "Evals, at most, in a new model's one week"))),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", action="store_true", help="print the table's modeled rows")
    args = parser.parse_args(argv)
    if args.rows:
        print("\n".join(rows()))
        return 0
    for plan, r in model().items():
        print(plan)
        for key, value in r.items():
            print(f"  {key}: {value:.4g}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
