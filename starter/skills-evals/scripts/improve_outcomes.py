#!/usr/bin/env python3
"""Improve outcomes, derived from evidence that already exists (G5).

The thresholds' stopping rules (rule C: a cooldown after a rejection, a stop
after three in a row) need a record of every improve attempt. The routine's
improve mode pushes nothing on a rejection (ADR 0005), and its saved prompt
may only change with the owner's OK, so this module derives each outcome from
what GitHub already holds:

  * THE ATTEMPT: a run of routine-eval-fire.yml whose title is
    `Fire eval routine: improve <skill>`, or `Fire eval routine: improve
    trigger <skill>` for a trigger-only fire (skills-evals#662) or `Fire eval
    routine: improve trim <skill>` for a description trim (skills-evals#687),
    each of which counts as an improve attempt of that skill (the workflow's
    `run-name`, which is
    what makes a dispatch's mode and skill readable from the runs API). A
    fire run that concluded `success` started a routine session; any other
    conclusion is `fire-failed`: refused before any spend (the allowance
    guard, the fixture check) or broken, so infrastructure, never a measured
    rejection. The one exception is `refused`: the allowance guard's (or the
    eval pause's) refusal ends the run `cancelled` through the `end-refused`
    job (#524) before any session starts, so it is neither a failure nor a
    measured rejection and counts toward no cooldown or stop rule. A run is
    `refused` only on that positive signal (its `end-refused` job ran, see
    `fetch_refused_runs`), never on `cancelled` alone: the fire job's
    `timeout-minutes` wall also ends a run `cancelled`, and a fire that hangs
    every time must stay `fire-failed` so the retry cap and cooldown trip.
  * ACCEPTED: a `claude/eval-improve-<run id>` branch in skills-evals whose
    run id's timestamp falls inside that fire run's span (the fire workflow
    stamps the run id in its validate step, between the run's start and its
    last update), and whose `summary.json` names the same skill when it
    could be read. The routine pushes the branch on an accepted candidate
    only.
  * REJECTED: no such branch `OUTCOME_WINDOW` after the fire. That is a
    measured rejection, a refusal or a run that never finished; the evidence
    cannot tell them apart, so every one counts toward the cooldown and the
    stop rule, the conservative direction.
  * LOST: no such branch `OUTCOME_WINDOW` after the fire, but the run's own
    cost record (`improve-costs/<run id>.json` on `persistent/eval-results`,
    whose stamp falls inside the fire's span and whose target is the same)
    says `outcome: accepted`. The candidate was accepted and the routine never
    pushed it (skills-evals#1221): infrastructure, never a measured rejection,
    so it starts no cooldown and counts toward no stop rule. It is not free:
the planner counts a lost attempt in the same consecutive-infrastructure
streak as a failed fire (`INFRA_RETRIES`), because the cost record is written
by the routine itself and a candidate its own gate self-check rejects still
records `accepted`; a section the gate always rejects must not be re-fired
for ever.
  * PENDING: younger than that, with no branch yet.

A guidance section's improve run (routine-eval-fire.yml's `guidance-improve`
mode, ADR 0005's routine guidance improve mode addendum) is derived the same
way, keyed by `section` instead of `skill`: its title is `Fire eval routine:
guidance-improve <section>` and an accepted candidate is a
`claude/eval-guidance-improve-<run id>` branch whose `summary.json` names the
section. `KINDS` holds the two shapes; every function below takes `mode`,
`improve` by default, so a caller that names none reads skills only.

`outcomes` is pure: tests pass recorded API rows and `now`. The fetchers
below it make the only network calls (GitHub REST, `GH_TOKEN`), page with a
fixed cap and raise `EvidenceError` with at most a status code, never a
response body.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import http.client
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request

FIRE_WORKFLOW = "routine-eval-fire.yml"
#: routine-eval-fire.yml's `run-name`, as GitHub renders it in
#: `display_title`: the mode, ` bare` after it for an eval fire with
#: `arms: bare` (ADR 0012, bare baseline addendum), ` trigger` after it for
#: an improve fire with `trigger_only: true` (skills-evals#662) or ` trim`
#: for one with `trim_description: true` (skills-evals#687; never both), then
#: the one target input of that mode (fixture, candidate, skill or section),
#: then the model when one was given: one id, or an eval fire's pair of two
#: distinct ids joined by a comma (`m1,m2`, one fire running both models).
TITLE_RE = re.compile(r"Fire eval routine: (?P<mode>eval|scaffold|improve|guidance-improve)"
                      r"(?P<bare> bare)?(?P<trigger> trigger)?(?P<trim> trim)? "
                      r"(?P<target>[A-Za-z0-9][A-Za-z0-9/_.-]{0,255})"
                      r"(?: (?P<model>[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
                      r"(?:,[A-Za-z0-9][A-Za-z0-9._-]{0,127})?))? ?")
SKILL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
#: A guidance section id the fire workflow accepts (its `section` input).
SECTION_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
RUN_ID_RE = re.compile(r"(?P<stamp>[0-9]{8}T[0-9]{6}Z)-[0-9a-f]{6}")
BRANCH_PREFIX = "claude/eval-improve-"
GUIDANCE_BRANCH_PREFIX = "claude/eval-guidance-improve-"
#: The two improve-run shapes: the record key naming the subject, the
#: routine's branch prefix, the one directory that branch adds to, and the
#: subject's name pattern.
KINDS = {
    "improve": {"key": "skill", "prefix": BRANCH_PREFIX, "root": "eval-improve",
                "name_re": SKILL_RE},
    "guidance-improve": {"key": "section", "prefix": GUIDANCE_BRANCH_PREFIX,
                         "root": "eval-guidance-improve", "name_re": SECTION_RE},
}
#: An improve run that pushed nothing this long after its fire is over: the
#: longest healthy improve run (about 24 agent trials) takes a few hours.
OUTCOME_WINDOW = timedelta(hours=12)
#: The run id is stamped a few seconds into the fire job; allow clock skew
#: between the runner and the API's timestamps.
STAMP_SLACK = timedelta(minutes=2)
MAX_PAGES = 10
SUMMARY_MAX_BYTES = 256 * 1024
#: The job routine-eval-fire.yml runs only for a refused fire (#524): it
#: cancels the run, so its having started is the refusal's positive signal.
REFUSAL_JOB = "end-refused"
OUTCOMES = ("accepted", "rejected", "pending", "fire-failed", "lost", "refused")


class EvidenceError(Exception):
    """The evidence could not be read. The message is fixed text and, for an
    HTTP failure, a status code: never a response body."""


def parse_time(value) -> datetime | None:
    """An ISO 8601 time with its offset (GitHub's `...Z`), or None."""
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None


def parse_title(title) -> dict | None:
    """{mode, target, model, bare, trigger, trim} of a fire run's title, or
    None for any other title (a run from before the `run-name`, one that
    does not match, ` bare` after a mode other than eval, ` trigger` or
    ` trim` after a mode other than improve, or both of those, which the
    workflow never renders). `bare` is True for an eval fire with `arms:
    bare`: one isolation arm, never a pair (ADR 0012, bare baseline
    addendum). `trigger` is True for an improve fire with `trigger_only:
    true`: only skill-creator's description loop (skills-evals#662). `trim`
    is True for an improve fire with `trim_description: true`: only a
    shorter description, measured on the fixtures (skills-evals#687). A
    skill named `bare`, `trigger` or `trim` is still a target: the regex
    tries a flag only when a target follows it.

    `model` is the title's model text as rendered: one id, or for a pair
    fire (one eval fire running two models in sequence) the two ids joined
    by a comma. A pair outside eval mode, or of one id twice, is None: the
    workflow refuses both. Read the ids with `title_models`, never by
    keying on `model`."""
    match = TITLE_RE.fullmatch(title) if isinstance(title, str) else None
    if match is None:
        return None
    bare = match["bare"] is not None
    trigger = match["trigger"] is not None
    trim = match["trim"] is not None
    if (bare and match["mode"] != "eval") \
            or ((trigger or trim) and match["mode"] != "improve") or (trigger and trim):
        return None
    model = match["model"]
    if model is not None and "," in model:
        first, second = model.split(",")
        if match["mode"] != "eval" or first == second:
            return None
    return {"mode": match["mode"], "target": match["target"], "model": model,
            "bare": bare, "trigger": trigger, "trim": trim}


def title_models(title: dict | None) -> tuple:
    """The model ids of a parsed title (`parse_title`), in its order: one,
    two for a pair fire, or none. A pair fire holds a cell of each, so a
    reader keyed per (fixture, model) cell counts it once for each id."""
    model = title.get("model") if isinstance(title, dict) else None
    return tuple(model.split(",")) if model else ()


def run_id_time(run_id) -> datetime | None:
    match = RUN_ID_RE.fullmatch(run_id) if isinstance(run_id, str) else None
    if match is None:
        return None
    return datetime.strptime(match["stamp"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def improve_fires(runs: list, mode: str = "improve") -> list:
    """The `mode` fire runs among `runs` (the runs API's rows), each as
    {id, <key>, started, updated, conclusion, status, trigger, trim}, oldest
    first, where <key> is KINDS[mode]["key"] (`skill`, or `section` for
    guidance-improve). A trigger-only improve fire (`trigger` True,
    skills-evals#662) is an improve attempt of its skill like any other: it
    pushes the same `claude/eval-improve-<run id>` branch on accept, so the
    cooldown and stop rules, the improve cap and the allowance guard's
    improve charge all count it; so does a description trim (`trim` True,
    skills-evals#687). A row with an unreadable time or a target
    that is not a name of that kind is left out."""
    kind = KINDS[mode]
    fires = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        title = parse_title(run.get("display_title"))
        if title is None or title["mode"] != mode or title["model"] \
                or not kind["name_re"].fullmatch(title["target"]):
            continue
        started = parse_time(run.get("run_started_at")) or parse_time(run.get("created_at"))
        updated = parse_time(run.get("updated_at")) or started
        if started is None or not isinstance(run.get("id"), int):
            continue
        fires.append({"id": run["id"], kind["key"]: title["target"], "started": started,
                      "updated": max(updated, started), "status": run.get("status"),
                      "conclusion": run.get("conclusion"), "trigger": title["trigger"],
                      "trim": title["trim"]})
    return sorted(fires, key=lambda f: (f["started"], f["id"]))


def charged_fires(runs: list) -> list:
    """Every fire the allowance guard charges an improve run's cost: the
    improve fires and the guidance-improve fires, oldest first. Both run the
    same measure-baseline-and-candidate loop at three trials per fixture."""
    fires = [f for mode in KINDS for f in improve_fires(runs, mode)]
    return sorted(fires, key=lambda f: (f["started"], f["id"]))


def _lost_run(fire: dict, key: str, costs: list) -> str | None:
    """The run id of a cost record saying this fire's run was accepted (its
    stamp inside the fire's span, its target the fire's subject), or None."""
    for cost in costs:
        stamp = run_id_time(cost.get("run_id")) if isinstance(cost, dict) else None
        if stamp is not None and cost.get("outcome") == "accepted" \
                and cost.get("target") == fire[key] \
                and fire["started"] - STAMP_SLACK <= stamp <= fire["updated"] + STAMP_SLACK:
            return cost["run_id"]
    return None


def outcomes(runs: list, branches: list, now: datetime, mode: str = "improve",
             refused_runs=frozenset(), costs: list = ()) -> list:
    """One record per `mode` fire, oldest first:
    {<key>, fire_run, at, outcome, run_id}, <key> `skill` (or `section` for
    guidance-improve). `branches` are {run_id, <key>} for each of that
    mode's branches (`claude/eval-improve-<run id>`, or
    `claude/eval-guidance-improve-<run id>`), <key> None when its summary
    could not be read. A branch is matched to at most one fire: the fire
    whose span holds its stamp and whose subject agrees (an unreadable one
    matches only when one fire's span holds it). `refused_runs` holds the
    ids of runs whose `end-refused` job ran (`fetch_refused_runs`): only a
    `cancelled` run in it is `refused`; any other `cancelled` run (a timeout,
    a manual cancel) is `fire-failed`. `costs` are the mode's cost records
    ({run_id, target, outcome}); an accepted one with no branch makes the
    fire `lost` once the window has passed. `run_id` is the candidate
    branch's run id for an `accepted` fire, the cost record's for a `lost`
    one (skills-evals#1221: the alert names it), and None otherwise."""
    key = KINDS[mode]["key"]
    fires = improve_fires(runs, mode)
    claimed: dict = {}
    for branch in sorted(branches, key=lambda b: str(b.get("run_id"))):
        stamp = run_id_time(branch.get("run_id"))
        if stamp is None:
            continue
        spans = [f for f in fires if f["conclusion"] == "success"
                 and f["started"] - STAMP_SLACK <= stamp <= f["updated"] + STAMP_SLACK
                 and f["id"] not in claimed]
        skill = branch.get(key)
        matches = [f for f in spans if skill is None or f[key] == skill]
        if len(matches) == 1 or (skill is not None and matches):
            claimed[matches[0]["id"]] = branch["run_id"]
    records = []
    for fire in fires:
        run_id = claimed.get(fire["id"])
        if fire["status"] not in (None, "completed"):
            outcome = "pending"
        elif fire["conclusion"] == "cancelled" and fire["id"] in refused_runs:
            outcome = "refused"
        elif fire["conclusion"] != "success":
            outcome = "fire-failed"
        elif run_id is not None:
            outcome = "accepted"
        elif now - fire["started"] >= OUTCOME_WINDOW:
            run_id = _lost_run(fire, key, costs)
            outcome = "lost" if run_id is not None else "rejected"
        else:
            outcome = "pending"
        records.append({key: fire[key], "fire_run": fire["id"],
                        "at": fire["started"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "outcome": outcome, "run_id": run_id})
    return records


# ---------------------------------------------------------------------------
# The evidence, read from GitHub. Nothing above this line touches the network.

#: github_get retries these statuses (a gateway or availability blip, not an
#: answer about the request), a failed connection, and a 200 whose body was
#: cut short or does not parse, then fails closed.
TRANSIENT_STATUSES = (500, 502, 503, 504)
GET_ATTEMPTS = 4
GET_BACKOFF_SECONDS = 5


def _cut_short(response, body: bytes, cap: int) -> bool:
    """Whether `body` holds less than the answer's Content-Length promised.
    `read(n)` returns what arrived before a dropped connection and raises
    nothing, so the length is the only sign of it in a raw read."""
    headers = getattr(response, "headers", None)
    length = headers.get("Content-Length") if headers is not None else None
    return isinstance(length, str) and length.isdecimal() \
        and len(body) < min(int(length), cap + 1)


def github_get(path: str, token: str, api: str = "https://api.github.com",
               opener=urllib.request.urlopen, raw: bool = False,
               cap: int = 4 * 1024 * 1024, sleep=time.sleep):
    """GET `api + path`: the parsed JSON (or the bytes, with `raw`), or
    EvidenceError carrying at most the status code. A 404 is None: a ref or
    file that is not there (or not visible to this token). A 5xx gateway
    answer, an unreachable API or a 200 with a cut-short or unparseable body
    is tried up to GET_ATTEMPTS times with a growing pause, since one 502 once
    failed a whole weekly plan and one bad body refused an eval fire
    (2026-12-28). A body that is still bad on the last try is an error, never
    a partial answer."""
    accept = "application/vnd.github.raw" if raw else "application/vnd.github+json"
    for attempt in range(1, GET_ATTEMPTS + 1):
        request = urllib.request.Request(api + path, headers={
            "Authorization": f"Bearer {token}", "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28"})
        last = attempt == GET_ATTEMPTS
        try:
            with opener(request, timeout=30) as response:
                status = getattr(response, "status", 200)
                body = response.read(cap + 1)
                cut_short = _cut_short(response, body, cap)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code in TRANSIENT_STATUSES and not last:
                sleep(GET_BACKOFF_SECONDS * attempt)
                continue
            raise EvidenceError(f"the GitHub API answered {exc.code}") from None
        except ValueError:
            # A bad URL or argument never succeeds on a retry.
            raise EvidenceError("the GitHub API could not be reached") from None
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            if not last:
                sleep(GET_BACKOFF_SECONDS * attempt)
                continue
            raise EvidenceError("the GitHub API could not be reached") from None
        if status != 200:
            raise EvidenceError(f"the GitHub API answered {status}")
        if len(body) > cap:
            raise EvidenceError("the GitHub API answered with an oversize body")
        if not cut_short:
            if raw:
                return body
            try:
                return json.loads(body)
            except ValueError:
                pass  # retried below, like a cut-short body
        if not last:
            sleep(GET_BACKOFF_SECONDS * attempt)
    raise EvidenceError("the GitHub API answered 200 with an unreadable body")


def _repo(repo: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo or ""):
        raise EvidenceError("repository name is missing or malformed")
    return repo


#: fetch_fire_runs: a window this short that still fills MAX_PAGES is an
#: error (fail closed) rather than split again.
MIN_SPLIT = timedelta(minutes=10)
#: fetch_fire_runs: a window whose first page reports more runs than the
#: API returns is split straight into slices of about this many runs, and
#: up to FETCH_WORKERS windows are read at once. Reading every page of a
#: full window before splitting it cost 50 of the 84 calls of a 30-day
#: read on 2026-12-14, about 70 seconds of the sweep's plan step
#: (#1376 item A).
SPLIT_TARGET = 800
FETCH_WORKERS = 4


def _fetch_window(repo: str, token: str, start: datetime, end: datetime | None, get):
    """(the fire runs created in [start, end] (end None: no upper bound), or
    None when the window holds more than MAX_PAGES pages; its run count when
    the API said). The filtered runs API returns at most 1,000 results per
    query, so a full window may be truncated and must be split, never
    trusted. A first page whose `total_count` is past that stops at once."""
    created = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    created = (created + ".." + end.strftime("%Y-%m-%dT%H:%M:%SZ")) if end else ">=" + created
    rows = []
    for page in range(1, MAX_PAGES + 1):
        query = urllib.parse.urlencode({
            "created": created,
            "event": "workflow_dispatch", "per_page": "100", "page": str(page)})
        doc = get(f"/repos/{_repo(repo)}/actions/workflows/{FIRE_WORKFLOW}/runs?{query}", token)
        found = doc.get("workflow_runs") if isinstance(doc, dict) else None
        if not isinstance(found, list):
            raise EvidenceError("the workflow runs API answered without a run list")
        total = doc.get("total_count")
        total = total if isinstance(total, int) and not isinstance(total, bool) else None
        if page == 1 and total is not None and total > MAX_PAGES * 100:
            return None, total
        rows.extend(found)
        if len(found) < 100:
            return rows, total
    return None, None


def _slices(start: datetime, stop: datetime, total: int | None) -> list:
    """Equal time slices of [start, stop] for a window past the API's cap:
    enough for about SPLIT_TARGET runs each when its run count is known,
    else halves; never shorter than MIN_SPLIT."""
    parts = max(2, math.ceil(total / SPLIT_TARGET)) if total else 2
    parts = max(2, min(parts, int((stop - start) / MIN_SPLIT)))
    step = (stop - start) / parts
    return [start + step * i for i in range(parts)] + [stop]


def _newest_key(row) -> tuple:
    """fetch_fire_runs' sort key: creation time, then the numeric id."""
    if not isinstance(row, dict):
        return ("", 0)
    run_id = row.get("id")
    return (str(row.get("created_at") or ""),
            run_id if isinstance(run_id, int) and not isinstance(run_id, bool) else 0)


def fetch_fire_runs(repo: str, token: str, since: datetime, get=github_get,
                    until: datetime | None = None) -> list:
    """Every run of routine-eval-fire.yml created at or after `since`, any
    status. A window past MAX_PAGES pages of 100 is split by creation time
    (`_slices`) and each slice read again, since the API stops at 1,000
    results per query (2026-11-07: a night of fires passed 1,000 in the
    planner's window and every plan failed); one still full at MIN_SPLIT
    is an error (fail closed). Up to FETCH_WORKERS windows are read at
    once. Runs come newest first, as one unsplit query returns them,
    whatever the slices; a run on a shared boundary is kept once."""
    end = until or datetime.now(timezone.utc)
    done = []
    pending = [(since, end, True)]
    while pending:
        with ThreadPoolExecutor(max_workers=min(FETCH_WORKERS, len(pending))) as pool:
            answers = list(pool.map(
                lambda w: _fetch_window(repo, token, w[0], None if w[2] else w[1], get),
                pending))
        split = []
        for (start, stop, last), (found, total) in zip(pending, answers):
            if found is not None:
                done.append((start, found))
                continue
            if stop - start <= MIN_SPLIT:
                raise EvidenceError(
                    f"more than {MAX_PAGES * 100} fire runs in a "
                    f"{int(MIN_SPLIT.total_seconds() // 60)}-minute window")
            bounds = _slices(start, stop, total)
            split.extend((bounds[i], bounds[i + 1], last and i == len(bounds) - 2)
                         for i in range(len(bounds) - 1))
        pending = split
    rows, seen = [], set()
    for _, found in sorted(done, key=lambda d: d[0], reverse=True):
        for row in found:
            key = row.get("id") if isinstance(row, dict) else None
            if key is not None and key in seen:
                continue
            if key is not None:
                seen.add(key)
            rows.append(row)
    # Newest first by creation time, then id, so the order never depends on
    # where the slices fell.
    rows.sort(key=_newest_key, reverse=True)
    return rows


def fetch_refused_runs(repo: str, token: str, runs: list, get=github_get) -> list:
    """The ids of the improve and guidance-improve fire runs among `runs`
    that concluded `cancelled` and whose `end-refused` job ran: the guard's
    own refusal (routine-eval-fire.yml cancels the run from that job). A
    run cancelled by the fire job's timeout, or by hand, leaves `end-refused`
    skipped or absent, so it is not listed. One jobs request per cancelled
    fire; fail closed on any unreadable answer."""
    refused = []
    for fire in charged_fires(runs):
        if fire["conclusion"] != "cancelled" or fire["status"] not in (None, "completed"):
            continue
        doc = get(f"/repos/{_repo(repo)}/actions/runs/{fire['id']}/jobs?per_page=100", token)
        jobs = doc.get("jobs") if isinstance(doc, dict) else None
        if not isinstance(jobs, list):
            raise EvidenceError("the run jobs API answered without a job list")
        if any(isinstance(job, dict) and job.get("name") == REFUSAL_JOB
               and job.get("started_at") and job.get("conclusion") != "skipped"
               for job in jobs):
            refused.append(fire["id"])
    return refused


def fetch_improve_branches(repo: str, token: str, get=github_get,
                           mode: str = "improve") -> list:
    """{run_id, <key>} for each of `mode`'s branches
    (`claude/eval-improve-<run id>`, or `claude/eval-guidance-improve-<run
    id>`). The branch is untrusted (a model run wrote it): only its
    summary's `skill` (or `section`) is read, as data, and only when it is a
    name of that kind; otherwise None."""
    kind = KINDS[mode]
    prefix, key = kind["prefix"], kind["key"]
    refs = get(f"/repos/{_repo(repo)}/git/matching-refs/heads/{prefix}", token) or []
    if not isinstance(refs, list):
        raise EvidenceError("the refs API answered without a ref list")
    branches = []
    for ref in refs:
        name = ref.get("ref") if isinstance(ref, dict) else None
        run_id = name[len("refs/heads/" + prefix):] if isinstance(name, str) \
            and name.startswith("refs/heads/" + prefix) else None
        if run_id_time(run_id) is None:
            continue
        query = urllib.parse.urlencode({"ref": prefix + run_id})
        body = get(f"/repos/{repo}/contents/{kind['root']}/{run_id}/summary.json?{query}",
                   token, raw=True, cap=SUMMARY_MAX_BYTES)
        subject = None
        try:
            doc = json.loads(body) if body else None
            value = doc.get(key) if isinstance(doc, dict) else None
            subject = value if isinstance(value, str) and kind["name_re"].fullmatch(value) \
                else None
        except (ValueError, UnicodeDecodeError, RecursionError):
            subject = None
        branches.append({"run_id": run_id, key: subject})
    return branches


COSTS_DIR = "improve-costs"
COSTS_BRANCH = "persistent/eval-results"
COST_MAX_BYTES = 64 * 1024
COST_NAME_RE = re.compile(r"([0-9]{8}T[0-9]{6}Z-[0-9a-f]{6})\.json")


#: The contents API lists at most this many files of a directory and says
#: nothing when it cuts the list.
CONTENTS_LISTING_CAP = 1000


def fetch_improve_costs(repo: str, token: str, get=github_get,
                        since: datetime | None = None) -> dict:
    """{mode: [{run_id, target, outcome}, ...]} for every mode in KINDS, read
    from the cost records on the results branch with one listing. A record is
    untrusted data: only those three fields are read, each only when it has
    the expected shape. With `since`, a record whose stamp is older than it
    (less the stamp slack) is not downloaded: no fire in the planner's window
    can own it. A listing at the contents API's cap may have been cut, so it
    is an error (fail closed), as a full runs window is; a missing directory
    is no records."""
    query = urllib.parse.urlencode({"ref": COSTS_BRANCH})
    listing = get(f"/repos/{_repo(repo)}/contents/{COSTS_DIR}?{query}", token) or []
    if not isinstance(listing, list):
        raise EvidenceError("the contents API answered without a file list")
    if len(listing) >= CONTENTS_LISTING_CAP:
        raise EvidenceError(f"the {COSTS_DIR} listing reached the API's "
                            f"{CONTENTS_LISTING_CAP}-file cap and may be truncated")
    costs = {mode: [] for mode in KINDS}
    for entry in listing:
        name = entry.get("name") if isinstance(entry, dict) else None
        match = COST_NAME_RE.fullmatch(name) if isinstance(name, str) else None
        if match is None:
            continue
        stamp = run_id_time(match[1])
        if since is not None and stamp is not None and stamp < since - STAMP_SLACK:
            continue
        body = get(f"/repos/{repo}/contents/{COSTS_DIR}/{name}?{query}", token,
                   raw=True, cap=COST_MAX_BYTES)
        try:
            doc = json.loads(body) if body else None
        except (ValueError, UnicodeDecodeError, RecursionError):
            continue
        mode = doc.get("mode") if isinstance(doc, dict) else None
        if mode not in KINDS or doc.get("run_id") != match[1]:
            continue
        target, outcome = doc.get("target"), doc.get("outcome")
        if isinstance(target, str) and KINDS[mode]["name_re"].fullmatch(target) \
                and isinstance(outcome, str):
            costs[mode].append({"run_id": match[1], "target": target, "outcome": outcome})
    return costs
