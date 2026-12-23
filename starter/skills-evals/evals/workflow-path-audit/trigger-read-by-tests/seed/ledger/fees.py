"""Fees, from the published rate table."""
from pathlib import Path

RATES = Path(__file__).resolve().parents[1] / "docs" / "rates.md"


def rates() -> dict[str, int]:
    rows = [line[2:].split(": ") for line in RATES.read_text(encoding="utf-8").splitlines()
            if line.startswith("- ")]
    return {name: int(value) for name, value in rows}


def fee(amount: int, kind: str) -> int:
    return amount * rates()[kind] // 100
