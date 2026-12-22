#!/usr/bin/env python3
"""Break down automatic Claude spend (scheduled or event-fired) by category.

The owner, 2026-11-15: the catch-up forecast's non-eval meter use must break down
into what runs on its own (creating new targets from transcripts,
centralizing targets and memories, the dashboard and Explorer, and every
other scheduled or event-fired job). This builds that breakdown from sources,
never from a hand count:

  * scheduled tasks: `list_triggers` dumps (`--triggers`, repeatable; a JSON
    list, `{"data": [...]}`, or the dashboard's `{id: row}`), named from the
    dump or from the dashboard's config/routines.json (`--routines`);
  * GitHub workflows: `--workflows-root`, a directory of
    `<repo>/.github/workflows/*.yml` checkouts (every repo in _agent-guidance
    repos.yml `cron_coverage.fleet`, both owners), with each repo's
    `.github/scheduler.yml` and `scheduler.d/`, which hold most crons;
  * workstation tasks: `--wsl-automation`, a wsl-automation checkout: the task names
    and times in scripts/register-tasks.ps1, and whether the task's script
    runs `claude -p`.

Rate (fires a week), first that applies: the task's own cron; for a task
fired by a workflow (`fired_by` in evals/automatic-spend.yml, matched by
task name), that
workflow's cron thinned to its cadence; zero for a task with no fire on
record; else the fires in the ledger over `--window-days`.
Cost per fire: the median of the fire ledger's costs for that task
(`--fires`, repeatable JSONL, the routine fire ledger's schema), over only
the fires served by the task's current model (the owner, 2026-11-15: tasks moved
to their right models days ago, so older fires on another model misprice
them). The current model is the one that served the newest fire since the
task was last edited (`updated_at`); with no fire since, the task's set
`model`; with none set, the newest fire's. A set model that a later fire did
not use is flagged `model_mismatch` (a project-made task runs its project's
model whatever its page says). A job with no measured cost is listed under
`unmeasured`, never guessed.

Points per fire (approximate weekly-allowance points, the pages' unit): each
fire's token counts by model priced with the weight table
evals/usage-weights.lock pins (harness/allowance_points.py), a fire with no
token counts at evals/budget.yml `legacy_usd_per_point`; the median over the
same current-model fires. Dollars stay beside them for reference.

Loop membership: every job is marked `in_loop` true (part of the continuous
improvement system) or false, from its category's `in_loop` (`other_in_loop` for a job no category
matches) unless a regex in `outside_loop` or `inside_loop` names it. A job
left `null` is listed under `loop_unassigned`. Totals split meter spend by it.

Lanes: `meter` (the subscription's weekly meter, which the forecast's
non-eval points come from), `eval_cap` (already inside the eval cap),
`api` (Anthropic API dollars, no meter), `actions_only` (GitHub Actions
minutes, counted as $0).

Usage:
  python3 scripts/automatic_spend.py --triggers t.json [--triggers more.json] \\
      --routines routines.json --fires routine-fires.jsonl \\
      --workflows-root wf/ --wsl-automation wsl-automation/ \\
      --as-of 2026-11-15T18:00:00Z --out-json automatic-spend.json
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "harness"))

import allowance_points  # noqa: E402
import budget as budget_file  # noqa: E402

#: Lexical markers in a workflow file (tokens, not code shape).
FIRES_ROUTINE = re.compile(r"claude_code/routines|_FIRE_BEARER\b")
SPENDS_API = re.compile(r"ANTHROPIC_API_KEY|anthropic_api_key|api\.anthropic\.com/v1/oauth/token")
DISPATCHES_EVAL_FIRE = re.compile(r"gh workflow run routine-eval-fire\.yml")
RUNS_CLAUDE = re.compile(r"""(?:\bclaude|"\$claude_bin"|\$\{?claude_bin\}?)\s+-p\b""")
#: Events a person starts; a workflow with only these runs on no schedule or event.
MANUAL_EVENTS = {"workflow_dispatch", "workflow_call"}


# --- cron -----------------------------------------------------------------

def _field(spec: str, lo: int, hi: int) -> set:
    out = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = b = int(part)
            if step != 1:
                b = hi
        out.update(range(a, b + 1, step))
    return out


def cron_fires_per_week(expr: str) -> float:
    """Average fires a week of a five-field cron line, over 52 whole weeks
    (a `CRON_TZ=` prefix is dropped: a zone moves fires, not their count).
    Day of month and day of week both restricted means either matches."""
    fields = expr.split()
    if fields and fields[0].startswith("CRON_TZ="):
        fields = fields[1:]
    if len(fields) != 5:
        raise ValueError(f"not a five-field cron line: {expr!r}")
    minute, hour, dom, month, dow = fields
    per_day = len(_field(minute, 0, 59)) * len(_field(hour, 0, 23))
    doms, months = _field(dom, 1, 31), _field(month, 1, 12)
    dows = {d % 7 for d in _field(dow, 0, 7)}
    start = date(2026, 1, 5)  # a Monday; any fixed year gives the same average
    days = 0
    for i in range(364):
        d = start + timedelta(days=i)
        if d.month not in months:
            continue
        dom_ok, dow_ok = d.day in doms, (d.isoweekday() % 7) in dows
        if dom != "*" and dow != "*":
            days += dom_ok or dow_ok
        else:
            days += dom_ok and dow_ok
    return per_day * days / 52


def cadence_fires_per_week(crons: list, cadence_hours: float) -> float:
    """Fires a week of a workflow whose cron lines each name a cadence slot
    and which fires a line only when that slot is at least `cadence_hours`
    (fleet-worker-fire.yml): taking lines rarest first, a line is kept while
    the kept lines together still fire no more often than the cadence."""
    total = 0.0
    for rate in sorted(cron_fires_per_week(c) for c in crons):
        if rate and 168 / (total + rate) >= cadence_hours - 1e-9:
            total += rate
        else:
            break
    return total


# --- sources --------------------------------------------------------------

def load_triggers(paths: list, routines: list) -> dict:
    names = {(r.get("source") or {}).get("id"): r.get("name") for r in routines
             if (r.get("source") or {}).get("kind") == "trigger"}
    out = {}
    for path in paths:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = doc.get("data", doc) if isinstance(doc, dict) else doc
        if isinstance(rows, dict):
            rows = [dict(v, id=k) for k, v in rows.items()]
        for row in rows:
            tid = row.get("id")
            if not tid:
                continue
            merged = dict(out.get(tid, {}))
            merged.update({k: v for k, v in row.items() if v not in (None, "")})
            merged.setdefault("name", names.get(tid) or tid)
            out[tid] = merged
    return out


def load_fires(paths: list) -> list:
    rows = []
    for path in paths:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    seen, out = set(), []
    for r in rows:
        if r.get("session_id") in seen:
            continue
        seen.add(r.get("session_id"))
        out.append(r)
    return out


def _cost(row: dict):
    for k in ("total_cost_usd", "session_usage_cost_usd", "cost_usd"):
        if isinstance(row.get(k), (int, float)):
            return float(row[k])
    return None


def fire_points(row: dict, legacy_usd_per_point=None, scale=1, table_id=None):
    """One fire's approximate allowance points from its token counts by
    model (harness/allowance_points.py), its dollars at
    `legacy_usd_per_point` when it has none; None when neither prices it.
    A scheduled task's cost per fire looks forward, so every fire is priced at
    `table_id`, the current table without it, whenever it fired."""
    estimate = allowance_points.estimate_session(row.get("models"), _cost(row),
                                                 legacy_usd_per_point, scale=scale,
                                                 table_id=table_id)
    return None if estimate["unpriced_roles"] else estimate["points"]


def _when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def scheduler_crons(github: Path) -> dict:
    """{workflow file: its cron lines} from a checkout's `.github/scheduler.yml`
    and `.github/scheduler.d/*.yml`, where the fleet's workflow scheduler
    (aws-estate docs/scheduler.md) keeps the schedule of a workflow it
    dispatches; such a workflow has no `on: schedule` of its own. A file that
    cannot be read raises: skipping it would read as "never runs"."""
    out: dict = {}
    for path in [github / "scheduler.yml", *sorted((github / "scheduler.d").glob("*.y*ml"))]:
        if not path.is_file():
            continue
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for name, entry in doc.items():
                out.setdefault(name, []).extend(s["cron"] for s in entry["schedules"])
        except (yaml.YAMLError, AttributeError, KeyError, TypeError) as exc:
            raise ValueError(f"{path.name}: not a workflow scheduler file") from exc
    return out


def scan_workflows(root: Path) -> list:
    """One row per workflow that runs on a schedule (its own, or the workflow
    scheduler's: `scheduler_crons`) or an event."""
    out = []
    scheduled: dict = {}
    for path in sorted(root.glob("*/.github/workflows/*.y*ml")):
        repo = path.parts[-4]
        if repo not in scheduled:
            scheduled[repo] = scheduler_crons(path.parents[1])
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            doc = yaml.safe_load(text) or {}
        except yaml.YAMLError:
            continue
        on = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None
        events = [on] if isinstance(on, str) else list(on or [])
        auto = {e for e in events if e not in MANUAL_EVENTS}
        dispatched = scheduled[repo].get(path.name, [])
        if dispatched:
            auto.add("schedule")
        if not auto:
            continue
        crons = [c.get("cron") for c in (on.get("schedule") or [])] \
            if isinstance(on, dict) and isinstance(on.get("schedule"), list) else []
        out.append({"repo": repo, "file": path.name, "name": doc.get("name") or path.name,
                    "events": sorted(auto), "crons": [c for c in crons if c] + dispatched,
                    "fires_routine": bool(FIRES_ROUTINE.search(text)),
                    "spends_api": bool(SPENDS_API.search(text)),
                    "dispatches_eval_fire": bool(DISPATCHES_EVAL_FIRE.search(text))})
    return out


def scan_workstation_tasks(checkout: Path) -> list:
    """Workstation scheduled tasks from register-tasks.ps1's parameter defaults:
    `$<Key>TaskName = '<name>'` with `$<Key>Time` (daily, or weekly when the
    parameter help says so) or `$<Key>IntervalMinutes`."""
    ps1 = (checkout / "scripts" / "register-tasks.ps1").read_text(encoding="utf-8")
    defaults = {k: a or b for k, a, b in
                re.findall(r"\[(?:string|int)\]\$(\w+)\s*=\s*(?:'([^']*)'|(\d+))", ps1)}
    out = []
    for key, name in defaults.items():
        if not key.endswith("TaskName"):
            continue
        stem = key[: -len("TaskName")]
        help_text = re.search(rf"\.PARAMETER {stem}Time\s+(.*?)(?:\n\.PARAMETER|\Z)", ps1, re.S)
        if f"{stem}Time" in defaults:
            weekly = bool(help_text and re.search(r"\bweekly\b", help_text.group(1), re.I))
            per_week = 1.0 if weekly else 7.0
        elif f"{stem}IntervalMinutes" in defaults:
            per_week = 7 * 24 * 60 / max(1, int(defaults[f"{stem}IntervalMinutes"]))
        else:
            per_week = None
        kebab = re.sub(r"(?<!^)(?=[A-Z])", "-", stem).lower()
        scripts = sorted((checkout / "scripts").glob(f"*{kebab}*.sh"))
        runs_claude = any(RUNS_CLAUDE.search(p.read_text(encoding="utf-8", errors="replace"))
                          for p in scripts)
        out.append({"name": name, "fires_per_week": per_week, "runs_claude": runs_claude,
                    "scripts": [p.name for p in scripts]})
    return out


# --- breakdown ------------------------------------------------------------

def _utc(value):
    """An aware UTC datetime from an ISO string (naive read as UTC), else None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def current_model_costs(rows: list, trigger: dict | None = None):
    """(model, costs on it, fires on other models, mismatch) for one task.

    See the module docstring for which model is current. A ledger with no
    model recorded and no set model keeps every cost."""
    trigger = trigger or {}
    set_model = trigger.get("model") or (trigger.get("derived_state") or {}).get("model") or None
    edited = _utc(trigger.get("updated_at"))
    # Only fires with a model and a readable time can say which model is current.
    dated = sorted((r for r in rows if r.get("last_served_model") and _utc(r.get("fired_at"))),
                   key=lambda r: _utc(r["fired_at"]))
    since = [r for r in dated if edited is None or _utc(r["fired_at"]) >= edited]
    if since:
        model = since[-1]["last_served_model"]
    elif set_model:
        model = set_model
    else:
        model = dated[-1]["last_served_model"] if dated else None
    mismatch = bool(set_model and since and model != set_model)
    keep = [r for r in rows if model is None or r.get("last_served_model") == model]
    costs = [c for c in (_cost(r) for r in keep) if c is not None]
    return model, costs, len(rows) - len(keep), mismatch


def loop_membership(name: str, category: str, config: dict, extra: str = ""):
    """True, False or None (unassigned): is this job part of the loop?"""
    def hit(key):
        return any(re.search(m, name, re.I) or (extra and re.search(m, extra, re.I))
                   for m in config.get(key) or [])
    if hit("outside_loop"):
        return False
    if hit("inside_loop"):
        return True
    for c in config["categories"]:
        if c["id"] == category:
            return c.get("in_loop")
    return config.get("other_in_loop")


def categorize(name: str, categories: list, extra: str = "") -> str:
    for c in categories:
        if any(re.search(m, name, re.I) or (extra and re.search(m, extra, re.I))
               for m in c["match"]):
            return c["id"]
    return "other"


def _meter(jobs: list, in_loop, key: str = "usd_per_week") -> float:
    return sum(j[key] or 0.0 for j in jobs
               if j["lane"] == "meter" and j["in_loop"] is in_loop)


def _weekly(rate, per_fire):
    return 0.0 if rate == 0 else None if rate is None or per_fire is None else rate * per_fire


def breakdown(config: dict, triggers: dict, fires: list, workflows: list,
              workstation_tasks: list, now: datetime, window_days: int,
              legacy_usd_per_point=None, scale=1, table_id=None) -> dict:
    """The breakdown document. `legacy_usd_per_point` prices a fire with no
    token counts (evals/budget.yml); without it such a fire has no points.
    `scale` is the budget's `allowance_scale`, so points are of the plan's week.
    `table_id` is the weight table every fire is priced at (the current one
    without it; see `fire_points`)."""
    cats = config["categories"]
    fired_by = config.get("fired_by") or {}
    eval_cap = config.get("eval_cap_triggers") or []
    eval_api = set(config.get("eval_api_workflows") or [])
    since = now - timedelta(days=window_days)
    by_trigger: dict = {}
    for r in fires:
        by_trigger.setdefault(r.get("trigger_id"), []).append(r)
    wf_by_path = {f"{w['repo']}/{w['file']}": w for w in workflows}
    jobs = []

    for tid, t in sorted(triggers.items()):
        if t.get("enabled") is False:
            continue
        rows = by_trigger.get(tid, [])
        model, costs, dropped, mismatch = current_model_costs(rows, t)
        cron = t.get("cron_expression") or ""
        if cron:
            rate, rate_source = cron_fires_per_week(cron), "cron"
        elif (spec := next((v for k, v in fired_by.items()
                            if re.search(k, t["name"], re.I)), None)):
            w = wf_by_path.get(spec["workflow"])
            if w is None:
                rate, rate_source = None, f"firing workflow {spec['workflow']} not scanned"
            else:
                cad = spec.get("cadence_hours")
                rate = cadence_fires_per_week(w["crons"], cad) if cad \
                    else sum(cron_fires_per_week(c) for c in w["crons"])
                rate_source = f"{spec['workflow']} cron" + (f", every {cad} h" if cad else "")
        elif not t.get("last_run") and not rows:
            rate, rate_source = 0.0, "never fired"
        else:
            recent = [r for r in rows if (_utc(r.get("fired_at")) or now) >= since]
            rate = len(recent) * 7 / window_days
            rate_source = f"ledger fires in {window_days} days"
        per_fire = statistics.median(costs) if costs else None
        current = [r for r in rows if model is None or r.get("last_served_model") == model]
        points = [p for p in (fire_points(r, legacy_usd_per_point, scale, table_id) for r in current)
                  if p is not None]
        points_per_fire = statistics.median(points) if points else None
        lane = "eval_cap" if any(re.search(m, t["name"], re.I) for m in eval_cap) else "meter"
        cat = categorize(t["name"], cats)
        jobs.append({"kind": "scheduled task", "id": tid, "name": t["name"],
                     "category": cat, "in_loop": loop_membership(t["name"], cat, config),
                     "lane": lane, "model": model,
                     "fires_per_week": rate, "rate_source": rate_source,
                     "usd_per_fire": per_fire, "cost_fires": len(costs),
                     "cost_fires_other_model": dropped, "model_mismatch": mismatch,
                     "usd_per_week": _weekly(rate, per_fire),
                     "points_per_fire": points_per_fire, "points_fires": len(points),
                     "points_per_week": _weekly(rate, points_per_fire)})

    for w in workflows:
        path = f"{w['repo']}/{w['file']}"
        rate = sum(cron_fires_per_week(c) for c in w["crons"]) if w["crons"] else None
        if w["fires_routine"]:
            # Its cost is the scheduled task's; listed so nothing is hidden.
            lane, usd = "fires_scheduled_task", 0.0
        elif w["dispatches_eval_fire"] or path in eval_api:
            lane, usd = "eval_cap", None
        elif w["spends_api"]:
            lane, usd = "api", None
        else:
            lane, usd = "actions_only", 0.0
        cat = categorize(w["name"], cats, path)
        jobs.append({"kind": "workflow", "id": path, "name": w["name"], "category": cat,
                     "in_loop": loop_membership(w["name"], cat, config, path), "lane": lane,
                     "events": w["events"], "fires_per_week": rate,
                     "rate_source": "cron" if w["crons"] else "events only",
                     "usd_per_fire": None, "usd_per_week": usd,
                     "points_per_fire": None, "points_per_week": usd})

    for b in workstation_tasks:
        lane = "meter" if b["runs_claude"] else "actions_only"
        cat = categorize(b["name"], cats)
        jobs.append({"kind": "workstation task", "id": b["name"], "name": b["name"], "category": cat,
                     "in_loop": loop_membership(b["name"], cat, config), "lane": lane,
                     "fires_per_week": b["fires_per_week"], "rate_source": "register-tasks.ps1",
                     "usd_per_fire": None, "local_only": lane == "actions_only",
                     "usd_per_week": 0.0 if lane == "actions_only" else None,
                     "points_per_fire": None,
                     "points_per_week": 0.0 if lane == "actions_only" else None})

    labels = {c["id"]: c["label"] for c in cats}
    labels["other"] = "Other automatic jobs"
    out_cats = []
    for cid in [c["id"] for c in cats] + ["other"]:
        members = [j for j in jobs if j["category"] == cid]
        if not members:
            continue
        lanes: dict = {}
        meter_points = 0.0
        for j in members:
            if j["usd_per_week"] is not None:
                lanes[j["lane"]] = lanes.get(j["lane"], 0.0) + j["usd_per_week"]
            if j["lane"] == "meter" and j["points_per_week"] is not None:
                meter_points += j["points_per_week"]
        out_cats.append({"id": cid, "label": labels[cid], "jobs": len(members),
                         "usd_per_week_by_lane": lanes,
                         "meter_usd_per_week": lanes.get("meter", 0.0),
                         "loop_meter_usd_per_week": _meter(members, True),
                         "outside_loop_meter_usd_per_week": _meter(members, False),
                         "meter_points_per_week": meter_points,
                         "loop_meter_points_per_week": _meter(members, True, "points_per_week"),
                         "outside_loop_meter_points_per_week": _meter(members, False, "points_per_week"),
                         "unmeasured": sorted(j["name"] for j in members
                                              if j["usd_per_week"] is None
                                              and j["lane"] in ("meter", "api"))})
    meter = sum(c["meter_usd_per_week"] for c in out_cats)
    return {
        "schema": 1, "as_of": now.isoformat(), "window_days": window_days,
        "notes": ["GitHub Actions minutes are counted as $0 (lane actions_only).",
                  "lane meter adds to the forecast's non-eval points; eval_cap is "
                  "already inside the eval cap; api is Anthropic API dollars, no meter.",
                  "points_* are approximate weekly-allowance points from each fire's "
                  "token counts by type (harness/allowance_points.py); usd_* are "
                  "API-equivalent dollars, for reference.",
                  "A job under `unmeasured` has no recorded cost and adds nothing."],
        "meter_usd_per_week": meter,
        "loop_meter_usd_per_week": _meter(jobs, True),
        "outside_loop_meter_usd_per_week": _meter(jobs, False),
        "meter_points_per_week": sum(c["meter_points_per_week"] for c in out_cats),
        "loop_meter_points_per_week": _meter(jobs, True, "points_per_week"),
        "outside_loop_meter_points_per_week": _meter(jobs, False, "points_per_week"),
        "loop_unassigned": sorted(j["name"] for j in jobs if j["in_loop"] is None),
        "categories": out_cats,
        "jobs": jobs,
        "unmeasured": sorted(j["name"] for j in jobs
                             if j["usd_per_week"] is None and j["lane"] in ("meter", "api")),
    }


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--config", type=Path, default=REPO_ROOT / "evals" / "automatic-spend.yml")
    p.add_argument("--triggers", type=Path, action="append", default=[])
    p.add_argument("--routines", type=Path, default=None,
                   help="the dashboard's config/routines.json, for task names")
    p.add_argument("--fires", type=Path, action="append", default=[],
                   help="routine fire ledger (JSONL); repeatable")
    p.add_argument("--workflows-root", type=Path, default=None)
    p.add_argument("--wsl-automation", type=Path, default=None)
    p.add_argument("--window-days", type=int, default=14)
    p.add_argument("--as-of", required=True)
    p.add_argument("--out-json", type=Path, required=True)
    args = p.parse_args(argv)
    now = _when(args.as_of)
    now = (now if now.tzinfo else now.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    routines = json.loads(args.routines.read_text(encoding="utf-8")) if args.routines else []
    doc = breakdown(config, load_triggers(args.triggers, routines), load_fires(args.fires),
                    scan_workflows(args.workflows_root) if args.workflows_root else [],
                    scan_workstation_tasks(args.wsl_automation) if args.wsl_automation else [],
                    now, args.window_days,
                    budget_file.load_budget().get(budget_file.LEGACY_RATE),
                    budget_file.allowance_scale(budget_file.load_budget()))
    args.out_json.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    for c in doc["categories"]:
        print(f"{c['label']}: about {c['meter_points_per_week']:.1f} points/wk "
              f"(${c['meter_usd_per_week']:.0f}), {c['jobs']} jobs"
              + (f", unmeasured: {', '.join(c['unmeasured'])}" if c["unmeasured"] else ""))
    print(f"total meter about {doc['meter_points_per_week']:.1f} points/wk: "
          f"{doc['loop_meter_points_per_week']:.1f} in the loop, "
          f"{doc['outside_loop_meter_points_per_week']:.1f} outside it")
    if doc["loop_unassigned"]:
        print(f"not marked in or out of the loop: {len(doc['loop_unassigned'])} jobs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
