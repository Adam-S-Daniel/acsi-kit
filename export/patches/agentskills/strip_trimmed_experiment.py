"""Re-pin round 32: the source owner's trimmed-guidance experiment is not shipped.

The source's fleet-guidance delivery carries a temporary experiment on the
owner's own sessions (ADR 0023, "Update 2026-12"): while a schedule file on
_agent-guidance main (`experiments/trimmed-guidance/schedule.json`) names a
window, each session installs either base.md or a trimmed file by that
schedule. The schedule fixes the owner's time zone (`America/New_York`) and
draws arms by it. The kit leaves the experiment's folder out of the export, an
adopter's _agent-guidance has no such schedule, and the kit never ships the
owner's zone as a setting (export/tests/test_time_zone_shipped.py), so the
code that reads the schedule is removed whole, with the tests that drive it:

- the plugin hook `on-session-start.sh` installs the fetched base.md (or its
  bundled copy), with no arm choice, arm log or time zone;
- `scripts/cloud-env-setup.sh` drops the per-session arm hook it writes (and
  its `settings.json` entry and the saved copy kept beside it);
- the tests of both go with them (`test_fleet_guidance_hook.py`,
  `test_generate_skills_lock.py`).

Each removal is by exact text and must match once, so a source change that
moves one fails the export instead of leaving a half-stripped script.
Runs on the substituted tree, so the source repo is `example-adopter/...`.
"""

from __future__ import annotations

import re
from pathlib import Path


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def _sub(text: str, old: str, new: str, where: str) -> str:
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"strip_trimmed_experiment: expected 1 occurrence in {where}, found {n}: {old[:70]!r}")
    return text.replace(old, new)


def _cut(text: str, start: str, end: str, where: str, new: str = "") -> str:
    """Replace the text from `start` up to (not including) `end` with `new`."""
    if text.count(start) != 1 or text.count(end) != 1:
        raise SystemExit(f"strip_trimmed_experiment: {where}: start {start[:50]!r} or end {end[:50]!r} not found once")
    i, j = text.index(start), text.index(end)
    if j < i:
        raise SystemExit(f"strip_trimmed_experiment: {where}: end before start ({start[:50]!r})")
    return text[:i] + new + text[j:]


# ── the plugin hook ──────────────────────────────────────────────────────────

HOOK = "plugins/acsi-anything-anywhere/hooks/fleet-guidance/on-session-start.sh"


def _hook(root: Path) -> None:
    text = _read(root, HOOK)
    text = _sub(text,
                "# entry allows 30 s in all, and the downloads can take up to 10 s of that\n"
                "# (base.md 5 s, the experiment's schedule 2 s and trimmed file 3 s), so a value\n"
                "# above 20 can outlast the hook and leave no verdict.",
                "# entry allows 30 s in all, and the download can take up to 5 s of that, so a value\n"
                "# above 25 can outlast the hook and leave no verdict.",
                HOOK)
    text = _cut(text, "# EXPERIMENT SWITCH (temporary", "# RESUME AND FORK (--keep-installed)", HOOK)
    text = _sub(text,
                "Rewriting it there swapped in that day's version or experiment arm, and Claude\n",
                "Rewriting it there swapped in that day's version, and Claude\n", HOOK)
    text = _sub(text,
                '# In a cloud session the arm hook is the single experiment writer (see the header).\n'
                'remote_full=0\n'
                'if [ "${CLAUDE_CODE_REMOTE:-}" = true ]; then\n'
                '  [ -f "$HOME/.claude/fleet-guidance-arm/on-session-start.sh" ] && exit 0\n'
                '  remote_full=1\n'
                'fi\n\n',
                "", HOOK)
    # The day, the arm log and the trimmed-block bookkeeping.
    text = _cut(text, "# Today in America/New_York, only when the zone really is Eastern",
                "# Install the bundled copy, say so, and stop.", HOOK)
    text = _cut(text, "# Install the bundled copy, say so, and stop.", "case \"$(printf '%s' \"${FLEET_GUIDANCE_FETCH:-}\"", HOOK,
                '# Install the bundled copy, say so, and stop.\n'
                'fall_back() {\n'
                '  env -u FLEET_GUIDANCE_PAYLOAD -u FLEET_GUIDANCE_PAYLOAD_STAMP FLEET_GUIDANCE_OWNER=1 \\\n'
                '    "$BASH" "$HERE/fleet-memory.sh"\n'
                '  printf "fleet-guidance-source: the acsi-anything-anywhere plugin\'s bundled copy (%s), '
                'which can be older than _agent-guidance main\\n" "$1"\n'
                '  exit 0\n'
                '}\n\n')
    # The experiment switch runs to the end of the file; cut it only when it
    # appears once and ends with the arm log and the payload install, so an
    # upstream change to the tail stops the export instead of losing code.
    switch = "# ---- Experiment switch (temporary; see the header)."
    tail_end = ('log_row "$arm" "$reason" "$payload" "$sha"\n\n'
                'env -u FLEET_GUIDANCE_PAYLOAD_STAMP FLEET_GUIDANCE_OWNER=1 \\\n'
                '  FLEET_GUIDANCE_PAYLOAD="$payload" \\\n'
                '  FLEET_GUIDANCE_PAYLOAD_STAMP="$epoch" "$BASH" "$HERE/fleet-memory.sh"\n'
                'exit 0\n')
    if text.count(switch) != 1 or not text.endswith(tail_end):
        raise SystemExit(f"strip_trimmed_experiment: {HOOK}: the experiment switch is not once, or the file's tail changed")
    i = text.index(switch)
    text = (text[:i]
            + 'env -u FLEET_GUIDANCE_PAYLOAD_STAMP FLEET_GUIDANCE_OWNER=1 \\\n'
              '  FLEET_GUIDANCE_PAYLOAD="$tmp/base.md" \\\n'
              '  FLEET_GUIDANCE_PAYLOAD_STAMP="$epoch" "$BASH" "$HERE/fleet-memory.sh"\n'
              'exit 0\n')
    for word in ("America/New_York", "trimmed", "experiment", "FLEET_GUIDANCE_ARM", "FLEET_GUIDANCE_TODAY",
                 "arm-log", "remote_full", "log_row"):
        if word in text:
            raise SystemExit(f"strip_trimmed_experiment: {HOOK} still mentions {word!r}")
    (root / HOOK).write_text(text, encoding="utf-8")


# ── the cloud environment setup script ───────────────────────────────────────

SETUP = "scripts/cloud-env-setup.sh"


def _setup(root: Path) -> None:
    text = _read(root, SETUP)
    text = _sub(text,
                '      },\n'
                '      {\n'
                '        "matcher": "startup",\n'
                '        "hooks": [\n'
                '          {\n'
                '            "type": "command",\n'
                '            "command": "bash -c \'f=/root/.claude/fleet-guidance-arm/on-session-start.sh; '
                '[ -f \\"$f\\" ] && exec bash \\"$f\\"; exit 0\'",\n'
                '            "timeout": 45\n'
                '          }\n'
                '        ]\n'
                '      }\n'
                '    ],\n',
                '      }\n    ],\n', SETUP)
    text = _cut(text, "  # Kept beside the per-session arm hook (below)",
                "  # HOME is the home the session runs as", SETUP)
    text = _cut(text, "# ---- BEGIN arm switch hook", "# ---- BEGIN setup record ----", SETUP)
    for word in ("America/New_York", "trimmed", "arm hook", "arm switch", "fleet-guidance-arm", "FLEET_GUIDANCE_ARM"):
        if word in text:
            raise SystemExit(f"strip_trimmed_experiment: {SETUP} still mentions {word!r}")
    (root / SETUP).write_text(text, encoding="utf-8")


# ── the tests ────────────────────────────────────────────────────────────────

HOOK_TEST = "scripts/test_fleet_guidance_hook.py"


def _hook_test(root: Path) -> None:
    text = _read(root, HOOK_TEST)
    text = _sub(text,
                'SCHEDULE_PATH = "experiments/trimmed-guidance/schedule.json"\n'
                'TRIMMED_PATH = "experiments/trimmed-guidance/base-trimmed.md"\n', "", HOOK_TEST)
    text = _cut(text, "  # The experiment files: absent (HTTP 404, curl exit 22) unless a case serves them.\n",
                "  https://raw.githubusercontent.com/*) body=", HOOK_TEST)
    text = _sub(text,
                "        self.schedule_body = None\n        self.trimmed_body = None\n", "", HOOK_TEST)
    text = _sub(text,
                '            **({"FAKE_SCHEDULE_BODY": str(self.schedule_body)} if self.schedule_body else {}),\n'
                '            **({"FAKE_TRIMMED_BODY": str(self.trimmed_body)} if self.trimmed_body else {}),\n',
                "", HOOK_TEST)
    text = _cut(text, "    def serve_schedule(self, text, **kwargs):", "    def preinstall(self, canary: str, stamp: int):",
                HOOK_TEST)
    text = _cut(text, "def schedule(**override) -> dict:", "@pytest.fixture\ndef world(tmp_path):", HOOK_TEST)
    # The experiment's tests, but not the helper the remaining tests use.
    text = _cut(text, "# =================================================================================\n"
                      "# The experiment switch (ADR 0023",
                "# =================================================================================\n"
                "# Resume and fork (--keep-installed)", HOOK_TEST,
                'def installed(world: World) -> str:\n'
                '    """Which payload the user memory holds: full or none."""\n'
                '    text = world.claude_md.read_text(encoding="utf-8") if world.claude_md.exists() else ""\n'
                '    return "full" if "FETCHED CANARY" in text else "none"\n\n\n')
    text = _sub(text,
                "def test_a_resume_keeps_an_installed_block_and_fetches_nothing(world):\n"
                "    experiment_world(world)  # a trimmed day: a rewrite would change the block\n"
                "    pre_existing_block(world)\n",
                "def test_a_resume_keeps_an_installed_block_and_fetches_nothing(world):\n"
                "    pre_existing_block(world)\n", HOOK_TEST)
    text = _sub(text,
                '    proc = world.run("--keep-installed", FLEET_GUIDANCE_TODAY="2031-03-01")\n'
                '    assert proc.stdout == "fleet-guidance: kept the installed block (resume or fork)\\n", proc\n'
                '    assert world.claude_md.read_bytes() == before\n'
                '    assert world.curl_calls() == [] and world.arm_lines() == []\n',
                '    proc = world.run("--keep-installed")\n'
                '    assert proc.stdout == "fleet-guidance: kept the installed block (resume or fork)\\n", proc\n'
                '    assert world.claude_md.read_bytes() == before\n'
                '    assert world.curl_calls() == []\n', HOOK_TEST)
    text = _sub(text,
                '    assert installed(world) == "full"\n    assert world.base_urls() == [world.raw_url]\n',
                '    assert installed(world) == "full"\n    assert world.urls() == [world.raw_url]\n', HOOK_TEST)
    # Without the arm bookkeeping the fall-back has one fleet-memory.sh command again.
    text = _sub(text,
                "    # Only the four fleet-memory.sh commands carry it; nothing exports it.\n",
                "    # Only the three fleet-memory.sh commands carry it; nothing exports it.\n", HOOK_TEST)
    text = _sub(text, 'assert code.count("FLEET_GUIDANCE_OWNER=1") == 4\n',
                'assert code.count("FLEET_GUIDANCE_OWNER=1") == 3\n', HOOK_TEST)
    # base_urls() was urls() less the experiment's two files; with them gone it is urls().
    text = re.sub(r"\.base_urls\(\)", ".urls()", text)
    text = _sub(text,
                "def test_on_resume_skip_payload_and_the_cloud_stand_aside_still_come_first(world, tmp_path):\n",
                "def test_on_resume_skip_and_payload_still_come_first(world, tmp_path):\n", HOOK_TEST)
    text = _sub(text,
                '    assert proc.stdout == ""\n'
                '    experiment_world(world)\n'
                '    arm_hook(world)\n'
                '    proc = world.run("--keep-installed", FLEET_GUIDANCE_TODAY="2031-03-01", **REMOTE)\n'
                '    assert proc.stdout == "" and world.curl_calls() == []\n',
                '    assert proc.stdout == ""\n', HOOK_TEST)
    for word in ("America/New_York", "trimmed", "TRIMMED", "schedule", "experiment", "arm_hook", "arm_log", "arm_lines", "REMOTE = {", "FLEET_GUIDANCE_ARM",
                 "FLEET_GUIDANCE_TODAY", "base_urls", "serve_schedule", "serve_trimmed"):
        for line in text.splitlines():
            if word in line:
                raise SystemExit(f"strip_trimmed_experiment: {HOOK_TEST} still has {word!r}: {line.strip()[:80]}")
    (root / HOOK_TEST).write_text(text, encoding="utf-8")


SETUP_TEST = "scripts/test_generate_skills_lock.py"


def _setup_test(root: Path) -> None:
    text = _read(root, SETUP_TEST)
    text = _sub(text,
                '    """The commands that run a child repo\'s own hook; the fleet-guidance arm\n'
                '    switch runs a script this setup writes in user scope instead."""\n'
                '    return [c for c in _documented_commands() if "fleet-guidance-arm" not in c]\n',
                '    """The commands that run a child repo\'s own hook."""\n'
                '    return list(_documented_commands())\n', SETUP_TEST)
    text = _sub(text,
                "    # The one other entry is the experiment's per-session arm switch.\n"
                "    assert len(list(_documented_commands())) == 3\n",
                "    assert len(list(_documented_commands())) == 2\n", SETUP_TEST)
    text = _cut(text, "# ---- the per-session arm switch hook (trimmed-guidance experiment, ADR 0023) ----",
                "def _documented_launcher() -> str:", SETUP_TEST)
    for word in ("America/New_York", "trimmed", "fleet-guidance-arm", "arm_world", "_EXP_"):
        if word in text:
            raise SystemExit(f"strip_trimmed_experiment: {SETUP_TEST} still mentions {word!r}")
    (root / SETUP_TEST).write_text(text, encoding="utf-8")


def apply(root: Path, ctx) -> None:
    _hook(root)
    _setup(root)
    _hook_test(root)
    _setup_test(root)
