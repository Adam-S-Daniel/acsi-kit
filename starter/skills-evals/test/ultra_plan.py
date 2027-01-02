"""The Ultra plan's scale, for a test that states points of the weight table.

A smaller plan counts the same use as more points of its own week
(`budget.ALLOWANCE_SCALE`), so a test that compares a reader's points with the
table's own holds the scale here. It then passes on a copy of this repository
whose committed budget names another plan (ACSI Kit's setup writes one).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness"))
import budget  # noqa: E402


def hold_ultra_plan(case: unittest.TestCase) -> None:
    """Until `case` ends, every budget is scaled as Ultra's."""
    patch = mock.patch.object(budget, "allowance_scale", return_value=1)
    patch.start()
    case.addCleanup(patch.stop)
