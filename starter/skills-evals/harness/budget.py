"""The weekly allowance budget: `evals/budget.yml`, read and validated (#68).

One reader for the three layers that enforce the owner's weekly cap decision
(https://github.com/Adam-S-Daniel/skills-evals/issues/68#issuecomment-6097945979;
the cap itself is `weekly_cap` in evals/budget.yml): run_eval's in-run stop,
scripts/allowance_guard.py's pre-fire check, and the weekly planner
(scripts/plan_week.py) through the guard. Every
value is a fraction of the subscription's weekly allowance, read the way the
CLI's meter reports it (`unifiedWindows.seven_day.utilization`, 0 to 1).

Strict, because a typo here is a spending decision nobody made: exactly the
four fraction keys plus `legacy_usd_per_point` (and the optional
`stop_when_session_above` and `loop_jobs_estimate`), no duplicates, each fraction a finite number above
0 and at most 1 (a bool is not a number), and `per_run_cap` no larger than
`weekly_cap`. A
problem is a BudgetError whose message names the key and the rule, never a
value from the file.

`claude_plan` names the subscription the meter belongs to, and decides
whether the 5-hour stop applies at all (`FIVE_HOUR_WINDOW`): required on a
plan Anthropic documents a 5-hour window for, refused on one it documents
none for. `working_hours` (optional) lowers that stop while the owner works,
and for the 5 hours before, so the loop does not hand the owner a nearly
spent window when their day starts.
"""

from __future__ import annotations

import math
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

#: The committed budget, beside the roster and the schedule.
DEFAULT_BUDGET = Path(__file__).resolve().parent.parent / "evals" / "budget.yml"
KEYS = ("weekly_cap", "per_run_cap", "per_run_overrun", "stop_when_account_above")
#: Keys a budget may leave out. `stop_when_session_above` (skills-evals#921)
#: is the same kind of stop as `stop_when_account_above`, read from the CLI's
#: 5-hour window (`unifiedWindows.five_hour.utilization`): a smaller plan's
#: sweep can use up a whole 5-hour window long before the week's meter moves
#: much. Absent, the 5-hour window is not read.
#: `loop_jobs_estimate` is what the loop's own scheduled tasks are expected to
#: use in a week, for an account that has not measured it or measures it
#: weekly: the allowance guard reserves it until spend/weekly.json carries a
#: `loop_jobs` block, and the larger of the two once that block is stale
#: (scripts/allowance_guard.py, "Loop reserve estimate"). Absent, the guard
#: refuses in both cases.
LOOP_JOBS_ESTIMATE = "loop_jobs_estimate"
OPTIONAL_KEYS = ("stop_when_session_above", LOOP_JOBS_ESTIMATE)
#: The subscription plan (required): it decides whether the 5-hour stop
#: applies. Not a fraction, so not in KEYS.
PLAN_KEY = "claude_plan"
#: Optional: hours the owner works, when the 5-hour stop is lower.
WORKING_HOURS = "working_hours"
#: Whether each plan has a 5-hour usage window, per Anthropic's help center
#: as read on 2026-11-20. "yes": the budget must set
#: `stop_when_session_above`; "no": it must not (nor `working_hours`);
#: "unverified": only an account not yet verified has one, so the stop is
#: optional.
#:   pro, max5x: https://support.claude.com/en/articles/11145838 ("Pro and
#:     Max plans have a five-hour session limit and a weekly limit").
#:   ultra (formerly Max 20x): https://support.claude.com/en/articles/17728952
#:     ("Verified Ultra accounts don't have a five-hour limit. If your
#:     account isn't verified yet, a temporary limit applies.").
#:   team_standard, team_premium, enterprise_seat: per-seat limits on a
#:     five-hour session and a week,
#:     https://support.claude.com/en/articles/9797557 and /9266767.
#:   enterprise_usage: https://support.claude.com/en/articles/9797531
#:     ("Usage-based Enterprise plans ... have no plan or seat-level usage
#:     limits").
FIVE_HOUR_WINDOW = {"pro": "yes", "max5x": "yes", "ultra": "unverified",
                    "team_standard": "yes", "team_premium": "yes",
                    "enterprise_seat": "yes", "enterprise_usage": "no"}
#: How many points of the plan's own week one point of an Ultra week is: the
#: usage-weights table (evals/usage-weights.lock) was measured on one Ultra
#: account, so its estimates are Ultra points, while the budget's fractions
#: and the meter deltas are of the account's own week. Weekly ratios from
#: Anthropic's published multipliers, read 2026-11-21, not measurements (the
#: weight table's own data is one Ultra account):
#:   ultra: "includes 10 times the Pro plan's usage every week"
#:     (https://support.claude.com/en/articles/17728952), so Pro is 10.
#:   max5x: "five times the Pro plan's usage every five hours and every week"
#:     (https://support.claude.com/en/articles/11049741), so 10 / 5 = 2.
#: The kit's retired points_per_usd sizing used 20 and 4, from the older
#: Max 20x naming. Only these plans are supported: the project runs on Claude
#: Pro and Max.
ALLOWANCE_SCALE = {"pro": 10, "max5x": 2, "ultra": 1}
#: How the explorer names those plans: (today's name, the name before
#: 2026-10-30 or None, the page that states its weekly use against Pro's).
#: Team and Enterprise seats are absent: their pages give a multiple of Pro's
#: use per session and none per week (read 2026-12-30).
PLAN_NAMES = {"ultra": ("Ultra", "Max 20x", "https://support.claude.com/en/articles/17728952"),
              "max5x": ("Max", "Max 5x", "https://support.claude.com/en/articles/11049741"),
              "pro": ("Pro", None, None)}
#: How long a 5-hour window lasts: a window opened this long before the
#: working day starts can still be open when it does.
SESSION_WINDOW = timedelta(hours=5)
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WORKING_HOURS_KEYS = ("timezone", "days", "start", "end", "session_stop")
#: The one key that is not a fraction of the week: dollars of API-equivalent
#: spend per point, used only for calls recorded without token counts
#: (harness/allowance_points.py prices everything else from tokens by type).
#: Optional (absent, such a call is left unpriced and the run falls back to
#: the meter, as before 2026-11-03); when present, a finite number above 0
#: with no upper bound, as dollars per point. The committed budget sets it.
LEGACY_RATE = "legacy_usd_per_point"
#: Optional: until this instant ("YYYY-MM-DDTHH:MM:SSZ") the allowance guard's
#: pace hold does not refuse eval fires (scripts/allowance_guard.py, "Pace
#: exception"). A date, not a switch, so it cannot be left on.
PACE_EXCEPTION = "evals_ahead_of_pace_until"
#: Optional: a dated window (`from`, `until`) in which eval fires are bounded
#: by the account's own meter alone, at this block's `stop_when_account_above`,
#: and not by `weekly_cap` (`cap_exception`; scripts/allowance_guard.py, "Cap
#: exception"). It is one push inside one allowance week, so it spans at most
#: a week and a reset the owner presses ends it.
CAP_EXCEPTION = "evals_past_weekly_cap"
CAP_EXCEPTION_KEYS = ("from", "until", "stop_when_account_above")
#: Optional in that block: true lets the loop's improve fires and its Loop
#: worker use the window too, at the same stop (`improve_exception`).
CAP_EXCEPTION_IMPROVE = "improve_fires"


def allowance_scale(budget) -> float:
    """The budget's `allowance_scale` (`ALLOWANCE_SCALE` of its plan), 1 for
    no budget or one built without a plan (an Ultra-table estimate)."""
    return (budget or {}).get("allowance_scale", 1)


class BudgetError(ValueError):
    """The budget file is missing, unreadable or breaks a rule."""


class _UniqueLoader(yaml.SafeLoader):
    """SafeLoader that refuses a repeated key, as plan_scheduled_evals does:
    PyYAML would otherwise keep the last one silently."""


def _mapping(loader, node):
    result = {}
    for key, value in loader.construct_pairs(node, deep=True):
        if not isinstance(key, str) or key in result:
            raise BudgetError("budget has a duplicate or non-string key")
        result[key] = value
    return result


_UniqueLoader.add_constructor("tag:yaml.org,2002:map", _mapping)


def parse_budget(text: str) -> dict:
    """The validated budget in `text`, or BudgetError: {key: float} for the
    fractions and `legacy_usd_per_point`, the `claude_plan` string, its
    `allowance_scale` (`ALLOWANCE_SCALE`), and, when set, the
    parsed `working_hours` (`_working_hours`), the `PACE_EXCEPTION`
    instant and the `CAP_EXCEPTION` window (`_cap_exception`)."""
    try:
        document = yaml.load(text, Loader=_UniqueLoader)
    except yaml.YAMLError:
        raise BudgetError("budget is not valid YAML") from None
    if not isinstance(document, dict):
        raise BudgetError("budget must be a mapping")
    unknown = sorted(set(document) - set(KEYS) - set(OPTIONAL_KEYS)
                     - {LEGACY_RATE, PLAN_KEY, WORKING_HOURS, PACE_EXCEPTION,
                        CAP_EXCEPTION})
    if unknown:
        raise BudgetError(f"budget has unknown keys {unknown}")
    missing = [key for key in KEYS if key not in document]
    if missing:
        raise BudgetError(f"budget is missing keys {missing}")
    budget = {}
    for key in (*KEYS, *(key for key in OPTIONAL_KEYS if key in document)):
        value = document[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or not 0 < value <= 1:
            raise BudgetError(f"budget {key} must be a number above 0 and at most 1")
        budget[key] = float(value)
    if LEGACY_RATE in document:
        rate = document[LEGACY_RATE]
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) \
                or not math.isfinite(rate) or rate <= 0:
            raise BudgetError(f"budget {LEGACY_RATE} must be a finite number above 0")
        budget[LEGACY_RATE] = float(rate)
    if PACE_EXCEPTION in document:
        budget[PACE_EXCEPTION] = _instant(document[PACE_EXCEPTION], PACE_EXCEPTION)
    if CAP_EXCEPTION in document:
        budget[CAP_EXCEPTION] = _cap_exception(document[CAP_EXCEPTION],
                                               budget["stop_when_account_above"])
    if budget["per_run_cap"] > budget["weekly_cap"]:
        raise BudgetError("budget per_run_cap must not exceed weekly_cap")
    _plan(document, budget)
    return budget


def _instant(value, key: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise BudgetError(f"budget {key} must be a quoted UTC time, "
                          "YYYY-MM-DDTHH:MM:SSZ") from None


def _cap_exception(value, stop: float) -> dict:
    """The validated `evals_past_weekly_cap` block: `from` before `until`, at
    most a week apart, and its own account stop, no lower than the plain one."""
    if not isinstance(value, dict) \
            or set(value) - {CAP_EXCEPTION_IMPROVE} != set(CAP_EXCEPTION_KEYS):
        raise BudgetError(f"budget {CAP_EXCEPTION} takes exactly the keys "
                          f"{', '.join(CAP_EXCEPTION_KEYS)} "
                          f"(and optionally {CAP_EXCEPTION_IMPROVE})")
    improve = value.get(CAP_EXCEPTION_IMPROVE, False)
    if not isinstance(improve, bool):
        raise BudgetError(f"budget {CAP_EXCEPTION}.{CAP_EXCEPTION_IMPROVE} must be true or false")
    start = _instant(value["from"], f"{CAP_EXCEPTION}.from")
    until = _instant(value["until"], f"{CAP_EXCEPTION}.until")
    if not timedelta(0) < until - start <= timedelta(weeks=1):
        raise BudgetError(f"budget {CAP_EXCEPTION}.until must be after from, "
                          "by at most a week")
    own = value["stop_when_account_above"]
    if isinstance(own, bool) or not isinstance(own, (int, float)) \
            or not math.isfinite(own) or not stop <= own <= 1:
        raise BudgetError(f"budget {CAP_EXCEPTION}.stop_when_account_above must be a number "
                          "at least the budget's stop_when_account_above and at most 1")
    return {"from": start, "until": until, "stop_when_account_above": float(own),
            CAP_EXCEPTION_IMPROVE: improve}


def _plan(document: dict, budget: dict) -> None:
    """Check `claude_plan` against the 5-hour stop and add it, and any
    `working_hours`, to `budget`."""
    plan = document.get(PLAN_KEY)
    if plan is None:
        raise BudgetError(f"budget is missing {PLAN_KEY} (one of "
                          f"{', '.join(FIVE_HOUR_WINDOW)}): it decides whether "
                          "the 5-hour stop applies")
    if plan not in FIVE_HOUR_WINDOW:
        raise BudgetError(f"budget {PLAN_KEY} must be one of {', '.join(FIVE_HOUR_WINDOW)}")
    if plan not in ALLOWANCE_SCALE:
        raise BudgetError(f"budget {PLAN_KEY} {plan} is not supported: this project "
                          f"supports only {', '.join(ALLOWANCE_SCALE)} "
                          "(harness/budget.py, ALLOWANCE_SCALE)")
    budget[PLAN_KEY] = plan
    budget["allowance_scale"] = ALLOWANCE_SCALE[plan]
    window = FIVE_HOUR_WINDOW[plan]
    stop = budget.get("stop_when_session_above")
    if window == "yes" and stop is None:
        raise BudgetError(f"budget {PLAN_KEY} {plan} has a 5-hour window: set "
                          "stop_when_session_above (harness/budget.py, FIVE_HOUR_WINDOW)")
    if window == "no" and (stop is not None or WORKING_HOURS in document):
        raise BudgetError(f"budget {PLAN_KEY} {plan} has no 5-hour window: remove "
                          f"stop_when_session_above and {WORKING_HOURS}")
    if WORKING_HOURS in document:
        if stop is None:
            raise BudgetError(f"budget {WORKING_HOURS} needs stop_when_session_above")
        budget[WORKING_HOURS] = _working_hours(document[WORKING_HOURS], stop)


def _clock(value, key: str) -> time:
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise BudgetError(f"budget {WORKING_HOURS}.{key} must be HH:MM")
    try:
        return time(int(value[:2]), int(value[3:]))
    except ValueError:
        raise BudgetError(f"budget {WORKING_HOURS}.{key} must be HH:MM") from None


def _working_hours(value, stop: float) -> dict:
    """The validated `working_hours` mapping: an IANA `timezone`, `days` from
    WEEKDAYS, `start` before `end` as HH:MM on the same day, and a
    `session_stop` fraction no higher than `stop_when_session_above`."""
    if not isinstance(value, dict):
        raise BudgetError(f"budget {WORKING_HOURS} must be a mapping")
    unknown = sorted(set(value) - set(WORKING_HOURS_KEYS))
    missing = [key for key in WORKING_HOURS_KEYS if key not in value]
    if unknown or missing:
        raise BudgetError(f"budget {WORKING_HOURS} takes exactly the keys "
                          f"{', '.join(WORKING_HOURS_KEYS)}")
    zone = value["timezone"]
    try:
        if not isinstance(zone, str):
            raise ValueError
        tz = ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        raise BudgetError(f"budget {WORKING_HOURS}.timezone must be an IANA "
                          "time zone, such as America/New_York") from None
    days = value["days"]
    if not isinstance(days, list) or not days or len(set(map(str, days))) != len(days) \
            or any(day not in WEEKDAYS for day in days):
        raise BudgetError(f"budget {WORKING_HOURS}.days must be a list of distinct "
                          f"days from {', '.join(WEEKDAYS)}")
    start, end = _clock(value["start"], "start"), _clock(value["end"], "end")
    if not start < end:
        raise BudgetError(f"budget {WORKING_HOURS}.start must be before end")
    session_stop = value["session_stop"]
    if isinstance(session_stop, bool) or not isinstance(session_stop, (int, float)) \
            or not math.isfinite(session_stop) or not 0 < session_stop <= stop:
        raise BudgetError(f"budget {WORKING_HOURS}.session_stop must be a number above 0 "
                          "and at most stop_when_session_above")
    return {"tz": tz, "days": frozenset(WEEKDAYS.index(day) for day in days),
            "start": start, "end": end, "session_stop": float(session_stop)}


def in_working_hours(hours: dict, now: datetime) -> bool:
    """Whether `now` (aware) falls in a working day's protected span: from
    SESSION_WINDOW before `start` to `end`, in the owner's time zone. The
    lead-in can begin the evening before. The lead-in is SESSION_WINDOW of
    real time, taken in UTC: aware arithmetic in the owner's zone moves the
    wall clock, which is an hour off on a day the clocks change."""
    local = now.astimezone(hours["tz"])
    for day in (local.date(), local.date() + timedelta(days=1)):
        if day.weekday() not in hours["days"]:
            continue
        begin = datetime.combine(day, hours["start"], hours["tz"]).astimezone(
            timezone.utc) - SESSION_WINDOW
        if begin <= now < datetime.combine(day, hours["end"], hours["tz"]):
            return True
    return False


def session_limit(budget: dict, now: datetime | None) -> float | None:
    """The 5-hour stop in force at `now`: `working_hours.session_stop` inside
    working hours (`in_working_hours`), else `stop_when_session_above`; None
    when the budget sets no 5-hour stop. With no `now`, the plain stop."""
    stop = budget.get("stop_when_session_above")
    hours = budget.get(WORKING_HOURS)
    if stop is not None and hours is not None and now is not None \
            and in_working_hours(hours, now):
        return hours["session_stop"]
    return stop


def pace_exception(budget: dict, now: datetime) -> bool:
    """Whether eval fires may run ahead of the pace line at `now`."""
    until = budget.get(PACE_EXCEPTION)
    return until is not None and now < until


def cap_exception(budget: dict, now: datetime | None) -> bool:
    """Whether eval fires may pass `weekly_cap` at `now`: inside the window,
    with no reset since it opened, the week's own or one the owner pressed and
    the calendar lists. (The guard also ends it at a pressed reset the calendar
    lacks, which only the meter shows.)"""
    window = budget.get(CAP_EXCEPTION)
    if window is None or now is None or not window["from"] <= now < window["until"]:
        return False
    # Read only here: it loads evals/account-week.yml on import, and a copy of
    # the harness without the evals folder still imports this module.
    import account_week  # noqa: PLC0415
    return account_week.week_start(now) <= window["from"]


def improve_exception(budget: dict, now: datetime | None) -> bool:
    """Whether the loop's improve fires and its Loop worker may use the cap
    exception's window at `now` (`improve_fires` in the block)."""
    return cap_exception(budget, now) and bool(
        budget[CAP_EXCEPTION].get(CAP_EXCEPTION_IMPROVE))


def eval_account_stop(budget: dict, now: datetime | None) -> float:
    """The account reading past which no eval starts at `now`: the cap
    exception's while it is open, else `stop_when_account_above`."""
    if cap_exception(budget, now):
        return budget[CAP_EXCEPTION]["stop_when_account_above"]
    return budget["stop_when_account_above"]


def load_budget(path: Path | None = None) -> dict:
    """`parse_budget` of the file at `path` (default: evals/budget.yml)."""
    path = Path(path) if path is not None else DEFAULT_BUDGET
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise BudgetError(f"budget file {path.name} could not be read") from None
    return parse_budget(text)


def run_reservation(budget: dict) -> float:
    """What one fire is charged before its spend is known: the per-run cap
    the in-run stop holds it to, plus the overrun past the last reading."""
    return budget["per_run_cap"] + budget["per_run_overrun"]
