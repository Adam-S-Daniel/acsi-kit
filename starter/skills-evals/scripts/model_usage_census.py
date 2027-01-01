#!/usr/bin/env python3
"""Count which Claude models this account actually used, per ISO week.

*** THE OUTPUT OF THIS SCRIPT IS PUBLISHED PUBLICLY. ***

It is committed to the `persistent/eval-results` branch of a PUBLIC repository as
`usage/latest.json` by `scripts/publish_usage_census.sh` (see
`evals/usage/CENSUS.md`). Treat every byte it emits as world-readable,
forever.

That is why the output is `{model_id: {iso_week: count}}` and NOTHING else. It
carries no project names, no directory names, no filesystem paths, no prompt
or reply text, no session ids, no timestamps finer than an ISO week. The
transcripts it reads are full of all of those — `~/.claude/projects/` encodes
the project path in the directory name alone — so the narrowness here is the
whole safety property, not tidiness.

AND THE KEYS ARE NOT TRUSTED EITHER. `message.model` is whatever the routing
layer wrote into the transcript, and it is not always a model id: a Bedrock
inference-profile ARN carries an AWS account number, a Vertex path carries a
GCP project id, a local proxy can put a filesystem path or free prose there.
Copying that verbatim into a top-level key published every one of them. Only
values matching `MODEL_ID_RE` become keys; everything else is counted under
the single key `other`, so the raw turn count this script publishes stays
honest — nothing is silently dropped — without any of those strings crossing
the boundary. The roster's own usage_share() then EXCLUDES `other`, and any
key it cannot rank, from what it divides by: this file's contract is a
truthful count of turns seen, not a truthful denominator for a model's
share, which is roster.py's decision to make. Nothing is ever passed
through `str()` — `str()` of a dict is `repr()`, which publishes its values.
`test/run_tests.py::TestIssue67::test_census_emits_only_model_week_counts_and
_leaks_nothing` and its review-round sibling in `TestIssue67Review` are the
guards on that, and they stay.

Runs on a durable machine (the transcripts are local, and a CI runner has
none). Weekly buckets, not daily: a daily series over one account is a
timeline of when a person was at their desk, and the roster policy only ever
asks about 4- and 8-week windows anyway.

Subagent transcripts are counted, on purpose: a subagent turn is a real API
turn against a real model, it is billed, and the roster's question is "what
does this account run", not "what did a human type at".

`generated_at` is when this script RAN, not when the usage happened — the
usage is in the week buckets. The roster's freshness check reads it as
"how long ago did someone last publish a census", which is the question it
should be asking of a publication timestamp.

NOT stdlib-only: classifying a `message.model` value against the tier ladder
needs `harness/roster.py`'s `tier_words()`/`load_policy()`, and roster.py
itself needs PyYAML. That import is LAZY (see `_require_model_id_re()`), so
importing this module and running `--help` work with no PyYAML installed —
only building an actual census does, and a machine that lacks it gets one
named line on stderr and exit 2, never an ImportError traceback. See
`evals/usage/CENSUS.md` for installing it on the durable machine that runs
this script.

SKILL USAGE rides the same walk when `--weekly-out` is given: how often each
skill was invoked, per ISO week, published beside the model census as
`usage/weekly-local.json` (schema: `harness/skill_usage.py`, the one place it
is defined). The same contract holds, and the keys are just as
untrusted: a `Skill` tool call's `input.skill` and a typed
`<command-name>` are free strings, so a name becomes a key ONLY when it is
in `skill_allowlist()` — skills that already appear by name in this public
repo, as a fixture or a non-coverage row whose registry is not private, or
that the published coverage census lists for a public registry
(`--coverage-census`) — and matches `SKILL_KEY_RE`. Every other Skill tool call counts under `other`; a
typed slash command that is not an allowlisted skill (`/clear`, `/model`)
is not a skill invocation and is not counted at all.

SKILL READS (the owner, 2026-11-15): a session that reads a file inside an
INSTALLED copy of a skill used it, even with no Skill call. A `Read`,
`Grep`, `Glob`, `NotebookRead` or `Bash` tool call whose path or command names
`.claude/skills/<name>` or `.claude/plugins/.../skills/<name>` (`skill_reads`)
is a read use of `<name>`, keyed as a Skill call is (`skill_key`; a private
plugin among the path's segments makes it `other`). A registry checkout
(`.../acsi-agentskills/plugins/<p>/skills/<name>/`) is maintenance, not use,
and never matches. Reads count at most once per (session, skill), in the week
of the session's first read, and not at all when the session (keyed by its
`sessionId`, so subagent transcripts join their parent) also called or typed
that skill: they become `skill-read` rows. The path never leaves this walk.

HOOK RUNS from the fleet's git hook runner (agent-checks writes one JSON line
per local run, `--hook-logs`) become `hook` rows in the same weekly file:
per check id, per allowlisted public repository, runs and failures. A check
id is published only when shaped like one, a repository only when it is
public (`public_repos()`); everything else is `other`, and an `all` row per
week counts every run, so the totals do not depend on either allowlist.

CLOUD GUIDANCE records are read only when `--cloud-guidance DIR` names a
checkout of the private `persistent/usage-events` branch: every
`events/*/cloud-guidance.jsonl` under it, read-only, one record per cloud
session. Their coverage is unknown: nothing says how
many cloud sessions ran without writing one. The records are as untrusted as
transcripts and `state` and `check_reported` cross a private-to-public
boundary, so each is mapped through a fixed enum (anything else is `invalid`
for `state`, `unknown` for `check_reported`); no session id, CLI version,
repository count or guidance version is copied.

CLOUD HOOK RECORDS (cloud sessions' agent-checks runs, one line per run,
uploaded by the cloud Stop hook) are read from the same checkout,
`events/*/cloud-hooks/<16 hex>.jsonl` (`cloud_hook_tally`, read-only, every
field checked by `cloud_hook_line_ok`, a malformed line skipped), and become
`hook` rows with `surface: "cloud"` through `skill_usage.hook_row`, exactly as
the local ones, plus a `scope: "hook-records"` source that exists only once a
record does: coverage before the first record is unknown, not zero.

PRIVATE EVENTS are the exception, and the only one: `--events-out` writes
one JSON line per skill invocation, with its timestamp, session id and title,
repository and branch. That file is NEVER published publicly:
`scripts/publish_usage_census.sh` commits it only to the private
`persistent/usage-events` branch of acsi-agentskills-private (see
`evals/usage/CENSUS.md`, "Private usage events"). Nothing from it reaches
the two public files.

Each private skill record also says which copy of the skill the session
loaded (`LoadedCopies`): `digest` (the lock digest of `harness/skill_digest.py`,
bare hex, or null), `digest_null_reason` (null, or one of
`DIGEST_NULL_REASONS`), `base_kind` (one of `BASE_KINDS`) and `registry`
(`owner/repo` or null). They come from the `isMeta` entry that links to the
call (`sourceToolUseID` for a Skill call, `parentUuid` for a typed command)
and whose first line is `Base directory for this skill: <path>`; the path
itself is never recorded. None of the four reaches a public file. A
plugin-cache record also carries `ref` (#562, 2026-11-02): the
`gitCommitSha` that `<.claude>/plugins/installed_plugins.json` records for
that install (the marketplace clone's commit, shared by every plugin it
installed, which is harmless here), 40 hex or null; every other kind has
`ref: null`, and lines stored before #562 have no `ref` at all.

LOADED SKILL COPIES (#562) become public `skill-digest` rows only through
`skill_digest_plan` and `digest_rows`, with `--event-store DIR` (a checkout
of the private branch, read-only): one row per (week, skill, registry,
copy) over this run's counted uses of allowlisted skills, never `other`.
Each use's copy is resolved once across the store (a non-null digest beats
null; two different non-null digests are `unknown:conflict`), and a 12-hex
prefix is published only for a `private: false` registry whose mirror
(`--registry-mirror OWNER/REPO=PATH`) shows that the digest was the
content of that skill's path at some commit on one of its branches (and, for
a plugin-cache record with a 40-hex `ref`, that the commit is on a branch
there). An unpublished local edit, such as a dirty skill in a checkout,
reads `unknown:unverified-commit`. A full digest, a path, a ref, a session
id and a fork's name never leave the private side.

CLOUD SKILL COPIES (#562 PR B, _agent-guidance ADR 0036) come from the
shards cloud sessions' Stop hook writes to the same branch,
`events/<YYYY-MM>/cloud-skills/<16 hex>.jsonl` (`cloud_skill_records`: every
field checked, a malformed line skipped), and become `skill-digest` rows with
`surface: "cloud"` by the same chain (`cloud_digest_plan`). An id also in
this run's records or a machine file counts once, as local. No cloud `skill`
rows are written, and cloud coverage is records seen, never complete. Readers
add the cloud `skill-digest` rows' invocations to the skill rows
(`harness/skill_usage.weight`, `has_recorded_use`). A shard line of kind
`skill-read` (the hook's read use, same shape) becomes a cloud `skill-read`
row instead, never a `skill-digest` one, so copy alerts are unchanged; it is
dropped when its session also has a `skill` line for that name.

Usage:
    python3 scripts/model_usage_census.py --out usage/latest.json \
        [--weekly-out usage/weekly-local.json] [--events-out events.jsonl] \
        [--hook-logs PATH[:PATH...]] [--guidance-records PATH[:PATH...]] \
        [--cloud-guidance DIR] \
        [--event-store DIR [--registry-mirror OWNER/REPO=PATH ...]
         | --event-store DIR --digest-plan-out FILE]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "harness"))
# Appended, not inserted: eval_coverage (for the skill allowlist) is the only
# module wanted from scripts/, and nothing there may shadow anything else.
sys.path.append(str(REPO_ROOT / "scripts"))
from timeweeks import iso_week, parse_ts, window_start, window_weeks  # noqa: E402
import session_surface  # noqa: E402
import skill_digest  # noqa: E402
import skill_usage  # noqa: E402

DEFAULT_PROJECTS = Path.home() / ".claude" / "projects"
DEFAULT_WEEKS = 8
POLICY_PATH = REPO_ROOT / "evals" / "roster-policy.yml"

#: The one message this script prints for a missing PyYAML, everywhere it can
#: be hit — main()'s guard and the test that shims the import away both key
#: off this exact string, so it can never drift out of step with itself.
PYYAML_MISSING_MESSAGE = ("model_usage_census needs PyYAML: "
                          "python3 -m pip install --user pyyaml")


def _model_id_re() -> re.Pattern:
    """The shape of a model id, and the ONLY shape that becomes a published
    key. Being lowercase-and-dashes is necessary but not sufficient — a
    proxy alias or a path-shaped value can be shaped exactly like an id
    (measured: `claude-home-user-secret-client-northrop-merger`). It must
    also carry, as one of its dash-separated tokens, a family word from the
    tier ladder in evals/roster-policy.yml (read via `roster.tier_words`,
    never hardcoded here), and it is capped at the length a real id needs —
    about 40 — so a long adjacent string cannot ride in just because it
    happens to contain a family word somewhere in it.

    `import roster` is LOCAL to this function, not at module level: it is
    the one place this script needs PyYAML (roster.py's own `import yaml`,
    to read the tier ladder) — the alternative, hand-rolling family words
    here, is exactly what NO MODEL IDS/FAMILY WORDS LIVE OUTSIDE
    roster-policy.yml exists to prevent. Deferring the import means a
    machine with no PyYAML installed can still import this module and reach
    `--help`/argument errors; only actually building a census needs it, and
    `main()` turns that ImportError into one named line, never a traceback.
    """
    import roster
    words = "|".join(re.escape(w) for w in
                     roster.tier_words(roster.load_policy(POLICY_PATH)))
    # `\Z`, not `$`: `$` matches just before a trailing newline too, so an
    # otherwise honest id with one appended would satisfy this pattern and
    # be published as its own (distinct, newline-carrying) key rather than
    # falling to `other` (see test/run_tests.py's HOSTILE_MODELS).
    return re.compile(
        rf"^(?=.{{1,40}}\Z)claude(?:-[a-z0-9.]{{1,20}})*-(?:{words})"
        rf"(?:-[a-z0-9.]{{1,20}})*\Z")


#: Populated by `_require_model_id_re()` on first use — never at import time.
MODEL_ID_RE: re.Pattern | None = None


def _require_model_id_re() -> re.Pattern:
    """The module-level MODEL_ID_RE, computed on first call. Raises
    ImportError, uncaught, if PyYAML (via roster.py) is not installed —
    callers that can reach a user (main()) must catch it themselves and
    print PYYAML_MISSING_MESSAGE; callers in a test that already has PyYAML
    installed never see it raise at all.
    """
    global MODEL_ID_RE
    if MODEL_ID_RE is None:
        MODEL_ID_RE = _model_id_re()
    return MODEL_ID_RE


#: Where everything else is counted. One key, no detail — the count is the
#: only part of a non-conforming value that is safe to publish.
OTHER_KEY = "other"


def published_key(model) -> str | None:
    """The key this `message.model` value may appear under, or None to skip.

    None means "this entry names no model" (absent or empty). Anything else
    that is not a model-id-shaped string — a dict, a list, an int, an ARN,
    a path, prose — is counted, but under `OTHER_KEY`.
    """
    if model is None or model == "":
        return None
    if isinstance(model, str) and _require_model_id_re().match(model):
        return model
    return OTHER_KEY


#: Effort levels Claude Code records; any other non-empty value is `other`.
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


def _effort(entry: dict) -> str | None:
    """The turn's effort level from the entry's top level, allowlisted."""
    value = entry.get("perTurnEffort")
    if value is None:
        value = entry.get("effort")
    if value is None or value == "":
        return None
    if isinstance(value, str) and value in EFFORT_LEVELS:
        return value
    return OTHER_KEY


def _context_tokens(message: dict) -> int | None:
    """Input plus cached input tokens on the turn: how full the context was.
    Only non-negative ints count; None when none of the three is valid."""
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    total = None
    for field in ("input_tokens", "cache_read_input_tokens",
                  "cache_creation_input_tokens"):
        value = usage.get(field)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            total = (total or 0) + value
    return total


def _turn_facts(entry: dict, message: dict) -> dict:
    """What one assistant entry says about its turn, for a skill record."""
    return {"model": published_key(message.get("model")),
            "effort": _effort(entry),
            "context_tokens": _context_tokens(message)}


def _turn_key(entry: dict, message: dict):
    """What identifies one API turn across the several entries it writes.

    A single assistant turn is written as several JSONL entries — a thinking
    block, a text block, one per tool call — all sharing `message.id`. Counting
    entries measured tool density, not turns (2.5x inflation on an agentic
    transcript), and the roster's 10% and 2% bars were being decided on it.
    `requestId` is the fallback for older transcripts; an entry with neither is
    counted on its own, because there is nothing to fold it into.
    """
    for candidate in (message.get("id"), entry.get("requestId")):
        if isinstance(candidate, str) and candidate:
            return candidate
    return None


#: The shape of a published skill key: a skill directory basename, lowercase.
#: Necessary even for an allowlisted name — the allowlist is read from files a
#: pull request can change, and this is the last check before a public key.
SKILL_KEY_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")

#: A typed slash command, as Claude Code records it in the user entry.
_COMMAND_NAME_RE = re.compile(r"<command-name>([^<]{0,200})</command-name>")


def coverage_skills(path: Path | None, registries: dict) -> set[str]:
    """The skill names the published coverage census (`coverage/latest.json`
    on `persistent/eval-results`, skill-coverage.yml's redacted census) lists
    for a registry that is `private: false` both there and in
    harness/registries.yml and whose names are not withheld: a public
    registry's skill that has neither a fixture nor a non-coverage row yet (a
    gap) is still a public name. Nothing for no path or an unreadable or
    malformed file: this source only adds names."""
    import eval_coverage
    if path is None:
        return set()
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return set()
    entries = doc.get("registries") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return set()
    names = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("private") is not False \
                or entry.get("names_withheld") is not False \
                or not isinstance(entry.get("skills"), list):
            continue
        registry = entry.get("name")
        config = registries.get(registry) if isinstance(registry, str) else None
        if not config or config.get("private") is not False \
                or registry in eval_coverage.PRIVATE_REGISTRIES:
            continue
        names |= {skill["skill"] for skill in entry["skills"]
                  if isinstance(skill, dict) and skill.get("registry") == registry
                  and isinstance(skill.get("skill"), str)}
    return names


def skill_allowlist(root: Path = REPO_ROOT,
                    coverage: Path | None = None) -> frozenset[str]:
    """The skill names that may become published keys.

    A name qualifies when this public repo already carries it: a skill
    fixture `scripts/eval_coverage.py` counts under `root/evals`, or a row
    of `root/evals/non-coverage.yml`, in either case only when its registry
    is not private (a private skill's name must not become a public key; its
    calls count under `other`). With `coverage`, a public registry's skill
    the published coverage census lists qualifies too (`coverage_skills`),
    so a gap is counted by name before its first fixture lands.
    Both are read by eval_coverage's own `count_fixtures`/`load_skips`, so
    "is a fixture" means the same here as in the coverage census. Raises
    `eval_coverage.CensusRefusal` or ValueError when either cannot be read;
    the caller fails closed. Needs PyYAML, so the import is lazy.
    """
    import eval_coverage
    import run_eval
    registries = {entry["name"]: entry
                  for entry in run_eval._load_registries_config()}
    fixtures = eval_coverage.count_fixtures(Path(root) / "evals", registries)
    skips: dict = {}
    eval_coverage.load_skips(Path(root) / "evals" / "non-coverage.yml",
                             registries, private=False, into=skips)
    names = {skill for registry, skill in fixtures
             if registry not in eval_coverage.PRIVATE_REGISTRIES}
    names |= {skill for registry, skill in skips
              if registry not in eval_coverage.PRIVATE_REGISTRIES}
    names |= coverage_skills(coverage, registries)
    return frozenset(name for name in names if SKILL_KEY_RE.fullmatch(name))


def private_plugins() -> frozenset[str]:
    """The plugin names harness/registries.yml lists for a private registry.
    Needs PyYAML, so the import is lazy."""
    import eval_coverage
    import run_eval
    return frozenset(plugin for entry in run_eval._load_registries_config()
                     if entry["name"] in eval_coverage.PRIVATE_REGISTRIES
                     for plugin in entry.get("plugins", ()))


def _private_prefix(raw, private: frozenset[str]) -> bool:
    """True when `raw` is prefixed (`plugin:skill`) by a private plugin. This
    guards prefixed invocations only: a bare name resolves by the allowlist."""
    if not isinstance(raw, str) or ":" not in raw:
        return False
    plugin = raw[1:] if raw.startswith("/") else raw
    return plugin.rsplit(":", 1)[0] in private


def _skill_name(raw) -> str | None:
    """`/acsi-coding-anywhere:workflow-path-audit` -> `workflow-path-audit`."""
    if not isinstance(raw, str):
        return None
    name = raw[1:] if raw.startswith("/") else raw
    return name.rsplit(":", 1)[-1]


def skill_key(raw, allowlist: frozenset[str],
              private: frozenset[str] = frozenset()) -> str:
    """The key a Skill tool call's `input.skill` is counted under. A name
    prefixed by a `private` registry's plugin counts under `other`."""
    name = _skill_name(raw)
    if _private_prefix(raw, private):
        return OTHER_KEY
    if name in allowlist and SKILL_KEY_RE.fullmatch(name):
        return name
    return OTHER_KEY


# --- Read uses (the owner, 2026-11-15) -------------------------------------------
# A tool call that reads an installed copy of a skill is a use of it: a Read,
# NotebookRead, Grep or Glob of a path in the copy, or a Bash command whose
# program only reads files (or runs a script) and whose argument is such a
# path. Only absolute paths count (`/`, `~/`, `$HOME/`, a drive letter), and
# never one a command writes, copies, deletes, fetches or merely mentions: a
# commit message, an echo, `cp -r`, `rm -rf` and a URL are not reads. Kept in
# step with _agent-guidance's guidance-load-record.sh `read_targets`.
_READ_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_ABS_PATH_RE = re.compile(r"(?:/|~/|\$HOME/|\$\{HOME\}/|[A-Za-z]:[/\\])")
#: The input fields each reading tool names a path in.
READ_FIELDS = {"Read": ("file_path",), "Grep": ("path",), "Glob": ("path", "pattern"),
               "NotebookRead": ("notebook_path",)}
MAX_READ_INPUT = 64 << 10


def skill_copy(path: str) -> tuple[str, list[str]] | None:
    """(skill directory name, the segments between `plugins/` and `skills/`)
    for an absolute path inside an installed skill copy, else None. An
    account-synced copy (`skills/synced/<name>`) is keyed by `<name>`; a
    registry checkout never matches, having no `.claude/` before `skills/`."""
    if not _ABS_PATH_RE.match(path):
        return None
    parts = re.split(r"[/\\]", path)
    if ".." in parts:
        return None
    for i, part in enumerate(parts):
        if part != ".claude":
            continue
        rest = parts[i + 1:]
        if rest[:1] == ["skills"]:
            between, tail = [], rest[1:]
            if tail[:1] == ["synced"]:
                tail = tail[1:]
        elif rest[:1] == ["plugins"] and "skills" in rest[1:]:
            j = rest.index("skills", 1)
            between, tail = rest[1:j], rest[j + 1:]
        else:
            continue
        if tail and _READ_NAME_RE.fullmatch(tail[0]):
            return tail[0], between
        return None
    return None


#: Programs whose path arguments a command reads (or runs, for a skill script).
#: awk and perl are left out: `awk -i inplace` and `perl -pi` write.
READ_PROGRAMS = frozenset({"cat", "head", "tail", "less", "more", "bat", "nl", "wc", "grep",
                           "egrep", "fgrep", "rg", "ls", "tree", "stat", "file", "sed", "find",
                           "python", "python3", "bash", "sh", "node", "ruby"})
#: Words that run the command after them: the reading program follows.
_COMMAND_PREFIXES = frozenset({"sudo", "env", "time", "nohup", "command", "exec"})
#: Options after which a reading program writes, deletes or runs something.
_WRITE_FLAGS = {"sed": re.compile(r"-[A-Za-z]*i.*|--in-place.*"),
               "find": re.compile(r"-(delete|exec|execdir|ok|okdir|fprint.*)")}
_PATTERN_PROGRAMS = frozenset({"grep", "egrep", "fgrep", "rg"})
_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.S)
_SHELL_SEPARATORS = frozenset(";&|\n()")


def _without_heredoc_bodies(command):
    """`command` with each here-document's body left out: a body is data a
    command reads from stdin, never a command line."""
    out, end = [], None
    for line in command.split("\n"):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        found = _HEREDOC_RE.search(line)
        if found:
            end = found.group(2)
    return "\n".join(out)


def _shell_tokens(text):
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|<>()\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    return list(lex)


def _bash_read_paths(command):
    """The path arguments of each simple command in `command` whose program
    reads files (READ_PROGRAMS, or a path run directly). Here-document bodies
    are skipped; a command that does not tokenize whole is read line by line,
    so one stray quote loses only its own line. A write flag (`sed -i`,
    `find -delete`), a redirection target and a grep pattern are not reads."""
    command = _without_heredoc_bodies(command)
    try:
        tokens = _shell_tokens(command)
    except ValueError:
        tokens = []
        for line in command.split("\n"):
            try:
                tokens += _shell_tokens(line) + [";"]
            except ValueError:
                continue
    paths, segment = [], []
    for token in tokens + [";"]:
        if token and set(token) <= _SHELL_SEPARATORS:
            words = [w for w in segment if not _ASSIGN_RE.fullmatch(w)]
            while words and words[0] in _COMMAND_PREFIXES:
                words = [w for w in words[1:] if not _ASSIGN_RE.fullmatch(w)]
            if words:
                program = re.split(r"[/\\]", words[0])[-1]
                args = words[1:]
                flags = _WRITE_FLAGS.get(program)
                if ".claude/" in words[0] or ".claude\\" in words[0]:
                    paths.append(words[0])
                elif program in READ_PROGRAMS and not (
                        flags and any(flags.fullmatch(w) for w in args)):
                    if program in _PATTERN_PROGRAMS and not any(
                            w in ("-e", "-f") or w.startswith(("-e", "-f", "--regexp", "--file"))
                            for w in args):
                        plain = [i for i, w in enumerate(args) if not w.startswith("-")]
                        if plain:
                            args = args[:plain[0]] + args[plain[0] + 1:]
                    paths += args
            segment = []
        elif token and set(token) <= set("<>"):
            segment.append(token)
        elif segment and segment[-1] in (">", ">>", "<>", ">|"):
            segment.pop()              # a redirection target is written, not read
        else:
            segment.append(token)
    return paths


def skill_reads(item: dict, private: frozenset[str] = frozenset()) -> list[tuple[str, bool]]:
    """(skill directory name, whether a private plugin's copy) for each
    installed skill copy a `tool_use` item reads; empty for any other tool or
    input."""
    tool, given = item.get("name"), item.get("input")
    if not isinstance(tool, str) or not isinstance(given, dict):
        return []
    if tool == "Bash":
        command = given.get("command")
        candidates = (_bash_read_paths(command[:MAX_READ_INPUT])
                      if isinstance(command, str) else [])
    else:
        candidates = [given.get(f) for f in READ_FIELDS.get(tool, ())]
    found = []
    for path in candidates:
        copy = skill_copy(path) if isinstance(path, str) else None
        if copy is not None:
            found.append((copy[0], any(seg in private for seg in copy[1])))
    return found


def _read_key(name: str, is_private: bool, allowlist: frozenset[str],
              private: frozenset[str]) -> str:
    """The key a read use of `name` counts under: a Skill call's (`skill_key`),
    and `other` for a private plugin's copy whatever its name."""
    return OTHER_KEY if is_private else skill_key(name, allowlist, private)


def _note_reads(state: dict, entry: dict, message: dict, kind: str, when: datetime,
                in_window: bool, allowlist: frozenset[str], private: frozenset[str],
                read_ids: set) -> None:
    """Record into one session's read `state` ({"called": basenames, "reads":
    {basename: (first read time, key)}}) what this entry called and read.
    Calls are noted whatever the week, so a call just outside the window still
    suppresses the read; reads only inside it."""
    if kind == "user":
        command = _typed_command(message)
        if command is not None:
            state["called"].add(_skill_name(command))
        return
    if not isinstance(message.get("content"), list):
        return
    for item in message["content"]:
        if not (isinstance(item, dict) and item.get("type") == "tool_use"):
            continue
        if item.get("name") == "Skill":
            given = item.get("input")
            raw = given.get("skill") if isinstance(given, dict) else None
            if isinstance(raw, str):
                state["called"].add(_skill_name(raw))
            continue
        reads = skill_reads(item, private)
        if reads and isinstance(item.get("id"), str):
            read_ids.add(item["id"])
        if not in_window:
            continue
        for name, is_private in reads:
            first = state["reads"].get(name)
            if first is None or when < first[0]:
                state["reads"][name] = (when, _read_key(name, is_private, allowlist, private))


def _typed_command(message: dict) -> str | None:
    """The slash command a user entry typed, as written, or None.

    Only the message's own text counts (a string, or `text` items): a
    `tool_result` can quote a transcript, and its tags were not typed here.
    The first text that carries a command decides.
    """
    content = message.get("content")
    if isinstance(content, str):
        texts = [content]
    elif isinstance(content, list):
        texts = [item["text"] for item in content
                 if isinstance(item, dict) and item.get("type") == "text"
                 and isinstance(item.get("text"), str)]
    else:
        return None
    for text in texts:
        match = _COMMAND_NAME_RE.search(text)
        if match:
            return match.group(1)
    return None


def _typed_skill(message: dict, allowlist: frozenset[str],
                 private: frozenset[str] = frozenset()) -> str | None:
    """The allowlisted skill a user entry's slash command names, or None
    (also None for a command prefixed by a `private` plugin)."""
    command = _typed_command(message)
    name = _skill_name(command)
    if _private_prefix(command, private):
        return None
    if name in allowlist and SKILL_KEY_RE.fullmatch(name):
        return name
    return None


# --- Private per-invocation records (`--events-out`) -----------------------
# These go ONLY to the private repository. They still get bounds: every free
# string is capped, and a repository is published as `owner/name` only when it
# has that shape, so a remote URL carrying a token never reaches the record.

#: Longest kept value of a free string in a private record.
EVENT_TEXT_CAP = 200
#: A host name that may name a file in the private store.
MACHINE_RE = re.compile(r"(?!cloud-)[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_GITHUB_REMOTE_RE = re.compile(
    r"(?:https://(?:[^@/\s]+@)?github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?")


def machine_name() -> str:
    """This host's name, or `unknown` when it is not shaped like one."""
    name = socket.gethostname()
    return name if isinstance(name, str) and MACHINE_RE.fullmatch(name) else "unknown"


def _text(value) -> str | None:
    """A non-empty string, capped; anything else is None."""
    return value[:EVENT_TEXT_CAP] if isinstance(value, str) and value else None


def github_repo(url) -> str | None:
    """`owner/name` of a github.com remote URL, or None for any other URL."""
    match = _GITHUB_REMOTE_RE.fullmatch(url) if isinstance(url, str) else None
    if not match or match.group(2) in (".", ".."):
        return None
    return f"{match.group(1)}/{match.group(2)}"


def cwd_repo(cwd, cache: dict) -> str | None:
    """`owner/name` of `cwd`'s `origin` when `cwd` still exists and that
    remote is on github.com; None otherwise. One `git` call per directory."""
    if not isinstance(cwd, str) or not cwd:
        return None
    if cwd not in cache:
        repo = None
        if os.path.isabs(cwd) and os.path.isdir(cwd):
            try:
                proc = subprocess.run(
                    ["git", "-C", cwd, "-c", "core.fsmonitor=false",
                     "remote", "get-url", "origin"],
                    capture_output=True, text=True, timeout=10,
                    stdin=subprocess.DEVNULL)
                if proc.returncode == 0:
                    repo = github_repo(proc.stdout.strip())
            except (OSError, subprocess.SubprocessError):
                repo = None
        cache[cwd] = repo
    return cache[cwd]


def _event_ts(when: datetime) -> str:
    """UTC, milliseconds, `Z`: one shape, so records sort as strings."""
    return when.astimezone(timezone.utc).isoformat(timespec="milliseconds") \
        .replace("+00:00", "Z")


def _skill_event(entry: dict, when: datetime, event_id, name: str,
                 cache: dict, machine: str, root: str,
                 model: str | None = None, effort: str | None = None,
                 context_tokens: int | None = None) -> dict:
    """One private record of a skill invocation. `session_title` is filled
    in when the whole transcript has been read. `model` is the sanitized
    key of the model running at the call, or None when unknown; `effort`
    and `context_tokens` come from the same assistant turn, None when
    unknown. `cli` is the Claude Code version the transcript line recorded
    (its use-time value), None when the line has none."""
    ts = _event_ts(when)
    session = _text(entry.get("sessionId"))
    if not _text(event_id):
        # No tool-use id or entry uuid: an id that is still stable across runs.
        event_id = hashlib.sha256(f"{session}\n{ts}\n{name}".encode("utf-8")).hexdigest()
    return {"v": 1, "id": _text(event_id), "ts": ts, "kind": "skill",
            "name": name[:EVENT_TEXT_CAP], "model": model,
            "effort": effort, "context_tokens": context_tokens, "surface": "local", "root": root,
            "cli": _text(entry.get("version")),
            "machine": machine,
            "session_id": session, "session_title": None,
            "cwd_repo": cwd_repo(entry.get("cwd"), cache),
            "branch": _text(entry.get("gitBranch")),
            **_NOT_LOADED}


# --- Which skill copy a local session loaded (private records only) --------
# Claude Code answers a Skill call, or a typed skill command, with a user entry
# marked `isMeta` whose text starts `Base directory for this skill: <path>`.
# That path names the copy the session loaded; the census hashes it with the
# lock digest (harness/skill_digest.py) and says where it lives. Only the
# digest, a reason, a kind and an `owner/repo` are recorded, never the path,
# and only in the private events: nothing here reaches a public file.

#: Why a skill record's `digest` is null (null when it has one).
DIGEST_NULL_REASONS = ("no-base-dir", "builtin", "outside-known-roots", "gone",
                       "changed-since-load", "refused-by-registry-rules",
                       "too-large", "bad-name")
#: Where the loaded copy lives.
BASE_KINDS = ("plugin-cache", "user-skills", "repo", "builtin", "account-plugin",
              "account-sync", "account-plugin-sync", "unknown")
#: Claude Code's built-in prompt skills, measured to write no base-directory
#: message.
BUILTIN_SKILLS = frozenset({"schedule", "update-config", "loop", "simplify",
                            "artifact-design", "workflow-authoring"})
#: A skill directory name; also what the base directory's basename must be.
SKILL_DIR_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_BASE_DIR_LINE = "Base directory for this skill: "
_OWNER_REPO_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})")
_HTTPS_GITHUB_RE = re.compile(
    r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}?)(?:\.git)?")
_DRIVE_PATH_RE = re.compile(r"([A-Za-z]):\\(.*)", re.DOTALL)
_WSL_UNC_RE = re.compile(r"\\\\wsl(?:\.localhost|\$)\\[^\\]+(\\.*)?",
                         re.DOTALL | re.IGNORECASE)
_NOT_LOADED = {"digest": None, "digest_null_reason": "no-base-dir",
               "base_kind": "unknown", "registry": None, "ref": None}
#: A commit sha as `installed_plugins.json` and git write it.
_COMMIT_RE = re.compile(r"[0-9a-f]{40}")


def _owner_repo(value) -> str | None:
    """`value` when it is an `owner/repo` string, else None."""
    match = _OWNER_REPO_RE.fullmatch(value) if isinstance(value, str) else None
    return value if match and match.group(2) not in (".", "..") else None


def base_dir_line(message: dict) -> str | None:
    """The path after `Base directory for this skill: ` when that is the
    FIRST line of the entry's text (a string, or a first `text` item), else
    None. A line quoted further down in prose does not count."""
    content = message.get("content")
    if isinstance(content, list):
        first = content[0] if content else None
        content = (first.get("text") if isinstance(first, dict)
                   and first.get("type") == "text" else None)
    if not isinstance(content, str):
        return None
    line = content.split("\n", 1)[0]
    if not line.startswith(_BASE_DIR_LINE):
        return None
    return line[len(_BASE_DIR_LINE):] or None


def native_path(raw: str) -> str:
    """`C:\\x\\y` -> `/mnt/c/x/y`, `\\\\wsl.localhost\\<distro>\\x` (or
    `\\\\wsl$\\...`) -> `/x`; anything else unchanged."""
    match = _DRIVE_PATH_RE.fullmatch(raw)
    if match:
        return f"/mnt/{match.group(1).lower()}/" + match.group(2).replace("\\", "/")
    match = _WSL_UNC_RE.fullmatch(raw)
    if match:
        return (match.group(1) or "\\").replace("\\", "/")
    return raw


def _path_shape(real: str) -> tuple[str, str | None, str | None]:
    """(kind by path alone, the `.claude` directory, the marketplace)."""
    parts = PurePosixPath(real).parts
    if "local-agent-mode-sessions" in parts:
        return "account-plugin", None, None
    for index, part in enumerate(parts):
        if part != ".claude":
            continue
        claude, rest = str(PurePosixPath(*parts[:index + 1])), parts[index + 1:]
        if len(rest) == 7 and rest[:2] == ("plugins", "cache") and rest[5] == "skills":
            return "plugin-cache", claude, rest[2]
        if len(rest) > 2 and rest[:2] == ("skills", "synced"):
            return "account-sync", claude, None
        if len(rest) == 6 and rest[:2] == ("plugins", "synced") and rest[4] == "skills":
            # The marketplace is in the bucket's manifest.json, read by the
            # resolver; this function looks at the path alone.
            return "account-plugin-sync", claude, None
        if len(rest) == 2 and rest[0] == "skills":
            return "user-skills", claude, None
    return "unknown", None, None


def _latest_change(root: str, skip: frozenset) -> float:
    """The latest max(st_mtime, st_ctime) of `root` and every entry under it
    (links not followed, `skip` left out). DigestTooLarge past the digest's
    file cap; OSError when the tree cannot be read."""
    def fail(error):
        raise error
    info = os.lstat(root)
    latest, count = max(info.st_mtime, info.st_ctime), 0
    for directory, subdirs, names in os.walk(root, followlinks=False, onerror=fail):
        for name in subdirs + names:
            path = os.path.join(directory, name)
            if path in skip:
                continue
            count += 1
            if count > 2 * skill_digest.MAX_FILES:
                raise skill_digest.DigestTooLarge("too many entries")
            info = os.lstat(path)
            latest = max(latest, info.st_mtime, info.st_ctime)
    return latest


class LoadedCopies:
    """Resolves which skill copy each private record's session loaded.

    One instance per census run: each base directory is walked and hashed
    at most once, each checkout asked for its ignored files and remote once;
    the change guard is then compared per record. Every lookup root (the
    `.claude` directory, the checkout) comes from the base directory itself.
    """

    def __init__(self):
        self._trees: dict = {}
        self._toplevels: dict = {}
        self._json: dict = {}

    def resolve(self, name: str, base: str | None, when: datetime) -> dict:
        """The five loaded-copy keys (`ref` only for plugin-cache) of a record invoking `name` at `when`
        whose base-directory message named `base` (None: no such message)."""
        out = dict(_NOT_LOADED, digest_null_reason=None)
        bare = name.split(":", 1)[1] if ":" in name else name
        if not SKILL_DIR_NAME_RE.fullmatch(bare):
            return dict(out, digest_null_reason="bad-name")
        if base is None:
            if bare in BUILTIN_SKILLS:
                return dict(out, base_kind="builtin", digest_null_reason="builtin")
            return dict(out, digest_null_reason="no-base-dir")
        path = native_path(base)
        if not os.path.isabs(path):
            return dict(out, digest_null_reason="outside-known-roots")
        if "bundled-skills" in PurePosixPath(path).parts:
            return dict(out, base_kind="builtin", digest_null_reason="builtin")
        real = os.path.realpath(path)
        if os.path.basename(os.path.normpath(path)) != bare \
                or os.path.basename(real) != bare:
            return dict(out, digest_null_reason="no-base-dir")
        kind, claude, marketplace = _path_shape(real)
        if not os.path.isdir(real):
            return dict(out, base_kind=kind, digest_null_reason="gone")
        checkout = None
        if kind in ("user-skills", "unknown"):
            checkout = self._toplevel(real)
            if checkout is not None:
                kind = "repo"
        if kind == "unknown":
            return dict(out, digest_null_reason="outside-known-roots")
        out["base_kind"] = kind
        if kind == "plugin-cache":
            out["registry"] = self._marketplace_repo(claude, marketplace)
            out["ref"] = self._install_ref(claude, os.path.dirname(os.path.dirname(real)))
        elif kind == "account-plugin-sync":
            # claude.ai re-serializes SKILL.md's frontmatter, so this digest
            # is the synced plugin's own copy, not the lock's pin.
            market = self._synced_marketplace(os.path.dirname(os.path.dirname(real)))
            out["registry"] = (self._marketplace_repo(claude, market)
                               if market is not None else None)
        elif kind == "repo":
            out["registry"] = self._origin_repo(checkout)
        tree = self._tree(real, checkout)
        reason = tree.get("reason")
        if reason is None and tree["latest"] > when.timestamp():
            reason = "changed-since-load"
        if reason is None:
            reason = self._digest(tree)
        if reason is not None:
            return dict(out, digest_null_reason=reason)
        out["digest"] = tree["digest"]
        if kind == "user-skills":
            out["registry"] = self._bootstrap_repo(claude, bare, tree["digest"])
        return out

    def _tree(self, real: str, checkout: str | None) -> dict:
        """{"latest", "skip"} or {"reason"} for one base directory, cached."""
        if real not in self._trees:
            try:
                skip = (skill_digest.git_ignored(checkout) if checkout is not None
                        else frozenset())
                self._trees[real] = {"path": real, "skip": skip,
                                     "latest": _latest_change(real, skip)}
            except skill_digest.DigestTooLarge:
                self._trees[real] = {"reason": "too-large"}
            except OSError:
                self._trees[real] = {"reason": "gone"}
        return self._trees[real]

    @staticmethod
    def _digest(tree: dict) -> str | None:
        """Hash the tree once; None, or the null reason."""
        if "digest" not in tree:
            try:
                tree["digest"] = skill_digest.lock_digest(tree["path"], tree["skip"])
            except skill_digest.DigestRefused:
                tree["reason"] = "refused-by-registry-rules"
            except skill_digest.DigestTooLarge:
                tree["reason"] = "too-large"
            except (OSError, UnicodeError):
                tree["reason"] = "gone"
            if "reason" in tree:
                tree["digest"] = None
        return tree.get("reason")

    def _toplevel(self, real: str) -> str | None:
        """The work tree `real` is inside, or None."""
        if real not in self._toplevels:
            top = None
            try:
                proc = subprocess.run(
                    ["git", "-C", real, "-c", "core.fsmonitor=false",
                     "rev-parse", "--show-toplevel"],
                    capture_output=True, text=True, timeout=10,
                    stdin=subprocess.DEVNULL)
                if proc.returncode == 0 and proc.stdout.strip():
                    top = os.path.realpath(proc.stdout.strip())
            except (OSError, subprocess.SubprocessError):
                top = None
            self._toplevels[real] = top
        return self._toplevels[real]

    def _origin_repo(self, checkout: str) -> str | None:
        """`owner/repo` of the checkout's github.com `origin`, else None."""
        key = ("origin", checkout)
        if key not in self._json:
            url = None
            try:
                proc = subprocess.run(
                    ["git", "-C", checkout, "config", "--get", "remote.origin.url"],
                    capture_output=True, text=True, timeout=10,
                    stdin=subprocess.DEVNULL)
                if proc.returncode == 0:
                    url = proc.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                url = None
            self._json[key] = github_repo(url)
        return self._json[key]

    def _load(self, path: str):
        """A JSON file's content, or None when it cannot be read."""
        if path not in self._json:
            try:
                with open(path, encoding="utf-8") as handle:
                    self._json[path] = json.load(handle)
            except (OSError, ValueError):
                self._json[path] = None
        return self._json[path]

    def _marketplace_repo(self, claude: str, marketplace: str) -> str | None:
        """The github `owner/repo` that `<claude>/plugins/known_marketplaces.json`
        names for `marketplace`, else None."""
        known = self._load(os.path.join(claude, "plugins", "known_marketplaces.json"))
        entry = known.get(marketplace) if isinstance(known, dict) else None
        source = entry.get("source") if isinstance(entry, dict) else None
        if isinstance(source, dict) and source.get("source") == "github":
            return _owner_repo(source.get("repo"))
        return None

    def _synced_marketplace(self, plugin_dir: str) -> str | None:
        """The `marketplaceName` that the bucket's `manifest.json`
        ({"plugins": [{"name", "marketplaceName"}]}) lists for the plugin
        whose directory is `plugin_dir`, else None."""
        manifest = self._load(os.path.join(os.path.dirname(plugin_dir), "manifest.json"))
        plugins = manifest.get("plugins") if isinstance(manifest, dict) else None
        for entry in plugins if isinstance(plugins, list) else ():
            if isinstance(entry, dict) and entry.get("name") == os.path.basename(plugin_dir):
                market = entry.get("marketplaceName")
                return market if isinstance(market, str) and market else None
        return None

    def _install_ref(self, claude: str, version_root: str) -> str | None:
        """The `gitCommitSha` that `<claude>/plugins/installed_plugins.json`
        (version 2: {"plugins": {key: [{"installPath", "gitCommitSha"}]}})
        records for the install whose `installPath` resolves to
        `version_root`, when it is 40 lowercase hex; else None (#562)."""
        record = self._load(os.path.join(claude, "plugins", "installed_plugins.json"))
        plugins = record.get("plugins") if isinstance(record, dict) else None
        for installs in plugins.values() if isinstance(plugins, dict) else ():
            for entry in installs if isinstance(installs, list) else ():
                path = entry.get("installPath") if isinstance(entry, dict) else None
                if not isinstance(path, str) or os.path.realpath(path) != version_root:
                    continue
                sha = entry.get("gitCommitSha")
                return sha if isinstance(sha, str) and _COMMIT_RE.fullmatch(sha) else None
        return None

    def _bootstrap_repo(self, claude: str, name: str, digest: str) -> str | None:
        """The registry the skills-bootstrap hook's install record names for
        `name`, only when its digest is this copy's and its URL is a plain
        `https://github.com/<owner>/<repo>`; else None."""
        record = self._load(os.path.join(claude, "skills",
                                         ".skills-bootstrap-installed.json"))
        installed = record.get("installed") if isinstance(record, dict) else None
        for entry in installed if isinstance(installed, list) else ():
            if not (isinstance(entry, dict) and entry.get("name") == name):
                continue
            recorded, url = entry.get("digest"), entry.get("registry")
            if not (isinstance(recorded, str) and isinstance(url, str)
                    and skill_digest.normalize(recorded) == digest):
                return None
            match = _HTTPS_GITHUB_RE.fullmatch(url)
            return _owner_repo(match.group(1)) if match else None
        return None


#: Signature strings that tell a session's loaded memory files apart. They
#: mirror the marker lines in _agent-guidance's agents-md/base.md (the full
#: fleet guidance) and agents-md/stub.md (the repo stub), plus the two
#: headings older versions carried before the markers existed.
GUIDANCE_FULL_MARKERS = ("guidance-marker: fleet-full", "## Working in these repos")
GUIDANCE_STUB_MARKERS = ("guidance-marker: fleet-stub",
                         "Fleet guidance is delivered once per session")
GUIDANCE_FULL, GUIDANCE_STUB, GUIDANCE_NEITHER, GUIDANCE_UNKNOWN = (
    "full", "stub-only", "neither", "unknown")


def _instruction_texts(entry: dict) -> list[str] | None:
    """The memory-file texts of an `attachment` entry of type `instructions`,
    or None when the entry is not one."""
    attachment = entry.get("attachment")
    if not isinstance(attachment, dict) or attachment.get("type") != "instructions":
        return None
    files = attachment.get("files")
    return [f["content"] for f in files if isinstance(f, dict)
            and isinstance(f.get("content"), str)] if isinstance(files, list) else []


def guidance_state(texts: list[str] | None) -> str:
    """Classify a session by the memory texts it loaded; None means no
    instructions entry was found (an older CLI may not write one)."""
    if texts is None:
        return GUIDANCE_UNKNOWN
    if any(m in t for t in texts for m in GUIDANCE_FULL_MARKERS):
        return GUIDANCE_FULL
    if any(m in t for t in texts for m in GUIDANCE_STUB_MARKERS):
        return GUIDANCE_STUB
    return GUIDANCE_NEITHER


#: How a session's first skill listing read (skills-evals#668). Claude Code
#: keeps the listing under a character budget and, over it, lists the last
#: skills by name alone. A plugin skill always has a description (the spec
#: requires one), so a namespaced name listed without one is that cut; a bare
#: built-in such as `init` can legitimately have none and does not count.
LISTING_FULL, LISTING_TRUNCATED, LISTING_UNKNOWN = "full", "truncated", "unknown"
_LISTED_RE = re.compile(r"^- (?P<name>[^\s:]+(?::[^\s:]+)?)(?P<rest>.*)$")


def listing_state(entry: dict) -> str | None:
    """`full` or `truncated` for an `attachment` entry holding the session's
    first (`isInitial`) skill listing; None for any other entry."""
    attachment = entry.get("attachment")
    if not isinstance(attachment, dict) or attachment.get("type") != "skill_listing" \
            or attachment.get("isInitial") is not True:
        return None
    content = attachment.get("content")
    if not isinstance(content, str):
        return None
    for line in content.split("\n"):
        match = _LISTED_RE.match(line)
        if match and ":" in match.group("name") \
                and not match.group("rest").lstrip(":").strip():
            return LISTING_TRUNCATED
    return LISTING_FULL


def _bump(counts: dict, key: str, week: str) -> None:
    counts.setdefault(key, {})
    counts[key][week] = counts[key].get(week, 0) + 1


# --- Cloud guidance records (`--cloud-guidance`) ----------------------------
# One line per cloud session, appended by _agent-guidance's guidance-load hook
# to events/<YYYY-MM>/cloud-guidance.jsonl on the private branch: {"v","ts",
# "kind":"guidance-load","session","state","check_expected","check_reported",
# "cli","repos","guidance_version","registry_sha","sources",...}. Only
# `session`, `ts`, `state`, `check_reported`, `sources` (a list of {"registry":
# "owner/repo", "ref"}, or null), an optional `listing` (`full` or
# `truncated`, how the session's skill listing read) and an optional
# `opted_out` (true: the environment set FLEET_GUIDANCE_SKIP) are read.

CLOUD_GUIDANCE_FILE = "cloud-guidance.jsonl"
#: The registry whose skills the usage census is about.
SKILLS_REGISTRY = "example-adopter/acsi-agentskills"
GUIDANCE_INVALID = "invalid"
GUIDANCE_STATES = (GUIDANCE_FULL, GUIDANCE_STUB, GUIDANCE_NEITHER, GUIDANCE_UNKNOWN)
#: A cloud row only: a stub-only session whose record says `opted_out` (its
#: environment set FLEET_GUIDANCE_SKIP on purpose, _agent-guidance#819), counted
#: apart so a chosen stub never reads as a delivery gap.
GUIDANCE_OPTED_OUT = "opted-out"
CHECK_UNKNOWN = "unknown"
CHECK_RESULTS = ("match", "mismatch", "none", "absent")


def _enum(value, allowed: tuple, otherwise: str) -> str:
    """`value` when it is one of the fixed strings in `allowed`, else
    `otherwise`; never anything else, whatever the record held."""
    return value if isinstance(value, str) and value in allowed else otherwise


def cloud_guidance_tally(root, now: datetime, weeks: int = DEFAULT_WEEKS) -> dict:
    """Weekly counts from `root`/events/*/cloud-guidance.jsonl, READ-ONLY.

    Returns {"guidance": {state: {iso_week: n}}, "checks": {result:
    {iso_week: n}}, "listed_full": {iso_week: n}, "listing_recorded": bool,
    "records_scanned": n, "earliest": datetime | None}. `listed_full` counts
    the sessions whose record names SKILLS_REGISTRY in `sources` AND says
    `listing: "full"`; `listing_recorded` is true when any counted record
    carried a `sources` list or a `listing` field (otherwise the records say
    nothing about exposure, which is unknown, not zero).
    A record counts only with a string `session` and a parseable `ts` inside
    the census window (not before the Monday of its oldest week, not in a
    later week than `now`'s); a session counts once across every file, at the
    earliest `ts`, the first line winning a tie (files in sorted order).
    Malformed lines, unreadable files and linked files are skipped without a
    trace. `records_scanned` is the number of distinct sessions counted.
    """
    wanted = set(window_weeks(now, weeks))
    start = datetime.fromisoformat(skill_usage.week_monday(window_weeks(now, weeks)[-1])
                                   ).replace(tzinfo=timezone.utc)
    first: dict[str, tuple[datetime, dict]] = {}
    for path in sorted(Path(root).glob(f"{EVENTS_DIR}/*/{CLOUD_GUIDANCE_FILE}")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict) or not isinstance(record.get("session"), str) \
                    or not record["session"] or not isinstance(record.get("ts"), str):
                continue
            when = parse_ts(record["ts"])
            when = None if when is None else when.astimezone(timezone.utc)
            if when is None or when < start or iso_week(when) not in wanted:
                continue
            kept = first.get(record["session"])
            if kept is None or when < kept[0]:
                first[record["session"]] = (when, record)
    tally = {"guidance": {}, "checks": {}, "listed_full": {}, "listing_recorded": False,
             "versions": [version_record(when, skill_usage.SURFACE_CLOUD, record)
                          for when, record in first.values()],
             "records_scanned": len(first),
             "earliest": min((when for when, _ in first.values()), default=None)}
    for when, record in first.values():
        week = iso_week(when)
        state = _enum(record.get("state"), GUIDANCE_STATES, GUIDANCE_INVALID)
        if state == GUIDANCE_STUB and record.get("opted_out") is True:
            state = GUIDANCE_OPTED_OUT
        _bump(tally["guidance"], state, week)
        _bump(tally["checks"], _enum(record.get("check_reported"), CHECK_RESULTS,
                                     CHECK_UNKNOWN), week)
        sources, listing = record.get("sources"), record.get("listing")
        if isinstance(sources, list) or isinstance(listing, str):
            tally["listing_recorded"] = True
        installed = isinstance(sources, list) and any(
            isinstance(s, dict) and s.get("registry") == SKILLS_REGISTRY for s in sources)
        if installed and listing == "full":
            tally["listed_full"][week] = tally["listed_full"].get(week, 0) + 1
    return tally


# --- Guidance versions per surface (skills-evals#1223) -----------------------
# A session's loaded base.md version is the 8-hex `guidance_version` of its
# guidance-load record: local ones in the hook's own sessions.jsonl (read with
# `--guidance-records`), cloud ones in cloud-guidance.jsonl. The census
# publishes only whether it equals the current version ("current" or "older"),
# per surface and a fixed entrypoint enum, never a version id.

VERSION_RE = re.compile(r"[0-9a-f]{8}", re.ASCII)
#: The guidance-load record's optional `reply_rules`: 8 hex of the rules about
#: replies to the owner the session was given at its start (printed by the
#: acsi-anything-anywhere plugin, acsi-agentskills ADR 0023), or `none`.
REPLY_RULES_KEY = "reply_rules"
REPLY_RULES_NONE = "none"
REPLY_RULES_RE = re.compile(r"[0-9a-f]{8}|none", re.ASCII)
#: The transcript entrypoints named; any other value publishes as `other`, a
#: record with none as `unknown`.
ENTRYPOINTS = ("cli", "claude-desktop", "sdk-cli", "local-agent", "remote_projects",
               "remote_trigger", "remote_mobile")
ENTRYPOINT_OTHER, ENTRYPOINT_UNKNOWN = "other", "unknown"
#: The newest session of the last this many days is read.
VERSION_RECENT = timedelta(days=7)
#: The cloud sessions this close to the newest one vote for the current
#: version, so one fallback or branch-install session does not decide it.
VERSION_VOTE = timedelta(days=2)
LOCAL_RECORDS_FILE = "sessions.jsonl"
#: This many newest sessions in a row with no `reply_rules` at all mean an old
#: recorder; one alone can be a session whose transcript could not say.
REPLY_RULES_SILENT = 2


def default_guidance_records() -> str:
    """Where the guidance-load hook writes local records, by its own rule."""
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state")
    return os.path.join(state, "fleet-guidance", LOCAL_RECORDS_FILE)


def version_record(when: datetime, surface: str, record: dict) -> dict | None:
    """One session's version facts from a guidance-load record: {when,
    surface, name (entrypoint enum), version, reply_rules (8 hex, `none`, or
    None when the record cannot say)}; None unless it is a full session with a
    well-formed version."""
    version = record.get("guidance_version")
    if record.get("state") != GUIDANCE_FULL or not isinstance(version, str) \
            or not VERSION_RE.fullmatch(version):
        return None
    entry = record.get("surface")
    name = (ENTRYPOINT_UNKNOWN if entry is None else
            entry if isinstance(entry, str) and entry in ENTRYPOINTS else ENTRYPOINT_OTHER)
    rules = record.get(REPLY_RULES_KEY)
    return {"when": when, "surface": surface, "name": name, "version": version,
            "reply_rules": rules if isinstance(rules, str) and REPLY_RULES_RE.fullmatch(rules)
            else None}


def local_version_records(paths: Iterable[str | Path], now: datetime,
                          weeks: int = DEFAULT_WEEKS) -> list[dict]:
    """`version_record`s from the hook's sessions.jsonl files at `paths` (this
    machine's and, under WSL, the Windows side's), one per session (the
    earliest line in any file), inside the census window. A record of a
    remote session is the cloud's, so it is skipped here. Unreadable files and
    malformed lines are skipped without a trace."""
    wanted = set(window_weeks(now, weeks))
    start = datetime.fromisoformat(skill_usage.week_monday(window_weeks(now, weeks)[-1])
                                   ).replace(tzinfo=timezone.utc)
    lines: list[str] = []
    for path in paths:
        target = Path(path)
        if target.is_symlink() or not target.is_file():
            continue
        try:
            lines += target.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
    first: dict[str, tuple[datetime, dict]] = {}
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("kind") != "guidance-load" \
                or record.get("remote") is True or not isinstance(record.get("session"), str) \
                or not isinstance(record.get("ts"), str):
            continue
        when = parse_ts(record["ts"])
        when = None if when is None else when.astimezone(timezone.utc)
        if when is None or when < start or iso_week(when) not in wanted:
            continue
        kept = first.get(record["session"])
        if kept is None or when < kept[0]:
            first[record["session"]] = (when, record)
    return [r for r in (version_record(w, skill_usage.SURFACE_LOCAL, rec)
                        for w, rec in first.values()) if r is not None]


def version_report(records: list, now: datetime, current: str | None = None) -> dict | None:
    """The `guidance-version` rows and source facts for `records`.

    The current version is `current` when given, else the version most cloud
    sessions loaded within `VERSION_VOTE` of the newest cloud session (a
    cloud session installs main's base.md; a tie goes to the newer). None
    without a record to tell it by. `changed_at` is when that version was
    first seen in any record, so it is a floor if the window began later.

    A version is `older` only when it is known to be superseded: first seen
    before the current one, and not on a cloud session since the current one
    first reached the cloud. Any other version that is not the current one
    (a surface ahead of the cloud, a fallback or branch install, a hash of
    differently encoded text) cannot be told from older by a hash, so it is
    left out of the rows and of `newest`: never an alert on a guess. With an
    explicit `current` that no record shows, every other version is `older`.

    What a session loads is base.md plus the reply rules the plugin prints, so
    without an explicit `current` the two together are the version. A machine
    whose plugin stopped updating then reads `older` even when its base.md is
    current (2026-12-29: Windows sat three releases behind). Against a current
    version with reply rules, a session given none is `older`; one whose record
    cannot say is left out of the rows when its base.md is current. When the
    newest REPLY_RULES_SILENT sessions of a local surface since the change all
    cannot say, its `newest` is `older`: its recorder comes from a plugin too, so
    a machine that stopped updating both plugins would otherwise never show
    (2026-12-30: Windows was still on the recorder of 2026-12-19). A cloud session given
    none never votes: `ingest_usage_sink.py health` reports those.

    Returns {"rows": {(week, surface, name, outcome): n}, "changed_at",
    "surfaces": [{surface, name, newest}]}, where `newest` reads each surface
    and entrypoint's newest full session of the last seven days. An `older`
    newest session that began before `changed_at` is left out: that surface
    has been idle since before the change, and had nothing newer to load."""
    records = [r for r in records if r is not None]
    if current is None:
        records = [{**r, "version": (r["version"], r.get("reply_rules"))}
                   for r in records]
        cloud = [r for r in records if r["surface"] == skill_usage.SURFACE_CLOUD
                 and r["version"][1] != REPLY_RULES_NONE]
        newest_cloud = max((r["when"] for r in cloud), default=None)
        votes: dict = {}
        for r in cloud:
            if r["when"] >= newest_cloud - VERSION_VOTE:
                count, last = votes.get(r["version"], (0, r["when"]))
                votes[r["version"]] = (count + 1, max(last, r["when"]))
        current = max(votes, key=votes.get) if votes else None
    if current is None:
        return None
    seen = [r["when"] for r in records if r["version"] == current]
    first_seen: dict = {}
    cloud_last: dict = {}
    for r in records:
        first_seen[r["version"]] = min(r["when"], first_seen.get(r["version"], r["when"]))
        if r["surface"] == skill_usage.SURFACE_CLOUD:
            cloud_last[r["version"]] = max(r["when"], cloud_last.get(r["version"], r["when"]))
    cloud_current = [r["when"] for r in records
                     if r["version"] == current and r["surface"] == skill_usage.SURFACE_CLOUD]

    def outcome_of(version: str | tuple) -> str | None:
        if version == current:
            return "current"
        if isinstance(current, tuple) and version[0] == current[0]:
            if current[1] in (None, REPLY_RULES_NONE) or version[1] is None:
                return None
            if version[1] == REPLY_RULES_NONE:
                return "older"
        if not seen:
            return "older"
        if first_seen[version] >= min(seen):
            return None
        if cloud_current and version in cloud_last and cloud_last[version] >= min(cloud_current):
            return None
        return "older"

    changed_at = min(seen) if seen else None
    rows: dict = {}
    newest: dict = {}
    for r in records:
        outcome = outcome_of(r["version"])
        if outcome is None:
            continue
        key = (iso_week(r["when"]), r["surface"], r["name"], outcome)
        rows[key] = rows.get(key, 0) + 1
        if r["when"] > now - VERSION_RECENT and r["when"] <= now:
            slot = (r["surface"], r["name"])
            if slot not in newest or r["when"] > newest[slot][0]:
                newest[slot] = (r["when"], outcome)
    if isinstance(current, tuple) and VERSION_RE.fullmatch(current[1] or ""):
        slots: dict = {}
        for r in records:
            if r["surface"] == skill_usage.SURFACE_LOCAL and changed_at <= r["when"] <= now \
                    and r["when"] > now - VERSION_RECENT:
                slots.setdefault((r["surface"], r["name"]), []).append(
                    (r["when"], r["version"][1] is None))
        for slot, found in slots.items():
            last = sorted(found)[-REPLY_RULES_SILENT:]
            if len(last) == REPLY_RULES_SILENT and all(silent for _, silent in last):
                newest[slot] = (last[-1][0], "older")
    return {"rows": rows, "changed_at": changed_at,
            "surfaces": [{"surface": s, "name": n, "newest": o}
                         for (s, n), (w, o) in sorted(newest.items())
                         if not (o == "older" and changed_at is not None and w < changed_at)]}


def census_counts(projects_dir: Path, now: datetime,
                  weeks: int = DEFAULT_WEEKS) -> dict:
    """{model_id: {iso_week: count}} over the trailing `weeks` ISO weeks.

    One count per assistant TURN that names a model, deduplicated per
    transcript on `message.id`. Entries outside the window, entries of any
    other type, entries without a model, and lines that are not JSON at all
    are all skipped — a transcript being written while this runs will have a
    torn last line, and that is not a reason to fail.
    """
    return census_all(projects_dir, now, weeks)[0]


# --- Local git-hook runs (`--hook-logs`) -----------------------------------
# agent-checks (managed in _agent-guidance) appends one line per local hook
# run: {"v":1,"ts":"...Z","event":"pre-commit|pre-push","repo":"owner/name"|null,
# "checks":[ids],"failed":[ids]}. The lines are as untrusted as transcripts.

#: The shape of a check id that may be a published key.
HOOK_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
HOOK_EVENTS = ("pre-commit", "pre-push")
#: The runner digest a log line may carry: 12 lowercase hex, nothing else.
RUNNER_RE = re.compile(r"[0-9a-f]{12}")
#: The per-week row that counts every run, whatever its checks.
HOOK_ALL = "all"
#: Public repositories that are not skill registries but run the hooks.
ALWAYS_PUBLIC_REPOS = frozenset({"example-adopter/skills-evals",
                                 "example-adopter/_agent-guidance"})
_HOOK_LIST_CAP = 200


def default_hook_log() -> str:
    """Where agent-checks writes, by the same rule it uses."""
    explicit = os.environ.get("AGENT_CHECKS_LOG")
    if explicit:
        return explicit
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state")
    return os.path.join(state, "agent-checks", "runs.jsonl")


def public_repos() -> frozenset[str]:
    """`owner/name` of every registry in harness/registries.yml that is not
    private, plus ALWAYS_PUBLIC_REPOS. Needs PyYAML, so the import is lazy."""
    import eval_coverage
    import run_eval
    repos = set(ALWAYS_PUBLIC_REPOS)
    for entry in run_eval._load_registries_config():
        if entry["name"] not in eval_coverage.PRIVATE_REGISTRIES:
            repo = github_repo(entry["url"])
            if repo:
                repos.add(repo)
    return frozenset(repos)


def public_registry_entries() -> list[dict]:
    """The `private: false` entries of harness/registries.yml as
    {"repo": canonical owner/repo, "layout": glob}, in file order (#562).
    Not ALWAYS_PUBLIC_REPOS: those hold no skills, so no loaded copy can
    come from them. Needs PyYAML, so the import is lazy."""
    import run_eval
    out = []
    for entry in run_eval._load_registries_config():
        repo = github_repo(entry["url"])
        if entry["private"] is False and repo:
            out.append({"repo": repo, "layout": entry["layout"]})
    return out


def public_registries() -> dict[str, str]:
    """{lowercase owner/repo: canonical owner/repo} of the `private: false`
    registries: a record's `registry` is compared case-insensitively and
    published only in the canonical form, so a fork or any other repository
    never matches (#562)."""
    return {entry["repo"].lower(): entry["repo"] for entry in public_registry_entries()}


_PUBLISHER_RE = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")


def automated_publishers(path) -> frozenset[str] | None:
    """The lower-cased `owner/repo` names listed in `path`, one per line
    (blank lines and `#` comments aside), or None when there is no such file.
    Their git-hook runs are left out of the hook counts: a job that pushes on
    a timer is not a person's or an agent's work.

    The names can be private, so an error names a line number, never a value
    or the path. Raises ValueError for a line that is not `owner/repo`, since a
    mistyped name would silently leave nothing out."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        raise ValueError("the automated publishers list could not be read") from None
    names = set()
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not _PUBLISHER_RE.fullmatch(line):
            raise ValueError(f"line {number} of the automated publishers list "
                             "is not owner/repo")
        names.add(line.lower())
    return frozenset(names)


def _id_list(value) -> list | None:
    if not isinstance(value, list) or len(value) > _HOOK_LIST_CAP:
        return None
    if not all(isinstance(item, str) and 0 < len(item) <= 100 for item in value):
        return None
    return value


def _hook_run(line: str) -> dict | None:
    """One well-formed agent-checks line, or None."""
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    if not isinstance(entry, dict) or type(entry.get("v")) is not int or entry["v"] != 1:
        return None
    when = parse_ts(entry["ts"]) if isinstance(entry.get("ts"), str) else None
    repo = entry.get("repo")
    checks, failed = _id_list(entry.get("checks")), _id_list(entry.get("failed"))
    if (when is None or entry.get("event") not in HOOK_EVENTS or checks is None
            or failed is None
            or not (repo is None or (isinstance(repo, str) and 0 < len(repo) <= 200))):
        return None
    runner = entry.get("runner")
    if not (isinstance(runner, str) and RUNNER_RE.fullmatch(runner)):
        runner = None
    return {"when": when, "event": entry["event"], "repo": repo,
            "checks": checks, "failed": failed, "runner": runner}


def _hook_key(check: str) -> str:
    return check if HOOK_ID_RE.fullmatch(check) and check != HOOK_ALL else OTHER_KEY


def _count_hook_run(rows: dict, week: str, repo: str | None, checks: list,
                    failed_ids: list, runner: str | None) -> None:
    """Add one run to `rows` ({(week, name, repo, runner): [runs, blocked]}):
    one count per check that ran, and one `all` count for the run. `repo` is
    already bucketed."""
    failed = {_hook_key(check) for check in failed_ids}
    ran = {_hook_key(check) for check in checks} | failed
    for name, hit in [((HOOK_ALL, None), bool(failed))] + \
            [((key, repo), key in failed) for key in ran]:
        counts = rows.setdefault((week, *name, runner), [0, 0])
        counts[0] += 1
        counts[1] += int(hit)


def hook_tally(paths, now: datetime, weeks: int, repos: frozenset[str],
               events: list | None = None, machine: str = "",
               publishers: frozenset[str] | None = None) -> dict | None:
    """{"rows": {(iso_week, name, repo, runner): [runs, blocked]},
    "runs_scanned": n}
    over the census window, or None when no file in `paths` could be read.

    A malformed line is skipped. A line seen twice (the same bytes in two
    logs) counts once: its id is the hash of the machine and the line. When
    `events` is a list, each run is appended to it as a private record.

    `publishers` is `automated_publishers()`'s: a run in one of those
    repositories is in no row and not in `runs_scanned`, and the result gains
    "left_out", {iso_week: runs}. Its private record is still written. None
    (no list) leaves nothing out and adds no key.
    """
    wanted = set(window_weeks(now, weeks))
    rows: dict = {}
    seen: set[str] = set()
    left_out: dict[str, int] = {}
    read = False
    for path in paths:
        try:
            handle = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        read = True
        with handle:
            for raw in handle:
                raw = raw.strip()
                run = _hook_run(raw) if raw else None
                if run is None or iso_week(run["when"]) not in wanted:
                    continue
                digest = hashlib.sha256(f"{machine}\n{raw}".encode("utf-8")).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                week = iso_week(run["when"])
                repo = run["repo"]
                if repo is not None and repo.lower() in (publishers or ()):
                    left_out[week] = left_out.get(week, 0) + 1
                else:
                    if repo is not None and repo not in repos:
                        repo = OTHER_KEY
                    _count_hook_run(rows, week, repo, run["checks"], run["failed"],
                                    run["runner"])
                if events is not None:
                    events.append({"v": 1, "id": digest, "ts": _event_ts(run["when"]),
                                   "kind": "hook", "event": run["event"],
                                   "repo": run["repo"], "checks": run["checks"],
                                   "failed": run["failed"], "runner": run["runner"],
                                   "surface": "local",
                                   "root": root_kind(path), "machine": machine})
    if not read:
        return None
    out = {"rows": rows, "runs_scanned": len(seen) - sum(left_out.values())}
    if publishers is not None:
        out["left_out"] = dict(sorted(left_out.items()))
    return out


def root_kind(path) -> str:
    """Which transcript root `path` is, for the private records: `cowork`
    (the desktop app's Cowork sandbox), `windows` (a Windows drive seen from
    WSL, `/mnt/<letter>/...`) or `wsl` (this side's own home)."""
    parts = Path(path).parts
    if "local-agent-mode-sessions" in parts:
        return "cowork"
    if len(parts) > 2 and parts[:2] == ("/", "mnt") and len(parts[2]) == 1:
        return "windows"
    return "wsl"


def _prompt_text(message: dict) -> str:
    """The text of a user message, for session classification only."""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(i["text"] for i in content
                         if isinstance(i, dict) and isinstance(i.get("text"), str))
    return ""


def _surface_rows(states: dict, wanted: set) -> dict:
    """{(iso_week, surface row name): [sessions, used, used raw]} from the
    per-session states `_census_root` collected (see session_surface)."""
    out: dict = {}
    for state in states.values():
        meta, when = state["meta"], state["first_week"]
        if meta is None or when not in wanted:
            continue  # only a subagent transcript was seen: not a session
        surface = session_surface.classify(
            meta["entrypoint"], meta["cwd"], meta["prompt"],
            projects_session=meta["projects"], root=meta["root"])
        if session_surface.is_scheduled(meta["prompt"]) \
                and surface not in session_surface.EXCLUDED_BY_DEFAULT:
            surface = session_surface.SCHEDULED_OTHER
        cell = out.setdefault((when, surface), [0, 0, 0])
        cell[0] += 1
        cell[1] += bool(session_surface.effective_skills(state["calls"]))
        cell[2] += bool(state["calls"])
    return out


def census_all(projects_dir, now: datetime, weeks: int = DEFAULT_WEEKS,
               allowlist: frozenset[str] | None = None,
               events: list | None = None,
               private: frozenset[str] = frozenset()) -> tuple[dict, dict]:
    """(model counts, skill tally) from ONE walk of the transcripts.

    `projects_dir` is one transcript root or a list of them (WSL, Windows,
    Cowork). A turn, Skill call or typed command whose id an EARLIER root
    already counted is skipped, so a session stored under two roots counts
    once. Inside one Cowork root the ids are deduplicated across files too:
    the desktop app stores each Cowork session twice.

    Model counts are `census_counts`'s. The skill tally is
    {"invocations": {skill: {iso_week: n}}, "sessions": {skill: {iso_week: n}},
    "sessions_scanned": n}. Invocations stay empty when `allowlist` is None;
    otherwise one per `Skill` tool call (deduplicated per transcript on the
    tool_use `id`) and one per user entry whose typed slash command names an
    allowlisted skill. `sessions` counts the distinct sessions that invoked a
    skill in a week (subagent transcripts join their parent, as in the
    skill-surface rows); `sessions_scanned` the transcript files read (those
    the mtime prefilter kept). Same window as the models.

    When `events` is a list (and `allowlist` is given), one private record
    per counted invocation is appended to it, the name as invoked; its
    `session_title` is the transcript's last `summary` or `custom-title`.

    With `allowlist`, the tally also has "reads" ({key: {iso_week: sessions}},
    the read uses: see the module docstring) and "read_ids" (every reading
    tool_use id, so a cloud line for the same call counts once, as local).
    """
    wanted = set(window_weeks(now, weeks))
    oldest = window_start(now, weeks)
    counts: dict[str, dict[str, int]] = {}
    skills: dict[str, dict[str, int]] = {}
    sessions: dict[str, dict[str, int]] = {}
    tally = {"invocations": skills, "sessions": sessions, "sessions_scanned": 0,
             "guidance": {}, "listing": {}}
    #: (st_dev, st_ino) of every transcript already processed. A symlink or a
    #: hard-linked copy is the SAME underlying file reachable via a second
    #: path in the walk — reading it twice double-counts every turn in it.
    #: This is deliberately NOT the same thing as deduping turns globally:
    #: inside one non-Cowork root `seen` below still resets per (unique)
    #: file, because two genuinely different transcripts can legitimately
    #: share a message id (a resumed session) and both must still count.
    seen_files: set[tuple[int, int]] = set()
    roots = ([Path(projects_dir)] if isinstance(projects_dir, (str, Path))
             else [Path(root) for root in projects_dir])
    record = events is not None and allowlist is not None
    machine = machine_name() if record else ""
    repos: dict = {}
    copies = LoadedCopies() if record else None
    #: ("t"|"c"|"u", id) of every turn, Skill call and typed entry counted
    #: under an earlier root.
    claimed: set[tuple[str, str]] = set()
    #: {session: {"called", "reads"}} across every root, so a session stored
    #: twice, or split into subagent transcripts, is one session.
    tally["read_state"], tally["read_ids"] = {}, set()
    #: {session: {"meta", "first_week", "calls"}} for the skill-surface rows:
    #: a subagent transcript adds its Skill calls to its parent's state.
    tally["surface_state"] = {}
    #: (skill, iso_week, session) already counted into `sessions`.
    tally["session_seen"] = set()
    for root in roots:
        if root.is_dir():
            claimed |= _census_root(root, wanted, oldest, counts, tally, seen_files,
                                    claimed, allowlist, events if record else None,
                                    repos, machine, private, copies)
    del tally["session_seen"]
    tally["surfaces"] = _surface_rows(tally.pop("surface_state"), wanted)
    reads = tally["reads"] = {}
    for state in tally.pop("read_state").values():
        for name, (when, key) in state["reads"].items():
            if name not in state["called"]:
                _bump(reads, key, iso_week(when))
    return counts, tally


def _census_root(root: Path, wanted: set, oldest: datetime, counts: dict,
                 tally: dict, seen_files: set, claimed: set, allowlist,
                 events: list | None, repos: dict, machine: str,
                 private: frozenset[str] = frozenset(),
                 copies: LoadedCopies | None = None) -> set:
    """Walk one transcript root into `counts` and `tally`; return the ids it
    counted. See census_all."""
    skills, sessions = tally["invocations"], tally["sessions"]
    record = events is not None
    # #562: (key, ISO week, record) of every counted use that has a record,
    # in memory only. The key is the one this run counted the use under, so
    # the skill-digest rows group exactly as the skill rows do; the record's
    # own `name` is the raw, capped string and can differ.
    counted = tally.setdefault("counted", []) if record else None
    kind_of_root = root_kind(root)
    this_root: set[tuple[str, str]] = set()

    def fresh(key) -> bool:
        if key in claimed or key in seen:
            return False
        seen.add(key)
        return True

    for transcript in sorted(root.rglob("*.jsonl")):
        try:
            stat = transcript.stat()
        except OSError:
            continue
        file_id = (stat.st_dev, stat.st_ino)
        if file_id in seen_files:
            continue
        seen_files.add(file_id)
        # A transcript last written before the window cannot hold an entry
        # inside it; skipping it unread is the difference between reading
        # eight weeks of transcripts and reading every one ever made. The
        # bound carries a whole extra week of slack (window_start), so a
        # file being appended to across a week boundary is never dropped.
        if datetime.fromtimestamp(stat.st_mtime, timezone.utc) < oldest:
            continue
        seen = this_root if kind_of_root == "cowork" else set()
        invoked: set[tuple[str, str]] = set()   # (skill, week) in this file
        file_events: list[dict] = []
        pending_model: list[dict] = []  # typed-command events awaiting a model
        # Each record's base-directory message: a Skill call links only by
        # `sourceToolUseID`, a typed command only by `parentUuid`.
        loads: list[dict] = []
        by_call: dict[str, dict] = {}
        by_parent: dict[str, dict] = {}
        title = None
        first_when = first_uuid = None
        is_sub = "subagents" in transcript.parts
        meta = {"entrypoint": None, "cwd": None, "prompt": None, "projects": False,
                "root": kind_of_root}
        file_session = None
        file_calls: list[str] = []
        texts: list[str] | None = None
        listing: str | None = None
        tally["sessions_scanned"] += 1
        try:
            with open(transcript, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(entry, dict):
                        continue
                    kind = entry.get("type")
                    if first_when is None:
                        first_when = parse_ts(entry.get("timestamp"))
                        first_uuid = entry.get("uuid")
                    if file_session is None and isinstance(entry.get("sessionId"), str) \
                            and entry["sessionId"]:
                        file_session = entry["sessionId"]
                    if entry.get("projectsSession") is True:
                        meta["projects"] = True
                    for field, source in (("entrypoint", "entrypoint"), ("cwd", "cwd")):
                        if meta[field] is None and isinstance(entry.get(source), str):
                            meta[field] = entry[source]
                    if meta["prompt"] is None and kind == "user" \
                            and entry.get("isMeta") is not True \
                            and entry.get("isSidechain") is not True \
                            and isinstance(entry.get("message"), dict):
                        meta["prompt"] = _prompt_text(entry["message"]).strip() or None
                    if kind == "attachment":
                        found = _instruction_texts(entry)
                        if found is not None:
                            texts = (texts or []) + found
                        if listing is None:
                            listing = listing_state(entry)
                        continue
                    if record and kind in ("summary", "custom-title"):
                        text = entry.get("summary" if kind == "summary" else "customTitle")
                        title = _text(text) or title
                        continue
                    if kind not in ("assistant", "user"):
                        continue
                    message = entry.get("message")
                    if not isinstance(message, dict):
                        continue
                    if record and kind == "user" and entry.get("isMeta") is True:
                        for table, key in ((by_call, entry.get("sourceToolUseID")),
                                           (by_parent, entry.get("parentUuid"))):
                            load = table.get(key) if isinstance(key, str) else None
                            if load is not None and load["base"] is None:
                                load["base"] = base_dir_line(message)
                    # "<synthetic>" marks a message Claude Code wrote itself
                    # (an interrupt or an API error), not a model's turn.
                    if kind == "assistant" and pending_model \
                            and message.get("model") != "<synthetic>":
                        facts = _turn_facts(entry, message)
                        if facts["model"] is not None:
                            for pending in pending_model:
                                pending.update(facts)
                            pending_model.clear()
                    when = parse_ts(entry.get("timestamp"))
                    if when is None:
                        continue
                    week = iso_week(when)
                    if allowlist is not None:
                        session = entry.get("sessionId")
                        state = tally["read_state"].setdefault(
                            session if isinstance(session, str) and session
                            else str(transcript), {"called": set(), "reads": {}})
                        _note_reads(state, entry, message, kind, when, week in wanted,
                                    allowlist, private, tally["read_ids"])
                    if week not in wanted:
                        continue
                    if kind == "user":
                        if allowlist is not None:
                            typed = _typed_skill(message, allowlist, private)
                            uuid = entry.get("uuid")
                            if typed is not None and isinstance(uuid, str) and uuid \
                                    and not fresh(("u", uuid)):
                                typed = None
                            if typed is not None:
                                _bump(skills, typed, week)
                                invoked.add((typed, week))
                                if record:
                                    raw = _typed_command(message)
                                    event = _skill_event(
                                        entry, when, entry.get("uuid"),
                                        raw[1:] if raw.startswith("/") else raw,
                                        repos, machine, kind_of_root)
                                    file_events.append(event)
                                    counted.append((typed, week, event))
                                    pending_model.append(event)
                                    load = {"event": event, "when": when,
                                            "base": None}
                                    loads.append(load)
                                    if isinstance(uuid, str) and uuid:
                                        by_parent.setdefault(uuid, load)
                        continue
                    if allowlist is not None and isinstance(message.get("content"), list):
                        for item in message["content"]:
                            if not (isinstance(item, dict)
                                    and item.get("type") == "tool_use"
                                    and item.get("name") == "Skill"):
                                continue
                            call = item.get("id")
                            if isinstance(call, str) and call \
                                    and not fresh(("c", call)):
                                continue
                            given = item.get("input")
                            raw = given.get("skill") if isinstance(given, dict) else None
                            name = skill_key(raw, allowlist, private)
                            file_calls.append(raw if isinstance(raw, str) else "")
                            _bump(skills, name, week)
                            invoked.add((name, week))
                            if record and _text(raw):
                                event = _skill_event(
                                    entry, when, call, raw, repos, machine,
                                    kind_of_root,
                                    **_turn_facts(entry, message))
                                file_events.append(event)
                                counted.append((name, week, event))
                                load = {"event": event, "when": when, "base": None}
                                loads.append(load)
                                if isinstance(call, str) and call:
                                    by_call.setdefault(call, load)
                    key = published_key(message.get("model"))
                    if key is None:
                        continue
                    turn = _turn_key(entry, message)
                    if turn is not None and not fresh(("t", turn)):
                        continue
                    _bump(counts, key, week)
        except OSError:
            continue
        sid = file_session or (transcript.parent.parent.name if is_sub
                               else str(transcript))
        for name, week in invoked:
            if (name, week, sid) not in tally["session_seen"]:
                tally["session_seen"].add((name, week, sid))
                _bump(sessions, name, week)
        if allowlist is not None:
            state = tally["surface_state"].setdefault(
                sid, {"meta": None, "first_week": None, "calls": []})
            state["calls"] += file_calls
            if not is_sub and state["meta"] is None and first_when is not None:
                state["meta"], state["first_week"] = meta, iso_week(first_when)
        # One guidance state per session, in the week of its first timestamped
        # entry; a session stored twice (Cowork, or under two roots) counts once.
        # A subagent transcript loads no memory of its own, so it would only
        # inflate `unknown`.
        if first_when is not None and iso_week(first_when) in wanted \
                and "subagents" not in transcript.parts \
                and not (isinstance(first_uuid, str) and first_uuid
                         and not fresh(("g", first_uuid))):
            _bump(tally["guidance"], guidance_state(texts), iso_week(first_when))
            _bump(tally.setdefault("listing", {}), listing or LISTING_UNKNOWN,
                  iso_week(first_when))
        for event in file_events:
            event["session_title"] = title
        for load in loads:
            load["event"].update(copies.resolve(
                load["event"]["name"], load["base"], load["when"]))
        if record:
            events.extend(file_events)
        if seen is not this_root:
            this_root |= seen
    return this_root


def build_document(projects_dir: Path, now: datetime,
                   weeks: int = DEFAULT_WEEKS) -> dict:
    """The published artifact. Exactly three keys — see the module docstring."""
    return _document(census_counts(projects_dir, now, weeks), now, weeks)


def _document(counts: dict, now: datetime, weeks: int) -> dict:
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "weeks": window_weeks(now, weeks),
        "counts": counts,
    }


def window_from(now: datetime, weeks: int) -> datetime:
    """The Monday (UTC) of the oldest week of the census window."""
    return datetime.fromisoformat(skill_usage.week_monday(window_weeks(now, weeks)[-1])
                                  ).replace(tzinfo=timezone.utc)


def build_weekly_document(tally: dict, now: datetime,
                          weeks: int = DEFAULT_WEEKS, hooks: dict | None = None,
                          cloud: dict | None = None, digests: tuple | None = None,
                          skill_keys: frozenset | None = None,
                          cloud_hooks: dict | None = None,
                          versions: dict | None = None) -> dict:
    """`usage/weekly-local.json`, built by `harness/skill_usage.py`, which
    owns its schema. The window starts at the Monday of its oldest week.
    `hooks` is `hook_tally()`'s result; None adds no hook rows or source.
    `cloud` is `cloud_guidance_tally()`'s; None adds no cloud rows or source.
    `digests` is (plan, rows) from `skill_digest_plan` and `digest_rows`;
    None adds no skill-digest rows or source (#562). `skill_keys` is the
    allowlist the census counted by name; it is published on the transcripts
    source so a reader can tell an untracked skill (counted under `other`)
    from an unused one. `cloud_hooks` is `cloud_hook_tally()`'s; None adds no
    cloud hook rows or source. `versions` is `version_report()`'s; None adds
    no `guidance-version` rows or source (skills-evals#1223)."""
    rows = [skill_usage.row(week, "skill", name, n,
                            tally["sessions"].get(name, {}).get(week, 0))
            for name, by_week in tally["invocations"].items()
            for week, n in by_week.items()]
    for (week, name), (n, used, raw) in tally.get("surfaces", {}).items():
        rows.append(skill_usage.surface_row(week, name, n, used))
        rows.append(skill_usage.surface_row(week, name, n, raw, raw=True))
    rows += [skill_usage.read_row(skill_usage.week_monday(week), name, n)
             for name, by_week in tally.get("reads", {}).items()
             for week, n in by_week.items()]
    rows += [skill_usage.guidance_row(week, state, n)
             for state, by_week in tally.get("guidance", {}).items()
             for week, n in by_week.items()]
    rows += [skill_usage.listing_row(week, state, n)
             for state, by_week in tally.get("listing", {}).items()
             for week, n in by_week.items()]
    if hooks is not None:
        rows += [skill_usage.hook_row(week, name, repo, runs, blocked, runner)
                 for (week, name, repo, runner), (runs, blocked) in hooks["rows"].items()]
    start = window_from(now, weeks)
    cloud_source = None
    if cloud is not None:
        rows += [skill_usage.guidance_row(week, state, n, skill_usage.SURFACE_CLOUD)
                 for state, by_week in cloud["guidance"].items()
                 for week, n in by_week.items()]
        rows += [skill_usage.guidance_check_row(week, result, n)
                 for result, by_week in cloud["checks"].items()
                 for week, n in by_week.items()]
        rows += [skill_usage.listing_row(week, "full", n, skill_usage.SURFACE_CLOUD)
                 for week, n in cloud.get("listed_full", {}).items()]
        # The Monday of the earliest record's week: no coverage is claimed
        # before the first record.
        earliest = cloud["earliest"]
        record_week = (None if earliest is None else datetime.fromisoformat(
            skill_usage.week_monday(iso_week(earliest))).replace(tzinfo=timezone.utc))
        cloud_source = {"from": max(start, record_week or start),
                        "records_scanned": cloud["records_scanned"],
                        "listing_recorded": bool(cloud.get("listing_recorded"))}
    cloud_hook_source = None
    if cloud_hooks is not None:
        rows += [skill_usage.hook_row(week, name, repo, runs, blocked, runner,
                                      skill_usage.SURFACE_CLOUD)
                 for (week, name, repo, runner), (runs, blocked) in cloud_hooks["rows"].items()]
        first = datetime.fromisoformat(skill_usage.week_monday(
            iso_week(cloud_hooks["earliest"]))).replace(tzinfo=timezone.utc)
        cloud_hook_source = {"from": max(start, first),
                             "records_scanned": cloud_hooks["records_scanned"]}
    if versions is not None:
        rows += [skill_usage.guidance_version_row(week, surface, name, outcome, n)
                 for (week, surface, name, outcome), n in versions["rows"].items()]
    doc = skill_usage.document(rows, now, start, tally["sessions_scanned"],
                               None if hooks is None else hooks["runs_scanned"],
                               cloud_source,
                               None if skill_keys is None else
                               [k for k in skill_keys if SKILL_KEY_RE.fullmatch(k)],
                               cloud_hook_source, versions)
    # How many runs `automated_publishers` kept out, by week, and no name, so
    # a smaller count is never silent.
    for scope, tally_of in (("hooks", hooks),
                            (skill_usage.CLOUD_HOOK_SCOPE, cloud_hooks)):
        for source in doc["sources"]:
            if source["scope"] == scope and "left_out" in (tally_of or {}):
                source[skill_usage.LEFT_OUT_FIELD] = tally_of["left_out"]
    if digests is not None:
        add_digest_rows(doc, *digests, now)
    return doc


#: Where the private store keeps records: events/<YYYY-MM>/<machine>.jsonl.
EVENTS_DIR = "events"
_MONTH_RE = re.compile(r"[0-9]{4}-[0-9]{2}")


def merge_events(events_path, store) -> int:
    """Add each record of `events_path` (this script's `--events-out`) to
    `store`/events/<YYYY-MM>/<machine>.jsonl unless its id is already there.

    Existing lines are kept byte for byte, whatever they hold; a file that
    gains a record is rewritten sorted by `ts` (stable, so equal stamps keep
    their order). Returns how many records were added. ValueError for a
    malformed record or a target path that goes through a symbolic link
    (the store is a clone of a branch, and a committed link could point the
    write at `lessons/` or outside the clone). PRIVATE:
    `scripts/publish_usage_census.sh` calls this only on its clone of the
    private `persistent/usage-events` branch, and prints only the count.
    """
    store = Path(store).resolve()
    groups: dict = {}
    with open(events_path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            event = json.loads(line)
            if not (isinstance(event, dict) and isinstance(event.get("id"), str)
                    and isinstance(event.get("ts"), str)
                    and isinstance(event.get("machine"), str)
                    and _MONTH_RE.fullmatch(event["ts"][:7])
                    and MACHINE_RE.fullmatch(event["machine"])):
                raise ValueError("an event record is malformed")
            groups.setdefault((event["ts"][:7], event["machine"]), []).append(event)
    added = 0
    for (month, machine), batch in sorted(groups.items()):
        path = store / EVENTS_DIR / month / f"{machine}.jsonl"
        if path.resolve() != path:
            raise ValueError("an event file's path goes through a link")
        kept, ids = [], set()
        if path.exists():
            for raw in path.read_text(encoding="utf-8").splitlines():
                if not raw.strip():
                    continue
                try:
                    old = json.loads(raw)
                except ValueError:
                    old = None
                old = old if isinstance(old, dict) else {}
                if isinstance(old.get("id"), str):
                    ids.add(old["id"])
                kept.append((old["ts"] if isinstance(old.get("ts"), str) else "", raw))
        new = []
        for event in batch:
            if event["id"] not in ids:
                ids.add(event["id"])
                new.append((event["ts"], json.dumps(event, sort_keys=True)))
        if not new:
            continue
        added += len(new)
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = sorted(kept + new, key=lambda pair: pair[0])
        path.write_text("".join(raw + "\n" for _, raw in lines), encoding="utf-8")
    return added


# --- Loaded skill copies, public rows (#562, 2026-11-02) ---------------------
# The private store says which copy each use loaded; the public file may say
# only a 12-hex prefix of it, and only when that content was once on a public
# branch of a `private: false` registry. Everything here runs on the owner's
# machine; the plan file is private scratch, removed with the publisher's
# temp directory.

_DIGEST_HEX_RE = re.compile(r"[0-9a-f]{64}")
#: The marker for an id whose stored lines predate #563 (no `digest` key).
PRE_RECORD = "pre-record"


def _stored_copy(record: dict):
    """(has a `digest` key, the copy or None). A line whose digest is not 64
    lowercase hex, or whose null reason is not a known one, is malformed and
    yields (True, None): it is skipped, so it can neither block the census
    nor publish a reason it made up."""
    if "digest" not in record:
        return False, None
    digest, reason = record.get("digest"), record.get("digest_null_reason")
    if digest is None:
        if reason not in DIGEST_NULL_REASONS:
            return True, None
    elif isinstance(digest, str) and _DIGEST_HEX_RE.fullmatch(digest):
        reason = None
    else:
        return True, None
    ref = record.get("ref")
    return True, {"digest": digest, "reason": reason,
                  "registry": _owner_repo(record.get("registry")),
                  "ref": ref if isinstance(ref, str) and _COMMIT_RE.fullmatch(ref) else None,
                  "ts": parse_ts(record.get("ts")) if isinstance(record.get("ts"), str) else None}


def _resolve_copies(copies: list) -> dict:
    """One id's copy from its well-formed lines, in file and line order: a
    non-null digest beats null; two different non-null digests are a
    `conflict`; the registry and refs come from the lines carrying the
    winning digest (registries that disagree leave it None, which publishes
    as unlisted); with only nulls, the earliest `ts` decides (ties: order)."""
    known = [c for c in copies if c["digest"] is not None]
    if len({c["digest"] for c in known}) > 1:
        return {"digest": None, "reason": "conflict", "registry": None, "refs": []}
    if known:
        registries = {c["registry"] for c in known}
        return {"digest": known[0]["digest"], "reason": None,
                "registry": registries.pop() if len(registries) == 1 else None,
                "refs": sorted({c["ref"] for c in known if c["ref"]})}
    far = datetime.max.replace(tzinfo=timezone.utc)
    first = min(range(len(copies)), key=lambda i: (copies[i]["ts"] or far, i))
    return {"digest": None, "reason": copies[first]["reason"],
            "registry": copies[first]["registry"], "refs": []}


def _jsonl_dicts(path: Path):
    """The JSON objects of `path`'s lines, in order; an unreadable file
    yields nothing and a line that is not a JSON object is skipped."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    for raw in text.splitlines():
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        if isinstance(record, dict):
            yield record


def _machine_skill_records(store):
    """(path, record) for every skill line, with a non-empty string `id`, of
    the machine files `store`/events/*/<machine>.jsonl, READ-ONLY: links and
    `cloud-*` files (MACHINE_RE on the stem) are skipped."""
    for path in sorted(Path(store).glob(f"{EVENTS_DIR}/*/*.jsonl")):
        if path.is_symlink() or not path.is_file() or not MACHINE_RE.fullmatch(path.stem):
            continue
        for record in _jsonl_dicts(path):
            if record.get("kind") == "skill" and isinstance(record.get("id"), str) \
                    and record["id"]:
                yield path, record


def machine_skill_ids(store) -> set:
    """The ids of every skill line in the store's machine files."""
    return {record["id"] for _, record in _machine_skill_records(store)}


# --- Cloud hook records (`--cloud-guidance` checkout) -------------------------
# A cloud session's Stop hook uploads one line per agent-checks run to
# events/<YYYY-MM>/cloud-hooks/<16 hex>.jsonl on the private branch (git, or
# the S3 sink through scripts/ingest_usage_sink.py). Same untrusted-line rules
# as the cloud skill shards: every field is checked, a failing line is skipped.

CLOUD_HOOKS_DIR = "cloud-hooks"
#: Exactly these keys (the hook writes them in this order; order is not checked).
CLOUD_HOOK_KEYS = ("v", "id", "ts", "kind", "surface", "session", "event", "repo",
                   "checks", "failed", "runner")
#: `id`: the first 16 hex of the sha256 of the raw run-log line.
CLOUD_HOOK_ID_RE = re.compile(r"[0-9a-f]{16}")
#: Whole seconds, UTC: the run log's own stamp.
CLOUD_HOOK_TS_RE = re.compile(
    r"(20[0-9]{2}|2100)-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
#: A run holds a few dozen checks at most; a longer list is not a run.
CLOUD_HOOK_LIST_CAP = 64


def _hook_id_list(value) -> list | None:
    """`value` when it is a bounded list of distinct kebab-case check ids."""
    if not (isinstance(value, list) and len(value) <= CLOUD_HOOK_LIST_CAP
            and all(isinstance(i, str) and HOOK_ID_RE.fullmatch(i) for i in value)
            and len(set(value)) == len(value)):
        return None
    return value


def cloud_hook_line_ok(record, month: str, session: str) -> bool:
    """Whether `record` has exactly the cloud hook record shape, filed under
    the shard (`month` directory, `session` stem) its own `ts` and `session`
    name."""
    if not isinstance(record, dict) or set(record) != set(CLOUD_HOOK_KEYS):
        return False
    ts, repo, runner = record["ts"], record["repo"], record["runner"]
    checks, failed = _hook_id_list(record["checks"]), _hook_id_list(record["failed"])
    return (type(record["v"]) is int and record["v"] == 1
            and isinstance(record["id"], str) and bool(CLOUD_HOOK_ID_RE.fullmatch(record["id"]))
            and isinstance(ts, str) and bool(CLOUD_HOOK_TS_RE.fullmatch(ts))
            and ts[:7] == month and parse_ts(ts) is not None
            and record["kind"] == "hook" and record["surface"] == "cloud"
            and record["session"] == session
            and isinstance(session, str) and bool(CLOUD_SESSION_RE.fullmatch(session))
            and isinstance(record["event"], str) and record["event"] in HOOK_EVENTS
            and (repo is None or _owner_repo(repo) is not None)
            and checks is not None and failed is not None and set(failed) <= set(checks)
            and (runner is None or isinstance(runner, str)
                 and bool(RUNNER_RE.fullmatch(runner))))


def cloud_hook_records(store) -> list[dict]:
    """Every well-formed line of `store`/events/<YYYY-MM>/cloud-hooks/<16
    hex>.jsonl, READ-ONLY, files in sorted order and lines in file order,
    skipping linked months, directories and shards and names of another
    shape, as `cloud_skill_records` does."""
    out = []
    for path in sorted(Path(store).glob(f"{EVENTS_DIR}/*/{CLOUD_HOOKS_DIR}/*.jsonl")):
        month = path.parent.parent
        if (not _MONTH_RE.fullmatch(month.name) or not CLOUD_SESSION_RE.fullmatch(path.stem)
                or month.is_symlink() or path.parent.is_symlink() or path.is_symlink()
                or not path.is_file()):
            continue
        out += [record for record in _jsonl_dicts(path)
                if cloud_hook_line_ok(record, month.name, path.stem)]
    return out


def cloud_hook_tally(store, now: datetime, weeks: int, repos: frozenset[str],
                     known: frozenset[str] | None = None,
                     publishers: frozenset[str] | None = None) -> dict | None:
    """{"rows": {(iso_week, name, repo, runner): [runs, blocked]},
    "records_scanned": n, "earliest": datetime} over the cloud hook records
    in the census window, counted like `hook_tally`'s rows (a repository not
    in `repos` is `other`); None when the store holds no valid record at all,
    which is not a count of zero but no coverage. A record counts once per
    `id` across every shard; one outside the window is not counted, but still
    proves the store has records. `earliest` is the earliest record of the
    STORE, so the source's `from` does not move when the window does.

    The records come from an untrusted drop, so a check id is published by
    name only when it is in `known` (the ids the trusted local hook log
    counted); any other id is counted as `other`. None keeps every id (tests
    and callers with no local log).

    `publishers` leaves runs out as in `hook_tally`."""
    records = cloud_hook_records(store)
    if not records:
        return None
    wanted = set(window_weeks(now, weeks))
    start = window_from(now, weeks)
    rows: dict = {}
    seen: set[str] = set()
    left_out: dict[str, int] = {}
    for record in records:
        when = parse_ts(record["ts"]).astimezone(timezone.utc)
        if record["id"] in seen or when < start or iso_week(when) not in wanted:
            continue
        seen.add(record["id"])
        repo = record["repo"]
        if repo is not None and repo.lower() in (publishers or ()):
            week = iso_week(when)
            left_out[week] = left_out.get(week, 0) + 1
            continue
        if repo is not None and repo not in repos:
            repo = OTHER_KEY
        name = (lambda c: c) if known is None else (lambda c: c if c in known else OTHER_KEY)
        _count_hook_run(rows, iso_week(when), repo, [name(c) for c in record["checks"]],
                        [name(c) for c in record["failed"]], record["runner"])
    earliest = min(parse_ts(r["ts"]).astimezone(timezone.utc) for r in records)
    out = {"rows": rows, "records_scanned": len(seen) - sum(left_out.values()),
           "earliest": earliest}
    if publishers is not None:
        out["left_out"] = dict(sorted(left_out.items()))
    return out


# --- Cloud shards (#562 PR B; _agent-guidance ADR 0036) ----------------------
# A cloud session's Stop hook writes one line per skill use to
# events/<YYYY-MM>/cloud-skills/<16 hex>.jsonl on the private branch, from the
# main transcript and subagent transcripts. A session with push access could
# write anything there, so every field of every line is checked against a
# fixed shape, and a line that fails any check is skipped whole.

CLOUD_SKILLS_DIR = "cloud-skills"
#: The shard's file stem and every line's `session`: sha256(session id)[:16].
CLOUD_SESSION_RE = re.compile(r"[0-9a-f]{16}")
#: A Skill tool_use id, or a typed command's entry uuid.
CLOUD_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
#: The hook writes the literal `invalid` for any other name (reason bad-name).
CLOUD_NAME_RE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?::[A-Za-z0-9][A-Za-z0-9._-]{0,127})?")
CLOUD_CLI_RE = re.compile(r"[0-9][0-9A-Za-z.+-]{0,31}")
#: UTC with `Z`, as the hook builds it with strftime (milliseconds optional).
CLOUD_TS_RE = re.compile(
    r"(20[0-9]{2}|2100)-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
#: Exactly these keys: a line with any other key, or without one, is skipped.
CLOUD_KEYS = frozenset({"v", "id", "ts", "kind", "surface", "session", "cli", "name",
                        "base_kind", "registry", "ref", "digest", "digest_null_reason"})
#: A Skill use, or a read use (the session read the copy's files; the copy
#: fields describe the directory the path pointed into).
CLOUD_SKILL_KINDS = ("skill", skill_usage.READ_KIND)


def _cloud_line_ok(record: dict, month: str, session: str) -> bool:
    """Whether a shard line has exactly the ADR 0036 shape. `month` and
    `session` are the shard's own (directory and stem): a line filed under
    another month or session is malformed."""
    if set(record) != CLOUD_KEYS:
        return False
    ts, digest, reason = record["ts"], record["digest"], record["digest_null_reason"]
    cli, registry, ref = record["cli"], record["registry"], record["ref"]
    if not (type(record["v"]) is int and record["v"] == 1
            and record["kind"] in CLOUD_SKILL_KINDS and record["surface"] == "cloud"
            and record["session"] == session
            and isinstance(record["id"], str) and CLOUD_ID_RE.fullmatch(record["id"])
            and isinstance(record["name"], str) and CLOUD_NAME_RE.fullmatch(record["name"])
            and isinstance(ts, str) and CLOUD_TS_RE.fullmatch(ts) and ts[:7] == month
            and parse_ts(ts) is not None
            and (cli is None or isinstance(cli, str) and CLOUD_CLI_RE.fullmatch(cli))
            and isinstance(record["base_kind"], str) and record["base_kind"] in BASE_KINDS
            and (registry is None or _owner_repo(registry) is not None)
            and (ref is None or isinstance(ref, str) and _COMMIT_RE.fullmatch(ref))):
        return False
    if digest is None:
        return isinstance(reason, str) and reason in DIGEST_NULL_REASONS
    return isinstance(digest, str) and bool(_DIGEST_HEX_RE.fullmatch(digest)) and reason is None


def cloud_skill_records(store) -> list[dict]:
    """Every well-formed line of `store`/events/<YYYY-MM>/cloud-skills/<16
    hex>.jsonl, READ-ONLY, files in sorted order and lines in file order. A
    month directory, `cloud-skills` directory or shard that is a link, a
    month or stem of another shape, and every malformed line are skipped."""
    out = []
    for path in sorted(Path(store).glob(f"{EVENTS_DIR}/*/{CLOUD_SKILLS_DIR}/*.jsonl")):
        month = path.parent.parent
        if (not _MONTH_RE.fullmatch(month.name) or not CLOUD_SESSION_RE.fullmatch(path.stem)
                or month.is_symlink() or path.parent.is_symlink() or path.is_symlink()
                or not path.is_file()):
            continue
        out += [record for record in _jsonl_dicts(path)
                if _cloud_line_ok(record, month.name, path.stem)]
    return out


def store_digests(store) -> dict:
    """{id: resolved copy, or PRE_RECORD} over every skill line of the
    machine files `store`/events/*/<machine>.jsonl and the cloud shards
    (`cloud_skill_records`), READ-ONLY. Machine files in sorted order, then
    shards, lines in file order; malformed lines are skipped. An id stored in
    both resolves across both. An id none of whose lines has a `digest` key
    is PRE_RECORD (a shard line always has one)."""
    lines: dict = {}
    records = [record for _, record in _machine_skill_records(store)]
    # A read line names the copy a session read, not one it loaded: it never
    # resolves a use's copy, so the copy rows and alerts are the calls' alone.
    calls = [r for r in cloud_skill_records(store) if r["kind"] == "skill"]
    for record in records + calls:
        has_key, copy = _stored_copy(record)
        entry = lines.setdefault(record["id"], {"keyless": False, "copies": []})
        if not has_key:
            entry["keyless"] = True
        elif copy is not None:
            entry["copies"].append(copy)
    return {key: (_resolve_copies(entry["copies"]) if entry["copies"] else PRE_RECORD)
            for key, entry in lines.items() if entry["copies"] or entry["keyless"]}


def skill_digest_plan(counted: list, stored: dict, start: datetime,
                      public: dict, cloud: dict | None = None) -> dict:
    """The private plan for the `skill-digest` rows: {"from", "uses",
    "registries"}, plus "cloud" (`cloud_digest_plan`'s) when `cloud` is given. `counted` is census_all's tally["counted"] (this run's
    uses, a multiset: a resumed transcript can repeat an id and both count, as
    in the skill rows); `stored` is store_digests'. A use under `other` gets
    no row. A stored id is final; an id the store lacks takes this run's
    record. `from` is the later of the window start and the Monday after the
    week of the latest PRE_RECORD use, so for every week on or after it the
    rows' invocations equal the skill rows'. `registries` names the public
    registries (canonical) a use with a digest points at: the mirrors the
    publisher must clone."""
    floor, uses = start, []
    for key, week, event in counted:
        if key == OTHER_KEY:
            continue
        copy = stored.get(event.get("id"))
        monday = datetime.fromisoformat(skill_usage.week_monday(week)).replace(tzinfo=timezone.utc)
        if copy == PRE_RECORD:
            floor = max(floor, monday + timedelta(days=7))
            continue
        if copy is None:
            _, own = _stored_copy(event)
            copy = (_resolve_copies([own]) if own is not None else
                    {"digest": None, "reason": "no-base-dir", "registry": None, "refs": []})
        session = event.get("session_id")
        uses.append({"week": monday, "name": key,
                     "session": session if isinstance(session, str) else None, **copy})
    uses = [dict(use, week=use["week"].date().isoformat())
            for use in uses if use["week"] >= floor]
    every = uses + (cloud["uses"] if cloud is not None else [])
    registries = sorted({public[use["registry"].lower()] for use in every
                         if use["digest"] is not None and use["registry"]
                         and use["registry"].lower() in public})
    plan = {"from": floor.strftime(skill_usage.STAMP), "uses": uses,
            "registries": registries}
    if cloud is not None:
        plan["cloud"] = cloud
    return plan


def cloud_digest_plan(records: list, local_ids: set, stored: dict, start: datetime,
                      now: datetime, allowlist: frozenset[str],
                      private: frozenset[str] = frozenset()) -> dict | None:
    """The cloud part of the plan: {"from", "uses"}, or None when the store
    holds no shard line at all (no record, no claim: before the hook ships,
    cloud copies are unknown, not zero). One use per distinct id
    of `records` (`cloud_skill_records`') whose `ts` is in the window
    [`start`, `now`] and whose name is keyed to an allowlisted skill
    (`skill_key`; `other` gets no row). An id in `local_ids` (this run's
    records, or any machine file) is a local use, a teleported session, so
    it counts once, there. A use's copy is the store's resolution of its id
    (`stored`), so lines of one id resolve together. `from` is the later of
    `start` and the Monday of the earliest valid line's week: the records
    promise nothing before the first one, and after it only what was
    uploaded (records seen, never complete).

    "reads" holds the read uses: one per (session, skill basename) over the
    `skill-read` lines in the same window, at its earliest line, unless the
    session has a `skill` line for that basename (the call wins) or the id is
    in `local_ids`; `other` gets no row, as for the uses."""
    if not records:
        return None
    floor, uses, seen = start, [], set(local_ids)
    earliest = min((when for when in (parse_ts(r["ts"]) for r in records) if when <= now),
                   default=None)
    if earliest is not None:
        floor = max(start, datetime.fromisoformat(skill_usage.week_monday(
            iso_week(earliest))).replace(tzinfo=timezone.utc))
    called = {(r["session"], _skill_name(r["name"])) for r in records if r["kind"] == "skill"}
    first_reads: dict = {}
    for record in records:
        when = parse_ts(record["ts"])
        if record["kind"] != "skill":
            name = _skill_name(record["name"])
            if (record["id"] in local_ids or when < floor or when > now
                    or (record["session"], name) in called):
                continue
            key = skill_key(record["name"], allowlist, private)
            first = first_reads.get((record["session"], name))
            if key != OTHER_KEY and (first is None or when < first[0]):
                first_reads[(record["session"], name)] = (when, key)
            continue
        if record["id"] in seen or when < floor or when > now:
            continue
        seen.add(record["id"])
        key = skill_key(record["name"], allowlist, private)
        copy = stored.get(record["id"])
        if key == OTHER_KEY or not isinstance(copy, dict):
            continue
        uses.append({"week": skill_usage.week_monday(iso_week(when)), "name": key,
                     "session": record["session"], **copy})
    reads = [{"week": skill_usage.week_monday(iso_week(when)), "name": key, "session": session}
             for (session, _), (when, key) in sorted(first_reads.items())]
    return {"from": floor.strftime(skill_usage.STAMP), "uses": uses, "reads": reads}


class MirrorCheck:
    """Whether a digest was ever on a public branch of a registry, read from
    local mirrors ({canonical owner/repo: path}); cached per run: the skill's
    path per (registry, name), its content history per (registry, path), and
    each ref. `unread` turns True when a mirror a use needed was missing or
    git failed, for the publisher's fixed `registry: not read` note."""

    def __init__(self, entries: list[dict], mirrors: dict):
        self.entries = {entry["repo"]: entry for entry in entries}
        self.mirrors = dict(mirrors)
        self.unread = False
        self._paths: dict = {}
        self._history: dict = {}
        self._refs: dict = {}

    def verified(self, repo: str, name: str, digest: str, refs: list) -> bool:
        mirror = self.mirrors.get(repo)
        if mirror is None:
            self.unread = True
            return False
        try:
            if (repo, name) not in self._paths:
                try:
                    self._paths[(repo, name)] = skill_digest.skill_relpath(
                        mirror, self.entries[repo]["layout"], name)
                except ValueError:
                    self._paths[(repo, name)] = None
            relpath = self._paths[(repo, name)]
            if relpath is None:
                return False
            if (repo, relpath) not in self._history:
                self._history[(repo, relpath)] = skill_digest.content_digests(mirror, relpath)
        except OSError:
            self.unread = True
            self._paths[(repo, name)] = None
            return False
        if digest not in self._history[(repo, relpath)]:
            return False
        # The issue's plugin-cache check, where the store has a 40-hex ref:
        # the installed commit must be in the mirror itself, on a branch.
        for ref in refs:
            if (repo, ref) not in self._refs:
                self._refs[(repo, ref)] = skill_digest.commit_on_branch(mirror, ref)
            if not self._refs[(repo, ref)]:
                return False
        return True


def digest_rows(plan: dict, entries: list[dict], mirrors: dict) -> tuple[list, bool]:
    """(the `skill-digest` rows of `plan`, local and, when the plan has a
    cloud part, cloud; whether a mirror was not read). A use's public digest
    is, in order: `unknown:<reason>` with no digest;
    `unknown:unlisted-registry` (repo null) for a registry that is not
    `private: false`, a fork among them; `unknown:unverified-commit` when the
    mirror does not show the content on a public branch; else the prefix."""
    check = MirrorCheck(entries, mirrors)
    public = {entry["repo"].lower(): entry["repo"] for entry in entries}
    groups: dict = {}
    parts = [(skill_usage.SURFACE_LOCAL, plan["uses"])]
    if "cloud" in plan:
        parts.append((skill_usage.SURFACE_CLOUD, plan["cloud"]["uses"]))
    for surface, uses in parts:
        for use in uses:
            repo = public.get((use["registry"] or "").lower())
            if use["digest"] is None:
                shown = f"unknown:{use['reason']}"
            elif repo is None:
                shown = "unknown:unlisted-registry"
            elif check.verified(repo, use["name"], use["digest"], use["refs"]):
                shown = use["digest"][:12]
            else:
                shown = "unknown:unverified-commit"
            group = groups.setdefault((surface, use["week"], use["name"], repo, shown),
                                      [0, set()])
            group[0] += 1
            group[1].add(use["session"])
    rows = [skill_usage.digest_row(week, name, repo, shown, n, len(sessions), surface)
            for (surface, week, name, repo, shown), (n, sessions) in groups.items()]
    # Cloud read uses ride the cloud part of the plan (a plan written before
    # them has none); each is one session, so the row counts sessions.
    reads: dict = {}
    for read in plan.get("cloud", {}).get("reads", []):
        reads[(read["week"], read["name"])] = reads.get((read["week"], read["name"]), 0) + 1
    rows += [skill_usage.read_row(week, name, n, skill_usage.SURFACE_CLOUD)
             for (week, name), n in reads.items()]
    return rows, check.unread


def add_digest_rows(doc: dict, plan: dict, rows: list, now: datetime) -> None:
    """Add `rows` (`digest_rows`') to `doc`, with one `skill-records` source
    per surface the plan covers: local always, cloud when it has a part."""
    local = [r for r in rows if r["surface"] == skill_usage.SURFACE_LOCAL]
    skill_usage.add_rows(doc, local, skill_usage.digest_source(
        parse_ts(plan["from"]), now, len(plan["uses"])))
    if "cloud" in plan:
        skill_usage.add_rows(
            doc, [r for r in rows if r["surface"] == skill_usage.SURFACE_CLOUD],
            skill_usage.digest_source(parse_ts(plan["cloud"]["from"]), now,
                                      len(plan["cloud"]["uses"]), skill_usage.SURFACE_CLOUD))


def apply_digest_plan(plan_path, weekly_path, mirrors: dict) -> bool:
    """Add the plan's `skill-digest` rows and their `skill-records` sources
    to the weekly file at `weekly_path`, in place; return whether a mirror
    was not read. The publisher's second step, after it cloned the mirrors
    the plan names."""
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    with open(weekly_path, encoding="utf-8") as f:
        doc = json.load(f)
    rows, unread = digest_rows(plan, public_registry_entries(), mirrors)
    add_digest_rows(doc, plan, rows, parse_ts(doc["generated_at"]))
    _write_json(Path(weekly_path), doc)
    return unread


def write_events(path: Path, events: list) -> None:
    """JSON lines, sorted by timestamp (then id). PRIVATE: see the docstring."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for event in sorted(events, key=lambda e: (e["ts"], e["id"])):
            f.write(json.dumps(event, sort_keys=True) + "\n")


def _write_json(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(document, f, indent=2, sort_keys=True)
        f.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projects", action="append", default=None,
                        help="Claude Code transcript root; repeat it, or separate "
                             "roots with the OS path separator, for several "
                             "(default ~/.claude/projects)")
    parser.add_argument("--weeks", type=int, default=DEFAULT_WEEKS)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--weekly-out", type=Path, default=None,
                        help="also write weekly skill invocations here "
                             "(published as usage/weekly-local.json)")
    parser.add_argument("--events-out", type=Path, default=None,
                        help="also write one private JSON line per skill "
                             "invocation here (never published publicly)")
    parser.add_argument("--hook-logs", default=None,
                        help="agent-checks run logs, separated by the OS path "
                             "separator; missing files are skipped (default: "
                             "agent-checks' own default path)")
    parser.add_argument("--automated-publishers", type=Path, default=None,
                        help="a file of owner/repo lines whose git-hook runs are "
                             "left out of the hook rows (jobs that push on a "
                             "timer); a missing file leaves nothing out")
    parser.add_argument("--guidance-records", action="append", default=None,
                        help="a guidance-load hook's local sessions.jsonl; repeat it, "
                             "or separate paths with the OS path separator, for "
                             "several (WSL and Windows); a missing file is skipped "
                             "(default: the hook's own default path)")
    parser.add_argument("--guidance-version", default=None,
                        help="the current base.md version (8 hex); default is the "
                             "newest cloud session's")
    parser.add_argument("--cloud-guidance", type=Path, default=None,
                        help="checkout of the private persistent/usage-events "
                             "branch; its events/*/cloud-guidance.jsonl are read "
                             "(never written) into cloud guidance rows")
    parser.add_argument("--event-store", type=Path, default=None,
                        help="checkout of the private persistent/usage-events "
                             "branch (an empty directory when it does not exist); "
                             "its machine files are read (never written) into "
                             "the skill-digest rows (#562); needs --weekly-out")
    parser.add_argument("--registry-mirror", action="append", default=[],
                        metavar="OWNER/REPO=PATH",
                        help="a bare clone of a private: false registry, for "
                             "verifying loaded-copy digests; repeatable")
    parser.add_argument("--digest-plan-out", type=Path, default=None,
                        help="with --event-store: write the PRIVATE plan here "
                             "and leave the skill-digest rows out, for the "
                             "publisher to add after cloning the mirrors it names")
    parser.add_argument("--skill-allowlist-root", type=Path, default=REPO_ROOT,
                        help="repo whose evals/ fixtures and non-coverage.yml "
                             "name the publishable skills (default: this "
                             "script's repo)")
    parser.add_argument("--coverage-census", type=Path, default=None,
                        help="the published coverage census (coverage/latest.json "
                             "on persistent/eval-results): its public registries' "
                             "skills are publishable names too")
    parser.add_argument("--now", default=None,
                        help="ISO-8601 instant to treat as now (tests and "
                             "scripts/publish_usage_census.sh's test seam); "
                             "default: the wall clock")
    args = parser.parse_args()

    try:
        _require_model_id_re()
    except ImportError:
        # PyYAML (via roster.py) is not installed on this machine. Printed
        # here, not raised: the durable machine that runs this script
        # (evals/usage/CENSUS.md) installs nothing by default,
        # and a bare ImportError traceback used to kill the import of this
        # module before argparse ever ran — even `--help` failed.
        print(PYYAML_MISSING_MESSAGE, file=sys.stderr)
        return 2

    roots = ([DEFAULT_PROJECTS] if args.projects is None else
             [Path(part) for value in args.projects
              for part in value.split(os.pathsep) if part])
    if not any(root.is_dir() for root in roots):
        # Say so and stop, rather than publishing a clean census of nothing —
        # never a clean census of nothing on a surface that cannot do the
        # job. The message names no path: this line reaches a scheduled
        # task's status report.
        print("no Claude Code transcript directory on this surface; "
              "nothing published", file=sys.stderr)
        return 2

    now = parse_ts(args.now) if args.now else datetime.now(timezone.utc)
    if now is None:
        print("--now is not an ISO-8601 instant", file=sys.stderr)
        return 2
    if args.event_store is not None and args.weekly_out is None:
        print("--event-store needs --weekly-out", file=sys.stderr)
        return 2
    allowlist = None
    repos = private = frozenset()
    entries: list = []
    if args.weekly_out is not None or args.events_out is not None:
        import eval_coverage
        try:
            allowlist = skill_allowlist(args.skill_allowlist_root, args.coverage_census)
            repos = public_repos()
            private = private_plugins()
            entries = public_registry_entries()
        except (eval_coverage.CensusRefusal, ValueError, OSError):
            # No detail: a refusal message can carry a path, and this line
            # reaches a scheduled task's status report. Nothing is written.
            print("skill allowlist could not be read from the evals "
                  "directory; nothing published", file=sys.stderr)
            return 2
    public = {entry["repo"].lower(): entry["repo"] for entry in entries}
    mirrors = {}
    for value in args.registry_mirror:
        repo, sep, path = value.partition("=")
        if not sep or not path or repo.lower() not in public:
            # No value echoed: this line reaches the publisher's output.
            print("a --registry-mirror does not name a public registry", file=sys.stderr)
            return 2
        mirrors[public[repo.lower()]] = path
    # The digest rows need this run's records even when none is written out.
    events = [] if args.events_out is not None or args.event_store is not None else None
    counts, tally = census_all(roots, now, args.weeks, allowlist, events, private)
    publishers = None
    if args.automated_publishers is not None:
        try:
            publishers = automated_publishers(args.automated_publishers)
        except ValueError as refusal:
            print(f"{refusal}; nothing published", file=sys.stderr)
            return 2
    hooks = None
    if allowlist is not None:
        paths = ([default_hook_log()] if args.hook_logs is None
                 else [p for p in args.hook_logs.split(os.pathsep) if p])
        hooks = hook_tally(paths, now, args.weeks, repos, events, machine_name(),
                           publishers)
    document = _document(counts, now, args.weeks)
    _write_json(args.out, document)

    # Non-identifying status line only: counts, and the OUTPUT path the caller
    # already knows — never a model id, never anything from under --projects.
    total = sum(sum(by_week.values()) for by_week in document["counts"].values())
    status = (f"census: {len(document['counts'])} models, {total} assistant turns, "
              f"{args.weeks} weeks -> {args.out}")
    if args.weekly_out is not None:
        cloud = (cloud_guidance_tally(args.cloud_guidance, now, args.weeks)
                 if args.cloud_guidance is not None and args.cloud_guidance.is_dir()
                 else None)
        known = (None if hooks is None else
                 frozenset(name for (_, name, _, _) in hooks["rows"]) - {HOOK_ALL})
        cloud_hooks = (cloud_hook_tally(args.cloud_guidance, now, args.weeks, repos,
                                        known if known is not None else frozenset(),
                                        publishers)
                       if args.cloud_guidance is not None and args.cloud_guidance.is_dir()
                       else None)
        if args.guidance_version is not None and not VERSION_RE.fullmatch(args.guidance_version):
            print("--guidance-version is not 8 lowercase hex characters", file=sys.stderr)
            return 2
        version_records = local_version_records(
            [default_guidance_records()] if args.guidance_records is None else
            [part for value in args.guidance_records for part in value.split(os.pathsep)
             if part], now, args.weeks)
        if cloud is not None:
            version_records += cloud.get("versions", [])
        versions = version_report(version_records, now, args.guidance_version)
        digests = None
        if args.event_store is not None:
            stored, start = store_digests(args.event_store), window_from(now, args.weeks)
            local_ids = {e["id"] for e in events if isinstance(e.get("id"), str)}
            local_ids |= tally.get("read_ids", set())
            cloud_plan = cloud_digest_plan(
                cloud_skill_records(args.event_store),
                local_ids | machine_skill_ids(args.event_store), stored, start, now,
                allowlist, private)
            plan = skill_digest_plan(tally.get("counted", []), stored, start, public,
                                     cloud_plan)
            if args.digest_plan_out is not None:
                # PRIVATE: session ids and full digests. Owner-only, in the
                # publisher's temp directory, never published.
                args.digest_plan_out.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(args.digest_plan_out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(plan, f, sort_keys=True)
            else:
                digests = (plan, digest_rows(plan, entries, mirrors)[0])
        _write_json(args.weekly_out,
                    build_weekly_document(tally, now, args.weeks, hooks, cloud, digests,
                                          allowlist, cloud_hooks, versions))
        calls = sum(sum(by_week.values()) for by_week in tally["invocations"].values())
        reads = sum(sum(by_week.values()) for by_week in tally.get("reads", {}).values())
        status += f"; {calls} skill invocations, {reads} skill reads -> {args.weekly_out}"
    if args.events_out is not None:
        write_events(args.events_out, events)
        status += f"; {len(events)} private events -> {args.events_out}"
    print(status)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
