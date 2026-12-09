"""Run the language-neutral test vectors against this package.

A vector file is `{"schema": 1, "conventions": ..., "cases": [...]}`. Each case is
`{"id", "fn", "input", "expect"}`: `fn` names a function of this package, `input`
holds its arguments by name (tables and price tables by packaged id), and
`expect` is the JSON of its result. A call that must be refused expects
`{"error": "ValueError"}`. Numbers match to a relative 1e-9. Other
implementations read the same files and run the cases that apply to them.
"""
from __future__ import annotations

import dataclasses
import json
import math
import os
from importlib import resources

from .estimate import api_usd, estimate
from .index import table_for
from .meter import delta_bounds, reading_bounds
from .records import resolve_model, tokens_from_usage
from .table import load_prices, load_table

SCHEMA = 1
REL_TOL = 1e-9
ABS_TOL = 1e-12


def _estimate(i):
    return estimate(i["records"], load_table(i["table"]), i.get("meter", "all_models"),
                    i.get("on_unknown", "error"))


def _api_usd(i):
    return api_usd(i["records"], load_prices(i["prices"]), i.get("on_unknown", "error"))


FUNCTIONS = {
    "tokens_from_usage": lambda i: tokens_from_usage(i["usage"]),
    "resolve_model": lambda i: resolve_model(i["model"], i["models"]),
    "estimate": _estimate,
    "reading_bounds": lambda i: reading_bounds(i["percent"], i["reader"]),
    "delta_bounds": lambda i: delta_bounds(i["before"], i["after"], i["reader"]),
    "api_usd": _api_usd,
    "table_for": lambda i: table_for(i["instant"], i["index"]),
}


def packaged_vectors() -> list[str]:
    """Ids of the vector files shipped in the package."""
    d = resources.files("usage_weights").joinpath("data", "vectors")
    return sorted(p.name[: -len(".json")] for p in d.iterdir() if p.name.endswith(".json"))


def load_vectors(name_or_path="v1") -> dict:
    """Load a vector file by packaged id or by file path, and check its shape."""
    if isinstance(name_or_path, os.PathLike) or os.path.isfile(str(name_or_path)):
        text = open(name_or_path, encoding="utf-8").read()
    else:
        ref = resources.files("usage_weights").joinpath("data", "vectors", f"{name_or_path}.json")
        if "/" in str(name_or_path) or not ref.is_file():
            raise ValueError(f"unknown vector file {name_or_path!r}; packaged: {', '.join(packaged_vectors())}")
        text = ref.read_text(encoding="utf-8")
    doc = json.loads(text)
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("cases"), list):
        raise ValueError(f"vector file {name_or_path!r} is not schema {SCHEMA}")
    seen = set()
    for case in doc["cases"]:
        if not isinstance(case, dict) or set(case) != {"id", "fn", "input", "expect"}:
            raise ValueError(f"vector case needs exactly id, fn, input, expect: {case!r}")
        cid = case["id"]
        if cid in seen:
            raise ValueError(f"duplicate vector id {cid!r}")
        seen.add(cid)
        if case["fn"] not in FUNCTIONS:
            raise ValueError(f"vector {cid}: unknown fn {case['fn']!r}")
        if not cid.startswith(case["fn"] + "."):
            raise ValueError(f"vector id {cid!r} must start with {case['fn'] + '.'!r}")
    return doc


def _jsonable(x):
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return {f.name: _jsonable(getattr(x, f.name)) for f in dataclasses.fields(x)}
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    return x


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def run_case(case: dict) -> str | None:
    """None when the package gives what the case expects, else why not."""
    expect = case["expect"]
    try:
        got = _jsonable(FUNCTIONS[case["fn"]](case["input"]))
    except Exception as e:  # any failure is compared with the expected error
        name = type(e).__name__
        if not (isinstance(expect, dict) and "error" in expect):
            return f"raised {name}: {e}"
        return None if expect["error"] == name else f"raised {name}, expected {expect['error']}"
    if isinstance(expect, dict) and "error" in expect:
        return f"expected {expect['error']}, got {json.dumps(got)}"
    if _same(got, expect):
        return None
    return f"expected {json.dumps(expect)}, got {json.dumps(got)}"


def run_vectors(name_or_path="v1") -> tuple[int, list[tuple[str, str]]]:
    """(case count, [(id, why)] for each failing case)."""
    doc = load_vectors(name_or_path)
    failures = []
    for case in doc["cases"]:
        why = run_case(case)
        if why is not None:
            failures.append((case["id"], why))
    return len(doc["cases"]), failures
