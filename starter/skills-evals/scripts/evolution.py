#!/usr/bin/env python3
"""evolution.py — how ACSI itself has changed (the explorer
document's `evolution`, drawn by the Evolution tab).

Four parts, all public:

  * `weeks`: one row per account week since the guidance began, each counted at
    the week's end (the current week: now): `words` and `sections` of
    _agent-guidance's agents-md/base.md at the last first-parent commit before
    then, `skills` and `checks` in place, and `evals`, every paired eval run
    on record that was fired in the week (`eval_counts`). A figure whose checkout is missing or shallow is null.
    A skill or hard check is in place from the day it was first written
    (`agent_made`'s `created`, which is traced past bulk copies; else its first
    commit in its repository) until the day a removed skill left. Hard checks
    since deleted are not known here, so an early week can read low.
  * `eras` and `dropped`: explorer/evolution.yml's words, read strictly. No
    file means no words: null and [].
  * `loop`: the loop's share of each weekly limit, its caps and what that is
    on each paid plan (scripts/loop_share.py); null without spend or words.
  * `decisions`: every record in the public repositories' docs/decisions/,
    newest first: `title` without its number, the `date` the record gives
    (`**Date:**`, else its accepted date, else its first commit), `repo`, `url`.

Text comes from public repositories only; `explorer_data.finish` still reads
the whole document before it is published."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

import account_week
import agent_made
import eval_facts
import loop_share
import spend_weeks

ROOT = Path(__file__).resolve().parent.parent
WORDS_FILE = ROOT / "explorer" / "evolution.yml"
GLOSSES_FILE = ROOT / "explorer" / "glosses.yml"
BASE_MD = "agents-md/base.md"
WEEK = timedelta(days=7)

DECISION_KEYS = ("date", "title", "repo", "url")
WEEK_KEYS = ("week", "words", "sections", "skills", "checks", "evals")
ERA_KEYS = {"from", "title", "text", "events"}
EVENT_KEYS = {"date", "text", "url"}
DROPPED_KEYS = {"what", "from", "to", "why", "url"}
LOOP_RATES = ("tasks_per_week", "session_per_run")
LOOP_KEY = {"caps", "evals_cap"}
LOOP_WORDS = {"row", "missing", "key", "plans", "was", "rows", "weeks", "evals", "tasks", "caps",
              "source", "how", "plans_how"}

_NUMBER = re.compile(r"^#\s*(?:ADR\s+)?\d{4}\s*[:.\u2014-]\s*")
_DATED = re.compile(r"\*\*Date:\*\*\s*(\d{4}-\d{2}-\d{2})")
_ACCEPTED = re.compile(r"accepted[^0-9\n]{0,12}(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
_RECORD = re.compile(r"\d{4}-[a-z0-9-]+\.md")
#: What `explorer_data.finish` refuses anywhere: one odd title must not stop every publish.
_UNPUBLISHABLE = re.compile(r"@|cse_|session_")


class EvolutionError(ValueError):
    """explorer/evolution.yml or glosses.yml is not in its documented shape."""


def _day(value, where: str) -> str:
    if type(value) is not date:
        raise EvolutionError(f"{where} must be a date shaped YYYY-MM-DD")
    return value.isoformat()


def _text(value, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvolutionError(f"{where} must be a non-empty sentence")
    return value.strip()


def _url(value, where: str) -> str:
    if not isinstance(value, str) or not value.startswith("https://github.com/"):
        raise EvolutionError(f"{where} must be a https://github.com/ link")
    return value


def _keys(row, keys: set, where: str) -> dict:
    if not isinstance(row, dict) or set(row) != keys:
        raise EvolutionError(f"{where} must have exactly the keys {', '.join(sorted(keys))}")
    return row


def _loop_words(raw) -> dict:
    """evolution.yml's `loop`: `words`, and each of LOOP_RATES as {week label: percent}."""
    _keys(raw, {*LOOP_RATES, "words"}, "loop")
    words = _keys(raw["words"], LOOP_WORDS, "loop.words")
    rows = words["rows"]
    if not isinstance(rows, list) or len(rows) != 4:
        raise EvolutionError("loop.words.rows must be four labels")
    rates: dict[str, dict[str, float]] = {key: {} for key in LOOP_RATES}
    for key in LOOP_RATES:
        for day, rate in raw[key].items():
            label = _day(day, f"a week of loop.{key}")
            if day.weekday() or isinstance(rate, bool) or not isinstance(rate, (int, float)) or rate < 0:
                raise EvolutionError(f"loop.{key} maps Mondays to percents")
            rates[key][label] = rate
    said = {k: _text(v, f"loop.words.{k}") for k, v in words.items() if k not in ("rows", "key")}
    said["rows"] = [_text(r, "loop.words.rows") for r in rows]
    said["key"] = {k: _text(v, f"loop.words.key.{k}")
                   for k, v in _keys(words["key"], LOOP_KEY, "loop.words.key").items()}
    return {**rates, "words": said}


def load_words(path: Path = WORDS_FILE) -> dict:
    """{"eras": [...] or None, "dropped": [...], "loop": {...} or None} from evolution.yml; no file is
    no words. Eras and their events must be in date order, each event inside its era."""
    if not path.is_file():
        return {"eras": None, "dropped": [], "loop": None}
    raw = _keys(yaml.safe_load(path.read_text(encoding="utf-8")), {"eras", "dropped", "loop"}, path.name)
    eras = []
    for i, row in enumerate(raw["eras"], 1):
        at = f"era {i}"
        _keys(row, ERA_KEYS, at)
        events = []
        for event in row["events"]:
            _keys(event, EVENT_KEYS, f"an event of {at}")
            events.append({"date": _day(event["date"], f"an event of {at}"),
                           "text": _text(event["text"], f"an event of {at}"),
                           "url": _url(event["url"], f"an event of {at}")})
        eras.append({"from": _day(row["from"], at), "title": _text(row["title"], at),
                     "text": _text(row["text"], at), "events": events})
    marks = [d for i, era in enumerate(eras) for d in
             (era["from"], *(e["date"] for e in era["events"]))]
    if not eras or marks != sorted(marks) or len({e["from"] for e in eras}) != len(eras):
        raise EvolutionError("the eras and their events must be in date order")
    dropped = []
    for row in raw["dropped"]:
        _keys(row, DROPPED_KEYS, "a dropped row")
        start = None if row["from"] is None else _day(row["from"], "a dropped row")
        end = _day(row["to"], "a dropped row")
        if start is not None and start > end:
            raise EvolutionError("a dropped row ends before it starts")
        dropped.append({"what": _text(row["what"], "a dropped row"), "from": start, "to": end,
                        "why": _text(row["why"], "a dropped row"), "url": _url(row["url"], "a dropped row")})
    dropped.sort(key=lambda r: r["to"], reverse=True)  # stable: the file's order inside a day
    return {"eras": eras, "dropped": dropped, "loop": _loop_words(raw["loop"])}


def load_glosses(path: Path = GLOSSES_FILE) -> dict:
    """{section id: one plain sentence} from glosses.yml."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise EvolutionError(f"{path.name} must map section ids to sentences")
    return {str(k): _text(v, f"{path.name}: {k}") for k, v in raw.items()}


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def week_ends(now: datetime, first: datetime) -> list[tuple[str, datetime]]:
    """[(week label, the instant it is counted at)] from the week holding `first` to `now`'s."""
    starts = spend_weeks.week_starts(account_week.scheduled_week_start(first), now)
    return [(spend_weeks.week_label(s), min(s + WEEK, now)) for s in starts]


def guidance_sizes(guidance: Path, ends: list[datetime]) -> list[tuple[int | None, int | None]]:
    """(words, `## ` headings) of base.md at each instant, from first-parent history."""
    log = agent_made._git(guidance, "log", "--first-parent", "--format=%H %cI", "HEAD", "--", BASE_MD) or ""
    commits = sorted((agent_made._utc(when), sha) for sha, when in (r.split(" ", 1) for r in log.splitlines()))
    seen: dict = {}
    out = []
    for end in ends:
        sha = next((s for when, s in reversed(commits) if when <= _stamp(end)), None)
        if sha is not None and sha not in seen:
            text = agent_made._git(guidance, "show", f"{sha}:{BASE_MD}") or ""
            seen[sha] = (len(text.split()), len(re.findall(r"^## ", text, re.MULTILINE)))
        out.append(seen.get(sha, (None, None)))
    return out


def _first_add(repo: Path | None, *paths: str) -> str | None:
    commit = agent_made.first(repo, "--diff-filter=A", "--", *paths) if agent_made.usable(repo) else None
    return commit["date"] if commit else None


def _skill_file(name: str) -> str:
    return f":(glob)**/{name}/SKILL.md"


def spans(doc: dict, registries: dict, local: dict) -> dict:
    """{"skill"|"check": [(first day in place, first instant gone or None)]} as UTC stamps.

    `registries` maps a registry to its checkout, `local` a repository
    ("owner/name") to the checkout its own hard checks live in. A subject
    whose start nothing dates is left out."""
    # An item made from guidance text or a draft was not a skill until it arrived.
    made = {(i["kind"], i["id"]): i["arrived"]["at"] if (i.get("arrived") or {}).get("how")
            in agent_made.ARRIVED_LATER else i.get("created")
            for i in ((doc.get("agent_made") or {}).get("items") or [])}
    skills = [(made.get(("skill", s["name"]))
               or _first_add(registries.get(s.get("registry")), _skill_file(s["name"])), None)
              for s in doc.get("skills") or []]
    listed = {(s.get("registry"), s["name"]) for s in doc.get("skills") or []}
    skills += [(_first_add(registries.get(r["registry"]), _skill_file(r["name"])), r["date"] + "T23:59:59Z")
               for r in doc.get("removed_skills") or [] if (r["registry"], r["name"]) not in listed]
    checks = [(made.get(("check", c["name"])) if c.get("where") == "fleet"
               else _first_add(local.get(c.get("repo")), ".agent-checks/local.sh"), None)
              for c in (doc.get("hooks") or {}).get("checks") or []]
    return {"skill": [s for s in skills if s[0]], "check": [c for c in checks if c[0]]}


def _in_place(rows: list, end: datetime) -> int:
    at = _stamp(end)
    return sum(1 for start, gone in rows if start <= at and (gone is None or gone > at))


def _filed_skill_runs(tree: Path) -> list[dict]:
    """The scored pairs under `results/<skill>/<stamp>/`, where the eval workflow and the first runs filed them."""
    out = []
    for path in sorted((Path(tree) / "results").glob("*/*/**/with_skill/summary.json")):
        stamp = path.relative_to(tree).parts[2]
        try:
            when = eval_facts.fired_at(stamp)
            arms = [json.loads((path.parents[1] / arm / path.name).read_text(encoding="utf-8"))
                    for arm in ("with_skill", "without_skill")]
        except (OSError, ValueError):
            continue
        if all(isinstance(arm, dict) and eval_facts.objective(arm)[0] is not None for arm in arms):
            out.append({"fired_at": when, "meter_points": None})
    return out


def eval_counts(doc: dict, tree: Path, labels: list[str]) -> list[int]:
    """Paired eval runs per week, every one on record: the eval routine's, and
    those filed under `results/`, which the spend block leaves out because it
    prices the routine's only. Never below that block's own figure."""
    starts = [spend_weeks.label_start(w) for w in labels]
    counted, _meter = spend_weeks.run_counts(
        eval_facts.scored_runs(str(tree), "", guidance_results=True)[0] + _filed_skill_runs(tree), starts)
    known = {w["week"]: w["eval_runs"] for w in ((doc.get("spend") or {}).get("weeks") or [])
             if isinstance(w.get("eval_runs"), int)}
    return [max(known.get(w, 0), counted.get(i, 0)) for i, w in enumerate(labels)]


def decisions(repos: dict) -> list[dict]:
    """The decision records of `repos` ({"owner/name": checkout}), newest first."""
    out = []
    for repo, path in sorted(repos.items()):
        folder = Path(path) / "docs" / "decisions"
        for file in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            if not _RECORD.fullmatch(file.name):
                continue
            text = file.read_text(encoding="utf-8")
            title = _NUMBER.sub("", text.split("\n", 1)[0]).strip().replace("`", "")
            head = "\n".join(text.split("\n")[1:16])
            found = _DATED.search(head) or _ACCEPTED.search(head)
            day = found.group(1) if found else (_first_add(Path(path), f"docs/decisions/{file.name}") or "")[:10]
            if day and title and not _UNPUBLISHABLE.search(title):
                out.append({"date": day, "title": title, "repo": repo,
                            "url": f"https://github.com/{repo}/blob/main/docs/decisions/{file.name}"})
    return sorted(out, key=lambda r: (r["date"], r["repo"], r["url"]), reverse=True)


def build(doc: dict, tree: Path, now: datetime, guidance: Path | None, registries: dict,
          repos: dict, words: dict | None = None) -> dict:
    """The `evolution` block for an explorer document `doc` that already has
    its `agent_made`. `repos` maps each public repository whose decision
    records and own hard checks count ("owner/name") to its checkout."""
    words = load_words() if words is None else words
    weeks: list[dict] = []
    began = _first_add(guidance, BASE_MD)
    if began:
        ends = week_ends(now, datetime.fromisoformat(began.replace("Z", "+00:00")))
        instants = [end for _label, end in ends]
        sizes = guidance_sizes(guidance, instants)
        placed = spans(doc, registries, repos)
        evals = eval_counts(doc, tree, [label for label, _end in ends])
        weeks = [{"week": label, "words": sizes[i][0], "sections": sizes[i][1],
                  "skills": _in_place(placed["skill"], end), "checks": _in_place(placed["check"], end),
                  "evals": evals[i]} for i, (label, end) in enumerate(ends)]
    return {"weeks": weeks, "loop": loop_share.build(doc, tree, now, words["loop"]),
            "eras": words["eras"], "dropped": words["dropped"], "decisions": decisions(repos)}
