#!/usr/bin/env python3
"""Validate a routine's `claude/eval-<run id>` branch and stage its results.

ADR 0010 decision 2: the eval routine pushes its results to
`claude/eval-<run id>`, and that branch is UNTRUSTED input to Actions (an AI
run wrote it). `.github/workflows/routine-eval-ingest.yml` runs this script
from the default branch's checkout, never from the pushed branch, and only
ever reads the branch's objects through git plumbing (`git diff --raw`,
`git cat-file`). Nothing from the branch is executed, imported or checked out.

What a branch must look like to be ingested:

  * its name is `claude/eval-<YYYYMMDDTHHMMSSZ>-<6 hex>` (BRANCH_RE);
  * its tip, diffed against its merge-base with the default branch, ADDS
    files and nothing else, every one a regular non-executable file (mode
    100644: no symlink, no submodule, no executable bit), all under ONE
    `eval-results/<run id>/` directory (SOURCE_ROOT), where `<run id>` is
    the branch's own;
  * every added path has one of the shapes the harness writes
    (`parse_result_path`): `<key>/<timestamp>/report.md`,
    `<key>/<timestamp>/[<fixture>/]<arm>[/trial-<k>]/summary.json` and the
    same arm directory's `transcripts/tool_trace.json`. Anything else,
    `raw.json` included, rejects the whole branch;
  * every file is under its size cap, valid UTF-8 with no control
    characters, and passes its schema (`check_summary`, `check_tool_trace`,
    `check_report`).

A rejected branch stages nothing. An accepted one is written to
`<out>/routine-results/<run id>/<path below the run id>`, a deterministic
path the `place` subcommand then copies onto a `persistent/eval-results`
checkout, refusing to overwrite a file that differs.

Subcommands (all output is `key=value` lines of already-validated values,
for $GITHUB_OUTPUT):

  resolve  --event-name NAME --event-path PATH    (adds kind=eval|cost|spend)
  validate --repo DIR --base REF --source REF --branch NAME
           [--expect-sha SHA] [--results-ref REF] --out DIR   (adds kind=, dest=)
  place    --staged DIR --tree DIR [--kind eval|cost|spend]
  estimate --tree DIR --run-id ID

A `claude/eval-cost-<run id>` branch (#572 part 1, 2026-11-02) is the other
kind: `validate` dispatches on the branch regex to `validate_cost`, which
accepts exactly one `improve-cost/<run id>/cost.json` passing
scripts/improve_cost.py's `check_record` and stages it at
`improve-costs/<run id>.json`. A rejection of either kind exits 1 (the run
goes red: that is the alarm). `place --kind cost` keeps the first record
ingested for a run id and reports `conflict=true`, exit 0, for a differing
second one.

A `claude/spend-<YYYYMMDDTHHMMSSZ>` branch is the third kind: the private
dashboard refresh (`dashboard/build.py --spend`) pushes the account's weekly
spend totals as exactly one `spend/weekly.json` in explorer/schema.json's
`$defs.spend_file` shape. `validate_spend` holds it to weekly totals only
(SPEND_KEYS and SPEND_WEEK_KEYS, never a per-session, per-thread or
id-bearing field) and stages it at `spend/weekly.json`; `place --kind spend`
replaces the file there unless the one already there was generated later
(`stale=true`, exit 0). Whether the public explorer shows it is
evals/public-export.yml's `include_spend`, read by explorer_data.py.
A week row that carries `locked_at` is written once (skills-evals#1274, W4):
`validate --results-ref REF` (the workflow gives the results branch, fetched
for a spend branch) rejects a file that changes or drops such a row on that
ref, and `place --kind spend` checks the same on the tree it writes.

`estimate` writes `routine-results/<run id>/cost_estimate.json` beside a run
just placed (owner decision, 2026-11-01): each run_eval invocation's
`usage.cost_estimate` with its `points` filled in, at the points-per-dollar
rate the runs already on the tree measure (`calibrate`, the meter figure,
with its whole-percent range), and each invocation and the document carry
`estimated_points` (points, low, high, complete): the invocation's trial token
counts priced by type through `allowance_points.estimate_blocks`, null when
nothing is priced. It reads only the tree, never the branch, and never
rewrites a file that is there.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
import re
import subprocess
from fractions import Fraction
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage_feed_check  # noqa: E402 (stdlib only, beside this file: a scripts-only checkout has it)


def _harness():
    """(allowance_points, budget) from harness/, imported only by the cost
    estimate: scripts/board_feed.py imports this module standalone, beside
    nothing but itself, and must not need the harness or yaml."""
    harness = str(Path(__file__).resolve().parent.parent / "harness")
    if harness not in sys.path:
        sys.path.insert(0, harness)
    import allowance_points  # noqa: PLC0415
    import budget  # noqa: PLC0415
    return allowance_points, budget


def _cost_weekday() -> int:
    """The weekday (Monday 0, UTC) the cost weeks start on (evals/account-week.yml)."""
    _harness()
    import account_week  # noqa: PLC0415
    return account_week.cost_start().weekday()


def _rate_share(run_id: str) -> float:
    """The share of the usual rate the plan's limits counted a run at, from its
    run id's fire time (harness/account_week.py `rate_share`)."""
    _harness()
    import account_week  # noqa: PLC0415
    try:
        return account_week.rate_share(
            datetime.strptime(run_id[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc))
    except ValueError:
        return 1.0


# ---------------------------------------------------------------------------
# Names and shapes.

RUN_ID = r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}"
BRANCH_RE = re.compile(rf"claude/eval-(?P<run_id>{RUN_ID})")
#: An improve run's cost record (#572 part 1, 2026-11-02): the routine
#: pushes `claude/eval-cost-<run id>` on EVERY improve or guidance-improve
#: exit, adding exactly COST_SOURCE. Used with fullmatch only, so it and
#: BRANCH_RE never match one name (`cost-` is not a run id's digits).
COST_BRANCH_RE = re.compile(rf"claude/eval-cost-(?P<run_id>{RUN_ID})")
COST_SOURCE_ROOT = "improve-cost"
COST_SOURCE_NAME = "cost.json"
#: Where an accepted record lands on persistent/eval-results: its own root,
#: never `routine-results/`, which the allowance guard and `calibrate` read
#: as one directory per ingested EVAL run (a cost record there would free
#: an eval fire's reservation).
COST_DEST_ROOT = "improve-costs"
COST_CAP = 4 * 1024
#: The dashboard refresh's weekly spend totals: the branch is named for the
#: UTC second it was pushed (no `eval-` prefix, so no `claude/eval-*`
#: trigger or ingest pattern can match it, and back) and adds exactly
#: SPEND_SOURCE, which lands at SPEND_DEST on persistent/eval-results
#: (explorer_public.build_spend reads it there). Latest generated wins.
SPEND_BRANCH_RE = re.compile(r"claude/spend-(?P<run_id>[0-9]{8}T[0-9]{6}Z)")
SPEND_SOURCE = "spend/weekly.json"
SPEND_DEST = "spend/weekly.json"
SPEND_CAP = 64 * 1024
SPEND_MAX_WEEKS = 1040
#: The only keys a spend file may carry: explorer/schema.json `$defs.spend_file`
#: allows more, and this gate does not, so a per-session or per-thread row can
#: never reach the public results branch.
SPEND_KEYS = frozenset({"schema", "generated_at", "plan", "weeks", "total", "loop_jobs",
                        "eval_routine", "rates", "scheduled_basis", "scheduled_model"})
SPEND_RATES_KEYS = frozenset({"eval_usd_per_point", "scheduled_task_usd_per_point", "thread_usd_per_point"})
SPEND_LOOP_JOBS_KEYS = frozenset({"as_of", "points_per_week", "usd_per_week", "big_parts"})
SPEND_EVAL_ROUTINE_KEYS = frozenset({"as_of", "points_per_fire", "usd_per_fire", "fires"})
SPEND_WEEK_KEYS = frozenset({"week", "table", "locked_at", "eval_runs", "plan_meter_points", "api_usd",
                             "thread_spend_usd", "cost_per_verdict", "plan", "run_usd",
                             "scheduled_usd", "run_points", "scheduled_points", "scheduled_loop_points"})
#: A week row that carries `locked_at` is locked (skills-evals#1274, W4): the refresh stamps it once,
#: and from then on the row is written once. `validate_spend` and `place` refuse a file that changes
#: or drops one that is on the results branch. The stamp is a UTC second, as the refresh writes it.
SPEND_LOCKED_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
#: The columns a locked row must hold as numbers: the refresh copies them out of it
#: (dashboard/build.py `lock_columns`, scripts/spend_weeks.py `eval_weeks`). The scheduled columns
#: may be null (no fire ledger yet) and are copied as they are.
SPEND_LOCKED_NUMBERS = ("eval_runs", "run_points", "run_usd", "api_usd", "plan_meter_points",
                        "thread_spend_usd")
#: A week row names the weight table its points figures are priced with
#: (skills-evals#1274, W0). A copy of explorer_public's `_TABLE_RE`; a test holds them equal.
SPEND_TABLE_RE = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,63}")
SPEND_TOTAL_KEYS = frozenset({"since", "verdicts", "usd", "run_usd", "thread_spend_usd",
                              "api_usd", "cost_per_verdict", "scheduled_usd", "scheduled_since",
                              "run_points", "scheduled_points", "verdicts_including_removed"})
#: Copies of explorer_public's FORBIDDEN_ID_RE and _PLAN_RE (that module
#: needs PyYAML and the harness, which this job does not install); a test
#: holds them equal.
FORBIDDEN_ID_RE = re.compile(r"(?:cse|session|cmsg|trig|trigger|thread|thr)_"
                             r"(?=[a-z]*[0-9A-Z])[A-Za-z0-9]{6,}")
PLAN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,39}")
SHA_RE = re.compile(r"[0-9a-f]{40}")
TIMESTAMP_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
TRIAL_RE = re.compile(r"trial-(?P<k>[1-9][0-9]?)")
#: The trial cap the harness itself enforces (run_eval.MAX_TRIALS).
MAX_TRIALS = 20
#: Names a fixture or arm segment may not take: each is a file or directory
#: name the harness writes inside a run, so it would make a path ambiguous.
RESERVED_NAMES = frozenset({"report.md", "summary.json", "transcripts",
                            "tool_trace.json", "raw.json"})

#: The one top-level directory the routine pushes results under: its saved
#: prompt (edited 2026-10-06, owner's answer "Pin eval-results/") writes
#: `eval-results/<run id>/` at the repo root and commits nothing else.
SOURCE_ROOT = "eval-results"
#: Branches pushed before the root was pinned, by run id and commit sha,
#: with the root each used. Only claude/eval-20261006T192432Z-93755e needs an entry
#: (`results/<run id>/`); claude/eval-20261006T194256Z-f944ea already used
#: `eval-results/`. claude/eval-20261006T195724Z-a3f2d3 wrote
#: `results/<key>/` with no run id directory and stays rejected.
LEGACY_ROOTS = {("20261006T192432Z-93755e",
                 "c3521ee53809daea4570e5fe80f3ac847959f88a"): "results"}
#: Where accepted results land on persistent/eval-results. Not `results/`:
#: that tree is eval.yml's main-pinned WIF output and the badge input, and
#: routine results are a local exhibit only (ADR 0010, decision 3), not
#: comparable to it until a paired run shows they agree.
DEST_ROOT = "routine-results"

#: Which validated result files are kept long-term on persistent/eval-results
#: (owner's answer, 2026-10-06: "summary + report only"). Every file is
#: validated either way; a file left out of this set is checked and then not
#: copied. `tool_trace.json` is dropped: harness/cli_json.py's tool-trace
#: notes say traces are never committed to persistent/eval-results.
KEEP_LONG_TERM = frozenset({"summary.json", "report.md"})

#: Byte caps, per file kind. The real files are 1.8 to 7.6 KB; the trace cap
#: leaves room for the harness's own 64 KiB event cap (TRACE_MAX_BYTES,
#: measured compact) once pretty-printed.
SIZE_CAPS = {"summary.json": 64 * 1024, "tool_trace.json": 192 * 1024,
             "report.md": 64 * 1024}
MAX_FILES = 256
MAX_TOTAL_BYTES = 4 * 1024 * 1024

#: Bounds for a free-form JSON value (agent usage, aggregates, guidance
#: extras): it may hold any JSON, but only so much of it.
MAX_DEPTH = 8
MAX_STRING = 4096
MAX_ITEMS = 512


class Rejected(Exception):
    """The branch, or one of its files, is not ingestible. The message never
    quotes file content: it names a path and a reason."""


# ---------------------------------------------------------------------------
# Paths.

def parse_result_path(rel: str) -> dict:
    """The parts of one path below `eval-results/<run id>/`, or Rejected.

    Returns {"kind", "key", "timestamp", "fixture", "arm", "trial"}; kind is
    the file's basename, which is also its schema.
    """
    parts = rel.split("/")
    if any(not p for p in parts) or len(parts) > 8:
        raise Rejected(f"{rel!r}: not a result path")
    stamps = [i for i, p in enumerate(parts) if TIMESTAMP_RE.fullmatch(p)]
    if len(stamps) != 1:
        raise Rejected(f"{rel!r}: needs exactly one timestamp segment")
    at = stamps[0]
    key_parts, below = parts[:at], parts[at + 1:]
    prefix_fixture = None
    if key_parts and key_parts[0] == "guidance" and len(key_parts) in (2, 3):
        if not NAME_RE.fullmatch(key_parts[1]):
            raise Rejected(f"{rel!r}: bad guidance section name")
        if len(key_parts) == 3:
            prefix_fixture = key_parts.pop()
            if (not NAME_RE.fullmatch(prefix_fixture) or prefix_fixture in RESERVED_NAMES
                    or TRIAL_RE.fullmatch(prefix_fixture)):
                raise Rejected(f"{rel!r}: bad guidance fixture name")
    elif len(key_parts) != 1 or not NAME_RE.fullmatch(key_parts[0]) \
            or key_parts[0] == "guidance":
        raise Rejected(f"{rel!r}: bad subject key")
    found = {"key": "/".join(key_parts), "timestamp": parts[at],
             "fixture": prefix_fixture, "arm": None, "trial": None}
    if below == ["report.md"]:
        return {"kind": "report.md", **found}
    if below[-1:] == ["summary.json"]:
        kind, arm_path = "summary.json", below[:-1]
    elif below[-2:] == ["transcripts", "tool_trace.json"]:
        kind, arm_path = "tool_trace.json", below[:-2]
    else:
        raise Rejected(f"{rel!r}: not a file the harness publishes")
    if arm_path and TRIAL_RE.fullmatch(arm_path[-1]):
        trial = int(TRIAL_RE.fullmatch(arm_path[-1]).group("k"))
        if trial > MAX_TRIALS:
            raise Rejected(f"{rel!r}: trial number out of range")
        found["trial"] = trial
        arm_path = arm_path[:-1]
    if len(arm_path) not in (1, 2):
        raise Rejected(f"{rel!r}: expected [<fixture>/]<arm>")
    for name in arm_path:
        if not NAME_RE.fullmatch(name) or name in RESERVED_NAMES \
                or TRIAL_RE.fullmatch(name) or TIMESTAMP_RE.fullmatch(name):
            raise Rejected(f"{rel!r}: bad fixture or arm name")
    if len(arm_path) == 2:
        if prefix_fixture is not None:
            raise Rejected(f"{rel!r}: fixture occurs twice")
        found["fixture"] = arm_path[0]
    found["arm"] = arm_path[-1]
    return {"kind": kind, **found}


# ---------------------------------------------------------------------------
# Content.

def decode_text(data: bytes, where: str) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Rejected(f"{where}: not UTF-8") from None
    if any((ord(c) < 32 and c not in "\n\t") or ord(c) == 127 for c in text):
        raise Rejected(f"{where}: has a control character")
    return text


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Rejected("duplicate JSON key")
        out[key] = value
    return out


def _no_constant(name):
    raise Rejected(f"non-finite JSON number {name}")


def load_json(text: str, where: str):
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates,
                          parse_constant=_no_constant)
    except Rejected as exc:
        raise Rejected(f"{where}: {exc}") from None
    except (ValueError, RecursionError):
        raise Rejected(f"{where}: not valid JSON") from None


def is_number(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def bounded(value, where: str, depth: int = 0) -> None:
    """Any JSON value, within MAX_DEPTH / MAX_STRING / MAX_ITEMS."""
    if depth > MAX_DEPTH:
        raise Rejected(f"{where}: nested too deep")
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        if not is_number(value):
            raise Rejected(f"{where}: not a finite number")
        return
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            raise Rejected(f"{where}: string too long")
        return
    if isinstance(value, list):
        if len(value) > MAX_ITEMS:
            raise Rejected(f"{where}: list too long")
        for item in value:
            bounded(item, where, depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > MAX_ITEMS:
            raise Rejected(f"{where}: object too large")
        for key, item in value.items():
            if len(key) > 128:
                raise Rejected(f"{where}: key too long")
            bounded(item, where, depth + 1)
        return
    raise Rejected(f"{where}: unexpected JSON type")


def _string(value, where, limit, *, null=False):
    if value is None and null:
        return
    if not isinstance(value, str) or len(value) > limit:
        raise Rejected(f"{where}: expected a string of at most {limit} chars")


def _integer(value, where, low, high, *, null=False):
    if value is None and null:
        return
    if isinstance(value, bool) or not isinstance(value, int) \
            or not low <= value <= high:
        raise Rejected(f"{where}: expected an integer in {low}..{high}")


def _number(value, where, low, high, *, null=False):
    if value is None and null:
        return
    if not is_number(value) or not low <= value <= high:
        raise Rejected(f"{where}: expected a number in {low}..{high}")


def _object(value, where, allowed, required=()):
    if not isinstance(value, dict):
        raise Rejected(f"{where}: expected an object")
    extra = set(value) - set(allowed)
    if extra:
        raise Rejected(f"{where}: unexpected keys {sorted(extra)}")
    missing = set(required) - set(value)
    if missing:
        raise Rejected(f"{where}: missing keys {sorted(missing)}")


#: `run_eval.sandbox_probe_status` values.
SANDBOX_PROBE_STATUSES = ("passed", "failed", "skipped", "not_run")
MODEL_ID_RE = re.compile(r"[^\s`|]{1,128}")
#: A summary's `judge` when the pair's objective result decided it (#371).
JUDGE_SKIPPED = {"status": "skipped", "reason": "objective-decided"}

SUMMARY_REQUIRED = ("arm", "timestamp", "error", "agent", "objective_checks",
                    "judge", "harness", "models_used", "judge_models_used")
#: `_write_summary`'s own keys, its `extra` keys for a skill fixture (fixture,
#: n, trial, and the trial aggregate's) and a guidance subject's.
SUMMARY_ALLOWED = SUMMARY_REQUIRED + (
    "skill", "fixture", "n", "trial",
    "errors", "scored", "trial_errors", "aggregate",
    "subject", "section", "mode", "bytes", "delivery", "hook_verdict",
    "installed", "decoy", "hook_returncode", "guard",
    "model_tokens", "cross_model", "guidance_violations") + ("pairing", "role", "context",
                                      "context_subject", "arm_context") + ("run", "usage") + (
    "judge_selection", "fixture_digest", "judge_conditional",
    # What the arm sandbox canary did (#1024, run_eval.sandbox_probe_status).
    "sandbox_probe") + (
    # An isolation guidance run's pooling key (#124): its fixture directory's
    # name and the section's and the rest of the guidance's digests.
    "fixture_name", "guidance_digests") + (
    # A guidance arm's own session receipt (#139, harness/guidance.py
    # receipt_verdict).
    "receipt",) + (
    # The usage feed block (AI Usage's port; harness/usage_feed.py): optional,
    # and held to usage_feed_check at ingest, where a block that fails it is
    # removed and counted, never a reason to refuse the run.
    "usage_feed",) + (
    # Whether a trial opened the skill under test (harness/skill_opened.py);
    # an arm's count is `aggregate.skill_opened`. Summaries from before it
    # was recorded have neither, which reads as unknown.
    "skill_opened",)
#: harness/skill_opened.py's HOW and REASONS, copied: a scripts-only
#: checkout has no harness. A test holds them equal.
SKILL_OPENED_HOW = ("skill-tool", "read")
SKILL_OPENED_REASONS = ("no_skill_under_test", "not_offered", "no_transcript",
                        "prompt_invokes_skill", "unresolved_command")
#: A guidance summary's `guidance_digests` (harness/guidance.py content_digests).
GUIDANCE_DIGEST_KEYS = ("section", "rest")
#: Allowed, not required: the digest of the `section` arm's tokenless payload,
#: which summaries from before it was recorded lack.
GUIDANCE_DIGEST_OPTIONAL = ("section_payload",)
#: A summary's `judge_selection` (#371): which model judges the arm, and the
#: rule that chose it. Null when the run selected no judge.
JUDGE_SELECTION_KEYS = ("model", "rule", "arm_tier", "judge_tier")
JUDGE_SELECTION_RULES = ("tier-above-arm", "roster-judge", "fixture-pin")
AGENT_KEYS = ("usage", "cost_usd", "num_turns", "duration_ms")
#: `harness` keys every summary has carried since #71; `effort` and
#: `git_version` (#535, run_eval.git_version) came later and are optional, so
#: an older summary still ingests.
HARNESS_KEYS = ("name", "version", "permission_mode")
HARNESS_ALLOWED = HARNESS_KEYS + ("effort", "git_version")
#: `harness.git_version`: `git --version`'s first line, as run_eval reduces
#: it (VERSION_MAX_CHARS characters of [A-Za-z0-9._() -]), or null.
GIT_VERSION_RE = re.compile(r"git version [0-9][A-Za-z0-9._() -]{0,51}")
#: run_eval's agent effort levels (guidance.EFFORT_LEVELS; a test pins the
#: two together). Null is the CLI's default.
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
#: run_eval's per-model counts (MODEL_TOKEN_FIELDS), its cap on one
#: (MAX_TOKEN_COUNT) and on the models kept (MODELS_USED_MAX).
MODEL_TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens",
                    "cache_creation_input_tokens")
MAX_TOKEN_COUNT = 10 ** 12
MAX_MODELS = 16
CROSS_MODEL_KEYS = ("model", "canonical_model", "complete", "dropped",
                    "other_share", "threshold", "flagged")
#: run_eval.CROSS_MODEL_SHARE_THRESHOLD: a summary may not move it.
CROSS_MODEL_SHARE_THRESHOLD = 0.5
#: How far a recorded share may sit from the one its counts give.
SHARE_TOLERANCE = 1e-9
#: run_eval.canonical_model_id's rules, repeated here because this script
#: imports nothing from the harness; a test runs both over the same cases.
_CANONICAL_ID = re.compile(r"claude-[a-z0-9]+(?:[.-][a-z0-9]+)*")
_ID_SUFFIX_VARIANT = re.compile(r"\[[^\]]*\]$")
_ID_PREFIX_BEDROCK = re.compile(r"^(?:[a-z]{2,4}\.)?anthropic\.")
_ID_SUFFIX_BEDROCK = re.compile(r"-v\d+(?::\d+)?$")
_ID_SUFFIX_DATE = re.compile(r"(?:-|@)\d{8}$")


def canonical_model_id(model) -> str | None:
    """run_eval.canonical_model_id: the canonical id a model string names,
    or None when it is not a full model id."""
    if not isinstance(model, str):
        return None
    text = _ID_SUFFIX_VARIANT.sub("", model.strip())
    text = _ID_PREFIX_BEDROCK.sub("", text)
    text = _ID_SUFFIX_BEDROCK.sub("", text)
    text = _ID_SUFFIX_DATE.sub("", text)
    return text if _CANONICAL_ID.fullmatch(text) else None


def expected_parts(tokens: dict, own_id: str) -> tuple | None:
    """(tokens on other models, all tokens) that `tokens` gives for the arm
    model `own_id`, as run_eval computes them; None when it cannot be
    told."""
    other = total = 0
    for model, counts in tokens.items():
        values = [counts[name] for name in MODEL_TOKEN_KEYS]
        entry_id = canonical_model_id(counts["canonical_model"] or model)
        if any(v is None for v in values) or entry_id is None:
            return None
        entry_total = sum(values)
        if entry_total > MAX_TOKEN_COUNT:
            return None
        total += entry_total
        if entry_id != own_id:
            other += entry_total
    if not tokens or total <= 0 or total > MAX_TOKEN_COUNT:
        return None
    return other, total


def over_threshold(other, total) -> bool:
    """`other / total` above CROSS_MODEL_SHARE_THRESHOLD, compared exactly
    (rationals, not floats), as run_eval flags it."""
    return Fraction(other) > Fraction(CROSS_MODEL_SHARE_THRESHOLD) * Fraction(total)


def check_model_tokens(value, where: str) -> None:
    """`model_tokens`: at most MAX_MODELS model ids, each with exactly the
    four counts (null, or a finite number in 0..MAX_TOKEN_COUNT) and its
    `canonical_model` (null or a model id)."""
    if not isinstance(value, dict) or len(value) > MAX_MODELS:
        raise Rejected(f"{where}: model_tokens must be an object of at most "
                       f"{MAX_MODELS} models")
    for model, counts in value.items():
        if not MODEL_ID_RE.fullmatch(model):
            raise Rejected(f"{where}: model_tokens key is not a model id")
        keys = MODEL_TOKEN_KEYS + ("canonical_model",)
        _object(counts, f"{where}: model_tokens entry", keys, keys)
        for name in MODEL_TOKEN_KEYS:
            _number(counts[name], f"{where}: model_tokens count", 0,
                    MAX_TOKEN_COUNT, null=True)
        canonical = counts["canonical_model"]
        if canonical is not None and not (isinstance(canonical, str)
                                          and MODEL_ID_RE.fullmatch(canonical)):
            raise Rejected(f"{where}: model_tokens canonical_model is not a "
                           "model id")


def check_cross_model(value, where: str, tokens) -> None:
    """`cross_model`: exactly CROSS_MODEL_KEYS, each its own type, and
    consistent with itself and with `tokens`, the summary's (already
    checked) `model_tokens`: completeness agrees with `dropped`, an
    incomplete accounting has no share or flag, the threshold is the fixed
    one, the flag is the share against it, and the share is the one the
    counts give."""
    _object(value, f"{where}: cross_model", CROSS_MODEL_KEYS, CROSS_MODEL_KEYS)
    for name in ("model", "canonical_model"):
        model = value[name]
        if model is not None and not (isinstance(model, str)
                                      and MODEL_ID_RE.fullmatch(model)):
            raise Rejected(f"{where}: cross_model.{name} is not a model id")
    if not isinstance(value["complete"], bool):
        raise Rejected(f"{where}: cross_model.complete is not a bool")
    _integer(value["dropped"], f"{where}: cross_model.dropped", 0, MAX_ITEMS)
    _number(value["other_share"], f"{where}: cross_model.other_share", 0, 1,
            null=True)
    _number(value["threshold"], f"{where}: cross_model.threshold", 0, 1)
    if value["flagged"] is not None and not isinstance(value["flagged"], bool):
        raise Rejected(f"{where}: cross_model.flagged is not a bool or null")

    complete, share = value["complete"], value["other_share"]
    if complete and (value["dropped"] or not tokens):
        raise Rejected(f"{where}: cross_model is complete with entries dropped "
                       "or none recorded")
    if not complete and (share is not None or value["flagged"] is not None):
        raise Rejected(f"{where}: cross_model has a share or flag for an "
                       "incomplete accounting")
    if value["threshold"] != CROSS_MODEL_SHARE_THRESHOLD:
        raise Rejected(f"{where}: cross_model.threshold is not "
                       f"{CROSS_MODEL_SHARE_THRESHOLD}")
    own_id = canonical_model_id(value["model"])
    if value["canonical_model"] != own_id:
        raise Rejected(f"{where}: cross_model.canonical_model does not match "
                       "its model")
    # Both the share and the flag are checked against the COUNTS, never the
    # flag against the supplied share: a share within the float tolerance of
    # the true one can sit on the other side of the threshold.
    parts = expected_parts(tokens, own_id) if complete and own_id else None
    if (share is None) != (parts is None) or (
            share is not None
            and abs(share - parts[0] / parts[1]) > SHARE_TOLERANCE):
        raise Rejected(f"{where}: cross_model.other_share does not match the "
                       "model_tokens counts")
    expected_flag = None if parts is None else over_threshold(*parts)
    if value["flagged"] != expected_flag:
        raise Rejected(f"{where}: cross_model.flagged does not match the "
                       "model_tokens counts")


#: An in-place arm's record (ADR 0012, run_eval._in_place_record): all five
#: keys or none. A summary without them is an isolation run.
IN_PLACE_KEYS = ("pairing", "role", "context", "context_subject", "arm_context")
SHA_RE = re.compile(r"[0-9a-f]{40}")
DIGEST_RE = re.compile(r"[0-9a-f]{64}")
REPOSITORY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9._-]{1,100}")
CONTEXT_KEYS = ("repository", "revision", "digest", "lock_digest", "sources",
                "guidance", "measurements")
#: Optional in `context` (#535, ADR 0012's fleet hooks addendum): the digest
#: of the fleet hook set the arm ran with (run_eval's
#: fleet_hooks.HookSet.digest). Absent for an unhooked run and in every
#: summary from before the hooks.
CONTEXT_OPTIONAL = ("fleet_hooks_digest",)
SOURCE_KEYS = ("registry", "revision", "digest", "bundles")
CONTEXT_GUIDANCE_KEYS = ("revision", "digest", "bytes", "sections", "hook_digest")
MEASUREMENT_KEYS = ("guidance_bytes", "skill_catalog_bytes", "skill_payload_bytes")
#: run_eval's hard budget ceiling (context.BUDGET_MAX), the largest a
#: measurement can be.
MAX_CONTEXT_BYTES = 64 * 1024 * 1024
MAX_CONTEXT_ITEMS = 64
SUBJECT_KEYS = {
    "skill": ("kind", "registry", "bundle", "skill", "action", "deployed_digest",
              "tested_digest", "bytes"),
    "guidance": ("kind", "section", "file", "heading", "action", "start_char",
                 "end_char", "start_byte", "end_byte", "bytes", "deployed_digest",
                 "tested_digest", "tested_bytes"),
}
#: Optional in a skill context_subject (skills-evals#548): which copy the with
#: arm tested, "main" (the registry checkout's) or "candidate"
#: (--subject-candidate), and for "main" the checkout's HEAD commit. Older
#: summaries lack both.
SUBJECT_OPTIONAL = {"skill": ("subject_source", "subject_revision")}
ARM_CONTEXT_KEYS = ("skills", "skills_digest", "guidance_bytes",
                    "guidance_digest", "subject_present")
#: Optional in arm_context (#70): the digest of the arm's skills other than
#: the subject, which compute_gates pairs the two arms by. Older summaries
#: lack it; their cells cannot be paired.
ARM_CONTEXT_OPTIONAL = ("others_digest",)


def _pattern(value, where, pattern, *, null=False):
    if value is None and null:
        return
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Rejected(f"{where}: malformed")


def check_in_place(doc, where: str, parts: dict) -> None:
    """An in-place arm's context record: bounded, well-formed, and
    consistent with its arm, its key and itself."""
    present = [key for key in IN_PLACE_KEYS if key in doc]
    if not present:
        return
    if len(present) != len(IN_PLACE_KEYS):
        raise Rejected(f"{where}: in-place keys come together")
    if doc["pairing"] != "in_place":
        raise Rejected(f"{where}: pairing must be in_place")
    if doc["role"] not in ("with", "without") or \
            doc["arm"].startswith("with_") != (doc["role"] == "with"):
        raise Rejected(f"{where}: role does not match its arm")

    context = doc["context"]
    _object(context, f"{where}: context", CONTEXT_KEYS + CONTEXT_OPTIONAL, CONTEXT_KEYS)
    if "fleet_hooks_digest" in context:
        _pattern(context["fleet_hooks_digest"], f"{where}: context.fleet_hooks_digest",
                 DIGEST_RE)
    _pattern(context["repository"], f"{where}: context.repository", REPOSITORY_RE)
    _pattern(context["revision"], f"{where}: context.revision", SHA_RE)
    _pattern(context["digest"], f"{where}: context.digest", DIGEST_RE)
    _pattern(context["lock_digest"], f"{where}: context.lock_digest", DIGEST_RE,
             null=True)
    sources = context["sources"]
    if not isinstance(sources, list) or len(sources) > MAX_CONTEXT_ITEMS \
            or (context["lock_digest"] is None) != (not sources):
        raise Rejected(f"{where}: context.sources must be a short list, empty "
                       "exactly when there is no lock")
    seen_sources, seen_bundles = set(), set()
    for source in sources:
        _object(source, f"{where}: context source", SOURCE_KEYS, SOURCE_KEYS)
        _pattern(source["registry"], f"{where}: source registry", REPOSITORY_RE)
        _pattern(source["revision"], f"{where}: source revision", SHA_RE)
        _pattern(source["digest"], f"{where}: source digest", DIGEST_RE)
        identity = (source["registry"], source["revision"], source["digest"])
        if identity in seen_sources:
            raise Rejected(f"{where}: duplicate context source")
        seen_sources.add(identity)
        bundles = source["bundles"]
        if not isinstance(bundles, list) or not bundles \
                or len(bundles) > MAX_CONTEXT_ITEMS:
            raise Rejected(f"{where}: source bundles must be a short list")
        for bundle in bundles:
            _object(bundle, f"{where}: bundle", ("name", "digest"), ("name", "digest"))
            _pattern(bundle["name"], f"{where}: bundle name", NAME_RE)
            if bundle["name"] in seen_bundles:
                raise Rejected(f"{where}: duplicate context bundle")
            seen_bundles.add(bundle["name"])
            _pattern(bundle["digest"], f"{where}: bundle digest", DIGEST_RE)
    proof = context["guidance"]
    _object(proof, f"{where}: context.guidance", CONTEXT_GUIDANCE_KEYS,
            CONTEXT_GUIDANCE_KEYS)
    _pattern(proof["revision"], f"{where}: guidance revision", SHA_RE)
    _pattern(proof["digest"], f"{where}: guidance digest", DIGEST_RE)
    _pattern(proof["hook_digest"], f"{where}: hook digest", DIGEST_RE, null=True)
    if proof["hook_digest"] is None:
        raise Rejected(f"{where}: in-place context requires a hook digest")
    _integer(proof["bytes"], f"{where}: guidance bytes", 1, MAX_CONTEXT_BYTES)
    if not isinstance(proof["sections"], list) or \
            len(proof["sections"]) > MAX_CONTEXT_ITEMS:
        raise Rejected(f"{where}: guidance sections must be a short list")
    for section in proof["sections"]:
        _pattern(section, f"{where}: guidance section", NAME_RE)
    if len(proof["sections"]) != len(set(proof["sections"])):
        raise Rejected(f"{where}: duplicate guidance section")
    measurements = context["measurements"]
    _object(measurements, f"{where}: measurements", MEASUREMENT_KEYS,
            MEASUREMENT_KEYS)
    for key in MEASUREMENT_KEYS:
        _integer(measurements[key], f"{where}: {key}", 0, MAX_CONTEXT_BYTES)
    if measurements["guidance_bytes"] != proof["bytes"]:
        raise Rejected(f"{where}: guidance bytes disagree")

    subject = doc["context_subject"]
    kind = "guidance" if parts["key"].startswith("guidance/") else "skill"
    if not isinstance(subject, dict) or subject.get("kind") != kind:
        raise Rejected(f"{where}: context_subject kind does not match its key")
    _object(subject, f"{where}: context_subject",
            SUBJECT_KEYS[kind] + SUBJECT_OPTIONAL.get(kind, ()), SUBJECT_KEYS[kind])
    if subject["action"] not in ("removed", "added"):
        raise Rejected(f"{where}: context_subject.action is not removed or added")
    _pattern(subject["tested_digest"], f"{where}: tested digest", DIGEST_RE)
    _pattern(subject["deployed_digest"], f"{where}: deployed digest", DIGEST_RE,
             null=True)
    # Removed: a candidate may replace the deployed subject in with.
    # Added: nothing deployed.
    if (subject["action"] == "removed") != (subject["deployed_digest"] is not None):
        raise Rejected(f"{where}: context_subject digests do not match its action")
    _integer(subject["bytes"], f"{where}: context_subject.bytes", 0, MAX_CONTEXT_BYTES)
    if kind == "skill":
        _pattern(subject["registry"], f"{where}: subject registry", REPOSITORY_RE)
        _pattern(subject["bundle"], f"{where}: subject bundle", NAME_RE)
        if subject["action"] == "removed" and not any(
                source["registry"] == subject["registry"] and any(
                    bundle["name"] == subject["bundle"] for bundle in source["bundles"])
                for source in sources):
            raise Rejected(f"{where}: removed subject is not in a deployed source bundle")
        if subject["skill"] != doc.get("skill"):
            raise Rejected(f"{where}: context_subject.skill does not match its key")
        if ("subject_source" in subject) != ("subject_revision" in subject):
            raise Rejected(f"{where}: context_subject subject_source and "
                           "subject_revision go together")
        if "subject_source" in subject:
            if subject["subject_source"] not in ("main", "candidate"):
                raise Rejected(f"{where}: context_subject.subject_source is not "
                               "main or candidate")
            if subject["subject_source"] == "main":
                _pattern(subject["subject_revision"], f"{where}: subject revision",
                         SHA_RE)
            elif subject["subject_revision"] is not None:
                raise Rejected(f"{where}: a candidate subject has no revision")
    else:
        if subject["section"] != doc.get("section"):
            raise Rejected(f"{where}: context_subject.section does not match its key")
        _integer(subject["tested_bytes"], f"{where}: tested extent bytes", 1, MAX_CONTEXT_BYTES)
        _string(subject["file"], f"{where}: subject file", 256)
        _string(subject["heading"], f"{where}: subject heading", 256)
        for key in ("start_char", "end_char", "start_byte", "end_byte"):
            _integer(subject[key], f"{where}: subject {key}", 0, MAX_CONTEXT_BYTES)
        if not (subject["start_byte"] <= subject["end_byte"]
                and subject["start_char"] <= subject["end_char"]
                and subject["bytes"] == subject["end_byte"] - subject["start_byte"]):
            raise Rejected(f"{where}: context_subject extent is inconsistent")

    arm = doc["arm_context"]
    _object(arm, f"{where}: arm_context", ARM_CONTEXT_KEYS + ARM_CONTEXT_OPTIONAL,
            ARM_CONTEXT_KEYS)
    if "others_digest" in arm:
        _pattern(arm["others_digest"], f"{where}: others digest", DIGEST_RE)
    _integer(arm["skills"], f"{where}: arm_context.skills", 0, 4096)
    if doc["arm"] == "with_skill" and doc["role"] == "with" \
            and arm["skills"] == 0:
        raise Rejected(f"{where}: with_skill arm has no installed skill")
    _pattern(arm["skills_digest"], f"{where}: skills digest", DIGEST_RE)
    _pattern(arm["guidance_digest"], f"{where}: arm guidance digest", DIGEST_RE)
    _integer(arm["guidance_bytes"], f"{where}: arm guidance bytes", 0,
             MAX_CONTEXT_BYTES)
    if kind == "skill" and arm["guidance_digest"] != proof["digest"]:
        raise Rejected(f"{where}: skill treatment changed guidance")
    if kind == "skill" and arm["guidance_bytes"] != proof["bytes"]:
        raise Rejected(f"{where}: skill treatment changed guidance size")
    if subject["action"] == "added" and doc["role"] == "without" \
            and arm["guidance_digest"] != proof["digest"]:
        raise Rejected(f"{where}: without arm changed guidance for an added subject")
    if kind == "guidance":
        wanted_bytes = proof["bytes"]
        if subject["action"] == "removed":
            wanted_bytes += (subject["tested_bytes"] - subject["bytes"] if doc["role"] == "with"
                             else -subject["bytes"])
        elif doc["role"] == "with":
            wanted_bytes += 1 + subject["tested_bytes"]
        if arm["guidance_bytes"] != wanted_bytes:
            raise Rejected(f"{where}: guidance size does not match its subject extent")
    if arm["subject_present"] is not (doc["role"] == "with"):
        raise Rejected(f"{where}: arm_context.subject_present does not match its role")



GUIDANCE_RULE_IDS = {
    "unpinned_actions": "pinning-github-actions",
    "event_input_in_run": "data-exposure-in-ci",
    "push_without_verification": "git-push-does-not-mean-commit-exists",
}


#: harness/guidance.py receipt_verdict's keys, reasons and file record.
RECEIPT_KEYS = ("proof", "ok", "reason", "detail", "files")
RECEIPT_REASONS = (None, "delivery_unproven", "receipt_contaminated")
RECEIPT_FILE_KEYS = ("path", "memory_type", "bytes", "sha256")
RECEIPT_FILES_MAX = 64
#: A recorded path is relative to the arm's scratch (`config/...`, `ws/...`)
#: or one of the two placeholders; never an absolute host path.
RECEIPT_PATH_RE = re.compile(r"(?:config|ws)(?:/[^\x00-\x1f/]+)*"
                             r"|<outside the arm's scratch>|<managed policy>")


def check_receipt(value, where: str) -> None:
    where = f"{where}: receipt"
    _object(value, where, RECEIPT_KEYS, RECEIPT_KEYS)
    if value["proof"] != "transcript" or not isinstance(value["ok"], bool):
        raise Rejected(f"{where}: malformed")
    if value["reason"] not in RECEIPT_REASONS or (value["reason"] is None) != value["ok"]:
        raise Rejected(f"{where}: reason disagrees with ok")
    _string(value["detail"], f"{where}: detail", 500, null=value["ok"])
    files = value["files"]
    if not isinstance(files, list) or len(files) > RECEIPT_FILES_MAX:
        raise Rejected(f"{where}: files")
    for entry in files:
        _object(entry, f"{where}: file", RECEIPT_FILE_KEYS, RECEIPT_FILE_KEYS)
        _pattern(entry["path"], f"{where}: file path", RECEIPT_PATH_RE)
        if any(part in ("..", ".") for part in entry["path"].split("/")):
            raise Rejected(f"{where}: file path")
        _string(entry["memory_type"], f"{where}: memory_type", 32, null=True)
        _integer(entry["bytes"], f"{where}: bytes", 0, 10 ** 9)
        _pattern(entry["sha256"], f"{where}: sha256", DIGEST_RE)


def check_guidance_violations(value, where: str) -> None:
    _object(value, f"{where}: guidance_violations", ("schema_version", "rules"), ("schema_version", "rules"))
    _integer(value["schema_version"], f"{where}: guidance violation version", 1, 1)
    _object(value["rules"], f"{where}: guidance rules", GUIDANCE_RULE_IDS, GUIDANCE_RULE_IDS)
    for name, section_id in GUIDANCE_RULE_IDS.items():
        entry = value["rules"][name]
        keys = ("section_id", "status", "count", "observed_count")
        _object(entry, f"{where}: guidance rule {name}", keys, keys)
        if entry["section_id"] != section_id or entry["status"] not in ("known", "unknown"):
            raise Rejected(f"{where}: guidance rule identity or status is invalid")
        _integer(entry["observed_count"], f"{where}: observed guidance violations", 0, 100_000_000)
        _integer(entry["count"], f"{where}: guidance violations", 0, 100_000_000, null=True)
        if (entry["status"] == "known" and entry["count"] != entry["observed_count"]) or (
                entry["status"] == "unknown" and entry["count"] is not None):
            raise Rejected(f"{where}: guidance violation count disagrees with its status")

# ---------------------------------------------------------------------------
# `run` and `usage` (#370 item 1): run_eval's `run_block` and `_RunTelemetry`.
# Optional, and only together, so a summary written before them still
# ingests. Every value is checked, not only every key: a field the harness
# only ever writes as null must be null here (`USAGE_ALWAYS_NULL`; a role's
# figures are null exactly when `reasons` says so). The one free-form value is a
# snapshot's `info`, the CLI's own object, which is bounded. The constants are
# run_eval's own; a test pins them equal.

RUN_CHOICES = {"billing": ("api", "subscription"),
               "runner": ("actions", "routine", "workstation"),
               "location": ("cloud", "local")}
#: The fields a `--run-*` flag can set, and per field the environment
#: sources the harness reads with the value each implies (None: the
#: variable's own).
RUN_FLAGGED = (*RUN_CHOICES, "id")
RUN_ENV = {"billing": {},
           "runner": {"env:GITHUB_ACTIONS": "actions"},
           "location": {"env:CLAUDE_CODE_REMOTE_SESSION_ID": "cloud"},
           "id": {"env:GITHUB_RUN_ID": None},
           "session_id": {"env:CLAUDE_CODE_REMOTE_SESSION_ID": None}}
RUN_NULLABLE = (*RUN_ENV, "harness_commit", "cli_version")
RUN_KEYS = ("schema_version", *RUN_NULLABLE, "source", "reasons")
RUN_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
USAGE_ROLES = ("agent", "judge", "guard")
USAGE_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
METER_FRACTION_RE = re.compile(r"(?:\.[0-9]{1,9})?Z")
LABEL_RE = re.compile(r"[A-Za-z0-9_.-]{1,32}")
OUTCOME_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
MAX_METER_SNAPSHOTS = 12
MAX_METER_WINDOWS = 16
MAX_USAGE_CALLS = 32
MAX_COUNT = 10 ** 6
WEEK_MS = 7 * 24 * 3600 * 1000
#: Fields the harness writes as null and nothing else, until something
#: measures them; `concurrent_runs` is computed after ingest, not before.
USAGE_ALWAYS_NULL = ("concurrent_runs", "limit_promotion", "price_table_version")
USAGE_NULLABLE = ("ended_at", "meter", "meter_delta", *USAGE_ALWAYS_NULL)
USAGE_KEYS = ("schema_version", "started_at", *USAGE_NULLABLE,
              "other_account_activity", "asserted_quiet_by", "outer_session",
              "measured", "reasons")
#: `budget_stop` (#68): present only on a run that stopped starting work for
#: its weekly allowance budget, so every summary written before it still
#: ingests. run_eval.budget_stop_reading's keys and reasons.
USAGE_OPTIONAL = ("budget_stop", "cost_estimate", "allowance_estimate")
BUDGET_STOP_KEYS = ("reason", "utilization", "moved", "limit")
BUDGET_STOP_REASONS = ("per_run_cap", "account_above", "session_above")
METER_KEYS = ("snapshot_count", "unreadable_events", "not_sampled")
NOT_SAMPLED = ("judge", "guard", "run_end")
TRIAL_METER_KEYS = ("snapshots", "omitted")
SNAPSHOT_KEYS = ("at", "at_source", "call", "info")
DELTA_KEYS = ("confounded", "scope", "from_at", "to_at", "uncovered", "windows")
UNCOVERED_KEYS = ("calls_before_first_snapshot", "calls_from_last_snapshot")
WINDOW_KEYS = ("from", "to", "delta", "window_reset")
MEASURED_NULLABLE = ("started_at", "ended_at", "calls", "meter")
MEASURED_KEYS = ("scope", *MEASURED_NULLABLE, *USAGE_ROLES, "reasons")
CALL_KEYS = ("role", "index", "started_at", "ended_at", "duration_ms", "outcome")
ROLE_NULLABLE = ("num_turns", "cost_usd", "cost_basis", "cache_creation", "models")
ROLE_KEYS = ("calls", "duration_ms", *ROLE_NULLABLE, "reasons")
ROLE_MODEL_KEYS = (*MODEL_TOKEN_KEYS, "cost_usd")
CACHE_SPLIT_KEYS = ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
#: `cost_estimate` (owner decision, 2026-11-01): optional, so a summary
#: written before it still ingests. run_eval._cost_estimate's keys and basis.
COST_ESTIMATE_USD = ("usd", *(f"{role}_usd" for role in USAGE_ROLES))
COST_ESTIMATE_NULLABLE = ("metered_usd", "last_agent_call_usd",
                          "points_per_usd", "points")
COST_ESTIMATE_KEYS = (*COST_ESTIMATE_USD, *COST_ESTIMATE_NULLABLE,
                      "calls_with_cost", "calls_without_cost", "basis", "reasons")
COST_ESTIMATE_BASIS = ("an estimate from the CLI's own per-call dollar figures "
                       "(total_cost_usd, else modelUsage costUSD), times the "
                       "measured points-per-dollar rate; not a meter reading")
MAX_USD = 10 ** 6
#: `allowance_estimate` (2026-11-20): optional, so a summary written before it
#: still ingests. harness/allowance_points.estimate_blocks's keys.
ALLOWANCE_RANGE = ("points", "low", "high")
ALLOWANCE_COUNTS = ("roles_from_tokens", "legacy_roles", "unpriced_roles")
ALLOWANCE_KEYS = ("table", *ALLOWANCE_RANGE, "fable", *ALLOWANCE_COUNTS,
                  "legacy_usd", "complete")
ALLOWANCE_TABLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
#: More points than any run could spend: ten whole weeks.
MAX_POINTS = 1000


def _reasons(block: dict, where: str, nullable) -> None:
    """`reasons` names exactly the fields of `nullable` that are null."""
    reasons = block["reasons"]
    if not isinstance(reasons, dict) \
            or set(reasons) != {name for name in nullable if block[name] is None}:
        raise Rejected(f"{where}: reasons must name exactly its null fields")
    for why in reasons.values():
        if not isinstance(why, str) or not 0 < len(why) <= 512:
            raise Rejected(f"{where}: a reason must be a short string")


def _time(value, where: str, *, null=False, fraction=False):
    """A real UTC time as the harness writes it (a snapshot's may carry the
    CLI's fraction of a second), returned for comparing; None when null."""
    if value is None and null:
        return None
    if not isinstance(value, str):
        raise Rejected(f"{where}: expected a UTC time")
    head, tail = value[:19] + "Z", value[19:]
    if not (tail == "Z" or (fraction and METER_FRACTION_RE.fullmatch(tail))):
        raise Rejected(f"{where}: expected a UTC time")
    try:
        if datetime.strptime(head, USAGE_TIME_FORMAT).strftime(
                USAGE_TIME_FORMAT) != head:
            raise ValueError
    except ValueError:
        raise Rejected(f"{where}: expected a UTC time") from None
    return value


def _span(block: dict, where: str, *, start_null=False, end_null=True) -> None:
    """`started_at` and `ended_at`, in that order when both are there."""
    started = _time(block["started_at"], f"{where}.started_at", null=start_null)
    ended = _time(block["ended_at"], f"{where}.ended_at", null=end_null)
    if started and ended and ended < started:
        raise Rejected(f"{where}: ends before it starts")


def check_run(run, where: str) -> None:
    where = f"{where}: run"
    _object(run, where, RUN_KEYS, RUN_KEYS)
    _integer(run["schema_version"], f"{where}.schema_version", 1, 1)
    for field, allowed in RUN_CHOICES.items():
        if run[field] is not None and run[field] not in allowed:
            raise Rejected(f"{where}.{field} is not a known value")
    for field in ("id", "session_id"):
        _pattern(run[field], f"{where}.{field}", RUN_NAME_RE, null=True)
    _pattern(run["harness_commit"], f"{where}.harness_commit", SHA_RE, null=True)
    _string(run["cli_version"], f"{where}.cli_version", 64, null=True)
    if run["cli_version"] == "":
        raise Rejected(f"{where}.cli_version is empty")
    _object(run["source"], f"{where}.source", RUN_ENV, RUN_ENV)
    for field, observed in RUN_ENV.items():
        source, value = run["source"][field], run[field]
        # A source is the flag, where the field has one, or an environment
        # variable the harness reads for THAT field, with the value it implies.
        known = (source is None and value is None) or (
            value is not None and (
                (source == "flag" and field in RUN_FLAGGED)
                or (isinstance(source, str) and source in observed
                    and observed[source] in (None, value))))
        if not known:
            raise Rejected(f"{where}.source does not match its fields")
    _reasons(run, where, RUN_NULLABLE)


def _check_role(block, where: str) -> None:
    _object(block, where, ROLE_KEYS, ROLE_KEYS)
    _integer(block["calls"], f"{where}.calls", 0, MAX_COUNT)
    _integer(block["duration_ms"], f"{where}.duration_ms", 0, WEEK_MS)
    _integer(block["num_turns"], f"{where}.num_turns", 0, 10 ** 7, null=True)
    _number(block["cost_usd"], f"{where}.cost_usd", 0, 10 ** 6, null=True)
    _pattern(block["cost_basis"], f"{where}.cost_basis", LABEL_RE, null=True)
    models = block["models"]
    if models is not None and (not isinstance(models, dict)
                               or len(models) > MAX_MODELS):
        raise Rejected(f"{where}.models must be an object of at most {MAX_MODELS}")
    for model, counts in (models or {}).items():
        if not MODEL_ID_RE.fullmatch(model):
            raise Rejected(f"{where}.models: bad model id")
        _object(counts, f"{where}.models", ROLE_MODEL_KEYS, ROLE_MODEL_KEYS)
        for name in ROLE_MODEL_KEYS:
            _number(counts[name], f"{where}.models", 0, MAX_TOKEN_COUNT, null=True)
    if block["cache_creation"] is not None:
        _object(block["cache_creation"], f"{where}.cache_creation",
                CACHE_SPLIT_KEYS, CACHE_SPLIT_KEYS)
        for name in CACHE_SPLIT_KEYS:
            _number(block["cache_creation"][name], f"{where}.cache_creation", 0,
                    MAX_TOKEN_COUNT)
    _reasons(block, where, ROLE_NULLABLE)


def _check_meter(usage, where: str, billing) -> None:
    """The run-level `meter` and `meter_delta`, and the trial's own snapshots
    under `measured.meter` (stored once each, in the trial that recorded
    them: an arm aggregate lists none, and an API-billed run has none)."""
    meter, delta = usage["meter"], usage["meter_delta"]
    if (meter is None) != (billing == "api") or (meter is None and delta is not None):
        raise Rejected(f"{where}.meter is null exactly when the run is API-billed")
    if meter is not None:
        _object(meter, f"{where}.meter", METER_KEYS, METER_KEYS)
        _integer(meter["snapshot_count"], f"{where}.meter.snapshot_count", 0, MAX_COUNT)
        _integer(meter["unreadable_events"], f"{where}.meter", 0, MAX_COUNT)
        _object(meter["not_sampled"], f"{where}.meter.not_sampled", NOT_SAMPLED)
        for why in meter["not_sampled"].values():
            if not isinstance(why, str) or not 0 < len(why) <= 512:
                raise Rejected(f"{where}.meter.not_sampled: not a short string")
    measured = usage["measured"]
    if not isinstance(measured, dict) or "meter" not in measured:
        raise Rejected(f"{where}.measured must carry its meter record")
    mine, where_mine = measured["meter"], f"{where}.measured.meter"
    if (mine is None) != (meter is None or measured.get("scope") == "arm"):
        raise Rejected(f"{where_mine} is null exactly for an arm aggregate or "
                       "an API-billed run")
    if mine is not None:
        _object(mine, where_mine, TRIAL_METER_KEYS, TRIAL_METER_KEYS)
        _integer(mine["omitted"], f"{where_mine}.omitted", 0, MAX_COUNT)
        if not isinstance(mine["snapshots"], list) \
                or len(mine["snapshots"]) > MAX_METER_SNAPSHOTS:
            raise Rejected(f"{where_mine}.snapshots must be a short list")
        if len(mine["snapshots"]) + mine["omitted"] > meter["snapshot_count"]:
            raise Rejected(f"{where_mine} holds more snapshots than its run")
        for snapshot in mine["snapshots"]:
            _object(snapshot, f"{where_mine} snapshot", SNAPSHOT_KEYS, SNAPSHOT_KEYS)
            _time(snapshot["at"], f"{where_mine} snapshot at", fraction=True)
            call = snapshot["call"]
            _object(call, f"{where_mine} snapshot call", ("role", "index"),
                    ("role", "index"))
            _integer(call["index"], f"{where_mine} snapshot call", 0, MAX_COUNT)
            if call["role"] not in USAGE_ROLES \
                    or snapshot["at_source"] not in ("cli_message", "call_start") \
                    or not isinstance(snapshot["info"], dict):
                raise Rejected(f"{where_mine} snapshot is not one the harness writes")
            bounded(snapshot["info"], f"{where_mine} snapshot info")
    if delta is not None:
        where = f"{where}.meter_delta"
        _object(delta, where, DELTA_KEYS, DELTA_KEYS)
        if delta["confounded"] is not True or delta["scope"] != "account-wide":
            raise Rejected(f"{where} must be labeled confounded and account-wide")
        if meter["snapshot_count"] < 2:
            raise Rejected(f"{where} needs two snapshots")
        for field in ("from_at", "to_at"):
            _time(delta[field], f"{where}.{field}", fraction=True)
        _object(delta["uncovered"], f"{where}.uncovered", UNCOVERED_KEYS,
                UNCOVERED_KEYS)
        for field in UNCOVERED_KEYS:
            _integer(delta["uncovered"][field], f"{where}.uncovered", 0, MAX_COUNT)
        windows = delta["windows"]
        if not isinstance(windows, dict) or not 0 < len(windows) <= MAX_METER_WINDOWS:
            raise Rejected(f"{where}.windows must name one to "
                           f"{MAX_METER_WINDOWS} windows")
        for name, window in windows.items():
            if not LABEL_RE.fullmatch(name):
                raise Rejected(f"{where}.windows: bad window name")
            _object(window, f"{where} window", WINDOW_KEYS, WINDOW_KEYS)
            for field in ("from", "to"):
                _number(window[field], f"{where} window {field}", 0, MAX_TOKEN_COUNT)
            _number(window["delta"], f"{where} window delta", -MAX_TOKEN_COUNT,
                    MAX_TOKEN_COUNT, null=True)
            if (window["delta"] is None) is not window["window_reset"]:
                raise Rejected(f"{where}: a window has no delta exactly when it "
                               "reset")
            if window["delta"] is not None and abs(
                    window["delta"] - (window["to"] - window["from"])) > 1e-6:
                raise Rejected(f"{where}: a window's delta is not its change")


def check_budget_stop(stop, where: str, billing) -> None:
    """`usage.budget_stop`: exactly its four keys, a reason the harness
    writes, and consistent with itself: the limit it names is a budget value
    (above 0, at most 1) and the reading it gives reached it. An API-billed
    run has no meter, so it never stops for one."""
    where = f"{where}.budget_stop"
    _object(stop, where, BUDGET_STOP_KEYS, BUDGET_STOP_KEYS)
    if billing == "api":
        raise Rejected(f"{where}: an API-billed run has no meter to stop on")
    if stop["reason"] not in BUDGET_STOP_REASONS:
        raise Rejected(f"{where}.reason is not one the harness writes")
    _number(stop["utilization"], f"{where}.utilization", 0, MAX_TOKEN_COUNT)
    _number(stop["moved"], f"{where}.moved", -MAX_TOKEN_COUNT, MAX_TOKEN_COUNT)
    _number(stop["limit"], f"{where}.limit", 0, 1)
    if stop["limit"] == 0:
        raise Rejected(f"{where}.limit must be above 0")
    reached = (stop["utilization"] if stop["reason"] in ("account_above", "session_above")
               else stop["moved"])
    if reached < stop["limit"]:
        raise Rejected(f"{where}: the reading does not reach its limit")


def check_cost_estimate(estimate, where: str) -> None:
    """`usage.cost_estimate`: exactly its keys, every dollar figure a number
    from 0, the total the sum of its roles', the last agent call and the
    metered span within the dollars they are part of, and the points null:
    the harness never calibrates them (ingest does, in cost_estimate.json)."""
    where = f"{where}.cost_estimate"
    _object(estimate, where, COST_ESTIMATE_KEYS, COST_ESTIMATE_KEYS)
    for name in COST_ESTIMATE_USD:
        _number(estimate[name], f"{where}.{name}", 0, MAX_USD)
    for name in ("metered_usd", "last_agent_call_usd"):
        _number(estimate[name], f"{where}.{name}", 0, MAX_USD, null=True)
    for name in ("calls_with_cost", "calls_without_cost"):
        _integer(estimate[name], f"{where}.{name}", 0, MAX_COUNT)
    if estimate["points_per_usd"] is not None or estimate["points"] is not None:
        raise Rejected(f"{where}: the harness never calibrates points")
    if estimate["basis"] != COST_ESTIMATE_BASIS:
        raise Rejected(f"{where}.basis is not the harness's")
    usd, slack = estimate["usd"], 1e-9 * max(1.0, estimate["usd"])
    parts = sum(estimate[f"{role}_usd"] for role in USAGE_ROLES)
    if abs(usd - parts) > slack:
        raise Rejected(f"{where}.usd is not the sum of its roles")
    if estimate["calls_with_cost"] == 0 and usd != 0:
        raise Rejected(f"{where}: dollars without a call that carries them")
    for name, within in (("metered_usd", usd), ("last_agent_call_usd",
                                                 estimate["agent_usd"])):
        if estimate[name] is not None and estimate[name] > within + slack:
            raise Rejected(f"{where}.{name} is more than it is part of")
    _reasons(estimate, where, COST_ESTIMATE_NULLABLE)


def _check_range(block, where: str) -> None:
    for name in ALLOWANCE_RANGE:
        _number(block[name], f"{where}.{name}", 0, MAX_POINTS)
    if not block["low"] <= block["points"] <= block["high"]:
        raise Rejected(f"{where}: points must lie from low to high")


def check_allowance_estimate(estimate, where: str) -> None:
    """`usage.allowance_estimate`: exactly its keys, points within their
    range on both meters, whole role counts, and `complete` true exactly when
    no role was priced from dollars or left unpriced."""
    where = f"{where}.allowance_estimate"
    _object(estimate, where, ALLOWANCE_KEYS, ALLOWANCE_KEYS)
    if not isinstance(estimate["table"], str) \
            or not ALLOWANCE_TABLE.fullmatch(estimate["table"]):
        raise Rejected(f"{where}.table is not a table id")
    _check_range(estimate, where)
    _object(estimate["fable"], f"{where}.fable", ALLOWANCE_RANGE, ALLOWANCE_RANGE)
    _check_range(estimate["fable"], f"{where}.fable")
    for name in ALLOWANCE_COUNTS:
        _integer(estimate[name], f"{where}.{name}", 0, MAX_COUNT)
    _number(estimate["legacy_usd"], f"{where}.legacy_usd", 0, MAX_USD)
    if estimate["complete"] is not (estimate["legacy_roles"] == 0
                                    and estimate["unpriced_roles"] == 0):
        raise Rejected(f"{where}.complete does not match its role counts")


def check_usage(usage, where: str, run: dict) -> None:
    where = f"{where}: usage"
    _object(usage, where, USAGE_KEYS + USAGE_OPTIONAL, USAGE_KEYS)
    if "budget_stop" in usage:
        check_budget_stop(usage["budget_stop"], where, run["billing"])
    if "cost_estimate" in usage:
        check_cost_estimate(usage["cost_estimate"], where)
    if "allowance_estimate" in usage:
        check_allowance_estimate(usage["allowance_estimate"], where)
    _integer(usage["schema_version"], f"{where}.schema_version", 1, 1)
    _span(usage, where)
    _check_meter(usage, where, run["billing"])
    for field in USAGE_ALWAYS_NULL:
        if usage[field] is not None:
            raise Rejected(f"{where}.{field} is not measured by any harness yet")
    quiet = usage["asserted_quiet_by"]
    _pattern(quiet, f"{where}.asserted_quiet_by", RUN_NAME_RE, null=True)
    if usage["other_account_activity"] != ("unknown" if quiet is None
                                           else "asserted_quiet"):
        raise Rejected(f"{where}.other_account_activity does not match who "
                       "asserted it")
    session = usage["outer_session"]
    _object(session, f"{where}.outer_session", ("id", "usage", "note"),
            ("id", "usage", "note"))
    _pattern(session["id"], f"{where}.outer_session.id", RUN_NAME_RE, null=True)
    if session["usage"] is not None or session["note"] != "not measured":
        raise Rejected(f"{where}.outer_session is not measured by any harness yet")
    _reasons(usage, where, USAGE_NULLABLE)

    measured, where = usage["measured"], f"{where}.measured"
    _object(measured, where, MEASURED_KEYS, MEASURED_KEYS)
    if measured["scope"] not in ("trial", "arm"):
        raise Rejected(f"{where}.scope is not a known value")
    _span(measured, where, start_null=True)
    calls = measured["calls"]
    if calls is not None and (not isinstance(calls, list)
                              or len(calls) > MAX_USAGE_CALLS):
        raise Rejected(f"{where}.calls must be a bounded list")
    for call in calls or ():
        _object(call, f"{where} call", CALL_KEYS, CALL_KEYS)
        _integer(call["index"], f"{where} call index", 0, MAX_USAGE_CALLS)
        _integer(call["duration_ms"], f"{where} call duration", 0, WEEK_MS)
        _pattern(call["outcome"], f"{where} call outcome", OUTCOME_RE)
        _span(call, f"{where} call", end_null=False)
        if call["role"] not in USAGE_ROLES:
            raise Rejected(f"{where}: call of an unknown role")
    for role in USAGE_ROLES:
        _check_role(measured[role], f"{where}.{role}")
        if calls is not None and measured[role]["calls"] != sum(
                call["role"] == role for call in calls):
            raise Rejected(f"{where}.{role}.calls does not match the calls listed")
    _reasons(measured, where, MEASURED_NULLABLE)


def _capped(detail: str) -> str:
    """The harness's own cut (run_eval._capped_detail): MAX_STRING
    characters, ending in a marker that says how long the detail was."""
    marker = f" [truncated: {len(detail)} chars]"
    return detail[:MAX_STRING - len(marker)] + marker


def cap_summary_details(doc) -> bool:
    """Cut every over-cap objective check `detail`, `error.detail` and
    `judge.error` string in a summary to MAX_STRING, in place; True when one
    was cut. A harness from before the cap wrote them whole, and that one long
    string (a passing `files_unchanged` naming every file, 2026-11-03; a judge
    parse error quoting 5000+ chars of the judge's raw output, 2026-11-07)
    rejected the whole paid run. Only these three fields are cut, and only
    strings: a wrong type is still check_summary's to refuse."""
    if not isinstance(doc, dict):
        return False
    holders = [doc.get("error")]
    if isinstance(doc.get("objective_checks"), list):
        holders.extend(doc["objective_checks"])
    cut = False
    for holder in holders:
        if isinstance(holder, dict) and isinstance(holder.get("detail"), str) \
                and len(holder["detail"]) > MAX_STRING:
            holder["detail"] = _capped(holder["detail"])
            cut = True
    judge = doc.get("judge")
    if isinstance(judge, dict) and isinstance(judge.get("error"), str) \
            and len(judge["error"]) > MAX_STRING:
        judge["error"] = _capped(judge["error"])
        cut = True
    return cut


#: What a summary's usage feed block may add past SIZE_CAPS["summary.json"]
#: before the block is judged: the port's 16 KB block as written with
#: indentation, with room (harness/usage_feed.py builds none that takes a
#: summary past 48 KB, so this is for a block this repo did not build).
FEED_ALLOWANCE = 48 * 1024


def usage_feed_problems(doc: dict) -> list:
    """What keeps a summary's `usage_feed` block from being kept (empty when
    it has none, or it passes): `usage_feed_check.check`, then `conserves`
    against the summary's own `usage.measured`. A summary of any shape is
    judged without an exception."""
    if "usage_feed" not in doc:
        return []
    try:
        return usage_feed_check.problems_in_summary(doc)
    except (AttributeError, LookupError, TypeError, ValueError, RecursionError):
        return ["usage_feed: not readable"]


def check_skill_opened(value, where: str) -> None:
    """One trial's `skill_opened`: `how` exactly when opened, `reason` exactly
    when unknown."""
    keys = ("opened", "how", "reason")
    _object(value, where, keys, keys)
    opened, how, reason = (value[k] for k in keys)
    if not (opened is None or isinstance(opened, bool)):
        raise Rejected(f"{where}.opened must be true, false or null")
    if how not in (SKILL_OPENED_HOW if opened is True else (None,)):
        raise Rejected(f"{where}.how does not match opened")
    if reason not in (SKILL_OPENED_REASONS if opened is None else (None,)):
        raise Rejected(f"{where}.reason does not match opened")


def check_skill_opened_count(value, where: str) -> None:
    """An arm's `aggregate.skill_opened`: opened <= judged <= trials."""
    keys = ("opened", "judged", "trials")
    _object(value, where, keys, keys)
    _integer(value["trials"], f"{where}.trials", 0, MAX_TRIALS)
    _integer(value["judged"], f"{where}.judged", 0, value["trials"])
    _integer(value["opened"], f"{where}.opened", 0, value["judged"])


def check_summary(doc, where: str, parts: dict) -> None:
    _object(doc, where, SUMMARY_ALLOWED, SUMMARY_REQUIRED)
    if doc["arm"] != parts["arm"]:
        raise Rejected(f"{where}: arm does not match its directory")
    if doc["timestamp"] != parts["timestamp"]:
        raise Rejected(f"{where}: timestamp does not match its directory")
    if doc.get("fixture") != parts["fixture"]:
        raise Rejected(f"{where}: fixture does not match its directory")
    if parts["key"].startswith("guidance/"):
        if doc.get("subject") != "guidance" \
                or doc.get("section") != parts["key"].split("/", 1)[1] \
                or "skill" in doc:
            raise Rejected(f"{where}: guidance subject does not match its key")
    elif doc.get("skill") != parts["key"] or "subject" in doc:
        raise Rejected(f"{where}: skill does not match its key")
    if parts["trial"] is not None:
        if doc.get("trial") != parts["trial"] or "n" in doc:
            raise Rejected(f"{where}: trial does not match its directory")
    elif "guidance_digests" in doc:
        # An isolation guidance run writes one trial per arm and no `n` (#124).
        if not parts["key"].startswith("guidance/") or "n" in doc or "trial" in doc:
            raise Rejected(f"{where}: an isolation guidance arm carries n or trial")
    else:
        _integer(doc.get("n"), f"{where}: n", 1, MAX_TRIALS)
        if "trial" in doc:
            raise Rejected(f"{where}: trial outside a trial directory")

    error = doc["error"]
    if error is not None:
        _object(error, f"{where}: error", ("type", "detail"), ("type",))
        _string(error["type"], f"{where}: error.type", 64)
        _string(error.get("detail", ""), f"{where}: error.detail", MAX_STRING)

    agent = doc["agent"]
    if agent is not None:
        _object(agent, f"{where}: agent", AGENT_KEYS)
        _number(agent.get("cost_usd"), f"{where}: agent.cost_usd", 0, 1000,
                null=True)
        _integer(agent.get("num_turns"), f"{where}: agent.num_turns", 0,
                 100_000, null=True)
        _integer(agent.get("duration_ms"), f"{where}: agent.duration_ms", 0,
                 7 * 24 * 3600 * 1000, null=True)
        bounded(agent.get("usage"), f"{where}: agent.usage")

    checks = doc["objective_checks"]
    if checks is not None:
        if not isinstance(checks, list) or len(checks) > 200:
            raise Rejected(f"{where}: objective_checks must be a short list")
        for check in checks:
            _object(check, f"{where}: objective check", ("id", "passed",
                                                         "detail"),
                    ("id", "passed"))
            bounded(check["id"], f"{where}: objective check id")
            if not isinstance(check["passed"], bool):
                raise Rejected(f"{where}: objective check passed not a bool")
            _string(check.get("detail", ""), f"{where}: objective detail",
                    MAX_STRING)

    judge = doc["judge"]
    if judge is not None:
        if not isinstance(judge, dict):
            raise Rejected(f"{where}: judge must be an object")
        bounded(judge, f"{where}: judge")
        # A judge the harness skipped because the objective result decided
        # the pair (#371) is exactly this block, and nothing else with a
        # `status` is one.
        if "status" in judge and judge != JUDGE_SKIPPED:
            raise Rejected(f"{where}: judge status is not a skip the harness "
                           "writes")
        if "overall" in judge:
            _number(judge["overall"], f"{where}: judge.overall", 0, 10)
        if isinstance(judge.get("dimensions"), list):
            for dim in judge["dimensions"]:
                if not isinstance(dim, dict):
                    raise Rejected(f"{where}: judge dimension not an object")
                if "score" in dim:
                    _number(dim["score"], f"{where}: judge score", 0, 10)

    harness = doc["harness"]
    _object(harness, f"{where}: harness", HARNESS_ALLOWED, HARNESS_KEYS)
    _string(harness["name"], f"{where}: harness.name", 64)
    _string(harness["version"], f"{where}: harness.version", 64, null=True)
    _string(harness["permission_mode"], f"{where}: harness.permission_mode",
            32, null=True)
    if harness.get("effort") is not None \
            and harness["effort"] not in EFFORT_LEVELS:
        raise Rejected(f"{where}: harness.effort is not a known level")
    _pattern(harness.get("git_version"), f"{where}: harness.git_version",
             GIT_VERSION_RE, null=True)
    if ("run" in doc) != ("usage" in doc):
        raise Rejected(f"{where}: run and usage come together")
    if "run" in doc:
        check_run(doc["run"], where)
        check_usage(doc["usage"], where, doc["run"])
    if ("model_tokens" in doc) != ("cross_model" in doc):
        raise Rejected(f"{where}: model_tokens and cross_model come together")
    if "model_tokens" in doc:
        check_model_tokens(doc["model_tokens"], where)
        check_cross_model(doc["cross_model"], where, doc["model_tokens"])

    for field in ("models_used", "judge_models_used"):
        models = doc[field]
        if not isinstance(models, list) or len(models) > 16 or not all(
                isinstance(m, str) and MODEL_ID_RE.fullmatch(m)
                for m in models):
            raise Rejected(f"{where}: {field} must be a short list of model ids")
    if "sandbox_probe" in doc and doc["sandbox_probe"] not in SANDBOX_PROBE_STATUSES:
        raise Rejected(f"{where}: sandbox_probe is not a known status")
    selection = doc.get("judge_selection")
    if selection is not None:
        _object(selection, f"{where}: judge_selection", JUDGE_SELECTION_KEYS,
                JUDGE_SELECTION_KEYS)
        if not isinstance(selection["model"], str) \
                or not MODEL_ID_RE.fullmatch(selection["model"]):
            raise Rejected(f"{where}: judge_selection.model is not a model id")
        if selection["rule"] not in JUDGE_SELECTION_RULES:
            raise Rejected(f"{where}: judge_selection.rule is not a known rule")
        for field in ("arm_tier", "judge_tier"):
            _string(selection[field], f"{where}: judge_selection.{field}", 64,
                    null=True)
    # A skipped judge made no call, so nothing beside it may name one.
    if judge == JUDGE_SKIPPED and (
            doc["judge_models_used"] or "usage" in doc
            and doc["usage"]["measured"]["judge"]["calls"] != 0):
        raise Rejected(f"{where}: a skipped judge beside a judge model or a "
                       "judge call")

    if "fixture_digest" in doc:
        _pattern(doc["fixture_digest"], f"{where}: fixture_digest", DIGEST_RE)
    if "judge_conditional" in doc and not isinstance(doc["judge_conditional"], bool):
        raise Rejected(f"{where}: judge_conditional must be true or false")
    if "fixture_name" in doc:
        _pattern(doc["fixture_name"], f"{where}: fixture_name", NAME_RE)
    if "guidance_digests" in doc:
        _object(doc["guidance_digests"], f"{where}: guidance_digests",
                GUIDANCE_DIGEST_KEYS + GUIDANCE_DIGEST_OPTIONAL, GUIDANCE_DIGEST_KEYS)
        for field in GUIDANCE_DIGEST_KEYS + tuple(
                f for f in GUIDANCE_DIGEST_OPTIONAL if f in doc["guidance_digests"]):
            _pattern(doc["guidance_digests"][field],
                     f"{where}: guidance_digests.{field}", DIGEST_RE)
    for field in ("errors", "scored"):
        if field in doc:
            _integer(doc[field], f"{where}: {field}", 0, MAX_TRIALS)
    check_in_place(doc, where, parts)
    if "skill_opened" in doc:
        check_skill_opened(doc["skill_opened"], f"{where}: skill_opened")
    aggregate = doc.get("aggregate")
    if isinstance(aggregate, dict) and "skill_opened" in aggregate:
        check_skill_opened_count(aggregate["skill_opened"],
                                 f"{where}: aggregate.skill_opened")
    if "guidance_violations" in doc:
        check_guidance_violations(doc["guidance_violations"], where)
    if "receipt" in doc:
        check_receipt(doc["receipt"], where)
    for field in ("trial_errors", "aggregate", "section", "mode", "bytes",
                  "delivery", "hook_verdict", "installed", "decoy",
                  "hook_returncode", "guard", "subject"):
        if field in doc:
            bounded(doc[field], f"{where}: {field}")


TRACE_KEYS = ("schema_version", "limits", "calls", "events", "omitted_events")
#: `cli_json.bounded_tool_trace`'s `complete` came later and is optional, so
#: an older trace still ingests.
TRACE_ALLOWED = TRACE_KEYS + ("complete",)
LIMIT_KEYS = ("input_chars", "output_chars", "max_bytes")
EVENT_KEYS = {
    "tool_use": ("call", "kind", "id", "name", "input", "input_chars",
                 "subagent"),
    "tool_result": ("call", "kind", "id", "is_error", "output",
                    "output_chars", "subagent"),
}
#: `cli_json.tool_events` adds this flag, always true, only to an event whose
#: text it clipped.
EVENT_FLAGS = {"tool_use": "input_incomplete", "tool_result": "output_incomplete"}
#: `_clip` appends "..." to a cut string, and a string too large to redact
#: becomes "<N chars, too large to redact>"; both fit within this slack.
CLIP_SLACK = 48


def check_tool_trace(doc, where: str) -> None:
    _object(doc, where, TRACE_ALLOWED, TRACE_KEYS)
    if doc["schema_version"] != 1 or isinstance(doc["schema_version"], bool):
        raise Rejected(f"{where}: unknown schema_version")
    if "complete" in doc and not isinstance(doc["complete"], bool):
        raise Rejected(f"{where}: complete not a bool")
    _object(doc["limits"], f"{where}: limits", LIMIT_KEYS, LIMIT_KEYS)
    input_cap = doc["limits"]["input_chars"]
    output_cap = doc["limits"]["output_chars"]
    _integer(input_cap, f"{where}: limits.input_chars", 1, 1000)
    _integer(output_cap, f"{where}: limits.output_chars", 1, 1000)
    _integer(doc["limits"]["max_bytes"], f"{where}: limits.max_bytes", 1,
             SIZE_CAPS["tool_trace.json"])
    _integer(doc["calls"], f"{where}: calls", 0, 100)
    _integer(doc["omitted_events"], f"{where}: omitted_events", 0, 1_000_000)
    if doc.get("complete") is True and doc["omitted_events"]:
        raise Rejected(f"{where}: complete with omitted events")
    events = doc["events"]
    if not isinstance(events, list) or len(events) > 5000:
        raise Rejected(f"{where}: events must be a bounded list")
    for event in events:
        if not isinstance(event, dict) or event.get("kind") not in EVENT_KEYS:
            raise Rejected(f"{where}: event of unknown kind")
        keys = EVENT_KEYS[event["kind"]]
        flag = EVENT_FLAGS[event["kind"]]
        _object(event, f"{where}: event", keys + (flag,), keys)
        if flag in event and event[flag] is not True:
            raise Rejected(f"{where}: event.{flag} not true")
        _integer(event["call"], f"{where}: event.call", 0, 100)
        # `cli_json._tool_use_id` writes null for an id it does not recognize.
        _string(event["id"], f"{where}: event.id", 128, null=True)
        if not isinstance(event["subagent"], bool):
            raise Rejected(f"{where}: event.subagent not a bool")
        if event["kind"] == "tool_use":
            _string(event["name"], f"{where}: event.name", 100 + CLIP_SLACK)
            _string(event["input"], f"{where}: event.input",
                    input_cap + CLIP_SLACK)
            _integer(event["input_chars"], f"{where}: event.input_chars", 0,
                     10**9)
        else:
            if not isinstance(event["is_error"], bool):
                raise Rejected(f"{where}: event.is_error not a bool")
            _string(event["output"], f"{where}: event.output",
                    output_cap + CLIP_SLACK)
            _integer(event["output_chars"], f"{where}: event.output_chars", 0,
                     10**9)


def check_report(text: str, where: str, parts: dict) -> None:
    first = text.split("\n", 1)[0]
    skill = parts["key"].split("/")[-1]
    if not first.startswith("# Eval report: ") or skill not in first:
        raise Rejected(f"{where}: report does not open with its eval title")


# ---------------------------------------------------------------------------
# Git, read-only.

def git(repo: str, *args: str) -> bytes:
    # Raw git is fine here (#343): the harness's own results checkout, never an agent-touched
    # workspace, so harness/workspace_git.py does not apply.
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True,
                            check=False)
    if result.returncode != 0:
        # Never echo git's stderr: it can quote a ref or a path from the
        # untrusted branch.
        raise Rejected(f"git {args[0]} failed (exit {result.returncode})")
    return result.stdout


def resolve_commit(repo: str, ref: str) -> str:
    sha = git(repo, "rev-parse", "--verify", "--quiet",
              f"{ref}^{{commit}}").decode().strip()
    if not SHA_RE.fullmatch(sha):
        raise Rejected("could not resolve a commit")
    return sha


def added_files(repo: str, base: str, tip: str,
                modes: tuple[str, ...] = ("100644",)) -> list[tuple[str, str, str]]:
    """(path, mode, blob id) of every file `tip` changes against `base`,
    rejecting any change that is not the addition of a regular file whose
    mode is one of `modes` (results: non-executable only; a scaffolded seed
    also keeps git's executable bit, scripts/scaffold_real_work.py)."""
    raw = git(repo, "diff", "--raw", "-z", "--no-abbrev", "--no-renames",
              "--no-ext-diff", "--no-textconv", base, tip)
    fields = raw.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    if len(fields) % 2:
        raise Rejected("unexpected git diff output")
    out = []
    for meta, path in zip(fields[0::2], fields[1::2]):
        try:
            _, new_mode, _, new_oid, status = meta.decode("ascii").split(" ")
            name = path.decode("utf-8")
        except (UnicodeDecodeError, ValueError):
            raise Rejected("a changed path is not plain UTF-8") from None
        if status != "A":
            raise Rejected(f"{name!r}: modified or deleted (status {status}); "
                           "only additions are ingestible")
        if new_mode not in modes:
            raise Rejected(f"{name!r}: mode {new_mode} is not an accepted regular file")
        if not SHA_RE.fullmatch(new_oid):
            raise Rejected(f"{name!r}: unexpected blob id")
        out.append((name, new_mode, new_oid))
    return out


# ---------------------------------------------------------------------------
# The cost estimate's points (owner decision, 2026-11-01).

ESTIMATE_NAME = "cost_estimate.json"
ESTIMATE_SCHEMA_VERSION = 2
CALIBRATION_BASIS = (
    "weekly meter points (usage.meter_delta seven_day, no overrun added) over "
    "the dollars of the calls that delta spans (cost_estimate.metered_usd), "
    "summed over every run_eval invocation of the runs ingested before this "
    "one that measured both")


def _invocation_groups(run_dir: Path) -> list:
    """One ingested run's run_eval invocations as (`usage`, trial `measured`
    blocks): each distinct run-level `usage` block (every summary of an
    invocation carries the same one), in summary path order, with the
    `usage.measured` block of each trial summary under it (an arm aggregate's
    is a sum of those, so it is not counted again), as allowance_guard files
    them. A symlink, an oversize summary or one that does not parse is
    skipped."""
    groups = {}
    for path in sorted(run_dir.rglob("summary.json")):
        try:
            if path.is_symlink() or path.stat().st_size > SIZE_CAPS["summary.json"]:
                continue
            summary = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError, RecursionError):
            continue
        usage = summary.get("usage") if isinstance(summary, dict) else None
        if isinstance(usage, dict):
            level = {key: value for key, value in usage.items() if key != "measured"}
            entry = groups.setdefault(json.dumps(level, sort_keys=True), (usage, []))
            measured = usage.get("measured")
            if isinstance(measured, dict) and measured.get("scope") == "trial":
                entry[1].append(measured)
    return list(groups.values())


def _invocations(run_dir: Path) -> list:
    """The run-level `usage` block of each of `_invocation_groups`."""
    return [usage for usage, _ in _invocation_groups(run_dir)]


def _week_moved(usage: dict):
    """How far one invocation's weekly meter moved, or None when it was
    not measured (no delta, or the window reset), as allowance_guard reads it."""
    delta = usage.get("meter_delta")
    windows = delta.get("windows") if isinstance(delta, dict) else None
    week = windows.get("seven_day") if isinstance(windows, dict) else None
    moved = week.get("delta") if isinstance(week, dict) else None
    if not is_number(moved) or week.get("window_reset") is not False:
        return None
    return max(0.0, float(moved))


def _week_range(usage: dict):
    """(low, high) points the weekly meter truly moved over one invocation:
    its seven_day `from` and `to` fractions (0.63 is a reading of 63) as the
    CLI's truncated whole percents, through `allowance_points.week_range`
    (the low end held at zero: a week that did not reset never moves down).
    The measured delta as both ends when `from` or `to` is missing.
    None when `_week_moved` is None."""
    moved = _week_moved(usage)
    if moved is None:
        return None
    week = usage["meter_delta"]["windows"]["seven_day"]
    before, after = week.get("from"), week.get("to")
    if not (is_number(before) and is_number(after)):
        return moved, moved
    allowance_points, _ = _harness()
    return allowance_points.week_range(before, after)


def calibrate(tree: Path, skip: str) -> dict:
    """The points-per-dollar rate measured over the ingested runs on `tree`
    other than `skip`: their weekly meter movement over the dollars of the
    calls it spans. No overrun is added: it is what these estimates are
    collected to size. The rate is None until some invocation measured both.
    A whole-percent reading is a range, so `meter_points_low` and
    `meter_points_high` sum each invocation's `_week_range`, and
    `points_per_usd_low` and `_high` are the rate at its ends. All of these
    are fractions of the weekly allowance like `meter_points` (0.01 is one
    point); `_week_range` itself is in points. A run fired while the plan's
    limits counted use at a share of the usual rate moved the meter that much
    less, so its movement is divided by the share (`_rate_share`): the rate is
    the usual one whatever the weeks it was measured over."""
    points = low = high = dollars = 0.0
    used = 0
    root = tree / DEST_ROOT
    runs = sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink()
                  and p.name != skip) if root.is_dir() else []
    for run_dir in runs:
        share = _rate_share(run_dir.name)
        for usage in _invocations(run_dir):
            estimate = usage.get("cost_estimate")
            metered = estimate.get("metered_usd") if isinstance(estimate, dict) else None
            moved = _week_moved(usage)
            if moved is None or not is_number(metered) or not 0 < metered <= MAX_USD:
                continue
            points += moved / share
            span = _week_range(usage)
            low += span[0] / 100 / share
            high += span[1] / 100 / share
            dollars += metered
            used += 1
    return {"invocations": used, "meter_points": points,
            "meter_points_low": low, "meter_points_high": high,
            "metered_usd": dollars,
            "points_per_usd": points / dollars if dollars and points else None,
            "points_per_usd_low": low / dollars if dollars and low else None,
            "points_per_usd_high": high / dollars if dollars and high else None}


def _legacy_rate():
    """evals/budget.yml's `legacy_usd_per_point` (dollars per point, for a
    call with no token counts), None when the file cannot be read."""
    _, budget_file = _harness()
    try:
        return budget_file.load_budget()[budget_file.LEGACY_RATE]
    except (budget_file.BudgetError, KeyError):
        return None


def _allowance_scale():
    """The budget's `allowance_scale` (points of the plan's own week per
    Ultra-table point), 1 when the file cannot be read."""
    _, budget_file = _harness()
    try:
        return budget_file.allowance_scale(budget_file.load_budget())
    except budget_file.BudgetError:
        return 1


def _estimated_points(blocks: list, legacy_rate, scale=1, table_id=None):
    """`usage.allowance_estimate`'s points, low, high and whether every role
    was priced from tokens or the legacy rate, over trial `measured` blocks,
    at the weight table `table_id` names (the current one without it); None
    when nothing was priced (no blocks, or no role with tokens or dollars)."""
    if not blocks:
        return None
    allowance_points, _ = _harness()
    found = allowance_points.estimate_blocks(blocks, legacy_rate, scale=scale,
                                             table_id=table_id)
    if not (found["roles_from_tokens"] or found["legacy_roles"]):
        return None
    return {key: found[key] for key in ("points", "low", "high", "complete")}


def _sum_estimated(parts: list):
    """The sum of `_estimated_points` results (None when none is priced);
    complete only when every invocation is priced and complete."""
    priced = [p for p in parts if p is not None]
    if not priced:
        return None
    return {"points": sum(p["points"] for p in priced),
            "low": sum(p["low"] for p in priced),
            "high": sum(p["high"] for p in priced),
            "complete": len(priced) == len(parts) and all(p["complete"] for p in priced)}


def estimate(tree: Path, run_id: str) -> dict:
    """Write `cost_estimate.json` for the ingested run `run_id`, unless one
    is there or no invocation of it carries `usage.cost_estimate` (a run
    from before it). An existing file that is not a JSON object (a write
    cut short before this was atomic) is rewritten. The write goes to a
    temporary file renamed into place, so it is never seen half written.
    Full precision; nothing is rounded. `points` is the
    meter-calibrated figure; `estimated_points` (schema 2) is the allowance
    estimate priced from the invocation's token counts by type."""
    if not re.fullmatch(RUN_ID, run_id):
        raise Rejected("run id is not a routine run id")
    run_dir = tree / DEST_ROOT / run_id
    target = run_dir / ESTIMATE_NAME
    if target.is_symlink() or not run_dir.is_dir() or run_dir.is_symlink() \
            or (target.exists() and _estimate_readable(target)):
        return {"estimated": "false"}
    found = [(u["cost_estimate"], measured)
             for u, measured in _invocation_groups(run_dir)
             if isinstance(u.get("cost_estimate"), dict)]
    if not found:
        return {"estimated": "false"}
    calibration = calibrate(tree, run_id)
    rate = calibration["points_per_usd"]
    legacy_rate = _legacy_rate()
    scale = _allowance_scale()
    # As charged: the table in force when the run fired, not when it was ingested.
    # At the usual rate though, also in a `rate_periods` row of the account week:
    # the figure is what a run like it costs, and the planner budgets later weeks
    # from it (plan_week.pair_costs).
    allowance_points = _harness()[0]
    try:
        fired = datetime.strptime(run_id[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        table_id = allowance_points.charged_table(fired)
    except allowance_points.LockError:
        raise
    except ValueError:
        raise Rejected("run id has no fire time a weight table prices") from None
    why = ("no run ingested before this one measured both a weekly meter delta "
           "and the dollars it spans")
    invocations = []
    for block, measured in found:
        reasons = {k: v for k, v in block["reasons"].items()
                   if k not in ("points_per_usd", "points")}
        if rate is None:
            reasons.update(points_per_usd=why, points=why)
        invocations.append({**block, "points_per_usd": rate,
                            "points": None if rate is None else block["usd"] * rate,
                            "estimated_points": _estimated_points(measured, legacy_rate, scale, table_id),
                            "reasons": reasons})
    doc = {"schema_version": ESTIMATE_SCHEMA_VERSION, "run_id": run_id,
           "calibration": {**calibration, "basis": CALIBRATION_BASIS},
           "usd": sum(i["usd"] for i in invocations),
           "points": None if rate is None else sum(i["points"] for i in invocations),
           "estimated_points": _sum_estimated(
               [i["estimated_points"] for i in invocations]),
           "invocations": invocations}
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return {"estimated": "true"}


def _estimate_readable(path: Path) -> bool:
    """Whether the estimate at `path` parses as a JSON object; a file that
    does not is a write cut short, and `estimate` replaces it."""
    try:
        return isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
    except (OSError, UnicodeDecodeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Subcommands.

def validate(repo: str, base: str, source: str, branch: str,
             expect_sha: str | None, out: Path) -> dict:
    match = BRANCH_RE.fullmatch(branch)
    if not match:
        raise Rejected("branch name is not claude/eval-<run id>")
    run_id = match.group("run_id")
    tip = resolve_commit(repo, source)
    if expect_sha is not None:
        if not SHA_RE.fullmatch(expect_sha):
            raise Rejected("expected sha is not a 40-hex commit id")
        if tip != expect_sha:
            raise Rejected("the branch moved since the push that triggered "
                           "this run; that newer push triggers its own ingest")
    base_sha = resolve_commit(repo, base)
    merge_base = git(repo, "merge-base", base_sha, tip).decode().strip()
    if not SHA_RE.fullmatch(merge_base):
        raise Rejected("the branch shares no history with the default branch")

    files = added_files(repo, merge_base, tip)
    if not files:
        raise Rejected("the branch adds no files")
    if len(files) > MAX_FILES:
        raise Rejected(f"the branch adds more than {MAX_FILES} files")
    prefix = f"{LEGACY_ROOTS.get((run_id, tip), SOURCE_ROOT)}/{run_id}/"

    staged, total, stripped = [], 0, 0
    for name, _, oid in files:
        if not name.startswith(prefix):
            raise Rejected(f"{name!r}: not under {prefix!r}")
        rel = name[len(prefix):]
        where = repr(name)
        parts = parse_result_path(rel)
        kind = parts["kind"]
        size = int(git(repo, "cat-file", "-s", oid).decode().strip())
        # A summary may exceed its cap by what its usage feed block adds: the
        # block is removed below when it does not hold, and a run is never
        # refused for it, so the cap is held to the size without it.
        if size > SIZE_CAPS[kind] + (FEED_ALLOWANCE if kind == "summary.json" else 0):
            raise Rejected(f"{name!r}: {size} bytes is over the {kind} cap")
        total += size
        if total > MAX_TOTAL_BYTES:
            raise Rejected("the branch's results are over the total size cap")
        data = git(repo, "cat-file", "blob", oid)
        if len(data) != size:
            raise Rejected(f"{name!r}: size changed while reading")
        if size > SIZE_CAPS[kind] and b'"usage_feed"' not in data:
            raise Rejected(f"{name!r}: {size} bytes is over the {kind} cap")
        text = decode_text(data, where)
        if kind == "summary.json":
            doc = load_json(text, where)
            changed = cap_summary_details(doc)
            if isinstance(doc, dict) and usage_feed_problems(doc):
                del doc["usage_feed"]
                stripped += 1
                changed = True
            if changed:
                data = (json.dumps(doc, indent=2)).encode("utf-8")
            if len(data) > SIZE_CAPS[kind] and isinstance(doc, dict) and "usage_feed" in doc:
                # Over the cap with a block that holds: the block is the excess.
                del doc["usage_feed"]
                stripped += 1
                data = (json.dumps(doc, indent=2)).encode("utf-8")
            if len(data) > SIZE_CAPS[kind]:
                raise Rejected(f"{name!r}: {len(data)} bytes is over the {kind} cap")
            check_summary(doc, where, parts)
        elif kind == "tool_trace.json":
            check_tool_trace(load_json(text, where), where)
        else:
            check_report(text, where, parts)
        if kind in KEEP_LONG_TERM:
            staged.append((rel, data))
    if not any(rel.endswith("summary.json") for rel, _ in staged) \
            and "summary.json" in KEEP_LONG_TERM:
        raise Rejected("the branch carries no summary.json")

    dest = out / DEST_ROOT / run_id
    if out.exists() and any(out.iterdir()):
        raise Rejected("the staging directory is not empty")
    for rel, data in staged:
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return {"run_id": run_id, "sha": tip, "files": str(len(staged)),
            "feed_blocks_stripped": str(stripped)}


def validate_cost(repo: str, base: str, source: str, branch: str,
                  expect_sha: str | None, out: Path,
                  evals_dir: Path | None = None) -> dict:
    """The cost-branch twin of `validate` (#572 part 1, 2026-11-02): the
    same merge-base, additions-only and mode rules, then exactly ONE file at
    exactly `improve-cost/<run id>/cost.json`, at most COST_CAP bytes, UTF-8
    JSON with no duplicate key or non-finite constant, passing
    improve_cost.check_record, for the branch's own run id. A schema 3 record
    must name its weight table; an older one (a run in flight when schema 3
    merged) is accepted as it always was (skills-evals#1274, W0). A record whose
    target is a private skill (plan_week.private_skills over main's
    evals/) or names no committed fixture set is refused: its name alone
    must never reach the public results branch. The destination is built
    from the validated run id, never the branch text; the commit message is
    never read."""
    import improve_cost  # noqa: PLC0415 - only a cost branch needs it
    match = COST_BRANCH_RE.fullmatch(branch)
    if not match:
        raise Rejected("branch name is not claude/eval-cost-<run id>")
    run_id = match.group("run_id")
    expected = f"{COST_SOURCE_ROOT}/{run_id}/{COST_SOURCE_NAME}"
    tip, name, data = _one_added_file(repo, base, source, expect_sha, expected,
                                      COST_CAP, "a cost branch")
    doc = load_json(decode_text(data, repr(name)), repr(name))
    try:
        improve_cost.check_record(doc)
    except improve_cost.Invalid as exc:
        raise Rejected(f"{name!r}: {exc}") from None
    if doc["run_id"] != run_id:
        raise Rejected(f"{name!r}: run_id is not the branch's")
    evals = evals_dir if evals_dir is not None else Path(repo) / "evals"
    check_cost_target(doc["mode"], doc["target"], evals)
    if out.exists() and any(out.iterdir()):
        raise Rejected("the staging directory is not empty")
    dest = f"{COST_DEST_ROOT}/{run_id}.json"
    (out / COST_DEST_ROOT).mkdir(parents=True, exist_ok=True)
    (out / dest).write_bytes(data)
    return {"run_id": run_id, "sha": tip, "files": "1"}, dest


def _one_added_file(repo: str, base: str, source: str, expect_sha: str | None,
                    expected: str, cap: int, what: str) -> tuple[str, str, bytes]:
    """(tip, path, bytes) of a branch that adds exactly the one regular file
    `expected`, at most `cap` bytes, against its merge-base with `base`: the
    shared opening of the cost and spend validators."""
    tip = resolve_commit(repo, source)
    if expect_sha is not None:
        if not SHA_RE.fullmatch(expect_sha):
            raise Rejected("expected sha is not a 40-hex commit id")
        if tip != expect_sha:
            raise Rejected("the branch moved since the push that triggered "
                           "this run; that newer push triggers its own ingest")
    base_sha = resolve_commit(repo, base)
    merge_base = git(repo, "merge-base", base_sha, tip).decode().strip()
    if not SHA_RE.fullmatch(merge_base):
        raise Rejected("the branch shares no history with the default branch")
    files = added_files(repo, merge_base, tip)
    if len(files) != 1:
        raise Rejected(f"{what} adds exactly one file")
    name, _, oid = files[0]
    if name != expected:
        raise Rejected(f"{name!r}: not {expected!r}")
    size = int(git(repo, "cat-file", "-s", oid).decode().strip())
    if size > cap:
        raise Rejected(f"{name!r}: {size} bytes is over the {cap}-byte cap")
    data = git(repo, "cat-file", "blob", oid)
    if len(data) != size:
        raise Rejected(f"{name!r}: size changed while reading")
    return tip, name, data


def validate_spend(repo: str, base: str, source: str, branch: str,
                   expect_sha: str | None, out: Path,
                   schema_path: Path | None = None, results_ref: str | None = None) -> dict:
    """The spend-branch twin of `validate_cost`: exactly ONE file at
    exactly SPEND_SOURCE, at most SPEND_CAP bytes, UTF-8 JSON with no
    duplicate key or non-finite constant, valid against explorer/schema.json
    `$defs.spend_file` (main's copy, with jsonschema), and weekly totals
    only (`check_spend`). With `results_ref`, the ref of the results branch
    (`persistent/eval-results`), it also keeps every locked week there
    (`check_locked_kept`): a row that carries `locked_at` on the results
    branch must be in the pushed file exactly as it is there. A ref that
    cannot be read is a rejection, never a pass. Staged at SPEND_DEST; the
    commit message is never read."""
    import jsonschema  # noqa: PLC0415 - only a spend branch needs it
    match = SPEND_BRANCH_RE.fullmatch(branch)
    if not match:
        raise Rejected("branch name is not claude/spend-<YYYYMMDDTHHMMSSZ>")
    run_id = match.group("run_id")
    tip, name, data = _one_added_file(repo, base, source, expect_sha, SPEND_SOURCE,
                                      SPEND_CAP, "a spend branch")
    text = decode_text(data, repr(name))
    doc = load_json(text, repr(name))
    path = schema_path if schema_path is not None else Path(repo) / "explorer" / "schema.json"
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
        spend_file = schema["$defs"]["spend_file"]
    except (OSError, ValueError, KeyError, TypeError):
        raise Rejected("explorer/schema.json has no $defs.spend_file") from None
    validator = jsonschema.validators.validator_for(schema)(spend_file)
    error = jsonschema.exceptions.best_match(validator.iter_errors(doc))
    if error is not None:
        # The path into the document, never the offending value.
        where = "/".join(str(p) for p in error.absolute_path) or "the document"
        raise Rejected(f"{name!r}: {where} does not match $defs.spend_file "
                       f"({error.validator})")
    check_spend(doc, text, repr(name))
    if results_ref is not None:
        there = spend_file_at(repo, results_ref)
        if there is not None:
            check_locked_kept(there, data, repr(name))
    if out.exists() and any(out.iterdir()):
        raise Rejected("the staging directory is not empty")
    target = out / SPEND_DEST
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {"run_id": run_id, "sha": tip, "files": "1"}


def spend_file_at(repo: str, ref: str) -> bytes | None:
    """The bytes of SPEND_DEST at commit `ref` (the results branch), or None when that commit has no
    such file. A ref that does not resolve, or a path that is not a regular file within SPEND_CAP, is
    a rejection: the write-once rule must never pass because the file could not be read."""
    commit = resolve_commit(repo, ref)
    listing = git(repo, "ls-tree", "-z", commit, "--", SPEND_DEST)
    if not listing:
        return None
    try:
        meta, _, path = listing.rstrip(b"\0").partition(b"\t")
        mode, kind, oid = meta.decode("ascii").split(" ")
    except (UnicodeDecodeError, ValueError):
        raise Rejected("unexpected git ls-tree output") from None
    if path != SPEND_DEST.encode() or mode != "100644" or kind != "blob" or not SHA_RE.fullmatch(oid):
        raise Rejected("the results branch's spend file is not a regular file")
    if int(git(repo, "cat-file", "-s", oid).decode().strip()) > SPEND_CAP:
        raise Rejected(f"the results branch's spend file is over the {SPEND_CAP}-byte cap")
    return git(repo, "cat-file", "blob", oid)


def is_locked_row(row) -> bool:
    """Whether a week row of the spend file is locked: the ONE test the gate (`check_locked_kept`,
    `check_spend`) and the refresh (scripts/spend_weeks.py `locked_rows`) share, so they cannot disagree
    about which rows are written once. A week's date, a `locked_at` stamp in SPEND_LOCKED_RE, a number in
    each of SPEND_LOCKED_NUMBERS and a number or null in the scheduled columns."""
    return (isinstance(row, dict) and isinstance(row.get("week"), str)
            and isinstance(row.get("locked_at"), str) and bool(SPEND_LOCKED_RE.fullmatch(row["locked_at"]))
            and all(is_number(row.get(k)) for k in SPEND_LOCKED_NUMBERS)
            and all(row.get(k) is None or is_number(row.get(k)) for k in ("scheduled_usd", "scheduled_points",
                                                                              "scheduled_loop_points")))


def check_locked_kept(there: bytes, pushed: bytes, where: str) -> None:
    """The write-once rule (skills-evals#1274, W4): every locked week row (`is_locked_row`) in `there`
    (the spend file already on the results branch) is in `pushed` (the file about to replace it) with
    exactly the same JSON, a number as written (3 is not 3.0). A locked row that differs or is missing
    is a rejection that names only its week's date. Rows of weeks not locked there, and weeks `pushed`
    adds, are free. `there` is a file this gate accepted, so one that cannot be read is a rejection too."""
    try:
        old = load_json(decode_text(there, "the results branch's spend file"), "the results branch's spend file")
        new = load_json(decode_text(pushed, where), where)
    except Rejected as exc:
        raise Rejected(f"{where}: cannot compare with the locked weeks: {exc}") from None
    old_weeks = old.get("weeks") if isinstance(old, dict) else None
    new_weeks = new.get("weeks") if isinstance(new, dict) else None
    if not isinstance(new_weeks, list):
        raise Rejected(f"{where}: has no weeks to compare with the locked ones")
    canonical = lambda row: json.dumps(row, sort_keys=True, separators=(",", ":"))
    pushed_rows = {w["week"]: canonical(w) for w in new_weeks if isinstance(w, dict) and "week" in w}
    for row in old_weeks if isinstance(old_weeks, list) else []:
        if not is_locked_row(row):
            continue
        if pushed_rows.get(row.get("week")) != canonical(row):
            day = row.get("week") if isinstance(row.get("week"), str) and \
                re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", row["week"]) else None
            raise Rejected(f"{where}: the locked week {day or 'a week'} is written once: "
                           "its row changed or is missing")


def check_spend(doc: dict, text: str, where: str) -> None:
    """Weekly totals only, past what the schema says: no key outside
    SPEND_KEYS / SPEND_WEEK_KEYS, a `generated_at`, at most SPEND_MAX_WEEKS
    weeks, each a distinct Monday that names its weight table (`table`, in
    SPEND_TABLE_RE) and, when locked, a `locked_at` stamp (SPEND_LOCKED_RE),
    a plan name in PLAN_RE, and no session,
    thread, message or trigger id or `@` anywhere in the text."""
    extra = set(doc) - SPEND_KEYS
    if extra:
        raise Rejected(f"{where}: carries a field that is not a weekly total")
    if "generated_at" not in doc:
        raise Rejected(f"{where}: has no generated_at")
    if len(doc["weeks"]) > SPEND_MAX_WEEKS:
        raise Rejected(f"{where}: more than {SPEND_MAX_WEEKS} weeks")
    if isinstance(doc.get("total"), dict) and set(doc["total"]) - SPEND_TOTAL_KEYS:
        raise Rejected(f"{where}: the total carries a field that is not a weekly total")
    if isinstance(doc.get("loop_jobs"), dict) and set(doc["loop_jobs"]) - SPEND_LOOP_JOBS_KEYS:
        raise Rejected(f"{where}: loop_jobs carries a field that is not a weekly total")
    if isinstance(doc.get("eval_routine"), dict) and set(doc["eval_routine"]) - SPEND_EVAL_ROUTINE_KEYS:
        raise Rejected(f"{where}: eval_routine carries a field that is not a per-fire total")
    if "rates" in doc and (not isinstance(doc["rates"], dict) or set(doc["rates"]) - SPEND_RATES_KEYS):
        raise Rejected(f"{where}: rates carries a field that is not a display rate")
    plans = [doc.get("plan")]
    seen = set()
    for i, week in enumerate(doc["weeks"]):
        if set(week) - SPEND_WEEK_KEYS:
            raise Rejected(f"{where}: week {i} carries a field that is not a weekly total")
        try:
            day = datetime.strptime(week["week"], "%Y-%m-%d")
        except ValueError:
            raise Rejected(f"{where}: week {i} is not a date") from None
        if day.weekday() != 0 and day.weekday() != _cost_weekday():  # Monday: rows from the shipped week
            raise Rejected(f"{where}: week {i} does not start on a Monday or on your reset day")
        table = week.get("table")
        if not isinstance(table, str) or not SPEND_TABLE_RE.fullmatch(table):
            raise Rejected(f"{where}: week {i} does not name its weight table")
        if "locked_at" in week and not is_locked_row(week):
            # A row the refresh could not read as locked must never become one: the gate would hold it
            # while the refresh recomputed it, and every later push would be refused.
            raise Rejected(f"{where}: week {i} has a locked_at but is not a complete locked row "
                           "(a UTC time and a number in each of its figure columns)")
        if week["week"] in seen:
            raise Rejected(f"{where}: week {i} repeats an earlier week")
        seen.add(week["week"])
        plans.append(week.get("plan"))
    if any(p is not None and not PLAN_RE.fullmatch(p) for p in plans):
        raise Rejected(f"{where}: a plan name is not a short plain name")
    if FORBIDDEN_ID_RE.search(text) or "cse_" in text or "session_" in text:
        raise Rejected(f"{where}: carries a session, thread, message or trigger id")
    if "@" in text:
        raise Rejected(f"{where}: carries an '@'")


def _generated_at(data: bytes) -> str | None:
    """A spend file's `generated_at` (fixed-width UTC, so it sorts as text),
    or None when it is not readable."""
    try:
        doc = json.loads(data)
    except ValueError:
        return None
    value = doc.get("generated_at") if isinstance(doc, dict) else None
    return value if isinstance(value, str) and re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value) else None


def check_cost_target(mode: str, target: str, evals: Path) -> None:
    """Refuse a target the public results branch must not name: a private
    skill, or one with no committed fixture set here. A skill's set is its
    fixtures or, for a trigger-only improve fire, its reviewed
    evals/<skill>/trigger-eval-set.json (2026-11-07: every trigger-only
    fire's record was refused). A guidance section must have fixtures under
    evals/guidance/<section>/ (the manifest is in _agent-guidance, which this
    workflow does not check out; the fire workflow's fire-check already
    required both)."""
    folder = evals / target if mode == "improve" else evals / "guidance" / target
    trigger_set = folder / "trigger-eval-set.json"
    has_set = any(folder.rglob("fixture.yaml")) or (
        mode == "improve" and trigger_set.is_file() and not trigger_set.is_symlink())
    if folder.is_symlink() or not folder.is_dir() or not has_set:
        raise Rejected("the record's target has no committed fixture set")
    if mode == "improve":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import plan_week  # noqa: PLC0415 - only a cost branch needs it
        if target in plan_week.private_skills(evals):
            raise Rejected("the record's target is a private skill")


def place(staged: Path, tree: Path, *, first_wins: bool = False,
          latest_wins: bool = False) -> dict:
    """Copy every staged file onto `tree`. A file already there with the
    same bytes is left alone; one with different bytes is a conflict and
    nothing is written. No path component in `tree` may be a symlink.
    With `first_wins` (a cost record, #572), a conflict is not an error:
    the record already ingested for that run id stands, nothing is written
    and `conflict=true` says so. With `latest_wins` (the spend file), a
    differing file is replaced unless its own `generated_at` is later than
    the staged one's; then nothing is written and `stale=true` says so (a
    re-dispatched old branch never rolls the totals back). A replacement
    must keep every locked week of the file it replaces (`check_locked_kept`)."""
    plan = []
    tree_root = tree.resolve()
    for path in sorted(p for p in staged.rglob("*") if p.is_file()):
        if path.is_symlink():
            raise Rejected("staged file is a symlink")
        rel = path.relative_to(staged)
        target = tree / rel
        cursor = tree
        for part in rel.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise Rejected(f"{str(rel)!r}: the destination path has a symlink")
        if not target.resolve().is_relative_to(tree_root):
            raise Rejected(f"{str(rel)!r}: escapes the destination tree")
        data = path.read_bytes()
        if target.exists():
            if not target.is_file() or target.read_bytes() != data:
                if first_wins:
                    return {"changed": "false", "added": "0", "conflict": "true"}
                if latest_wins and target.is_file():
                    there, new = _generated_at(target.read_bytes()), _generated_at(data)
                    if there is not None and new is not None and there > new:
                        return {"changed": "false", "added": "0", "stale": "true"}
                    # Checked again here, on the tree about to be written: a locked week stays as it is
                    # on the branch even if another spend file landed since `validate_spend` read it.
                    check_locked_kept(target.read_bytes(), data, repr(str(rel)))
                    plan.append((target, data))
                    continue
                raise Rejected(f"{str(rel)!r}: already ingested with different content")
            continue
        plan.append((target, data))
    for target, data in plan:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return {"changed": "true" if plan else "false", "added": str(len(plan))}


def resolve_ingest(event_name: str, event_path: str) -> dict:
    """`resolve` for this workflow's three branch kinds, dispatched by branch
    regex alone: `kind=eval` for claude/eval-<run id>, `kind=cost` for
    claude/eval-cost-<run id> (#572), `kind=spend` for
    claude/spend-<timestamp>. Each kind's own validator then judges the
    branch, so no branch ever reaches another kind's validator."""
    for pattern, shape, kind in (
            (COST_BRANCH_RE, "claude/eval-cost-<run id>", "cost"),
            (SPEND_BRANCH_RE, "claude/spend-<YYYYMMDDTHHMMSSZ>", "spend")):
        try:
            return {**resolve(event_name, event_path, pattern, shape), "kind": kind}
        except Rejected:
            pass
    return {**resolve(event_name, event_path,
                      shape="claude/eval-<run id>, claude/eval-cost-<run id> "
                            "or claude/spend-<YYYYMMDDTHHMMSSZ>"),
            "kind": "eval"}


def resolve(event_name: str, event_path: str, branch_re: re.Pattern = BRANCH_RE,
            shape: str = "claude/eval-<run id>") -> dict:
    """The branch (and, for a push, the sha) to ingest, from the event file
    the runner wrote, as validated values only. `branch_re`'s named groups
    are returned beside them (the run id here; the scaffold gate passes its
    own pattern, scripts/scaffold_real_work.py)."""
    try:
        with open(event_path, encoding="utf-8") as handle:
            event = json.load(handle)
    except (OSError, ValueError):
        raise Rejected("could not read the event file") from None
    if not isinstance(event, dict):
        raise Rejected("event is not an object")
    if event_name == "workflow_run":
        run = event.get("workflow_run")
        repo = (event.get("repository") or {}).get("full_name")
        if not isinstance(run, dict) or run.get("event") != "push":
            raise Rejected("the triggering run was not a push")
        if (run.get("head_repository") or {}).get("full_name") != repo \
                or not isinstance(repo, str):
            raise Rejected("the triggering push is not from this repository")
        branch, sha = run.get("head_branch"), run.get("head_sha")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            raise Rejected("the triggering push has no valid head sha")
    elif event_name == "workflow_dispatch":
        branch, sha = (event.get("inputs") or {}).get("branch"), ""
    else:
        raise Rejected("unsupported event")
    if not isinstance(branch, str) or not branch_re.fullmatch(branch):
        raise Rejected(f"branch is not {shape}")
    return {"branch": branch, "sha": sha, **branch_re.fullmatch(branch).groupdict()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("resolve")
    p.add_argument("--event-name", required=True)
    p.add_argument("--event-path", required=True)
    p = sub.add_parser("validate")
    p.add_argument("--repo", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--expect-sha", default="")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--results-ref", default="",
                   help="a spend branch is held to the locked weeks of the file at this ref "
                        "(the results branch); the workflow always gives it")
    p = sub.add_parser("place")
    p.add_argument("--staged", required=True, type=Path)
    p.add_argument("--tree", required=True, type=Path)
    p.add_argument("--kind", choices=("eval", "cost", "spend"), default="eval")
    p = sub.add_parser("estimate")
    p.add_argument("--tree", required=True, type=Path)
    p.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "resolve":
            result = resolve_ingest(args.event_name, args.event_path)
        elif args.command == "validate" and COST_BRANCH_RE.fullmatch(args.branch):
            result, dest = validate_cost(args.repo, args.base, args.source,
                                         args.branch, args.expect_sha or None,
                                         args.out)
            result.update(kind="cost", dest=dest)
        elif args.command == "validate" and SPEND_BRANCH_RE.fullmatch(args.branch):
            result = validate_spend(args.repo, args.base, args.source, args.branch,
                                    args.expect_sha or None, args.out,
                                    results_ref=args.results_ref or None)
            result.update(kind="spend", dest=SPEND_DEST)
        elif args.command == "validate":
            result = validate(args.repo, args.base, args.source, args.branch,
                              args.expect_sha or None, args.out)
            result.update(kind="eval", dest=f"{DEST_ROOT}/{result['run_id']}")
        elif args.command == "estimate":
            result = estimate(args.tree, args.run_id)
        else:
            result = place(args.staged, args.tree,
                           first_wins=args.kind == "cost",
                           latest_wins=args.kind == "spend")
    except Rejected as exc:
        # Paths are already repr()-escaped; this is the backstop, so no
        # message can start a new log line (a `::workflow-command::`).
        message = "".join(c if c.isprintable() else repr(c)[1:-1]
                          for c in str(exc))
        print(f"rejected: {message}", file=sys.stderr)
        return 1
    for key, value in result.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
