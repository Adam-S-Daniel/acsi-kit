#!/usr/bin/env python3
"""Cross-checks: a monitor that checks a measurement against a second source
(judgment sweep, 2026-12-08).

Every problem the owner found by hand in Nov and Dec was a number or label that
contradicted nearby data, or something that sat in the same state for days
(docs: the monitors record of Dec 1 to 8). This script holds one entry per such
problem in `evals/cross-checks.yml` and evaluates all of them on data the daily
explorer job already has: the explorer document, files on the results branch
(`persistent/eval-results`), and GitHub REST reads of public repositories with
the job's own token. It spends no model calls and reads nothing private.

    cross_checks.py --checks evals/cross-checks.yml --doc explorer/latest.json \
        --results <results checkout> [--run-url URL] [--summary FILE] [--dry-run]

Three kinds of entry (the YAML header says how each is written):

* `agree`: two values that must agree (`left`, `right`; each a value spec, see
  `values()`, reduced by `left_as`/`right_as`: number, count, sum or set), equal within an optional `tolerance` (`absolute`, `relative`), or
  with `relation: subset`, the left set inside the right one.
* `nonzero`: something that must not stay at zero for more than `days`. Either
  `timestamps` (a value spec yielding times; at least `min_count`, default 1,
  must fall in the last `days`) or `items` + `counted` (every item older than
  `days` needs a counted time at or after its own).
* `no_repeat`: something that must not stay or repeat past `days`: `issues`
  (open issues matching a filter older than `days`), `arm_errors` (the same
  error type on every arm of each of the newest `runs` eval runs, which span
  at least `days`) or `missing_evidence` (below).

MISSING EVIDENCE (skills-evals#1229, 2026-12-08). A fixture whose workspace is
never built scores as a floor: both arms fail, and the gate and the scope pass
read that as "too hard" and park it. The check detail tells the two apart: the
same evidence file reported `no such file:` (a `require_present` check,
harness/scorers/objective.py) in every arm of every run means nobody, with or
without the subject, ever produced it. For each fixture on main, only the arm
runs whose recorded `fixture_digest` is the fixture's digest on main
(`run_eval.fixture_digest`) are read, so an edited fixture's older runs never
count; arm runs that carry an `error` are skipped (the `arm_errors` check owns
them). Whole fires are taken newest first until the window holds at least
`runs` arm runs, two fires and `days` days; a fixture fails when that window
also holds a with and a without arm and one path is missing in every arm run of
it. A fixture with too few current runs passes. Only fixtures that declare a
`setup:` or `deps:` step are read (2026-12-11, skills-evals#1263): a fixture
without one gets its workspace by a plain seed copy, which either happens or
errors the run, so a file missing in every arm of it is a file the task asks
the agent to write and no agent did (writing-adrs/pr-body-outgrows-itself's
ADR), a task-difficulty finding the gate already owns. Accepted limit: such a
task WITH a setup step still fails; the detail names the path so the reader
can tell which case it is.

EVALS ONLY WHEN NEEDED (2026-12-29, docs/decisions/0020). While
evals/on-demand.yml says on-demand, no new run may ever replace an old
reading, so two parameters apply then and are ignored in continuous mode.
`quiet_after_days` (on `arm_errors` and `missing_evidence`): a finding whose
newest run is older than this passes. `on_demand: requested` (on `nonzero`
items): only an item whose skill has an open request (evals/requests.yml) is
owed a time, since nothing else will be measured.

A check reads `pass`, `fail` or `unknown` (a source could not be read, so
nothing is filed or closed). One issue per check id in skills-evals, labeled
`agent-ready` and `half-built-or-broken`, carries the line
`Finding-ID: skills-evals/cross-check-<id>`: a failing check creates it, or
reopens or updates the one it already has (never a second); a passing check
closes it. An issue labeled `on-hold` is never closed.

RETIRE (the owner, 2026-12-08: a check that cries wolf is removed, not tuned): a
check whose issues were closed as "not planned" twice (counted from the
issues' `closed` events, reopenings included) is reported in the run's output
and summary as "retire this check" and gets no new or reopened issue. The
YAML line is never deleted here; a person removes it.

PRIVACY: only public sources are supported, and the log carries only check ids
and pass, fail or unknown, never a value. A finding's issue names the values
the check compared (public counts, issue numbers and skill names).

Exit 0 when every check was evaluated and every issue action ran (a failing
check is a finding, not an error); 1 when a `gh` call failed; 2 on bad input.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compute_gates  # noqa: E402
import copy_alert_issues  # noqa: E402
import on_demand  # noqa: E402
import retire_skill  # noqa: E402
import work_item_issues  # noqa: E402

EVALS_REPO = work_item_issues.EVALS_REPO
FINDING_PREFIX = "skills-evals/cross-check-"
ALERT_LABEL = copy_alert_issues.ALERT_LABEL
READY_LABEL = work_item_issues.READY_LABEL
HOLD_LABEL = "on-hold"
KINDS = ("agree", "nonzero", "no_repeat")
RETIRE_AFTER = 2
#: A reading stamped slightly ahead of the runner's clock is fresh, not absent.
CLOCK_SKEW = dt.timedelta(hours=1)
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")
_PATH = re.compile(r"[A-Za-z0-9._/-]{1,200}")
_FINDING = re.compile(r"Finding-ID: " + re.escape(FINDING_PREFIX) + r"(\S+)")
_STAMP = re.compile(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z-[0-9a-f]+")
_MISSING = re.compile(r"no such file: (.+?) \u2014 ")
_EVIDENCE = re.compile(r"[A-Za-z0-9._/*?\[\]-]{1,200}")
_SEGMENT = re.compile(r"([A-Za-z0-9_-]+)(?:\[(?:(\w+)(!=|\^=|=)([^\]]*))?\])?")


class CheckError(ValueError):
    """Bad input: the YAML or a document is not what the script reads."""


class Unreadable(Exception):
    """A source could not be read: the check reads `unknown`, never pass."""


# ----- time -----


def parse_time(text) -> dt.datetime:
    if not isinstance(text, str):
        raise Unreadable("a time is not text")
    try:
        when = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise Unreadable("a time is not ISO 8601") from exc
    return when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)


def stamp_of(run_name: str) -> dt.datetime:
    match = _STAMP.fullmatch(run_name)
    if not match:
        raise ValueError("not a run folder")
    return dt.datetime(*(int(g) for g in match.groups()), tzinfo=dt.timezone.utc)


# ----- reading -----


class Env:
    """What a check reads: the explorer document, the results checkout, a
    `gh` callable and the clock, each fixed for the run; and, for
    `missing_evidence`, the fixtures on main (`evals`) and how a fixture
    directory is digested (`digest`, `run_eval.fixture_digest` by default)."""

    def __init__(self, doc, results, gh, now: dt.datetime, evals: Path | None = None,
                 digest=None):
        self.doc, self.results, self.gh, self.now = doc, results, gh, now
        self.evals = evals if evals is not None else compute_gates.REPO_ROOT / "evals"
        # {(kind, subject)} with an open request while evals run only when
        # needed; None in continuous mode, or without evals/on-demand.yml.
        self.asked = (on_demand.requested(self.evals.parent, now)
                      if (self.evals.parent / on_demand.POLICY).is_file() else None)
        self.digest = digest or compute_gates.run_eval.fixture_digest
        self._rows: dict = {}
        self._digests: dict = {}
        self._builds: dict = {}

    def builds_workspace(self, directory: Path) -> bool:
        """Whether the fixture on main declares a `setup:` or `deps:` step,
        read once; an unreadable fixture.yaml reads as False."""
        if directory not in self._builds:
            try:
                data = yaml.safe_load((directory / "fixture.yaml").read_text(encoding="utf-8"))
            except (OSError, yaml.YAMLError):
                data = None
            self._builds[directory] = isinstance(data, dict) and bool(
                data.get("setup") or data.get("deps"))
        return self._builds[directory]

    def fixture_digest(self, directory: Path):
        """The digest of a fixture directory on main, or None, read once."""
        if directory not in self._digests:
            self._digests[directory] = (self.digest(directory)
                                        if (directory / "fixture.yaml").is_file() else None)
        return self._digests[directory]

    def rows(self, kind: str, repo: str, state: str) -> list:
        """Issues or pull requests of one public repository, read once."""
        key = (kind, repo, state)
        if key not in self._rows:
            self._rows[key] = (fetch_issues if kind == "issues" else fetch_pulls)(
                self.gh, repo, state)
        return self._rows[key]


def _lines(text: str) -> list:
    out = []
    for line in text.splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError as exc:
                raise Unreadable("a GitHub record is not JSON") from exc
    return out


def fetch_issues(gh, repo: str, state: str) -> list:
    """Every issue (no pull request) of `repo`: number, state, labels, body,
    created_at."""
    try:
        text = gh(["api", "--paginate", f"repos/{repo}/issues?state={state}&per_page=100",
                   "--jq", ".[] | select(.pull_request == null) | {number: .number, "
                           "state: .state, labels: [.labels[]?.name], body: (.body // \"\"), "
                           "created_at: .created_at}"])
    except retire_skill.RetireError as exc:
        raise Unreadable(str(exc)) from exc
    return _lines(text)


def fetch_pulls(gh, repo: str, state: str) -> list:
    """Every pull request of `repo`: number, head, merged_at."""
    try:
        text = gh(["api", "--paginate", f"repos/{repo}/pulls?state={state}&per_page=100",
                   "--jq", ".[] | {number: .number, head: .head.ref, merged_at: .merged_at}"])
    except retire_skill.RetireError as exc:
        raise Unreadable(str(exc)) from exc
    return _lines(text)


def fetch_file(gh, repo: str, path: str) -> str:
    try:
        return gh(["api", "-H", "Accept: application/vnd.github.raw",
                   f"repos/{repo}/contents/{path}"])
    except retire_skill.RetireError as exc:
        raise Unreadable(str(exc)) from exc


def select(obj, path: str) -> list:
    """The values at a dotted path. A segment `name` steps into a mapping,
    `name[]` then walks the list there, and `name[k=v]`, `name[k!=v]` or
    `name[k^=v]` keeps the list's mappings whose `k` reads (not) `v` (or starts with it). A key missing from every
    mapping at a step is Unreadable; missing from only some, those are skipped."""
    current = [obj]
    for segment in path.split("."):
        match = _SEGMENT.fullmatch(segment)
        if not match:
            raise CheckError(f"path segment {segment!r} is not valid")
        name, key, op, want = match.groups()
        listed = "[" in segment
        found, nxt = False, []
        for item in current:
            if not isinstance(item, dict) or name not in item:
                continue
            found = True
            value = item[name]
            if not listed:
                nxt.append(value)
                continue
            if not isinstance(value, list):
                raise Unreadable(f"{name} is not a list")
            for entry in value:
                if key is None:
                    nxt.append(entry)
                elif isinstance(entry, dict):
                    text = str(entry.get(key))
                    hit = text.startswith(want) if op == "^=" else text == want
                    if hit == (op != "!="):
                        nxt.append(entry)
        if current and not found:
            raise Unreadable(f"{name} is missing")
        current = nxt
    return current


def _numbers(vals: list) -> list:
    for v in vals:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise Unreadable("a value is not a number")
    return vals


def issue_matches(row: dict, spec: dict) -> bool:
    labels = set(row.get("labels") or [])
    if spec.get("labels_any") and not labels & set(spec["labels_any"]):
        return False
    if labels & set(spec.get("labels_none") or ()):
        return False
    body = row.get("body") or ""
    if spec.get("body_not_regex") and re.search(spec["body_not_regex"], body):
        return False
    regex = spec.get("body_regex")
    return not regex or re.search(regex, body) is not None


def values(spec, env: Env) -> list:
    """A value spec's values. A list of specs concatenates. One mapping holds
    exactly one source: `explorer: <path>` (with `if_missing`, that one value stands for a path the document lacks,
    instead of `unknown`); `results: {file, path, max_age_days}` (a JSON
    file in the results checkout; with the optional `max_age_days`, the file's own
    top-level `generated_at` must be no older than that, else the check reads
    `unknown`: a workstation that is off must file and close nothing); `issues: {repo, state, labels_any, labels_none,
    body_regex, capture}` (the issue numbers, or, with `capture`, the first group
    of each match in each body); `file: {repo, path, regex}` (every match of the
    multiline regex in a file of a public repository)."""
    if isinstance(spec, list):
        return [v for one in spec for v in values(one, env)]
    if "explorer" in spec:
        try:
            return select(env.doc, spec["explorer"])
        except Unreadable:
            if "if_missing" not in spec:
                raise
            return [spec["if_missing"]]
    if "results" in spec:
        if env.results is None:
            raise Unreadable("no results checkout")
        rel = spec["results"]["file"]
        target = (env.results / rel)
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Unreadable("a results file is unreadable") from exc
        days = spec["results"].get("max_age_days")
        if days is not None:
            stamped = parse_time(data.get("generated_at") if isinstance(data, dict) else None)
            if stamped < env.now - dt.timedelta(days=float(days)):
                raise Unreadable("a results file is older than its limit")
        return select(data, spec["results"]["path"])
    if "issues" in spec:
        one = spec["issues"]
        rows = [r for r in env.rows("issues", one["repo"], one.get("state", "open"))
                if issue_matches(r, one)]
        if one.get("capture"):
            return [m for r in rows for m in re.findall(one["capture"], r["body"])]
        return [r["number"] for r in rows]
    if "file" in spec:
        one = spec["file"]
        text = fetch_file(env.gh, one["repo"], one["path"])
        return [m.group(0) for m in re.finditer(one["regex"], text, re.MULTILINE)]
    raise CheckError("a value spec names no source")


def reduce(vals: list, how: str):
    if how == "number":
        if len(vals) != 1:
            raise Unreadable("a number is not exactly one value")
        return _numbers(vals)[0]
    if how == "count":
        return len(vals)
    if how == "sum":
        return sum(_numbers(vals))
    if how == "set":
        return {str(v) for v in vals}
    raise CheckError(f"unknown reducer {how!r}")


# ----- the three kinds -----


class Result:
    def __init__(self, status: str, detail: str = ""):
        self.status, self.detail = status, detail


def _words(items, limit: int = 12) -> str:
    items = sorted(str(i) for i in items)
    return ", ".join(items[:limit]) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def run_agree(check: dict, env: Env) -> Result:
    left = reduce(values(check["left"], env), check.get("left_as", "number"))
    right = reduce(values(check["right"], env), check.get("right_as", "number"))
    if check.get("relation", "equal") == "subset":
        extra = left - right
        return Result("pass" if not extra else "fail",
                      f"{len(extra)} in the left set are not in the right one: {_words(extra)}")
    tol = check.get("tolerance") or {}
    allowed = max(float(tol.get("absolute", 0)), float(tol.get("relative", 0)) * abs(right))
    ok = abs(left - right) <= allowed
    return Result("pass" if ok else "fail",
                  f"left reads {left:g}, right reads {right:g} (allowed difference {allowed:g})")


def _item_rows(spec: dict, env: Env) -> list:
    """(key, time) of each pull request a nonzero `items` spec lists."""
    pulls = spec["pulls"]
    rows = [r for r in env.rows("pulls", pulls["repo"], pulls.get("state", "closed"))
            if r.get("merged_at") and str(r.get("head", "")).startswith(pulls.get("head_prefix", ""))]
    out = []
    for row in rows:
        match = re.match(spec["key_regex"], row["head"])
        if match:
            out.append((match.group(1), parse_time(row["merged_at"])))
    return out


def quiet(check: dict, env: Env, newest: dt.datetime) -> bool:
    """Whether on-demand mode leaves a finding alone: its newest run is older
    than the check's `quiet_after_days`."""
    days = check.get("quiet_after_days")
    return env.asked is not None and days is not None \
        and newest < env.now - dt.timedelta(days=float(days))


def run_nonzero(check: dict, env: Env) -> Result:
    limit = env.now - dt.timedelta(days=float(check["days"]))
    if "timestamps" in check:
        times = [parse_time(v) for v in values(check["timestamps"], env)]
        recent = [t for t in times if limit <= t <= env.now + CLOCK_SKEW]
        need = int(check.get("min_count", 1))
        return Result("pass" if len(recent) >= need else "fail",
                      f"{len(recent)} readings in the last {check['days']:g} days, {need} needed")
    newest: dict = {}
    for key, when in _item_rows(check["items"], env):
        newest[key] = max(when, newest.get(key, when))
    counted = check["counted"]
    owners = {}
    for entry in select(env.doc, counted["explorer"]):
        if isinstance(entry, dict) and isinstance(entry.get(counted["key"]), str):
            owners[entry[counted["key"]]] = [parse_time(t) for t in select(entry, counted["times"])]
    waiting = sorted(key for key, when in newest.items()
                     if when <= limit and key in owners and not any(t >= when for t in owners[key])
                     and (env.asked is None or check.get("on_demand") != "requested"
                          or ("skill", key) in env.asked))
    return Result("pass" if not waiting else "fail",
                  f"{len(waiting)} wait more than {check['days']:g} days with nothing counted "
                  f"since: {_words(waiting)}")


def arm_errors(env: Env, runs: int) -> list:
    """[(run name, {error type or None per arm})] of the newest `runs` eval runs
    under `routine-results/`, oldest first."""
    if env.results is None:
        raise Unreadable("no results checkout")
    root = env.results / "routine-results"
    if not root.is_dir():
        raise Unreadable("the results checkout has no routine-results")
    names = []
    for entry in root.iterdir():
        try:
            stamp_of(entry.name)
        except ValueError:
            continue
        names.append(entry.name)
    out = []
    for name in sorted(names)[-runs:]:
        arms = []
        for summary in sorted((root / name).rglob("summary.json")):
            if "trial-" in str(summary.relative_to(root / name)):
                continue
            try:
                data = json.loads(summary.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise Unreadable("a run summary is unreadable") from exc
            err = data.get("error") if isinstance(data, dict) else None
            arms.append(err.get("type") if isinstance(err, dict) else None)
        out.append((name, arms))
    return out


def _missing_paths(doc: dict) -> set:
    """The evidence paths a summary's objective checks report absent."""
    out = set()
    for one in doc.get("objective_checks") or []:
        detail = one.get("detail") if isinstance(one, dict) else None
        match = _MISSING.match(detail) if isinstance(detail, str) else None
        if match:
            out |= {p for p in match.group(1).split(", ") if _EVIDENCE.fullmatch(p)}
    return out


def _evidence_run(key: tuple, entry: dict, env: Env):
    """(fixture label, fire, time, role, missing paths) of one arm run whose
    fixture digest is the fixture's on main and which carries no error, or
    None. A run of several trials misses a path only when every trial does."""
    run_dir, subject, stamp, fixture, arm = key
    try:
        summary = json.loads(entry["summary"].read_text(encoding="utf-8")) \
            if entry["summary"] else None
        trials = [json.loads(p.read_text(encoding="utf-8")) for _, p in sorted(entry["trials"])]
    except (OSError, ValueError) as exc:
        raise Unreadable("a run summary is unreadable") from exc
    if not isinstance(summary, dict) or summary.get("error") \
            or not isinstance(summary.get("fixture_digest"), str):
        return None
    if subject.startswith("guidance/"):
        name = summary.get("fixture_name")
        role = compute_gates.GUIDANCE_MODES.get(summary.get("mode"), (None, None))[1]
        if not (isinstance(name, str) and compute_gates.ingest.NAME_RE.fullmatch(name)):
            return None
        directory, label = env.evals / subject / name, f"{subject}/{name}"
    else:
        role = summary.get("role") or compute_gates.run_eval._ROLES.get(arm)
        directory = env.evals / subject / (fixture or "")
        label = "/".join(p for p in (subject, fixture) if p)
    if role not in ("with", "without") \
            or env.fixture_digest(directory) != summary["fixture_digest"] \
            or not env.builds_workspace(directory):
        return None
    scored = [t for t in trials if isinstance(t, dict) and not t.get("error")] \
        if trials else [summary]
    if not scored:
        return None
    missing = set.intersection(*(_missing_paths(t) for t in scored))
    parts = run_dir.split("/")
    fire = "/".join(parts[:2]) if parts[0] == "routine-results" else run_dir
    try:
        when = stamp_of(f"{stamp}-0")
    except ValueError:
        return None
    return label, fire, when, role, missing


def missing_evidence(check: dict, env: Env) -> Result:
    """The `missing_evidence` reading (module docstring, MISSING EVIDENCE)."""
    if env.results is None or not (env.results / "routine-results").is_dir():
        raise Unreadable("no results checkout")
    need, days = int(check["missing_evidence"]["runs"]), float(check["days"])
    by_fixture: dict = {}
    for key, entry in compute_gates._summaries(env.results).items():
        run = _evidence_run(key, entry, env)
        if run:
            by_fixture.setdefault(run[0], {}).setdefault(run[1], []).append(run[2:])
    failing = []
    for label, fires in sorted(by_fixture.items()):
        window: list = []
        newest_first = sorted(fires, key=lambda f: max(r[0] for r in fires[f]), reverse=True)
        for taken, fire in enumerate(newest_first, start=1):
            window += fires[fire]
            times = [r[0] for r in window]
            span = (max(times) - min(times)).total_seconds() / 86400
            if len(window) >= need and taken >= 2 and span >= days:
                break
        else:
            continue  # too few current runs to tell
        roles = {r[1] for r in window}
        common = set.intersection(*(r[2] for r in window))
        if roles == {"with", "without"} and common \
                and not quiet(check, env, max(r[0] for r in window)):
            failing.append(f"{label} ({', '.join(sorted(common))})")
    return Result("pass" if not failing else "fail",
                  f"{len(failing)} fixtures miss the same evidence file in every arm of "
                  f"their newest current runs: {_words(failing)}")


def run_no_repeat(check: dict, env: Env) -> Result:
    days = float(check["days"])
    if "missing_evidence" in check:
        return missing_evidence(check, env)
    if "issues" in check:
        one = check["issues"]
        limit = env.now - dt.timedelta(days=days)
        stale = []
        for repo in one["repos"]:
            for row in env.rows("issues", repo, "open"):
                if issue_matches(row, one) and parse_time(row["created_at"]) <= limit:
                    stale.append(f"{repo}#{row['number']}")
        return Result("pass" if not stale else "fail",
                      f"{len(stale)} open more than {days:g} days: {_words(stale)}")
    need = int(check["arm_errors"]["runs"])
    runs = arm_errors(env, need)
    if len(runs) < need:
        return Result("pass", "too few runs to compare")
    types = None
    for _, arms in runs:
        if not arms or None in arms or len(set(arms)) != 1:
            return Result("pass", "the newest runs do not all carry one error")
        types = {arms[0]} if types is None else types & {arms[0]}
    if not types:
        return Result("pass", "the newest runs carry different errors")
    if quiet(check, env, stamp_of(runs[-1][0])):
        return Result("pass", "no run newer than the errors is due, and they are old")
    span = (stamp_of(runs[-1][0]) - stamp_of(runs[0][0])).total_seconds() / 86400
    repeated = sorted(types)[0]
    return Result("fail" if span >= days else "pass",
                  f"error type {repeated} is on every arm of the newest {need} runs, "
                  f"which span {span:.1f} days (limit {days:g})")


def evaluate(check: dict, env: Env) -> Result:
    try:
        return {"agree": run_agree, "nonzero": run_nonzero,
                "no_repeat": run_no_repeat}[check["kind"]](check, env)
    except Unreadable:
        return Result("unknown")


# ----- the YAML -----


def _need(cond: bool, cid, why: str) -> None:
    if not cond:
        raise CheckError(f"check {cid!r}: {why}")


def _spec_ok(spec, cid) -> None:
    if isinstance(spec, list):
        _need(bool(spec), cid, "an empty spec list")
        for one in spec:
            _spec_ok(one, cid)
        return
    _need(isinstance(spec, dict), cid, "a value spec is not a mapping")
    sources = [k for k in ("explorer", "results", "issues", "file") if k in spec]
    _need(len(sources) == 1, cid, "a value spec names exactly one source")
    if "issues" in spec:
        _need(isinstance(spec["issues"], dict) and _REPO.fullmatch(str(spec["issues"].get("repo"))),
              cid, "issues needs a repo")
    if "results" in spec:
        _need(isinstance(spec["results"], dict) and _PATH.fullmatch(str(spec["results"].get("file")))
              and ".." not in spec["results"]["file"] and spec["results"].get("path"),
              cid, "results needs a file and a path")
        age = spec["results"].get("max_age_days")
        _need(age is None or (isinstance(age, (int, float)) and not isinstance(age, bool) and age > 0),
              cid, "results max_age_days is a number above 0")
    if "file" in spec:
        one = spec["file"]
        _need(isinstance(one, dict) and _REPO.fullmatch(str(one.get("repo")))
              and _PATH.fullmatch(str(one.get("path"))) and ".." not in one["path"]
              and one.get("regex"), cid, "file needs a repo, a path and a regex")


def load_checks(path: Path) -> list:
    """The entries of the YAML, validated: shape errors are CheckError."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CheckError(f"{path}: unreadable") from exc
    _need(isinstance(data, dict) and isinstance(data.get("checks"), list), None,
          "the file needs a `checks` list")
    seen, out = set(), []
    for check in data["checks"]:
        _need(isinstance(check, dict), None, "an entry is not a mapping")
        cid = check.get("id")
        _need(isinstance(cid, str) and _ID.fullmatch(cid), cid, "id is not a lowercase slug")
        _need(cid not in seen, cid, "id appears twice")
        seen.add(cid)
        _need(check.get("kind") in KINDS, cid, f"kind is one of {', '.join(KINDS)}")
        _need(isinstance(check.get("description"), str) and check["description"].strip(),
              cid, "description is missing")
        caught = check.get("caught")
        _need(isinstance(caught, dict) and isinstance(caught.get("case"), str)
              and re.fullmatch(r"https://\S+|[A-Za-z0-9._/-]+", str(caught.get("ref"))),
              cid, "caught needs a case and a ref (a URL or a file)")
        for field in (caught.get("date"), check.get("since")):
            _need(isinstance(field, dt.date) or bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(field))),
                  cid, "caught.date and since are YYYY-MM-DD dates")
        kind = check["kind"]
        age = check.get("quiet_after_days")
        _need(age is None or (isinstance(age, (int, float)) and not isinstance(age, bool)
                              and age > 0), cid, "quiet_after_days is a number above 0")
        _need(check.get("on_demand") in (None, "requested"), cid, "on_demand is `requested`")
        if kind == "agree":
            for side in ("left", "right"):
                _spec_ok(check.get(side), cid)
            _need(check.get("relation", "equal") in ("equal", "subset"), cid, "relation")
        elif kind == "nonzero":
            _need(isinstance(check.get("days"), (int, float)) and check["days"] > 0, cid, "days")
            if "timestamps" in check:
                _spec_ok(check["timestamps"], cid)
            else:
                items, counted = check.get("items"), check.get("counted")
                _need(isinstance(items, dict) and isinstance(items.get("pulls"), dict)
                      and _REPO.fullmatch(str(items["pulls"].get("repo")))
                      and items.get("key_regex"), cid, "items needs pulls and key_regex")
                _need(isinstance(counted, dict) and all(counted.get(k) for k in
                                                        ("explorer", "key", "times")),
                      cid, "counted needs explorer, key and times")
        else:
            _need(isinstance(check.get("days"), (int, float)) and check["days"] >= 0, cid, "days")
            if "issues" in check:
                one = check["issues"]
                _need(isinstance(one, dict) and isinstance(one.get("repos"), list) and one["repos"]
                      and all(_REPO.fullmatch(str(r)) for r in one["repos"]), cid, "issues.repos")
            elif "missing_evidence" in check:
                _need(isinstance(check["missing_evidence"], dict)
                      and isinstance(check["missing_evidence"].get("runs"), int)
                      and check["missing_evidence"]["runs"] >= 2, cid,
                      "missing_evidence.runs is 2 or more")
            else:
                _need(isinstance(check.get("arm_errors"), dict)
                      and isinstance(check["arm_errors"].get("runs"), int)
                      and check["arm_errors"]["runs"] >= 2, cid, "arm_errors.runs is 2 or more")
        out.append(check)
    return out


# ----- issues -----


def finding_id(cid: str) -> str:
    return FINDING_PREFIX + cid


def marker(cid: str) -> str:
    return f"<!-- skills-evals:cross-check:{cid} -->"


def issue_text(check: dict, detail: str, run_url: str | None) -> tuple:
    """(title, body) of a failing check's issue: fixed text, the check's own
    description and caught case, and the public values it compared."""
    caught = check["caught"]
    lines = [
        "Kind: broken", "Severity: medium", f"Finding-ID: {finding_id(check['id'])}",
        marker(check["id"]), "",
        f"Cross-check `{check['id']}` ({check['kind']}) fails: {check['description'].strip()}",
        "", f"What it read: {detail}", "",
        f"This check would have caught: {caught['case'].strip()} "
        f"({caught['ref']}, {caught['date']}).", "",
        "Recommendation: fix: find which of the two sources is wrong or stale and fix that "
        "one, or, when the check itself is wrong, change or remove its entry in "
        "`evals/cross-checks.yml`. Closing this issue as not planned twice retires the check "
        "(scripts/cross_checks.py).", "",
        "This issue closes itself once the check passes."]
    if run_url:
        lines += ["", f"{work_item_issues.RUN_PREFIX}{run_url}"]
    lines += ["", "---", "_Filed by explorer-data.yml (scripts/cross_checks.py)._"]
    return f"Cross-check failed: {check['id']}", "\n".join(lines) + "\n"


def _stable(body: str) -> str:
    return "\n".join(line for line in body.splitlines()
                     if not line.startswith(work_item_issues.RUN_PREFIX)).strip()


def group_issues(issues: list) -> dict:
    """{check id: {"open": issue or None, "closed": [issues, newest first],
    "all": [issues]}} of the issues carrying a cross-check Finding-ID line."""
    out: dict = {}
    for issue in sorted(issues, key=lambda i: -i["number"]):
        for line in issue["body"].splitlines():
            match = _FINDING.fullmatch(line.strip())
            if match:
                slot = out.setdefault(match.group(1), {"open": None, "closed": [], "all": []})
                slot["all"].append(issue)
                if issue["state"] == "open":
                    slot["open"] = slot["open"] or issue
                else:
                    slot["closed"].append(issue)
                break
    return out


def plan(checks: list, results: dict, issues: list, retire: set, run_url: str | None,
         stamp: str, declined: frozenset = frozenset(), unreadable: frozenset = frozenset()) -> list:
    """The issue actions for the results ({id: Result}). `retire` holds the ids
    reported for retirement, which file and reopen nothing more; `declined` the
    ids whose newest closed issue was closed as not planned (nothing is filed
    until a person reopens it or the check passes); `unreadable` the ids whose
    close events could not be read (unknown for the lifecycle). An on-hold issue
    (open, or the newest closed one) is never touched."""
    known = group_issues(issues)
    tail = f"\n\n{work_item_issues.RUN_PREFIX}{run_url}" if run_url else ""
    actions = []
    for check in checks:
        cid, result = check["id"], results[check["id"]]
        slot = known.get(cid, {"open": None, "closed": [], "all": []})
        if result.status == "unknown" or cid in unreadable:
            continue
        held = [i for i in (slot["open"], slot["closed"][0] if slot["closed"] else None)
                if i and HOLD_LABEL in (i.get("labels") or [])]
        if held:
            actions.append({"alert": cid, "issue": held[0]["number"], "action": "none",
                            "reason": "the owner holds the issue (on-hold)"})
            continue
        if result.status == "fail":
            if cid in retire:
                actions.append({"alert": cid, "issue": None, "action": "none",
                                "reason": "the check is reported for retirement"})
            elif slot["open"]:
                title, body = issue_text(check, result.detail, run_url)
                same = _stable(slot["open"]["body"]) == _stable(body)
                actions.append({"alert": cid, "issue": slot["open"]["number"],
                                "action": "none" if same else "update-issue",
                                "reason": "the open issue stands" if same else "the reading changed",
                                "body": body})
            elif cid in declined:
                actions.append({"alert": cid, "issue": slot["closed"][0]["number"],
                                "action": "none", "reason": "the newest issue was closed as not planned"})
            elif slot["closed"]:
                actions.append({"alert": cid, "issue": slot["closed"][0]["number"],
                                "action": "reopen-issue", "reason": "the check fails again",
                                "comment": f"The check fails again as of {stamp} UTC: "
                                           f"{result.detail}. Reopening." + tail})
            else:
                title, body = issue_text(check, result.detail, run_url)
                actions.append({"alert": cid, "issue": None, "action": "create-issue",
                                "reason": "no issue", "title": title, "body": body,
                                "labels": [ALERT_LABEL, READY_LABEL]})
        elif slot["open"]:
            actions.append({"alert": cid, "issue": slot["open"]["number"],
                            "action": "close-issue", "reason": "the check passes",
                            "comment": f"The check passes as of {stamp} UTC. Closing." + tail})
    return actions


def commands(action: dict) -> list:
    issue = str(action["issue"])
    kind = action["action"]
    if kind == "create-issue":
        labels = [x for label in action["labels"] for x in ("--label", label)]
        return [["gh", "issue", "create", "-R", EVALS_REPO, "--title", action["title"],
                 *labels, "--body-file", "-"]]
    if kind == "update-issue":
        return [["gh", "issue", "edit", issue, "-R", EVALS_REPO, "--body-file", "-"]]
    if kind == "reopen-issue":
        return [["gh", "issue", "reopen", issue, "-R", EVALS_REPO],
                ["gh", "issue", "comment", issue, "-R", EVALS_REPO, "--body-file", "-"]]
    if kind == "close-issue":
        return [["gh", "issue", "comment", issue, "-R", EVALS_REPO, "--body-file", "-"],
                ["gh", "issue", "close", issue, "-R", EVALS_REPO, "--reason", "completed"]]
    return []


def close_reasons(gh, number: int) -> list:
    """The reasons of an issue's close events, oldest first."""
    text = gh(["api", "--paginate", f"repos/{EVALS_REPO}/issues/{number}/events",
               "--jq", '.[] | select(.event == "closed") | {reason: .state_reason}'])
    return [row.get("reason") for row in _lines(text)]


def retire_ids(checks: list, issues: list, gh) -> tuple:
    """(ids whose issues were closed as not planned RETIRE_AFTER times, ids whose
    newest closed issue was last closed as not planned, ids whose events could
    not be read)."""
    known = group_issues(issues)
    retire, declined, unreadable = set(), set(), set()
    for check in checks:
        slot = known.get(check["id"])
        if not slot:
            continue
        total, newest = 0, None
        try:
            for issue in slot["all"]:
                reasons = close_reasons(gh, issue["number"])
                total += reasons.count("not_planned")
                if slot["closed"] and issue is slot["closed"][0]:
                    newest = reasons[-1] if reasons else None
        except (retire_skill.RetireError, Unreadable):
            unreadable.add(check["id"])
            continue
        if total >= RETIRE_AFTER:
            retire.add(check["id"])
        if newest == "not_planned":
            declined.add(check["id"])
    return retire, declined, unreadable


def summary_text(checks: list, results: dict, retire: set) -> str:
    lines = ["## Cross-checks", "", "| Check | Result |", "|---|---|"]
    lines += [f"| `{c['id']}` | {results[c['id']].status} |" for c in checks]
    for cid in sorted(retire):
        lines += ["", f"**Retire this check: `{cid}`.** Its issues were closed as not planned "
                      f"{RETIRE_AFTER} times. Remove its entry from `evals/cross-checks.yml`."]
    return "\n".join(lines) + "\n"


def main(argv: list | None = None, *, gh=retire_skill.default_gh, out=sys.stdout,
         now: dt.datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--checks", type=Path, default=Path("evals/cross-checks.yml"))
    parser.add_argument("--doc", type=Path, required=True)
    parser.add_argument("--results", type=Path, default=None)
    parser.add_argument("--run-url", default=None)
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        checks = [c for c in load_checks(args.checks)
                  if "needs_file" not in c or Path(c["needs_file"]).is_file()]
        doc = json.loads(args.doc.read_text(encoding="utf-8"))
    except (CheckError, OSError, ValueError, UnicodeDecodeError, RecursionError) as exc:
        print(f"cross_checks: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    try:
        env = Env(doc, args.results, gh, now)
        results = {c["id"]: evaluate(c, env) for c in checks}
    except (CheckError, on_demand.OnDemandError, KeyError, TypeError, ValueError,
            re.error) as exc:
        print(f"cross_checks: {type(exc).__name__} while evaluating a check", file=sys.stderr)
        return 2
    for check in checks:
        out.write(f"{check['id']}: {results[check['id']].status}\n")
    failed = 0
    try:
        issues = work_item_issues.fetch_issues(gh)
        retire, declined, unreadable = retire_ids(checks, issues, gh)
        failed = len(unreadable)
        actions = plan(checks, results, issues, retire, args.run_url,
                       now.strftime("%Y-%m-%dT%H:%M:%SZ"), frozenset(declined),
                       frozenset(unreadable))
    except retire_skill.RetireError as exc:
        print(f"cross_checks: {exc}", file=sys.stderr)
        return 1
    for cid in sorted(retire):
        out.write(f"retire this check: {cid}\n")
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(summary_text(checks, results, retire))
    if args.dry_run:
        out.write(json.dumps({"dry_run": True, "actions": [
            {**a, "would_run": commands(a)} for a in actions]}, indent=2, sort_keys=True) + "\n")
        return 0
    if any(a["action"] == "create-issue" for a in actions):
        try:
            work_item_issues.ensure_labels(
                gh, [ALERT_LABEL, READY_LABEL],
                {**copy_alert_issues.ALERT_LABELS, **work_item_issues.LABELS})
        except retire_skill.RetireError as exc:
            print(f"cross_checks: {exc}", file=sys.stderr)
            return 1
    for action in actions:
        stdin = action.get("body") if action["action"] in ("create-issue", "update-issue") \
            else action.get("comment")
        try:
            for command in commands(action):
                gh(command[1:], stdin if "--body-file" in command else None)
        except retire_skill.RetireError as exc:
            failed += 1
            print(f"cross_checks: {action['alert']}: {exc}", file=sys.stderr)
            continue
        if action["action"] != "none":
            out.write(f"{action['action']}: {action['alert']}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
