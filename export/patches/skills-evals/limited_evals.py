"""Evals only when needed: take out the parts that stay switched off.

skills-evals' ADR 0020 (2026-12-29) runs evals on request and in one capped
batch after a new Opus or Sonnet. `evals/on-demand.yml` keeps the older,
continuous way behind a switch. The owner asked for the kit to leave out what
is switched off, so the manifest excludes three parts (their scripts, settings
and tests) and this patch takes out what named them:

- the diagnose issues (a daily job, scripts/diagnose_triggers.py);
- the catch-up forecast (scripts/forecast_catch_up.py);
- the weekly eval scope review (docs/routines/eval-scope-review.md).

It also fits the on-demand settings to an adopter: the header speaks to the
adopter, the setup fixture is one the kit ships, and the models in the
roster's first version are not new, so a first install starts no batch.

Every old text must occur exactly once and every named function must exist, so
a source change that moves one stops the export. Runs on the substituted tree,
after machinery_tests.py has taken out the tests of these parts.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

SETUP_FIXTURE = "evals/vendor-release-impact-issues/closed-duplicate"

ON_DEMAND_HEAD = """\
# EVALS ONLY WHEN NEEDED (docs/decisions/0020). This file is the one switch and
# the one home of the limits. scripts/on_demand.py reads it strictly: a missing
# or malformed file is an error, never a default.
#
# mode: on-demand   Nothing starts an eval by itself. An eval runs for a
#                   subject in evals/requests.yml, or in the one capped batch
#                   after a new Opus or Sonnet.
#       continuous  The two-week batch, the routine re-checks, automatic
#                   improvement runs, the eval scope pass and requests for
#                   harder sample tasks run too. This costs far more: evals
#                   may then use the whole `weekly_cap` in evals/budget.yml.
#
# Evals inside `weekly_points` (`new_model.raised_points` in a new model's one
# week) run without asking you first. `weekly_cap` is above both limits and
# never rises for either.
mode: on-demand
"""

# path -> functions to remove, by name
FUNCTIONS = {
    "scripts/loop_status.py": ["fetch_gates", "loop_jobs_input", "run_forecast"],
    "test/issues/test_issue_account_week.py": ["old_with_resets", "old_non_eval_week_curves", "old_eval_pace"],
}

# path -> [(old, new)]
TEXT = {
    "evals/on-demand.yml": [
        ("  # A model seated before this is not new.\n",
         "  # A model seated before this is not new, and neither is one in the first\n"
         "  # version of evals/roster.yml: setting up evals starts no batch.\n"),
        ("setup_fixture: evals/writing-adrs/bootstrap", f"setup_fixture: {SETUP_FIXTURE}"),
    ],
    "scripts/on_demand.py": [
        ("policy's `seated_from`, each with the one account week its raised limit applies\nto; ",
         "policy's `seated_from` and not in the roster's first version (what the kit\n"
         "shipped is not new), each with the one account week its raised limit applies\nto; "),
        ("""    found = []
    for model in seated:
""", """    found = []
    for model in seated - set(versions[0][1]):
"""),
    ],
    "test/issues/test_issue_on_demand.py": [
        # The kit's weekly_cap is 30 points (standing_budget.py), not the source's 25.
        ('lambda d: d["new_model"].update(raised_points=26)', 'lambda d: d["new_model"].update(raised_points=31)'),
        ("    def test_only_an_opus_or_sonnet_seated_since_the_start_is_new(self):\n",
         """    def test_the_rosters_first_version_is_not_new(self):
        self.edit(lambda d: d["new_model"].update(seated_from="2026-01-01T00:00:00Z"))
        self.policy = on_demand.load_policy(self.root)
        self.assertEqual(self.models(), [])
        seated = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.roster(NEW, OLD, when=seated)
        self.assertEqual([m.model for m in self.models()], [NEW])

    def test_only_an_opus_or_sonnet_seated_since_the_start_is_new(self):
"""),
    ],
    # ---- the diagnose issues
    "scripts/trace_triggers.py": [
        ("from pathlib import Path\n\nimport yaml\n", "from pathlib import Path\nfrom zoneinfo import ZoneInfo\n\nimport yaml\n"),
        ("import diagnose_triggers  # noqa: E402\n", ""),
        ("""AUTHORED_LABEL = diagnose_triggers.AUTHORED_LABEL
HOLD_LABEL = diagnose_triggers.HOLD_LABEL
LABELS = diagnose_triggers.LABELS
EASTERN = diagnose_triggers.EASTERN
""", """AUTHORED_LABEL = "agent-authored"
HOLD_LABEL = "on-hold"
LABELS = {**work_item_issues.LABELS,
          AUTHORED_LABEL: ("ededed", "Opened by an agent on the owner's behalf")}
ZONE = ZoneInfo("UTC")
"""),
        ("now.astimezone(EASTERN).date()", "now.astimezone(ZONE).date()"),
        ("tzinfo=EASTERN)\n    start = diagnose_triggers.week_start(now)\n", "tzinfo=ZONE)\n    start = week_start(now)\n"),
        ("\n\nclass TraceError(", '''

def week_start(now: dt.datetime) -> dt.datetime:
    """Monday 00:00 UTC of `now`'s week, as an aware datetime."""
    local = now.astimezone(ZONE)
    monday = (local - dt.timedelta(days=local.weekday())).date()
    return dt.datetime(monday.year, monday.month, monday.day, tzinfo=ZONE)


class TraceError('''),
    ],
    ".github/workflows/explorer-data.yml": [
        ("`cross-checks`, `diagnose-triggers` and `trace-triggers`", "`cross-checks` and `trace-triggers`"),
    ],
    "test/issues/test_issue_555_fires_without_results.py": [
        ('''                                   # diagnose-triggers (2026-12-15, #1296) files diagnose issues.
                                   "File, keep or close the diagnose issues",
''', ""),
    ],
    "test/issues/test_issue_72_explorer_data.py": [
        ('''"diagnose-triggers", "publish",''', '''"publish",'''),
        ('''"cross-checks", "diagnose-triggers",
                     "trace-triggers"''', '''"cross-checks", "trace-triggers"'''),
    ],
    "test/issues/test_issue_fixture_queue.py": [
        ('''"cross-checks", "diagnose-triggers",
                          "trace-triggers"''', '''"cross-checks", "trace-triggers"'''),
    ],
    # ---- the catch-up forecast
    "scripts/loop_status.py": [
        ("import contextlib\n", ""),
        ("for every window `run_forecast` computed (a", "for every window the document holds (a"),
        ("needs PyYAML, as collect's forecast does", "needs PyYAML"),
        ("""    forecast_path, forecast_error = work / "forecast.json", None
    if not forecast_off() \\
            and stale(forecast_path, timedelta(minutes=args.forecast_every_minutes), now):
        try:
            run_forecast(work, tree, args.meter_history, now)
        except (RuntimeError, OSError, ValueError, KeyError, ImportError) as exc:
            # Keep the previous forecast; say it is not fresh.
            forecast_error = f"forecast not refreshed: {exc}"
""", ""),
        ("status_from_tree(tree, limits, now, args, forecast_path, forecast_error)",
         "status_from_tree(tree, limits, now, args, None, NO_FORECAST)"),
        ("""    p.add_argument("--meter-history", type=Path, default=None,
                   help="collect: the meter history CSV forecast_catch_up.py measures non-eval use from")
""", ""),
        ("""    p.add_argument("--forecast-every-minutes", type=float, default=15)
""", ""),
        ('help="status: forecast_catch_up.py output to show"', 'help="status: a forecast document to show"'),
        ("from forecast_catch_up.py's\n", "from a forecast document's\n"),
        (" [--meter-history <csv>]\n", "\n"),
        ("`gh` logged in for the gates artifact and, when GH_TOKEN is unset, the token\nthe guard counts fires with.",
         "`gh` logged in for the token the guard counts fires with when GH_TOKEN is\nunset."),
    ],
    "test/issues/test_issue_loop_status.py": [
        ("allowance_guard.py or forecast_catch_up.py; these tests", "allowance_guard.py or a forecast document; these tests"),
        ('''"""The page can switch between basis windows (evals/forecast.yml), so
    `collect` precomputes each one (the owner, 2026-11-26)."""''',
         '''"""The page can switch between a forecast's basis windows."""'''),
    ],
    "test/issues/test_issue_on_demand_switches.py": [
        ("""  * loop_status computes and shows no forecast;
  * the eval scope review routine stops first.
""", """  * loop_status shows no forecast.
"""),
        ("import os\n", ""),
        # The kit's harness/registries.yml has no example site.
        ("https://github.com/example-adopter/example-site-platform", "https://github.com/example-adopter/acsi-agentskills"),
        ("""{"example-site-platform": self.checkout},
                {"example-site-platform": "skills/*/SKILL.md"}""",
         """{"acsi-agentskills": self.checkout},
                {"acsi-agentskills": "skills/*/SKILL.md"}"""),
    ],
    "test/issues/test_issue_account_week.py": [
        ("import forecast_catch_up as fc  # noqa: E402\n", ""),
        ("           # forecast_catch_up.py\n", "\n"),
        ("import math\n", ""),
        ("from pathlib import Path\nfrom unittest import mock\n", "from pathlib import Path\n"),
    ],
    "test/issues/test_issue_eval_routine_cost.py": [("import forecast_catch_up as fc  # noqa: E402\n", "")],
    "test/issues/test_issue_half_rate_period.py": [("import forecast_catch_up as forecast  # noqa: E402\n", "")],
    "test/issues/test_issue_partial_reset.py": [
        ("import account_checks  # noqa: E402\n", ""),
        ("import forecast_catch_up as forecast  # noqa: E402\n", ""),
    ],
    "test/issues/test_issue_pricing_modes.py": [("import forecast_catch_up as forecast  # noqa: E402\n", "")],
    "evals/trace-parts.yml": [
        ('        - "scripts/forecast_catch_up.py"\n', ""),
        ('        - "evals/forecast.yml"\n', ""),
    ],
    "evals/target-sources.yml": [
        ("publishes the count as arrivals/targets.json on persistent/eval-results,\n"
         "# and scripts/forecast_catch_up.py takes its arrival rates from that file.\n",
         "publishes the count as arrivals/targets.json on persistent/eval-results.\n"),
    ],
    "scripts/target_arrivals.py": [
        ("arrival rate the catch-up forecast uses must come from data, never a hand\ncount.",
         "arrival rate must come from data, never a hand count."),
        ("persistent/eval-results,\nand scripts/forecast_catch_up.py `--arrivals` reads it.", "persistent/eval-results."),
    ],
    ".github/workflows/target-arrivals.yml": [
        ("persistent/eval-results for scripts/forecast_catch_up.py `--arrivals`.", "persistent/eval-results."),
    ],
    "harness/account_week.py": [
        ("They had been four copies of the same facts: scripts/allowance_guard.py,\nscripts/forecast_catch_up.py, dashboard/build.py",
         "They had been copies of the same facts: scripts/allowance_guard.py,\ndashboard/build.py"),
        ("impact.js, which honored the pressed reset in two of the four.", "impact.js, which did not all honor the pressed reset."),
        (" The forecast's own rule for a fall\n(scripts/forecast_catch_up.py `with_resets`) does not change.\n", "\n"),
        ("(the forecast and the guard count the pressed reset;", "(the guard counts the pressed reset;"),
    ],
    "scripts/account_checks.py": [
        ("from a zero reading at the reset (the way\nscripts/forecast_catch_up.py `with_resets` does).", "from a zero reading at the reset."),
    ],
    "harness/gates.py": [
        ("Nov 15 kept cells (docs/forecasts/\ncatch-up-2026-11-15.md, \"Re-run, 12:15 PM ET\"):", "Nov 15 kept cells:"),
        ("more\npairs (docs/forecasts/catch-up-2026-11-15.md): cells", "more\npairs: cells"),
        (" Reporting only (scripts/forecast_catch_up.py).", " Reporting only."),
    ],
    "dashboard/build.py": [
        ("charges it once per run priced from its own calls,\n    and scripts/forecast_catch_up.py takes `usd_per_fire` as its `fire_overhead_usd`. None (the\n"
         "    block is left out, and both say they fall back)",
         "charges it once per run priced from its own calls.\n    None (the block is left out, and the guard says it falls back)"),
    ],
    "dashboard/README.md": [
        ("priced from its own calls, and the forecast takes\n`usd_per_fire` as `fire_overhead_usd`; it is left out when no such fire is in the window, and\n"
         "both then fall back to their configured figures (`per_run_overrun`, the forecast's default) and\nsay so.",
         "priced from its own calls; it is left out when\nno such fire is in the window, and the guard then falls back to `per_run_overrun` and says so."),
    ],
    # ---- the pages
    "README.md": [
        ("""  forecast_catch_up.py     # (continuous mode) eval catch-up time and weekly keep-up cost, from the planner's own per-cell projection;
                           # measured rates averaged over the basis window in evals/forecast.yml,
                           # its old edge faded (ADR 0018)
""", ""),
        ("""  diagnose_triggers.py     # daily, in continuous mode: files a capped "Diagnose <subject>: <trigger>" issue for a parked, cannot-discriminate or unused subject (evals/diagnose.yml)
""", ""),
        ("  forecasts/               # dated catch-up forecasts: measured assumptions and the report each run produced\n", ""),
        ("read by the guard, the forecast, the dashboard", "read by the guard, the dashboard"),
    ],
    "docs/decisions/0020-evals-run-only-when-needed.md": [
        ("""- **Deleting the code.** Each part reads the switch, so `mode: continuous`
  brings all of it back. Deleting can come later.
""", """- **Deleting the code.** Each part reads the switch, so `mode: continuous`
  brings it back. This repository starts without three parts that only the
  continuous mode used: the catch-up forecast (ADR 0018), the diagnose issues
  and the weekly eval scope review.
"""),
    ],
    "docs/decisions/0018-fade-the-forecast-basis-windows-old-edge.md": [
        ("\n## Context\n", "\nThis repository starts without the forecast (ADR 0020), so the files named\nbelow are not here. The record is kept for its reasoning.\n\n## Context\n"),
    ],
}


def _cut(text: str, start: str, end: str, new: str, where: str) -> str:
    """Replace from `start` up to (not including) `end`, each found once after the other."""
    if text.count(start) != 1:
        raise SystemExit(f"limited_evals: {where}: expected one {start[:70]!r}, found {text.count(start)}")
    at = text.index(start)
    stop = text.find(end, at + len(start))
    if stop < 0:
        raise SystemExit(f"limited_evals: {where}: no {end[:70]!r} after {start[:70]!r}")
    return text[:at] + new + text[stop:]


# path -> [(start, end, new)]: everything from start up to end
SPANS = {
    ".github/workflows/explorer-data.yml": [("  # Diagnose triggers (", "  # Trace triggers (", "")],
    "scripts/loop_status.py": [
        ("  * forecast: `forecast_catch_up.py`'s", "\nUsage:\n",
         "  * forecast: null, with `NO_FORECAST` as `forecast_error`: this repository\n"
         "    has no catch-up forecast (docs/decisions/0020). `status --forecast` still\n"
         "    shows a document it is given, in continuous mode.\n"),
    ],
    "docs/workflows.md": [
        (" Its `diagnose-triggers` job (", " Its `trace-triggers` job (", ""),
        ("; `scripts/forecast_catch_up.py --arrivals` reads it", " |", ""),
    ],
    "docs/how-it-works.md": [
        (" The\ncatch-up forecast ([`scripts/forecast_catch_up.py`]", "\n\n### The weekly allowance guard", ""),
        ("In continuous mode, the half of the scope call that needs judgment", "\n## 4. ", ""),
    ],
}


def _drop_functions(text: str, names: list, where: str) -> str:
    found = {n.name: n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef)}
    missing = [n for n in names if n not in found]
    if missing:
        raise SystemExit(f"limited_evals: {where} has no function {', '.join(missing)}")
    lines = text.splitlines(keepends=True)
    for node in sorted((found[n] for n in names), key=lambda n: -n.lineno):
        end = node.end_lineno
        while end < len(lines) and not lines[end].strip():
            end += 1
        del lines[node.lineno - 1:end]
    return "".join(lines)


def apply(root: Path, ctx) -> None:
    for rel in sorted({*FUNCTIONS, *TEXT, *SPANS}):
        path = root / rel
        text = path.read_text(encoding="utf-8")
        if rel in FUNCTIONS:
            text = _drop_functions(text, FUNCTIONS[rel], rel)
        for start, end, new in SPANS.get(rel, []):
            text = _cut(text, start, end, new, rel)
        for old, new in TEXT.get(rel, []):
            if text.count(old) != 1:
                raise SystemExit(f"limited_evals: {rel}: expected one {old[:70]!r}, found {text.count(old)}")
            text = text.replace(old, new)
        if rel == "evals/on-demand.yml":
            text, n = re.subn(r"\A# EVALS ONLY WHEN NEEDED.*?^mode: on-demand\n", lambda _: ON_DEMAND_HEAD, text, flags=re.S | re.M)
            if n != 1:
                raise SystemExit(f"limited_evals: {rel}: its header moved")
        path.write_text(text, encoding="utf-8")
