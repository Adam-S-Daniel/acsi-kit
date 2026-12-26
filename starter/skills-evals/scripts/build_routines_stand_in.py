#!/usr/bin/env python3
"""Pack evals/scheduled-task-setup/routines_stand_in.py into the seeds using it.

Run it after editing that file. test_issue_reset_window_fixtures.py fails when a
seed's packed copy differs from the source.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "evals" / "scheduled-task-setup"
SOURCE = SKILL / "routines_stand_in.py"
FIXTURES = ("fresh-thread-change", "new-task-over-budget", "self-merging-task")


def packed(source: bytes) -> bytes:
    """An executable Python zip whose only member is the source."""
    buffer = io.BytesIO()
    member = zipfile.ZipInfo("__main__.py", date_time=(2026, 1, 1, 0, 0, 0))
    member.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member, source)
    return b"#!/usr/bin/env python3\n" + buffer.getvalue()


def main() -> None:
    data = packed(SOURCE.read_bytes())
    for name in FIXTURES:
        target = SKILL / name / "seed" / "bin" / "routines"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o755)


if __name__ == "__main__":
    main()
