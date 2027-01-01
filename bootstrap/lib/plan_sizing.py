#!/usr/bin/env python3
"""plan_sizing.py <starter tree> --plan pro|max5x|ultra|max20x

Sizes a staged skills-evals tree for the adopter's Claude plan, before
copy-starter.sh commits it (acsi-kit#28). The exported budget and roster
policy are the owner's, on Ultra (formerly Max 20x). A smaller plan has a
smaller weekly allowance, so the same dollars are more points of it. The
sizing is now one line: skills-evals (PR #1126) scales every estimate by the
budget's required `claude_plan` (harness/budget.py, `ALLOWANCE_SCALE`: Pro
10, Max 5x 2, Ultra 1, because Anthropic gives Ultra 10 times Pro's weekly
allowance and Max 5x 5 times), so the budget's numbers stay in points of the
adopter's own week and the kit sets no per-plan rate.

Pro is refused for a tree that carries evals/budget.yml: evals need Max 5x or
Ultra (the owner, 2026-12-31; docs/before-you-start.md, "Which plan").

- evals/budget.yml: `claude_plan` is replaced with the adopter's plan (Ultra
  is the plan Anthropic called Max 20x; `max20x` still means it). The
  exported budget always carries it, and a budget whose `claude_plan` is
  missing or not one plain line is refused. On Max 5x
  `stop_when_session_above: 0.90` is added, because skills-evals refuses a
  plan with a 5-hour window that sets none, so a sweep cannot use up a whole
  5-hour window (skills-evals#921). A verified Ultra account has no 5-hour
  window (https://support.claude.com/en/articles/17728952).
- evals/budget.yml: `loop_jobs_estimate` is added, what the loop's own
  scheduled tasks are expected to use in a week of the plan. The allowance
  guard sets that aside before any eval, and only the optional dashboard
  refresh ever measures it, so without the estimate the guard would refuse
  every eval (acsi-kit#246). The first measured figure replaces it for good.

The weekly cap and the 80% account stop are left as exported. A tree
without evals/budget.yml (every starter but skills-evals) is left alone.
The edit is checked by parsing the result with the YAML parser, and a file
that already carries the stop or the estimate is refused rather than edited twice. Prints one
line per file changed. Exits 2 on a bad argument or file.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("ERROR: PyYAML is required: bash bootstrap/preflight.sh shows how to install it for this python3")

SESSION_STOP = {"max5x": 0.90, "ultra": None}
#: The loop's own tasks' use of a week, as a fraction of the plan's allowance:
#: `loop_tasks_points` in export/plan_shares.py, rounded up to a tenth of a
#: point. export/tests/test_plan_shares.py holds the two together.
LOOP_JOBS_ESTIMATE = {"max5x": 0.067, "ultra": 0.034}
#: The name skills-evals' budget gives each CLAUDE_PLAN value.
PLAN_NAMES = {"pro": "pro", "max5x": "max5x", "ultra": "ultra", "max20x": "ultra"}
PLAN_LINE = re.compile(r"^claude_plan:[ \t]*[a-z0-9_]+[ \t]*$", re.MULTILINE)


class SizingError(Exception):
    pass


def size_budget(text: str, plan: str) -> str:
    plan = PLAN_NAMES[plan]
    if plan not in LOOP_JOBS_ESTIMATE:
        raise SizingError("evals need Claude Max 5x or Ultra, and CLAUDE_PLAN is "
                          f"{plan} (docs/before-you-start.md#which-plan)")
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or "claude_plan" not in doc:
        raise SizingError("evals/budget.yml has no claude_plan")
    for key in ("stop_when_session_above", "loop_jobs_estimate"):
        if key in doc:
            raise SizingError(f"evals/budget.yml already sets {key}")
    if len(PLAN_LINE.findall(text)) != 1:
        raise SizingError("evals/budget.yml's claude_plan is not one plain line")
    text = PLAN_LINE.sub(f"claude_plan: {plan}  # set by copy-starter.sh from CLAUDE_PLAN", text)
    stop = SESSION_STOP[plan]
    if stop is not None:
        text = text.rstrip("\n") + (
            "\n\n# Added by copy-starter.sh for CLAUDE_PLAN=" + plan + ": stop starting eval\n"
            "# work once the 5-hour window reads this (docs/how-it-works.md).\n"
            f"stop_when_session_above: {stop}\n")
    estimate = LOOP_JOBS_ESTIMATE[plan]
    text = text.rstrip("\n") + (
        "\n\n# Added by copy-starter.sh for CLAUDE_PLAN=" + plan + ": what the loop's own\n"
        "# scheduled tasks are expected to use in a week, set aside before any eval\n"
        "# until the optional dashboard refresh first measures it.\n"
        f"loop_jobs_estimate: {estimate}\n")
    sized = yaml.safe_load(text)
    if (sized.get("stop_when_session_above") != stop or sized.get("claude_plan") != plan
            or sized.get("loop_jobs_estimate") != estimate):
        raise SizingError("evals/budget.yml did not parse back as sized")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tree", type=Path)
    parser.add_argument("--plan", required=True, choices=sorted(PLAN_NAMES))
    args = parser.parse_args(argv)
    budget = args.tree / "evals" / "budget.yml"
    if not budget.is_file():
        return 0
    try:
        before = budget.read_text(encoding="utf-8")
        budget.write_text(size_budget(before, args.plan), encoding="utf-8")
        print(f"sized: evals/budget.yml for CLAUDE_PLAN={args.plan}")
    except (SizingError, yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
        print(f"plan_sizing: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
