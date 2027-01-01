"""Which parts of the system are in place, for the dashboard's Setup tab.

`setup.yml` lists the components and their pieces. This module says which GitHub
reads those pieces need (`reads`, for refresh/setup_probe.py) and turns the
readings into one dataset row per component (`rows`, for build.py). It makes no
network call.

Every piece ends in one state:

    in       in place, and the page says what showed it
    failing  in place, but its last use failed
    off      there, but switched off
    missing  a reader that could see it found it absent
    unknown  nothing that ran could tell

"Could not read" is never "missing": a refused read (403) is `unknown`.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "setup.yml"
DISPLAY = HERE.parent / "explorer" / "display.json"
STATES = ("in", "failing", "off", "missing", "unknown")
CHECKS = ("repo", "file", "branch", "environment", "values", "app", "workflow", "task", "usage", "config", "switch")
#: A reading older than this no longer counts: the page says "can't tell" again.
READING_DAYS = 120
#: The readings themselves: refresh/setup_probe.py writes this file under inputs/.
PROBE_FILE = "setup_probe.json"

Reading = dict[str, Any]


def manifest(path: Path = MANIFEST) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def owner(path: Path = DISPLAY) -> str:
    """The GitHub owner whose setup this is: the first issue repository's (explorer/display.json)."""
    return json.loads(path.read_text(encoding="utf-8"))["issue_repos"][0].split("/")[0]


def eval_mode() -> str:
    """evals/on-demand.yml's `mode`. An unusable file is an error, as everywhere else that reads it."""
    sys.path.insert(0, str(HERE.parent / "scripts"))
    import on_demand  # noqa: PLC0415 - the probe imports this module and needs none of it
    return on_demand.load_policy(HERE.parent).mode


def components(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for g in doc["groups"] for c in g["components"]]


def check_of(piece: dict[str, Any]) -> str:
    found = [k for k in CHECKS if k in piece]
    if len(found) != 1:
        raise ValueError(f"setup.yml: piece {piece.get('what')!r} needs exactly one check, has {found}")
    return found[0]


def value_key(piece: dict[str, Any], name: str) -> str:
    """`secret:NAME` or `variable:NAME` of a values/app piece, as a reading key. It ends with the workflow that
    reads the name, so the probe can tell a name nothing asks for from one that is missing."""
    spec = piece[check_of(piece)]
    kind, _, bare = name.partition(":")
    used_in = spec.get("used_in") or (piece.get("proof") or {}).get("workflow") or ""
    return "|".join([kind, spec["repo"], spec.get("environment") or "", bare, used_in])


def proof_key(piece: dict[str, Any]) -> str | None:
    p = piece.get("proof")
    if not p:
        return None
    return "|".join(["step", piece[check_of(piece)]["repo"], p["workflow"], p.get("job") or "", p["step"]])


def piece_keys(piece: dict[str, Any]) -> list[str]:
    """The reading keys one piece needs from GitHub."""
    kind, out = check_of(piece), []
    spec = piece[kind]
    if kind == "repo":
        out = [f"repo|{spec}"]
    elif kind == "file":
        out = [f"file|{spec['repo']}|{spec['path']}"]
    elif kind in ("branch", "environment", "workflow"):
        out = [f"{kind}|{spec['repo']}|{spec['name']}"]
    elif kind in ("values", "app"):
        out = [value_key(piece, n) for n in spec["names"]]
    proof = proof_key(piece)
    return out + ([proof] if proof else [])


def reads(doc: dict[str, Any]) -> list[str]:
    """Every distinct reading key, in the manifest's order."""
    return list(dict.fromkeys(k for c in components(doc) for p in c["pieces"] for k in piece_keys(p)))


# --- Judging ---------------------------------------------------------------------

def _time(text: str | None) -> datetime | None:
    """The time, or None when there is none or it is not one (the counts come from a branch other jobs write)."""
    try:
        t = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _fresh(reading: Reading | None, now: datetime) -> Reading | None:
    """The reading, or None when it says nothing or is too old to count."""
    if not reading or reading.get("state") not in STATES or reading["state"] == "unknown":
        return None
    at = _time(reading.get("at"))
    return reading if at and now - at <= timedelta(days=READING_DAYS) else None


def _result(state: str, detail: str, at: str | None = None, url: str | None = None) -> Reading:
    return {"state": state, "detail": detail, "at": at, "url": url}


def _values(piece: dict[str, Any], kind: str, readings: dict[str, Reading], now: datetime) -> Reading:
    """Secrets and variables by name, and the workflow step that proves they work."""
    spec = piece[kind]
    got = {n.partition(":")[2]: _fresh(readings.get(value_key(piece, n)), now) for n in spec["names"]}
    proof = _fresh(readings.get(proof_key(piece) or ""), now)
    bad = {state: [n for n, r in got.items() if r and r["state"] == state] for state in ("missing", "off")}
    known = [r for r in got.values() if r]
    oldest = min((r["at"] for r in known), default=None)
    for state, text in (("missing", "Not set: "), ("off", "Switched off: ")):
        if bad[state]:
            at = min(got[n]["at"] for n in bad[state])
            # A later run that used it beats an older reading that did not find it.
            if not (proof and _time(proof["at"]) > _time(at)):
                return _result(state, text + ", ".join(bad[state]), at, settings_url(spec))
    if proof:
        return proof
    if known and len(known) == len(got):
        if kind == "app":
            return _result("unknown", "Its keys are stored, but no run has used them lately, so nothing shows it is "
                           "installed", oldest)
        if all(r["detail"].startswith("Not needed") for r in known):
            return _result("in", known[0]["detail"], oldest)
        return _result("in", "Set" if len(got) == 1 else "All set", oldest, settings_url(spec))
    return _result("unknown", "GitHub does not let the refresh read these names")


def settings_url(spec: dict[str, Any]) -> str:
    base = f"https://github.com/{owner()}/{spec['repo']}/settings/"
    if spec.get("environment"):
        return base + "environments"
    return base + ("secrets/actions" if spec["names"][0].startswith("secret:") else "variables/actions")


def _words(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()


def _task(name: str, tasks: list[dict[str, Any]], read: bool) -> Reading:
    if not read:
        return _result("unknown", "Your scheduled tasks have not been read yet")
    found = [t for t in tasks if _words(name) in _words(t["name"])]
    if not found:
        return _result("missing", "No scheduled task with this name")
    # An enabled one first: a replaced task often keeps its name.
    t = sorted(found, key=lambda x: not x["enabled"])[0]
    if not t["enabled"]:
        return _result("off", "Paused", t["at"], t["link"])
    if t["failed"]:
        return _result("failing", "Its last run failed", t["at"], t["link"])
    return _result("in", "Last ran" if t["at"] else "On, and has not run yet", t["at"], t["link"])


def tasks_of(routines: list[dict[str, Any]], triggers: dict[str, Any], run_watch: dict[str, Any]) -> list[dict[str, Any]]:
    """Every live scheduled task: config/routines.json's rows with their reads, then any the run watch saw with no row."""
    out: list[dict[str, Any]] = []
    seen = set()

    def add(name: str, tid: str, live: dict[str, Any], link: str | None, listed: bool,
            only_in_mode: str | None = None) -> None:
        last = live.get("last_run") or {}
        out.append({"id": tid, "name": name, "enabled": live.get("enabled", True) is not False, "listed": listed,
                    "failed": "FAILED" in str(last.get("status") or ""), "at": last.get("fired_at"),
                    "link": link or f"https://claude.ai/scheduled-task/{tid}", "only_in_mode": only_in_mode})
        seen.add(tid)

    for r in routines:
        src = r.get("source") or {}
        if src.get("kind") == "trigger" and not r.get("retired") and src["id"] in triggers:
            live = triggers[src["id"]]
            add(r["name"], src["id"], live.get("trigger") or live, r.get("link"), True, r.get("only_in_mode"))
    for t in run_watch.get("tasks") or []:
        if isinstance(t, dict) and t.get("trigger_id") and t.get("name") and t["trigger_id"] not in seen:
            add(t["name"], t["trigger_id"], t, None, False)
    return out


def _usage(spec: dict[str, Any], sources: list[dict[str, Any]], now: datetime) -> Reading:
    times = [s["to"] for s in sources if s.get("surface") == spec["surface"] and s.get("scope") == spec["scope"]
             and _time(s.get("to"))]
    if not times:
        return _result("missing", "No counts have arrived")
    last = max(times, key=_time)
    if now - _time(last) > timedelta(days=spec["within_days"]):
        return _result("failing", "Counts stopped arriving", last)
    return _result("in", "Last counted", last)


def _piece(piece: dict[str, Any], readings: dict[str, Reading], ctx: dict[str, Any]) -> Reading:
    kind, now = check_of(piece), ctx["now"]
    spec = piece[kind]
    if kind in ("values", "app"):
        return _values(piece, kind, readings, now)
    if kind == "task":
        return _task(spec, ctx["tasks"], ctx["tasks_read"])
    if kind == "usage":
        return _usage(spec, ctx["sources"], now)
    if kind == "config":
        value = ctx["site"].get(spec)
        return _result("in", "Set", None, value) if value else _result("missing", "Not set in config/site.json")
    if kind == "switch":
        value = (yaml.safe_load((HERE.parent / spec["file"]).read_text(encoding="utf-8")) or {}).get(spec["key"])
        url = f"https://github.com/{owner()}/skills-evals/blob/main/{spec['file']}"
        return _result("in", "On", None, url) if value is True else _result("off", "Switched off", None, url)
    got = _fresh(readings.get(piece_keys(piece)[0]), now)
    proof = _fresh(readings.get(proof_key(piece) or ""), now)
    if got and got.get("shown_at"):
        got = {**got, "at": got["shown_at"]}
    return got or proof or _result("unknown", "GitHub does not let the refresh read this" if kind == "environment"
                                   else "Could not be read")


def where(piece: dict[str, Any]) -> str:
    """Where a piece lives, in the words of the place itself."""
    kind = check_of(piece)
    spec = piece[kind]
    if kind == "repo":
        return spec
    if kind in ("values", "app"):
        names = ", ".join(n.partition(":")[2] for n in spec["names"])
        return f"{names} in {spec['repo']}" + (f", environment {spec['environment']}" if spec.get("environment") else "")
    if kind == "file":
        return f"{spec['path']} in {spec['repo']}"
    if kind in ("branch", "environment", "workflow"):
        return f"{spec['name']} in {spec['repo']}"
    if kind == "switch":
        return spec["file"]
    return {"task": "claude.ai scheduled task", "usage": "usage counts", "config": "config/site.json"}[kind]


def roll_up(pieces: list[dict[str, Any]], optional: bool) -> str:
    """One state for the component: in, failing, part, none (an optional one nobody set up), missing, off, unknown."""
    need = [p["state"] for p in pieces if not p["optional"]]
    if all(s == "in" for s in need):
        return "in"
    started = any(s in ("in", "failing") for s in need)
    if not started and any(s == "missing" for s in need):
        return "none" if optional else "missing"
    if "missing" in need:
        return "part"
    if "failing" in need:
        return "failing"
    return "off" if "off" in need else "unknown"


def rows(doc: dict[str, Any], probe: dict[str, Any], *, now: datetime, site: dict[str, Any],
         routines: list[dict[str, Any]], triggers: dict[str, Any], run_watch: dict[str, Any],
         sources: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """One row per component, in setup order, each with its pieces. `mode` is the eval mode (`eval_mode`)."""
    readings = probe.get("readings") or {}
    tasks = tasks_of(routines, triggers, run_watch)
    ctx = {"now": now, "site": site, "tasks": tasks, "tasks_read": bool(triggers or run_watch.get("tasks")),
           "sources": sources}
    out = []
    for group in doc["groups"]:
        for c in group["components"]:
            pieces = [{"what": p["what"], "why": p.get("why"), "optional": bool(p.get("optional")), "kind": check_of(p),
                       "where": where(p), **_piece(p, readings, ctx)} for p in c["pieces"]]
            out.append({"id": c["id"], "title": c["title"],
                        "what": c["what"][mode] if isinstance(c["what"], dict) else c["what"], "group": group["title"],
                        "group_about": group["about"], "optional": bool(c.get("optional")),
                        "state": roll_up(pieces, bool(c.get("optional"))), "needs": c.get("needs") or [],
                        "guide": c.get("guide"), "pieces": pieces})
        if group["id"] == "tasks":
            named = [_words(p["task"]) for c in components(doc) for p in c["pieces"] if "task" in p]
            own = [t for t in tasks if t["listed"] and not any(n in _words(t["name"]) for n in named)]
            if own:
                idle = "Wakes on schedule and stops at once: its work is switched off in the current eval mode."
                pieces = [{"what": t["name"], "why": idle if t["only_in_mode"] not in (None, mode) else None, "optional": False, "kind": "task",
                           "where": "claude.ai scheduled task", **_task(t["name"], [t], True)} for t in own]
                out.append({"id": "own-tasks", "title": "Your other scheduled tasks", "group": group["title"],
                            "what": "The ones no component here names.",
                            "group_about": group["about"], "optional": True, "state": roll_up(pieces, True),
                            "needs": [], "guide": None, "pieces": pieces})
    return out
