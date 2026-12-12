import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jobs  # noqa: E402


def test_an_unknown_job_signals_nothing():
    assert jobs.Jobs().stop("nightly") is False
