"""The model the committed roster (evals/roster.yml) seats in each tier.

For a test that runs code against the real roster file. A roster pull request
can change only that file and merges by itself, so a test that writes the
current default's id beside it blocks every vendor default change. A test with
its own roster fixture keeps its literal ids.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROSTER = Path(__file__).resolve().parents[1] / "evals" / "roster.yml"


def seated(tier: str) -> str:
    """The one arm of `tier` ("sonnet", "opus") in the committed roster."""
    arms = yaml.safe_load(ROSTER.read_text(encoding="utf-8"))["arms"]
    found = [arm["id"] for arm in arms if arm["id"].startswith(f"claude-{tier}-")]
    if len(found) != 1:
        raise AssertionError(f"evals/roster.yml seats {len(found)} {tier} arms, not one")
    return found[0]
