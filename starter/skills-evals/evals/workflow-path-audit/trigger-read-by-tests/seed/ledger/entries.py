"""Ledger entries."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def required_fields() -> list[str]:
    return json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))["required"]


def is_valid(entry: dict) -> bool:
    return all(field in entry for field in required_fields())


def total(entries: list[dict]) -> int:
    return sum(entry["amount"] for entry in entries)
