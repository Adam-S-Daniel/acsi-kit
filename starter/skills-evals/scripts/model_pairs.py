#!/usr/bin/env python3
"""model_pairs.py: how two models compare on the same tasks (the explorer
document's `model_pairs`, drawn on the front page and on Results, Models;
the owner, 2026-12-30: show how models and versions differ, accounting for the
targets and the fixtures).

A plain pass rate per model compares different work: each model ran its own
set of tasks. So models are compared in PAIRS, over the tasks both ran:

  * WHAT COUNTS. The runs whose two arms both have checks to add up: a skill
    against without it, or all the guidance against all of it but one section
    (`in_situ`). A task scored by the judge alone is not here.
  * THE SAME TASK. Same target, same fixture name (a renamed one by
    harness/gates.py `FIXTURE_ALIASES`), same `fixture_digest`
    (its files and checks) and same `tested_digest` (the skill's or section's
    text). A run that recorded either as unknown is left out. A task both
    models ran, but never in one version, is only counted, in `changed`. The
    rest of the guidance may differ, as it may in the gate's own pooling
    (evals/gate-policy.yml, `rest_policy`).
  * EACH TASK ONCE, whatever its number of runs: in the newest version both
    models ran. A share over tasks is the mean of the tasks' shares.
  * ONE TASK'S CALL. Deal the task's runs to the two models at random, as
    many to each as it had: a gap is a clear difference (`a` or `b`, the
    model that passed more) when a gap at least that large comes up less often
    than `CHANCE`, counted exactly (`chance`). Else `close`; `few` when no
    split of so few runs could have passed that mark. The run is the unit, as
    in harness/gates.py.
  * THE CALL OVER ALL TASKS. The same mark, each task's gap as likely to point
    either way (`overall`): `a`, `b`, `close`, or `unsure` for a gap of `WIDE`
    or more that chance could still explain, or fewer than `MIN_TASKS` tasks.

The pairs: every two models of the roster (`current`), each roster model and
the newest earlier version of its family (`version`), and those earlier
versions against each other (`previous`). A pair with no shared task is left
out, so a missing comparison is missing, never zero.

`finding` and each pair's `said` are sentences built from those calls; `words`
are the page's fixed sentences. They travel in the document because the
private page has a hard size cap."""

from __future__ import annotations

import math
from collections import Counter
from itertools import combinations

import gates

CHANCE = 0.05
WIDE = 0.05
MIN_TASKS = 6
#: The normal value a sum of random signs passes less often than CHANCE.
_NORMAL = 1.96
ARMS = ("without", "with")
PAIR_KEYS = ("a", "b", "kind", "names", "tasks", "skills", "sections", "changed", "share", "calls", "overall", "said",
             "rows")
ROW_KEYS = ("kind", "id", "name", "share", "tasks")
TASK_KEYS = ("task", "without", "with")

WORDS = {
    "title": "Checks passed on the same tasks, by model",
    "note": "Average share per task, without and with the skill or guidance section it is about. Each line runs from 0% to "
            "100%.",
    "more": "Where they differ",
    "heading": "How much do the models differ?",
    "without": "without it",
    "with": "with it",
    "strip": "Tasks",
    "few": "Too few runs to tell",
    "close": "No clear difference",
    "better": "better",
    "table": "Every task, in numbers",
    "task": "Task",
    "how": [
        "Two models are compared only on tasks both ran, and only while the task, its checks and the text of the "
        "skill or section were the same for both. Each task counts once, however often it ran.",
        "\"Without it\" takes away only that skill or section. The guidance around it may have been edited between "
        "one model's runs and the other's.",
        "Runs of one task vary. A task shows a clear difference when a gap that large would come up less than 1 time "
        "in 20 if its runs were dealt to the two models at random. So up to 1 task in 20 can look different by "
        "chance alone. With too few runs, no gap could pass that mark.",
        "A gap over all the tasks is held to the same mark, with each task's gap as likely to point either way. It "
        "speaks for these tasks only: the tasks of one skill or section can lean the same way together, so other "
        "tasks could come out differently.",
        "In the lists, each task has one mark, in the same order in both columns. Where both models pass nearly "
        "every check, little room is left for a gap to show.",
        "These are checks only. The judge's score is not counted."],
}


def friendly(model: str) -> str:
    """`Opus 5.6` from `claude-opus-5-6`; a dated suffix is left out."""
    words, numbers = [], []
    for token in model.split("-"):
        if token.isdecimal():
            if len(token) < 8:
                numbers.append(token)
        elif token != "claude":
            words.append(token.capitalize())
    return " ".join([*words, *([".".join(numbers)] if numbers else [])]) or model


def _family(model: str) -> tuple:
    return tuple(t for t in model.split("-") if not t.isdecimal())


def _version(model: str) -> tuple:
    return tuple(int(t) for t in model.split("-") if t.isdecimal())


def _run(record: dict) -> tuple[int, int] | None:
    """(checks passed, checks) of one arm's scored trials; None with no check to add up."""
    checks = [ok for t in record["trials"] if t.get("scored") for ok in t["checks"].values()]
    return (sum(checks), len(checks)) if checks else None


def task_runs(index: dict, skills: set, sections: set) -> dict:
    """{model: {(kind, target, fixture): {version: [(timestamp, without, with)]}}} of the listed targets, a
    version being (fixture digest, text digest) and each arm (passed, checks)."""
    arms: dict = {}
    for kind, listed, records in (("skills", skills, index["runs"]),
                                  ("guidance", sections, index["guidance_runs"])):
        for r in records:
            if r["skill"] in listed and r.get("pair", "in_situ") == "in_situ":
                name = gates.FIXTURE_ALIASES.get((r["skill"], r["fixture"] or ""), r["fixture"])
                arms.setdefault((r["model"], (kind, r["skill"], name), r["path"]), {}).setdefault(r["role"], r)
    out: dict = {}
    for (model, task, _path), pair in arms.items():
        if len(pair) < 2:
            continue
        scores = [_run(pair[arm]) for arm in ARMS]
        version = (pair["with"]["fixture_digest"], pair["with"]["tested_digest"])
        if None in scores or None in version or pair["without"]["fixture_digest"] != version[0]:
            continue
        out.setdefault(model, {}).setdefault(task, {}).setdefault(version, []).append(
            (pair["with"]["timestamp"], *scores))
    return out


def chance(a: list, b: list) -> float:
    """How often a random deal of all these runs, len(a) of them to one model, gives a gap between the two mean
    shares at least as large as the one seen. Each run is (passed, checks). Counted exactly."""
    scale = math.lcm(*(checks for _passed, checks in a + b))
    values = [passed * (scale // checks) for passed, checks in a + b]
    n, size, total = len(a), len(values), sum(values)
    seen = abs(sum(values[:n]) * size - total * n)
    deals = [Counter() for _ in range(n + 1)]  # by runs dealt: {their sum: number of deals}
    deals[0][0] = 1
    for value in values:
        for k in range(n - 1, -1, -1):
            for subtotal, ways in deals[k].items():
                deals[k + 1][subtotal + value] += ways
    return sum(ways for subtotal, ways in deals[n].items()
               if abs(subtotal * size - total * n) >= seen) / math.comb(size, n)


def call(a: list, b: list) -> str:
    """One task's call (module docstring)."""
    rarest = (2 if len(a) == len(b) else 1) / math.comb(len(a) + len(b), len(a))
    if rarest >= CHANCE:
        return "few"
    if chance(a, b) >= CHANCE:
        return "close"
    return "a" if _mean(p / n for p, n in a) > _mean(p / n for p, n in b) else "b"


def overall(gaps: list[float]) -> str:
    """The call over all tasks from each one's gap, a's share less b's (module docstring)."""
    size = math.sqrt(sum(g * g for g in gaps))
    if len(gaps) >= MIN_TASKS and size and abs(sum(gaps)) / size > _NORMAL:
        return "a" if sum(gaps) > 0 else "b"
    return "unsure" if len(gaps) < MIN_TASKS or abs(sum(gaps)) / len(gaps) >= WIDE else "close"


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values)


def _figure(runs: list) -> dict:
    return {"passed": sum(p for p, _n in runs), "checks": sum(n for _p, n in runs), "runs": len(runs)}


def _share(tasks: list, arm: str, side: str) -> float:
    return _mean(t[arm][side]["passed"] / t[arm][side]["checks"] for t in tasks)


def compare(a: str, b: str, kind: str, runs: dict, names: dict) -> dict | None:
    """One pair (PAIR_KEYS), or None when no task was run by both in one version. `runs` is `task_runs`',
    `names` {(kind, id): the name shown}."""
    mine, theirs = runs.get(a, {}), runs.get(b, {})
    both = sorted(set(mine) & set(theirs), key=lambda t: (t[0], t[1], t[2] or ""))
    targets: dict = {}
    for task in both:
        versions = set(mine[task]) & set(theirs[task])
        if not versions:
            continue
        version = max(versions, key=lambda v: (max(r[0] for r in mine[task][v] + theirs[task][v]), v))
        row = {"task": task[2]}
        for i, arm in enumerate(ARMS, 1):
            x, y = ([r[i] for r in side[task][version]] for side in (mine, theirs))
            row[arm] = {"a": _figure(x), "b": _figure(y), "call": call(x, y)}
        targets.setdefault(task[:2], []).append(row)
    tasks = [t for rows in targets.values() for t in rows]
    if not tasks:
        return None
    out = {"a": a, "b": b, "kind": kind, "names": {"a": friendly(a), "b": friendly(b)}, "tasks": len(tasks),
           **{name: sum(1 for k, _id in targets if k == key) for name, key in
              (("skills", "skills"), ("sections", "guidance"))},
           "changed": len(both) - len(tasks),
           "share": _shares(tasks),
           "calls": {arm: {c: sum(1 for t in tasks if t[arm]["call"] == c) for c in ("close", "a", "b", "few")}
                     for arm in ARMS},
           "overall": {arm: overall([_share([t], arm, "a") - _share([t], arm, "b") for t in tasks]) for arm in ARMS},
           "rows": [{"kind": key[0], "id": key[1], "name": names[key], "share": _shares(rows), "tasks": rows}
                    for key, rows in targets.items()]}
    out["rows"].sort(key=lambda r: (-sum(t[arm]["call"] in "ab" for t in r["tasks"] for arm in ARMS),
                                    -max(abs(r["share"][arm]["a"] - r["share"][arm]["b"]) for arm in ARMS), r["name"]))
    out["said"] = {"title": f"{friendly(a)} and {friendly(b)}", "over": _over(out), "left": _left(out),
                   **{arm: _counted(out, arm) for arm in ARMS}}
    return out


def _shares(tasks: list) -> dict:
    return {arm: {side: _share(tasks, arm, side) for side in "ab"} for arm in ARMS}


def _count(n: int, thing: str) -> str:
    return f"{n} {thing}{'s' * (n != 1)}"


def _over(pair: dict) -> str:
    """`122 tasks from 14 skills and 19 guidance sections.`"""
    of = [_count(n, thing) for n, thing in ((pair["skills"], "skill"), (pair["sections"], "guidance section")) if n]
    return f"{_count(pair['tasks'], 'task')} from {' and '.join(of)}."


def _left(pair: dict) -> str:
    """What was left out: the tasks both ran that changed in between; `` when none did."""
    n = pair["changed"]
    return f"{_count(n, 'more task')} changed between the two, so {'they are' if n > 1 else 'it is'} left out." if n else ""


def _counted(pair: dict, arm: str) -> str:
    """`Without it: no clear difference on 100 of 122 tasks, Opus 5.6 better on 13, ...`: each task is in one part."""
    n = pair["calls"][arm]
    parts = [f"no clear difference on {n['close']} of {_count(pair['tasks'], 'task')}",
             *(f"{pair['names'][side]} better on {n[side]}" for side in "ab" if n[side]),
             *([f"too few runs to tell on {n['few']}"] if n["few"] else [])]
    return f"{WORDS[arm].capitalize()}: {', '.join(parts)}."


def _sentence(pair: dict) -> str:
    """The pair's two calls over all tasks, in words."""
    a, b = pair["names"]["a"], pair["names"]["b"]
    helped, alone = pair["overall"]["with"], pair["overall"]["without"]
    first = {"close": f"{a} and {b} pass about the same share of checks",
             "unsure": f"{a} and {b} cannot be told apart yet",
             "a": f"{a} passes more checks than {b}", "b": f"{b} passes more checks than {a}"}[helped]
    if helped == alone:
        return f"{first}, with the matching skill or guidance or without it."
    return f"{first} with the matching skill or guidance. Without it, " + {
        "close": "they pass about the same share.", "unsure": "they cannot be told apart yet.",
        "a": f"{a} passes more.", "b": f"{b} passes more."}[alone]


def finding(pairs: list) -> str:
    """The lead: what the current models' calls say, then each version against the one before it, in one
    sentence when those all came out alike."""
    said = [_sentence(p) for p in pairs if p["kind"] == "current"]
    versions = [p for p in pairs if p["kind"] == "version"]
    alike = {(p["overall"]["with"], p["overall"]["without"]) for p in versions}
    if said and len(versions) > 1 and alike == {("close", "b")}:
        said.append("Each passes more without it than the version before, and about the same with it.")
    else:
        said += [_sentence(p) for p in versions]
    return f"On the same tasks, {' '.join(said)}"


def previous(model: str, models: set) -> str | None:
    """The newest of `models` that is an earlier version of `model`'s family."""
    older = [m for m in models if _family(m) == _family(model) and _version(m) < _version(model)]
    return max(older, key=_version, default=None)


def build(index: dict, roster: list[str], skills: dict, sections: dict) -> dict | None:
    """The block, or None while no two models share a task. `index` is compute_gates.build_index's, `roster` the
    model ids evals run on now, `skills` and `sections` {id: the name shown} of the targets the document lists."""
    runs = task_runs(index, set(skills), set(sections))
    names = {**{("skills", k): v for k, v in skills.items()}, **{("guidance", k): v for k, v in sections.items()}}
    now = sorted(set(roster))
    before = {m: old for m in now if (old := previous(m, set(runs)))}
    plan = [*((a, b, "current") for a, b in combinations(now, 2)),
            *((old, m, "version") for m, old in before.items()),
            *((a, b, "previous") for a, b in combinations(sorted(set(before.values()) - set(now)), 2))]
    pairs = [p for p in (compare(a, b, kind, runs, names) for a, b, kind in plan) if p]
    return {"finding": finding(pairs), "pairs": pairs, "words": WORDS} if pairs else None
