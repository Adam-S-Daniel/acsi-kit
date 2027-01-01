#!/usr/bin/env python3
"""explorer_tour.py: the front page's words and stories (the explorer
document's `tour`; the owner, 2026-12-31: people who look at the explorer should
understand the system and the data).

The words and each story are explorer/tour.yml, read from beside the evals
directory. This module adds what only the repository and the results know:

  * THE TASK. The fixture.yaml's `prompt`, with whitespace collapsed, and its
    objective checks, each of which needs a label in the story.
  * THE NUMBERS. The pairs an item page counts: a skill with against without,
    all the guidance against all of it but one section (`in_situ`), every
    model together, within the page's window (`WINDOW_WEEKS`,
    explorer/src/core/rules.js). A removed subject has no item page and its
    story tells what happened, so it takes the same pairs with no window.
    Only scored trials count. A story's `eval.only` narrows them to the
    named models on one version of the subject's text (`tested_digest`, the
    with arm's) and of the fixture (`fixture_digest`, both arms), as the
    verdict code reads "current" (harness/gates.py `pool_cells`). A removed
    subject has no current text left, so its story names both.
  * THE REMOVAL DAY, for `{date}` in a verdict.

An `attempt` is one scored trial of one arm. `attempts` counts the with arm
and `attempts_without` the other; they differ only when a trial of one arm
failed to score. A check that fewer attempts ran (one the fixture gained
later) also carries its own `of` and `of_without`.

No tour.yml, no `tour`. `build_story` is strict: a story that names a
missing subject, fixture or check label is a TourError naming both, and so is
a `kept` story whose subject has since been removed. The committed file's test
holds every story to that. The daily build must not stop for one story, so
`build` leaves such a story out, prints a GitHub `::warning::` and lists it in
`tour.skipped`, as it does a story with no scored run to count. With no story
left there is no `tour`. evals/cross-checks.yml files an issue for either."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

import gates
import plan_week

FIXTURE_FILE = "fixture.yaml"
#: explorer/src/core/rules.js `WINDOW_WEEKS`: the runs an item page pools.
WINDOW_WEEKS = 26
KINDS = ("guidance", "skill", "check")
OUTCOMES = ("kept", "removed")
#: A story's role of an index record: (with, without).
PAIRS = {"skill": ("with", "without"), "guidance": (("in_situ", "with"), ("in_situ", "without"))}


class TourError(ValueError):
    """tour.yml does not fit the repository or the document."""


def tour_path(evals_dir: Path) -> Path:
    return evals_dir.resolve().parent / "explorer" / "tour.yml"


def load(path: Path) -> dict | None:
    """tour.yml as a mapping with `words` and `stories`, or None when there is no file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("words"), dict) \
            or not isinstance(doc.get("stories"), list) or not doc["stories"]:
        raise TourError(f"{path.name} needs a `words` mapping and a list of `stories`")
    return doc


def _need(mapping: object, key: str, where: str) -> str:
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise TourError(f"{where}: `{key}` is missing")
    return value.strip()


def _optional(mapping: dict, key: str, where: str) -> str | None:
    return None if mapping.get(key) is None else _need(mapping, key, where)


def _day(value: object, where: str) -> str | None:
    """A YAML date, or a `YYYY-MM-DD` string, as the latter."""
    if value is None:
        return None
    try:
        return (value if type(value) is date else date.fromisoformat(value)).isoformat()
    except (TypeError, ValueError):
        raise TourError(f"{where}: `date` is not YYYY-MM-DD") from None


def _said(day: str) -> str:
    """`December 25, 2026` from `2026-12-25`."""
    moment = date.fromisoformat(day)
    return f"{moment:%B} {moment.day}, {moment.year}"


def fixture(evals_dir: Path, kind: str, subject: str, name: str | None, where: str) -> tuple[str, list[str]]:
    """(the prompt on one line, the objective check ids) of a story's fixture."""
    root = evals_dir / "guidance" if kind == "guidance" else evals_dir
    path = root / subject / (name or "") / FIXTURE_FILE
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise TourError(f"{where}: no fixture {name or '(unnamed)'} of {subject}") from None
    prompt = " ".join(_need(doc, "prompt", f"{where}: {FIXTURE_FILE}").split())
    checks = [c["id"] for c in doc.get("objective_checks") or []]
    if not checks:
        raise TourError(f"{where}: the fixture has no objective check")
    return prompt, checks


def _only(told: object, where: str) -> dict | None:
    """`eval.only`, checked (module docstring)."""
    if told is None:
        return None
    where = f"{where}: only"
    models = told.get("models") if isinstance(told, dict) else None
    if not isinstance(models, list) or not models or not all(isinstance(m, str) and m for m in models):
        raise TourError(f"{where}: `models` must list model ids")
    return {"models": set(models), **{k: _need(told, k, where) for k in ("tested_digest", "fixture_digest")}}


def _selected(with_arm: dict, without_arm: dict, only: dict) -> bool:
    return (with_arm["model"] in only["models"] and with_arm["tested_digest"] == only["tested_digest"]
            and {with_arm["fixture_digest"], without_arm["fixture_digest"]} == {only["fixture_digest"]})


def pairs(index: dict, kind: str, subject: str, since: str,
          only: dict | None = None) -> list[tuple[str, list[dict], list[dict]]]:
    """[(fixture name, with trials, without trials)] of the subject's runs that have both arms scored,
    none stamped before `since`, and only those `only` (`_only`'s) selects. `index` is
    compute_gates.build_index's."""
    records = index["guidance_runs" if kind == "guidance" else "runs"]
    arms: dict = {}
    for record in records:
        if record["skill"] != subject:
            continue
        role = (record["pair"], record["role"]) if kind == "guidance" else record["role"]
        arms.setdefault((record["path"], record["fixture"], record["model"]), {}).setdefault(role, record)
    out = []
    for (_path, name, _model), found in sorted(arms.items(), key=lambda a: tuple(p or "" for p in a[0])):
        both = [found.get(role) for role in PAIRS[kind]]
        if None in both or both[0]["timestamp"] < since or (only and not _selected(*both, only)):
            continue
        scored = [[t for t in record["trials"] if t.get("scored")] for record in both]
        if all(scored):
            out.append((gates.FIXTURE_ALIASES.get((subject, name or ""), name) or "", *scored))
    return out


def totals(runs: list) -> dict:
    """Checks passed and run, per arm, over `pairs`' runs."""
    arms = [[ok for run in runs for t in run[i] for ok in t["checks"].values()] for i in (1, 2)]
    return {"with": sum(arms[0]), "without": sum(arms[1]), "total": len(arms[0]),
            "total_without": len(arms[1])}


def _eval(story: dict, kind: str, subject: str, runs: list, evals_dir: Path, where: str) -> dict:
    told = story.get("eval")
    if not isinstance(told, dict):
        raise TourError(f"{where}: `eval` is missing")
    name = told.get("fixture")
    prompt, ids = fixture(evals_dir, kind, subject, name, where)
    labels = told.get("checks") or {}
    unlabeled = [i for i in ids if i not in labels]
    extra = sorted(set(labels) - set(ids))
    if unlabeled or extra:
        raise TourError(f"{where}: " + "; ".join(
            f"{what}: {', '.join(found)}" for what, found in
            (("no label for check", unlabeled), ("a label for a check the fixture does not have", extra))
            if found))
    mine = [r for r in runs if r[0] == (name or "")]
    trials = [[t for r in mine for t in r[i]] for i in (1, 2)]
    checks = []
    for check_id in ids:
        key = gates.check_key(check_id)
        ran = [[t["checks"][key] for t in arm if key in t["checks"]] for arm in trials]
        row = {"id": check_id, "label": _need(labels, check_id, where),
               "with": sum(ran[0]), "without": sum(ran[1])}
        if (len(ran[0]), len(ran[1])) != (len(trials[0]), len(trials[1])):
            row |= {"of": len(ran[0]), "of_without": len(ran[1])}
        checks.append(row)
    return {"fixture": name, "prompt": prompt, "attempts": len(trials[0]),
            "attempts_without": len(trials[1]), "checks": checks,
            "tasks": len({r[0] for r in runs}), "all": totals(runs),
            "replies": _replies(told.get("replies"), ids, where)}


def _replies(told: object, ids: list[str], where: str) -> dict | None:
    if told is None:
        return None
    where = f"{where}: replies"
    if not isinstance(told, dict):
        raise TourError(f"{where} is not a mapping")
    out = {"date": _day(told.get("date"), where), "model": _need(told, "model", where)}
    for arm in ("with", "without"):
        side = told.get(arm)
        text = _need(side, "text", f"{where}.{arm}")
        passed = side.get("passed")
        if not isinstance(passed, list) or not set(passed) <= set(ids):
            raise TourError(f"{where}.{arm}: `passed` must list check ids of the fixture")
        out[arm] = {"text": text, "passed": passed}
    if out["date"] is None:
        raise TourError(f"{where}: `date` is missing")
    return out


def _listed(doc: dict, kind: str) -> tuple[set, dict]:
    """(the subjects of one kind the document lists and has not removed, {removed subject: removal day
    or None})."""
    if kind == "guidance":
        rows, key = doc["guidance"]["sections"], "id"
        removed = {r["id"]: r["date"] for r in doc["guidance"]["removed"]}
    else:
        rows, key = doc["skills"], "name"
        removed = {r["name"]: r["date"] for r in doc["removed_skills"]}
    for row in rows:
        if (row.get("removal") or {}).get("state") == "removed":
            removed.setdefault(row[key], row["removal"].get("since"))
    return {row[key] for row in rows} - set(removed), removed


def _removal_day(story: dict, doc: dict, kind: str, subject: str, where: str) -> str | None:
    """The removal day of a `removed` story, None of a `kept` one; TourError when the document disagrees."""
    if kind == "check":
        if story["outcome"] != "kept":
            raise TourError(f"{where}: the document records no removed hard checks")
        hooks = doc.get("hooks")  # None: not read, so nothing is known to be absent
        if hooks is not None and subject not in {c["name"] for c in hooks["checks"]}:
            raise TourError(f"{where}: no hard check {subject} in the document")
        return None
    listed, removed = _listed(doc, kind)
    if story["outcome"] == "kept":
        if subject not in listed:
            raise TourError(f"{where}: {subject} is " + ("removed, but the story says kept"
                            if subject in removed else "not in the document"))
        return None
    if subject not in removed:
        raise TourError(f"{where}: no removed {kind} {subject} in the document")
    return removed[subject]


def build_story(story: object, doc: dict, index: dict, evals_dir: Path, since: str) -> dict:
    where = f"story {story.get('id') if isinstance(story, dict) else None}"
    ident = _need(story, "id", where)
    kind, subject, outcome = (_need(story, k, where) for k in ("kind", "subject", "outcome"))
    if kind not in KINDS or outcome not in OUTCOMES:
        raise TourError(f"{where}: `kind` is one of {', '.join(KINDS)}; `outcome` of {', '.join(OUTCOMES)}")
    removed_on = _removal_day(story, doc, kind, subject, where)
    mistake, fix = (story.get(k) if isinstance(story.get(k), dict) else {} for k in ("mistake", "fix"))
    verdict = _need(story, "verdict", where)
    if "{date}" in verdict:
        if removed_on is None:
            raise TourError(f"{where}: the verdict asks for a removal date the document does not have")
        verdict = verdict.replace("{date}", _said(removed_on))
    out = {"id": ident, "tab": _need(story, "tab", where), "kind": kind, "subject": subject,
           "outcome": outcome,
           "mistake": {"date": _day(mistake.get("date"), where), "text": _need(mistake, "text", where),
                       "quote": _optional(mistake, "quote", where), "url": _need(mistake, "url", where)},
           "fix": {"date": _day(fix.get("date"), where), "text": _optional(fix, "text", where),
                   "quote": _need(fix, "quote", where), "url": _need(fix, "url", where)},
           "eval": None, "before": None, "after": None, "verdict": verdict,
           "removal_url": _optional(story, "removal_url", where)}
    if kind == "check":
        before = story.get("before")
        section = _need(before, "section", f"{where}: before")
        listed, removed = _listed(doc, "guidance")
        if section not in listed and section not in removed:
            raise TourError(f"{where}: no guidance section {section} in the document")
        out["before"] = {"section": section, "text": _need(before, "text", f"{where}: before"),
                         **totals(pairs(index, "guidance", section, since))}
        out["after"] = _need(story, "after", where)
    else:
        told = story.get("eval")
        only = _only(told.get("only") if isinstance(told, dict) else None, where)
        runs = pairs(index, kind, subject, "" if outcome == "removed" else since, only)
        out["eval"] = _eval(story, kind, subject, runs, evals_dir, where)
    return out


def _warn(ident: str, reason: str) -> None:
    """A GitHub annotation, on one line."""
    said = f"tour story {ident} left out: {reason}".replace("%", "%25").replace("\r", " ").replace("\n", " ")
    print(f"::warning::{said}", flush=True)


def build(doc: dict, index: dict, evals_dir: Path, as_of: str, path: Path | None = None) -> dict | None:
    """The block, or None without a tour.yml or a story that can be told. `doc` is the explorer
    document, `index` compute_gates.build_index's and `as_of` its results timestamp."""
    tour = load(path or tour_path(evals_dir))
    if tour is None:
        return None
    since = (plan_week._stamp_time(as_of) - timedelta(weeks=WINDOW_WEEKS)).strftime("%Y%m%dT%H%M%SZ")
    stories, skipped, seen = [], [], set()
    for number, told in enumerate(tour["stories"], 1):
        ident = told.get("id") if isinstance(told, dict) else None
        ident = ident.strip() if isinstance(ident, str) and ident.strip() else f"number {number}"
        try:
            if ident in seen:
                raise TourError(f"story {ident}: two stories share this id")
            seen.add(ident)
            story = build_story(told, doc, index, evals_dir, since)
            if not (story["eval"]["attempts"] if story["eval"] else story["before"]["total"]):
                raise TourError(f"story {ident}: no scored run to count")
            stories.append(story)
            continue
        except TourError as exc:
            reason = str(exc).split(": ", 1)[-1]
        except (OSError, yaml.YAMLError, KeyError, TypeError) as exc:
            # The type only: a message may carry a local path, and this is published.
            reason = f"it or its fixture cannot be read ({type(exc).__name__})"
        _warn(ident, reason)
        skipped.append({"id": ident, "reason": reason})
    return {"words": tour["words"], "stories": stories, "skipped": skipped} if stories else None
