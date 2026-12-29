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
- how often the fleet worker fires on each plan (`fleet_worker_hours` in
  bootstrap/lib/common.sh).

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

#: Dollars per fire, API-equivalent at list prices: each session's own
#: `total_cost_usd`, one fire of each on the owner's Max 20x account and
#: 16-repo fleet (FLEET_SIZE), 2026-11-13. One fire is a thin sample.
USD_PER_FIRE = {
    "fleet_worker": 1.85,   # a fire that took an issue; an idle fire costs less
    "changelog": 2.68,      # a fire that stopped at its first step
    "memory": 4.54,         # ran on Opus
    "sweep": 2.03,          # the parent session only; see FLEET_SIZE
}
#: An eval fire: the mean of 304 routine fires from 2026-11-09 to 2026-11-12
#: ($0.75) plus the runner session that starts it ($0.12).
USD_PER_EVAL_FIRE = 0.87

#: Fires a week that do not come from the kit's code. The changelog watcher's
#: schedule is set by hand (docs/routines.md: weekly on Pro); the sweep fires
#: when the changelog watcher asks, taken as weekly, as the first model did
#: (the owner's record held two fires by 2026-11-13).
CHANGELOG_PER_WEEK = {"pro": 1, "max5x": 7, "max20x": 7}
MEMORY_PER_WEEK = 1
SWEEP_PER_WEEK = 1

#: Dollars per point of the Ultra (Max 20x) weekly meter. The cautious end is
#: the exported budget's `legacy_usd_per_point` ($12.35, the lower of the two
#: controlled quiet nights of 2026-11-19: $12.35 on Sonnet 5.5, $17.15 on
#: Opus 5.5). Middle: $14, the lowest of three whole weeks of the account's
#: known spend (at least $14, $17 and $20 a point), between the two nights.
#: Favorable: $17, the Opus night and the middle whole week. The flat rate the
#: budget used until 2026-11-20 ($6.67, then $10 as the middle) charged evals
#: about 1.9 to 2.6 times their real use, so both are gone.
USD_PER_POINT_MIDDLE = 14.0
USD_PER_POINT_FAVORABLE = 17.0

#: A plan's week as a fraction of Ultra's. The cautious end is skills-evals'
#: own scale (`1 / ALLOWANCE_SCALE`: Ultra is 10 times Pro's week and Max 5x
#: is 5 times Pro's, per Anthropic, so Pro is 1/10 and Max 5x 1/2). The
#: favorable end is the weekly hours Anthropic gave in 2025 (40-80, 140-280,
#: 240-480), which make Max 5x 0.58 of Ultra's week and Pro a sixth.
WEEK_RATIO_FAVORABLE = {"pro": 1 / 6, "max5x": 0.58, "max20x": 1.0}

#: How two routines grow with the number of repos in the fleet. Bounds read
#: from one fire's tool calls and context sizes, not a measured slope: the
#: fleet worker's fire covered the owner's 16 repos (`cron_coverage.fleet` in
#: _agent-guidance's repos.yml on 2026-11-13, the fire's date), and one small
#: repo's sweep child session cost $0.46. measured_repos is a fact about that
#: fire, so it stays fixed when the owner's fleet grows; the docs quote it and
#: export/tests/test_plan_shares.py holds them to it.
FLEET_SIZE = {"measured_repos": 16, "fleet_worker_usd_per_repo": (0.02, 0.09),
              "sweep_child_usd_per_repo": 0.46}


def fleet_worker_hours(plan: str) -> int:
    out = subprocess.run(
        ["bash", "-c", '. "$1"; fleet_worker_hours "$2"', "_",
         str(KIT / "bootstrap" / "lib" / "common.sh"), plan],
        check=True, capture_output=True, text=True).stdout
    return int(out)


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
                + MEMORY_PER_WEEK * USD_PER_FIRE["memory"]
                + SWEEP_PER_WEEK * USD_PER_FIRE["sweep"])
        week = {"cautious": 100 * usd_per_point,
                "middle": 100 * USD_PER_POINT_MIDDLE * ratio,
                "favorable": 100 * USD_PER_POINT_FAVORABLE * WEEK_RATIO_FAVORABLE[plan]}
        evals = {"ordinary": on_demand["weekly_points"] * usd_per_point,
                 "new_model": on_demand["new_model"]["raised_points"] * usd_per_point}
        out[plan] = {
            "fleet_worker_fires": fires, "base_usd": base,
            **{f"week_usd_{k}": v for k, v in week.items()},
            **{f"base_share_{k}": base / v for k, v in week.items()},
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


def rows() -> list[str]:
    m = model()
    def row(label, cell):
        return f"| {label} | " + " | ".join(cell(m[p]) for p in PLANS) + " |"
    return [
        row("One week of the plan, in API-equivalent dollars (model)",
            lambda r: f"about {usd(r['week_usd_middle'])} ({usd(r['week_usd_cautious'])} to "
                      f"{usd(r['week_usd_favorable'])})"),
        row("Base routines, a week", lambda r: f"about ${r['base_usd']:.0f}"),
        row("Base routines, share of the week (model)",
            lambda r: f"~{pct(r['base_share_middle'])} ({pct(r['base_share_favorable'])} to "
                      f"{pct(r['base_share_cautious'])})"),
        *(row(label, lambda r, k=key: f"about {usd(r[f'eval_usd_{k}'])}: {r[f'eval_runs_{k}']:.0f} runs")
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
