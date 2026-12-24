"""Every function a shipped workflow or action calls in an expression exists.

GitHub refuses the whole file when a `${{ }}` expression or an `if:` calls a
function it does not have (`split`, say), so the workflow never runs. The YAML
is parsed, so a comment that quotes an expression is not read as one.

Run: python3 -m pytest export/tests/test_workflow_expressions.py -q
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parents[2]
# https://docs.github.com/en/actions/reference/workflows-and-actions/expressions
# Function names are not case-sensitive.
KNOWN = {
    "contains", "startswith", "endswith", "format", "join", "tojson", "fromjson", "hashfiles", "case",
    "success", "always", "cancelled", "failure",
}
# An escaped quote ('') reads as the end of one string and the start of the next.
STRING = re.compile(r"'[^']*'")
EXPRESSION = re.compile(r"\$\{\{((?:'[^']*'|[^'])*?)\}\}")
CALL = re.compile(r"(?<![\w.-])([A-Za-z_][\w-]*)\s*\(")


def unknown_calls(node, key: str = "") -> set[str]:
    """The unknown functions called in the expressions of a parsed YAML value."""
    if isinstance(node, dict):
        return set().union(*(unknown_calls(v, str(k)) for k, v in node.items()))
    if isinstance(node, list):
        return set().union(*(unknown_calls(v) for v in node))
    if not isinstance(node, str):
        return set()
    expressions = EXPRESSION.findall(node)
    if key == "if" and not expressions:   # an `if:` is an expression without the braces
        expressions = [node]
    return {name for e in expressions for name in CALL.findall(STRING.sub("''", e)) if name.lower() not in KNOWN}


def shipped() -> dict[str, dict]:
    """Every workflow and composite action in the starters, templates included."""
    out = {}
    for pattern in ("*.yml", "*.yaml"):
        for path in sorted((KIT / "starter").rglob(pattern)):
            rel = path.relative_to(KIT)
            if "node_modules" in rel.parts or not {".github", "templates"} & set(rel.parts):
                continue
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and ("jobs" in doc or "runs" in doc):
                out[rel.as_posix()] = doc
    return out


def test_an_unknown_function_is_found():
    assert unknown_calls({"repositories": "${{ vars.R && split(vars.R, '/')[1] }}"}) == {"split"}
    assert unknown_calls({"if": "always() && trim(github.ref) != ''"}) == {"trim"}
    assert unknown_calls({"a": ["${{ format('split({0}) }}', toJSON(github.event)) }}"], "run": "split(x)"}) == set()


def test_shipped_workflows_call_only_functions_github_has():
    docs = shipped()
    assert len(docs) >= 50, len(docs)
    bad = {rel: sorted(names) for rel, doc in docs.items() if (names := unknown_calls(doc))}
    assert not bad, f"unknown functions in expressions: {bad}"
