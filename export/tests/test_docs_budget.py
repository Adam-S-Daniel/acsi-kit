"""The kit's hand-written docs quote the eval budget the starter ships.

docs/before-you-start.md and docs/evals-and-loop.md are not generated, but
they quote numbers from starter/skills-evals/evals/budget.yml and
on-demand.yml, which the daily re-sync moves with the source. They went stale
once (30% and 0.035 quoted while 25% and 0.0105 shipped, acsi-kit#28); this
fails the re-sync pull request that changes a limit until the docs follow it.

The quotes are found as lexical tokens in prose (no code shape is read).

Run: python3 -m pytest KIT/export/tests -q
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

KIT = Path(__file__).resolve().parent.parent.parent
BUDGET = yaml.safe_load((KIT / "starter/skills-evals/evals/budget.yml").read_text(encoding="utf-8"))
ON_DEMAND = yaml.safe_load((KIT / "starter/skills-evals/evals/on-demand.yml").read_text(encoding="utf-8"))
RAISED = ON_DEMAND["new_model"]["raised_points"]
DOCS = {name: (KIT / "docs" / name).read_text(encoding="utf-8")
        for name in ("before-you-start.md", "evals-and-loop.md")}
TEXT = "\n".join(DOCS.values())


def pct(fraction: float) -> str:
    return f"{fraction * 100:g}"


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# (what, pattern with one group, the value it must quote, how many at least)
QUOTES = [
    ("weekly cap as a share", r"(\d+)% (?:of the weekly allowance|cap\b)", pct(BUDGET["weekly_cap"]), 2),
    ("weekly cap in the plan table", r"loop's (\d+)% cap", pct(BUDGET["weekly_cap"]), 1),
    ("weekly eval points", r"[Ee]vals may use (\d+) points", f"{ON_DEMAND['weekly_points']:g}", 1),
    ("weekly eval share", r"stop at (\d+)% of your plan's week", f"{ON_DEMAND['weekly_points']:g}", 1),
    ("new model's points", r"and (\d+) in a new model's one week", f"{RAISED:g}", 1),
    ("new model's share", r"or (\d+)% in a new model's one week", f"{RAISED:g}", 1),
    ("eval points in the plan table", r"two eval limits \((\d+) and", f"{ON_DEMAND['weekly_points']:g}", 1),
    ("a request's life", r"`request_days` \((\d+)\)", str(ON_DEMAND["request_days"]), 1),
    ("account stop", r"meter reads (\d+)%", pct(BUDGET["stop_when_account_above"]), 2),
    ("account stop in the plan table", r"(\d+)% account stop", pct(BUDGET["stop_when_account_above"]), 1),
    ("per-run reservation", r"reserves ([0-9.]+) for one eval fire",
     f"{BUDGET['per_run_cap'] + BUDGET['per_run_overrun']:g}", 1),
    ("per-run cap", r"one run at ([0-9.]+) plus", f"{BUDGET['per_run_cap']:g}", 1),
    ("per-run overrun", r"plus a ([0-9.]+) overrun", f"{BUDGET['per_run_overrun']:g}", 1),
    ("exported legacy_usd_per_point", r"`legacy_usd_per_point` of \$([0-9.]+)",
     f"{BUDGET['legacy_usd_per_point']:g}", 1),
]


@pytest.mark.parametrize("what, pattern, want, least", QUOTES, ids=[q[0] for q in QUOTES])
def test_every_quote_matches_the_shipped_budget(what, pattern, want, least):
    found = re.findall(pattern, flat(TEXT))
    assert len(found) >= least, f"{what}: expected at least {least} quote(s) in docs/, found {len(found)}"
    wrong = sorted({f for f in found if abs(float(f) - float(want)) > 1e-12})
    assert not wrong, (f"{what}: docs/ quotes {wrong}, but starter/skills-evals/evals/ "
                       f"ships {want}; update docs/before-you-start.md and docs/evals-and-loop.md")
