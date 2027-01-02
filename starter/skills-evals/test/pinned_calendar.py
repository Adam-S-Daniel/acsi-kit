"""The account week the suite runs on, whatever `evals/account-week.yml` says.

An adopter writes their own reset day and time into that file, and the tests'
times and expected weeks are worked out from one calendar. So the suite reads
the fixture `fixtures/account-week.yml`. `conftest.py` (a pytest run) and
`run_tests.py` (a serial run) import this module before any test module.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))
import account_week  # noqa: E402

FIXTURE = HERE / "fixtures" / "account-week.yml"
account_week.CALENDAR = account_week.load(FIXTURE)
