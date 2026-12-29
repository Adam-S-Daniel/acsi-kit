#!/usr/bin/env python3
"""Evals only when needed (the owner, 2026-12-29; docs/decisions/0020): what may
run while evals/on-demand.yml's `mode` is `on-demand`.

`load_policy` and `load_requests` read evals/on-demand.yml and
evals/requests.yml strictly: a missing file, an unknown key or a bad value is
an OnDemandError, never a default. `open_requests` are the requests that have
not lapsed. `new_models` are the roster's Opus and Sonnet arms seated since the
policy's `seated_from` and not in the roster's first version (what the kit
shipped is not new), each with the one account week its raised limit applies
to; the seating is the first commit of evals/roster.yml on the default branch
that names the model, so it needs a full checkout. Without one the planner
stops and the guard keeps the ordinary limit (`weekly_limit`). `idle` says
whether there is anything an eval could run for at all.

`python3 scripts/on_demand.py mode` prints `continuous=true|false`, which the
workflows and routines whose work is off in on-demand mode read first (also to
$GITHUB_OUTPUT). `python3 scripts/on_demand.py idle` prints `idle=true|false`.
Either exits 1 on a file it cannot read, so a broken switch starts nothing."""

import argparse
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "harness"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import account_week  # noqa: E402

POLICY = Path("evals") / "on-demand.yml"
REQUESTS = Path("evals") / "requests.yml"
ROSTER = "evals/roster.yml"
MODES = ("on-demand", "continuous")
PURPOSES = ("removal", "rewrite")
TIERS = ("opus", "sonnet")
WEEK = timedelta(days=7)
POLICY_KEYS = {"mode", "weekly_points", "request_days", "credit_first_days", "new_model"}
NEW_MODEL_KEYS = {"tiers", "seated_from", "raised_points", "min_days_left", "setup_fixture",
                  "skills_at_a_time", "compare_after_days"}
REQUEST_KEYS = {"purpose", "asked_on", "reason", "link"}
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
FIXTURE_RE = re.compile(r"evals/[a-z0-9][a-z0-9/-]{0,199}")
MODEL_RE = re.compile(r"claude-(?P<tier>[a-z]+)-[0-9][0-9a-z-]*")


class OnDemandError(Exception):
    """An unusable policy, request list or roster history (fixed text and key
    names only)."""


@dataclass(frozen=True)
class NewModelPolicy:
    tiers: tuple[str, ...]
    seated_from: datetime
    raised_points: float
    min_days_left: int
    setup_fixture: str
    skills_at_a_time: int
    compare_after_days: int


@dataclass(frozen=True)
class Policy:
    mode: str
    weekly_points: float
    request_days: int
    credit_first_days: int
    new_model: NewModelPolicy

    @property
    def on(self) -> bool:
        """Whether evals run only when needed."""
        return self.mode == "on-demand"


@dataclass(frozen=True)
class Request:
    kind: str  # "skill" or "guidance", as the planner names a subject
    subject: str
    purpose: str
    asked_on: date
    reason: str
    link: str


@dataclass(frozen=True)
class NewModel:
    model: str
    seated: datetime
    week: datetime  # the start of the one account week with the raised limit

    def in_week(self, now: datetime) -> bool:
        return self.week <= now < self.week + WEEK


def _read(path: Path, name: str) -> dict:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise OnDemandError(f"{name} is missing or unreadable") from exc
    if not isinstance(doc, dict):
        raise OnDemandError(f"{name} is not a mapping")
    return doc


def _whole(doc: dict, low: int, high: int, key: str) -> int:
    value = doc[key]
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise OnDemandError(f"on-demand.yml: {key} must be a whole number, {low} to {high}")
    return value


def _points(doc: dict, key: str, high: float) -> float:
    value = doc[key]
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 < value <= high:
        raise OnDemandError(f"on-demand.yml: {key} must be over 0 and at most {high:g} points")
    return float(value)


def load_policy(root: Path = REPO_ROOT) -> Policy:
    """evals/on-demand.yml under `root`, validated. Neither limit may pass the
    loop's own `weekly_cap` (evals/budget.yml)."""
    import budget  # noqa: PLC0415
    doc = _read(root / POLICY, "on-demand.yml")
    if set(doc) != POLICY_KEYS:
        raise OnDemandError(f"on-demand.yml: the keys must be {', '.join(sorted(POLICY_KEYS))}")
    if doc["mode"] not in MODES:
        raise OnDemandError(f"on-demand.yml: mode must be one of {', '.join(MODES)}")
    new = doc["new_model"]
    if not isinstance(new, dict) or set(new) != NEW_MODEL_KEYS:
        raise OnDemandError("on-demand.yml: the new_model keys must be "
                            f"{', '.join(sorted(NEW_MODEL_KEYS))}")
    tiers = new["tiers"]
    if not isinstance(tiers, list) or not tiers or any(t not in TIERS for t in tiers):
        raise OnDemandError(f"on-demand.yml: tiers must list some of {', '.join(TIERS)}")
    try:
        seated = datetime.fromisoformat(str(new["seated_from"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise OnDemandError("on-demand.yml: seated_from is not a time") from exc
    if seated.tzinfo is None:
        raise OnDemandError("on-demand.yml: seated_from has no time zone")
    fixture = new["setup_fixture"]
    if not isinstance(fixture, str) or not FIXTURE_RE.fullmatch(fixture):
        raise OnDemandError("on-demand.yml: setup_fixture must be a path under evals/")
    try:
        cap = budget.load_budget(root / "evals" / "budget.yml")["weekly_cap"] * 100
    except budget.BudgetError as exc:
        raise OnDemandError(f"on-demand.yml: the loop's own cap is unreadable ({exc})") from exc
    weekly = _points(doc, "weekly_points", cap)
    raised = _points(new, "raised_points", cap)
    if raised < weekly:
        raise OnDemandError("on-demand.yml: new_model.raised_points is below weekly_points")
    request_days = _whole(doc, 1, 90, "request_days")
    compare = _whole(new, 7, 89, "compare_after_days")
    if compare >= request_days:
        raise OnDemandError("on-demand.yml: compare_after_days must be under request_days, "
                            "or the comparison is never filed")
    return Policy(
        mode=doc["mode"], weekly_points=weekly,
        request_days=request_days,
        credit_first_days=_whole(doc, 0, 14, "credit_first_days"),
        new_model=NewModelPolicy(
            tiers=tuple(tiers), seated_from=seated, raised_points=raised,
            min_days_left=_whole(new, 1, 7, "min_days_left"), setup_fixture=fixture,
            skills_at_a_time=_whole(new, 1, 50, "skills_at_a_time"),
            compare_after_days=compare))


def load_requests(root: Path = REPO_ROOT) -> list[Request]:
    """evals/requests.yml under `root`, validated: every row, lapsed ones too."""
    doc = _read(root / REQUESTS, "requests.yml")
    if set(doc) != {"requests"} or not isinstance(doc["requests"], list):
        raise OnDemandError("requests.yml: the one key must be `requests`, a list")
    out: list[Request] = []
    for number, row in enumerate(doc["requests"], 1):
        def bad(what: str, number: int = number) -> OnDemandError:
            return OnDemandError(f"requests.yml: row {number}: {what}")
        if not isinstance(row, dict) or set(row) not in (REQUEST_KEYS | {"skill"},
                                                         REQUEST_KEYS | {"section"}):
            raise bad("needs `skill` or `section`, and "
                      f"{', '.join(sorted(REQUEST_KEYS))}")
        kind = "skill" if "skill" in row else "guidance"
        subject = row["skill"] if kind == "skill" else row["section"]
        if not isinstance(subject, str) or not NAME_RE.fullmatch(subject):
            raise bad("the subject is not a name")
        if row["purpose"] not in PURPOSES:
            raise bad(f"purpose must be one of {', '.join(PURPOSES)}")
        try:
            asked = date.fromisoformat(str(row["asked_on"]))
        except ValueError as exc:
            raise bad("asked_on is not a date") from exc
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            raise bad("reason is empty")
        if not isinstance(row["link"], str) or not row["link"].startswith("https://"):
            raise bad("link is not an https URL")
        if any((r.kind, r.subject) == (kind, subject) for r in out):
            raise bad("the subject is listed twice")
        out.append(Request(kind, subject, row["purpose"], asked, row["reason"], row["link"]))
    return out


def open_requests(requests: list[Request], policy: Policy, now: datetime) -> list[Request]:
    """The requests that have not lapsed. One dated ahead by up to a day (the
    asker's clock) is open; one further ahead is not."""
    today = now.date()
    return [r for r in requests
            if timedelta(days=-1) <= today - r.asked_on <= timedelta(days=policy.request_days)]


def requested(root: Path, now: datetime) -> set[tuple[str, str]] | None:
    """{(kind, subject)} with an open request, or None in continuous mode,
    where a verdict acts without one."""
    policy = load_policy(root)
    if not policy.on:
        return None
    return {(r.kind, r.subject) for r in open_requests(load_requests(root), policy, now)}


def raised_week(seated: datetime, min_days_left: int) -> datetime:
    """The start of the one account week a model seated at `seated` raises the
    limit for."""
    week = account_week.scheduled_week_start(seated)
    return week if week + WEEK - seated >= timedelta(days=min_days_left) else week + WEEK


def _roster_ids(text: str) -> set[str]:
    return {arm["id"] for arm in yaml.safe_load(text)["arms"]}


def new_models(policy: Policy, root: Path = REPO_ROOT) -> list[NewModel]:
    """The current roster's new arms (module docstring), oldest seating first.
    OnDemandError when the roster's history cannot be read."""
    import plan_week  # noqa: PLC0415 - it imports this module's callers
    try:
        versions = plan_week.history_versions(root, ROSTER, _roster_ids)
    except plan_week.PlanError as exc:
        raise OnDemandError("the roster's history is unreadable (a shallow checkout?)") from exc
    first: dict[str, datetime] = {}
    for when, ids in versions:
        for model in ids:
            first.setdefault(model, when.astimezone(timezone.utc))
    try:
        seated = _roster_ids((root / ROSTER).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError) as exc:
        raise OnDemandError("roster.yml is unreadable") from exc
    found = []
    for model in seated - set(versions[0][1]):
        match = MODEL_RE.fullmatch(model)
        when = first.get(model)
        if match and match["tier"] in policy.new_model.tiers and when is not None \
                and when >= policy.new_model.seated_from:
            found.append(NewModel(model, when, raised_week(when, policy.new_model.min_days_left)))
    return sorted(found, key=lambda m: (m.seated, m.model))


def weekly_limit(policy: Policy, models: list[NewModel], now: datetime) -> float:
    """The points evals may use in `now`'s account week."""
    raised = any(m.in_week(now) for m in models)
    return policy.new_model.raised_points if raised else policy.weekly_points


def recent_models(policy: Policy, models: list[NewModel], now: datetime) -> list[NewModel]:
    """The new models whose batch, or what follows from it, may still run:
    `request_days` from the seating or the end of the raised week, if later."""
    return [m for m in models
            if m.seated <= now < max(m.seated + timedelta(days=policy.request_days),
                                     m.week + WEEK)]


def idle(root: Path, now: datetime) -> bool:
    """Whether on-demand mode has nothing to run an eval for: no open request
    and no recent new model."""
    policy = load_policy(root)
    if not policy.on:
        return False
    if open_requests(load_requests(root), policy, now):
        return False
    return not recent_models(policy, new_models(policy, root), now)


def credit_first_until(request: Request, policy: Policy) -> datetime:
    """Until when the monthly API credit has first call on a request."""
    return datetime.combine(request.asked_on, time.min, timezone.utc) \
        + timedelta(days=policy.credit_first_days + 1)


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("command", choices=("mode", "idle"))
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    try:
        if args.command == "mode":
            line = f"continuous={'false' if load_policy(args.root).on else 'true'}"
        else:
            line = f"idle={'true' if idle(args.root, now or datetime.now(timezone.utc)) else 'false'}"
    except OnDemandError as exc:
        print(f"::error::{exc}")
        return 1
    print(line)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(line + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
