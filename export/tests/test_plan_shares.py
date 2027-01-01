"""The "which plan" table quotes the model in export/plan_shares.py.

The table's shares went stale once because the model behind them was kept
outside the repo (acsi-kit#43). This fails a change to the eval budget, the
plan sizing, the fleet worker's cadence or the model's inputs until
docs/before-you-start.md follows it.

The rows are found as whole lines of prose (no code shape is read).

Run: python3 -m pytest KIT/export/tests -q
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(KIT / "export"))
import plan_shares  # noqa: E402

DOC = (KIT / "docs" / "before-you-start.md").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("row", plan_shares.rows(), ids=lambda r: r.split("|")[1].strip())
def test_the_table_carries_each_modeled_row(row):
    assert row in DOC, (
        "docs/before-you-start.md does not carry this row of the model "
        f"(python3 export/plan_shares.py --rows):\n{row}")


def test_the_docs_quote_the_measured_fleet_size():
    # Lexical: the number in one sentence of prose, not code shape.
    found = re.findall(r"owner's fleet of (\d+) repos", " ".join(DOC))
    assert found, "docs/before-you-start.md no longer names the owner's fleet size"
    want = plan_shares.FLEET_SIZE["measured_repos"]
    assert {int(n) for n in found} == {want}, (
        f"docs/before-you-start.md says the owner's fleet has {found} repos; "
        f"export/plan_shares.py FLEET_SIZE['measured_repos'] is {want}")


def test_the_base_counts_the_fleet_worker_at_its_cadence(monkeypatch):
    monkeypatch.setattr(plan_shares, "fleet_worker_hours", lambda plan: 168)
    after = plan_shares.model()["pro"]["base_usd"]
    fire = plan_shares.USD_PER_FIRE
    assert after == pytest.approx(
        fire["fleet_worker"]
        + plan_shares.CHANGELOG_PER_WEEK["pro"] * fire["changelog"]
        + 7 * (fire["memory"] + fire["memory_machine"] + fire["promotion"])
        + plan_shares.SWEEP_PER_WEEK * fire["sweep"])


def test_the_docs_quote_what_the_guard_reserves_on_pro():
    # Lexical: one number in one sentence of prose.
    found = re.findall(r"sets aside about (\d+) points", " ".join(DOC))
    want = f"{plan_shares.model()['pro']['loop_reserve_points']:.0f}"
    assert found and set(found) == {want}, (
        f"docs/before-you-start.md quotes {found}; the model says {want}")


@pytest.mark.parametrize("plan, scale", [("pro", 10), ("max5x", 2), ("max20x", 1)])
def test_a_plans_week_is_the_ultra_week_over_skills_evals_allowance_scale(plan, scale):
    # The scale comes from the starter's own harness/budget.py, never from this
    # model: a plan's dollars per point are legacy_usd_per_point / scale.
    assert plan_shares._allowance_scale()[plan_shares.plan_sizing.PLAN_NAMES[plan]] == scale
    result = plan_shares.model()[plan]
    legacy = plan_shares.yaml.safe_load(
        (KIT / "starter/skills-evals/evals/budget.yml").read_text(encoding="utf-8"))["legacy_usd_per_point"]
    assert result["week_usd_cautious"] == pytest.approx(100 * legacy / scale)


@pytest.mark.parametrize("plan", plan_shares.PLANS)
def test_the_week_estimates_run_from_cautious_to_favorable(plan):
    r = plan_shares.model()[plan]
    assert r["week_usd_cautious"] <= r["week_usd_middle"] <= r["week_usd_favorable"]
