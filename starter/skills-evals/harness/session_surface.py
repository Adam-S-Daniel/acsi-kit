#!/usr/bin/env python3
"""Which surface a Claude Code session ran on, and which skill uses count.

The Desktop-vs-CLI "skill-use gap" was mostly a measurement artifact: Desktop
scheduled tasks (one turn, never a skill) inflated the denominator, and the
CLI's numerator was mostly orchestration skills. These shared rules fix both;
`scripts/model_usage_census.py` writes the `skill-surface` rows with them and
`skill_usage.surface_rates` is the one reader.

SURFACES (a fixed vocabulary, so the ids are safe to publish):

    desktop-code       Desktop app Code tab, typed by a person
    desktop-scheduled  Desktop scheduled task
    remote-control     project thread or Remote Control session, any host
    cli                interactive terminal
    claude-p           headless `claude -p` / sdk-cli not otherwise classified
    harness            cwd under /tmp, a Windows `\\Temp\\` or
                       `AppData\\Local\\Temp`, or macOS `/T/` or `/private/var/folders`
    cowork             Desktop Cowork (entrypoint `local-agent`, or a cowork root)
    other              anything else; never folded into another surface

`classify` precedence, first match wins: harness (temp cwd) > cowork >
desktop-scheduled (the first prompt opens with `<scheduled-task`, and the
entrypoint starts with `claude-desktop`) > remote-control (the first prompt
opens with `<wake `, `<relay from="coordinator"`, `<coordinator-relay` or
`<project_claude_message`, or a `projectsSession` flag) > desktop-code (entrypoint `claude-desktop*`) > cli (entrypoint `cli`)
> claude-p (entrypoint `sdk-cli`) > other.

A `bridge-session` entry is NOT a remote-control mark: Remote Control is on by
default, so most interactive CLI and Desktop Code-tab sessions carry one (in
the 2026-12-08 review, 118 of 139 WSL CLI sessions and 14 of 16 Desktop Code-tab
sessions did).

EXCLUDED BY DEFAULT from any rate: the surfaces in `EXCLUDED_BY_DEFAULT`, and
any session whose first prompt opens with `<scheduled-task` on ANY surface
(`excluded`). A scheduled session that classifies to a surface other than
those two is counted by the census under the row name `scheduled-other`
(`SCHEDULED_OTHER`), never in its surface's row.

ORCHESTRATION SKILLS (`ORCHESTRATION_SKILLS`) start, schedule or repeat other
sessions; calling one says nothing about whether a skill helped with the work.
A session "used a skill" for rate purposes only when `effective_skills` of its
Skill calls is non-empty. Names match by basename: a `plugin:` prefix and a
leading `/` are dropped. The report that motivated this also excluded
disarm-inherited-reach inside automated sprint-worker prompts, a judgment a
model made from reading the prompts; it is deliberately not reproduced here
(the trigger fix for that skill is separate).

Stdlib only, no network.
"""

from __future__ import annotations

import re

SURFACES = ("desktop-code", "desktop-scheduled", "remote-control", "cli",
            "claude-p", "harness", "cowork", "other")
EXCLUDED_BY_DEFAULT = ("desktop-scheduled", "harness")
#: Census row name for a scheduled-task session on a surface not excluded above.
SCHEDULED_OTHER = "scheduled-other"
#: Every name a `skill-surface` row may carry.
ROW_NAMES = SURFACES + (SCHEDULED_OTHER,)
#: Row names left out of a rate unless the caller asks for them.
EXCLUDED_ROW_NAMES = EXCLUDED_BY_DEFAULT + (SCHEDULED_OTHER,)
ORCHESTRATION_SKILLS = ("launch-top-level-claude-session", "schedule", "loop")

_SCHEDULED_RE = re.compile(r"\s*<scheduled-task\b")
_THREAD_RE = re.compile(r'\s*(?:<wake[ >]|<relay from="coordinator"|<coordinator-relay'
                        r"|<project_claude_message)")
# System temp roots only, anchored at the start of the path: /tmp and /var/tmp,
# macOS's per-user /var/folders/<x>/<y>/T, a Windows user's AppData\Local\Temp
# (native or under /mnt/<drive>), and C:\Windows\Temp. A project folder that
# merely has "temp" or "T" in its path is real work, not a harness run.
_TEMP_RE = re.compile(
    r"^/(?:var/)?tmp(?:/|$)"
    r"|^(?:/private)?/var/folders/[^/]+/[^/]+/T(?:/|$)"
    r"|^(?:[A-Za-z]:|/mnt/[A-Za-z])[\\/]Users[\\/][^\\/]+[\\/]AppData[\\/]Local[\\/]Temp(?:[\\/]|$)"
    r"|^[A-Za-z]:[\\/]Windows[\\/]Temp(?:[\\/]|$)",
    re.IGNORECASE)


def is_scheduled(first_prompt_text) -> bool:
    """True when the first prompt opens with a `<scheduled-task` tag."""
    return isinstance(first_prompt_text, str) and bool(_SCHEDULED_RE.match(first_prompt_text))


def classify(entrypoint, cwd, first_prompt_text, *, projects_session: bool = False,
             root=None) -> str:
    """The surface id of one session; see the module docstring for precedence.
    `root` is the transcript root's kind (`cowork` marks a Cowork session)."""
    entry = entrypoint if isinstance(entrypoint, str) else ""
    prompt = first_prompt_text if isinstance(first_prompt_text, str) else ""
    if isinstance(cwd, str) and _TEMP_RE.search(cwd):
        return "harness"
    if entry == "local-agent" or root == "cowork":
        return "cowork"
    if entry.startswith("claude-desktop") and is_scheduled(prompt):
        return "desktop-scheduled"
    if projects_session or _THREAD_RE.match(prompt):
        return "remote-control"
    if entry.startswith("claude-desktop"):
        return "desktop-code"
    if entry == "cli":
        return "cli"
    if entry == "sdk-cli":
        return "claude-p"
    return "other"


def excluded(surface: str, scheduled: bool) -> bool:
    """Whether a session is left out of rates by default."""
    return bool(scheduled) or surface in EXCLUDED_BY_DEFAULT


def _base(name) -> str:
    return name.strip().lstrip("/").rsplit(":", 1)[-1] if isinstance(name, str) else ""


def is_orchestration(name) -> bool:
    return _base(name) in ORCHESTRATION_SKILLS


def effective_skills(names) -> list[str]:
    """The names that are not orchestration skills, in order."""
    return [n for n in names if isinstance(n, str) and n.strip() and not is_orchestration(n)]
