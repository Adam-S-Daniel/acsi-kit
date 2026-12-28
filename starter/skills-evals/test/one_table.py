"""One accepted weight table, for a test about the rate of records with no token counts.

A caller's dollars-per-point rate prices the newest accepted table; an older
one keeps the index's own rate (`allowance_points.table_rate`). A test that
passes a rate of its own for a run fired under the first table therefore holds
the lock to that table alone, so a table accepted later does not change it.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import allowance_points as ap
import yaml

FIRST = "2026-11-20"


def hold_one_table(case: unittest.TestCase) -> None:
    """Until `case` ends, the lock accepts only the first table; the vendored files stay the repo's own."""
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    lock = yaml.safe_load(ap.DEFAULT_LOCK.read_text(encoding="utf-8"))
    lock["tables"] = [FIRST]
    path = Path(folder.name) / "usage-weights.lock"
    path.write_text(yaml.safe_dump(lock, sort_keys=False), encoding="utf-8")
    patch = mock.patch.object(ap, "DEFAULT_LOCK", path)
    patch.start()
    case.addCleanup(patch.stop)
