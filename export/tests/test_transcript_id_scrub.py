"""The common scrub rule that removes local transcript id lines."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import yaml

EXPORT_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("kit_export", EXPORT_DIR / "export.py")
export = sys.modules.get("kit_export") or importlib.util.module_from_spec(_spec)
if "kit_export" not in sys.modules:
    sys.modules["kit_export"] = export
    _spec.loader.exec_module(export)

COMMON = yaml.safe_load((EXPORT_DIR / "manifests" / "_common.yml").read_text(encoding="utf-8"))
LT = "local " + "transcript"  # split so the leak scan does not read this file as a hit
SAMPLE = (
    "causes:\n"
    "  - id: one\n"
    "    evidence:\n"
    f"      - {LT} 123e4567-e89b-12d3-a456-426614174000\n"
    "      - the run log\n"
    "    note: kept\n"
    "  - id: two\n"
    f"    evidence: {LT} 123E4567-E89B-12D3-A456-426614174001 turn 4\n"
)


def _scrub(text):
    rules = [r for r in COMMON["substitutions"] if r["name"].startswith("C7 local transcript")]
    assert len(rules) == 1
    return export.Substituter(export.compile_rules(rules)).sub(text, "starter/skills-evals/evals/agent-made-causes.yml")


def test_local_transcript_id_lines_are_removed_and_the_rest_kept():
    out = _scrub(SAMPLE)
    assert LT not in out and "123e4567" not in out.lower()
    assert "      - the run log\n" in out and "    note: kept\n" in out and "  - id: two\n" in out


def test_the_leak_scan_flags_a_local_transcript_id():
    rx = [re.compile(e["regex"]) for e in COMMON["leak_scan"] if e["name"] == "local transcript id"]
    assert len(rx) == 1 and rx[0].search(SAMPLE)
    assert not rx[0].search(_scrub(SAMPLE))
    assert not rx[0].search("cloud sessions are not in " + LT + "s")
