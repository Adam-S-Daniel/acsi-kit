# The eval runner's cloud environment runs without the full fleet guidance

The eval runner routine (`trig_EXAMPLE`, prompt:
[`eval-runner-prompt.md`](eval-runner-prompt.md)) runs in the claude.ai cloud
environment **"skills-evals eval routine (slim)"**. That environment sets
`FLEET_GUIDANCE_SKIP`, so its sessions load the repo stub only, never the
owner's full guidance (`_agent-guidance` `agents-md/base.md`). This is on
purpose. Keep it.

## Why

- **The orchestrator does not use the guidance.** The routine follows
  [`eval-runner-instructions.md`](eval-runner-instructions.md) and starts
  arms through `harness/run_eval.py`. Every guidance arm gets its payload from
  the harness, at the pinned revision, in a fresh config dir
  (`harness/guidance.py`). Nothing the orchestrator itself loads reaches an
  arm.
- **It costs on every fire.** The runner fires up to about a hundred times a
  day. `base.md` is about 26 KB, loaded into every one of those sessions for
  nothing. Dropping it was one of the cuts in the 2026-11-04 decision to
  slim this routine (remove connectors, skip the guidance, attach fewer
  repos).
- **No contamination risk is added or removed by it.** The harness isolates
  each arm's `HOME` and `CLAUDE_CONFIG_DIR` and proves delivery with a token
  probe, so this choice is about cost, not about eval validity.

The acsi-kit re-sync fixer routine uses the same slim setup on purpose (the owner's
2026-11-12 config; acsi-kit `export/FIX-ROUTINE-SETUP.md`).

## How the record and the census count it

Since `_agent-guidance#819`, the guidance-load Stop hook adds
`opted_out: true` to the record of a session whose environment sets
`FLEET_GUIDANCE_SKIP`. The census counts such a stub-only session as
`opted-out`, not `stub-only`, so it is not read as a delivery gap
([`evals/usage/CENSUS.md`](../../evals/usage/CENSUS.md)).
`scripts/ingest_usage_sink.py health` leaves those sessions out when it checks
each surface's stub-only share week on week, and raises a jump of the rest.

Records written before the hook carried the field cannot say so. From
2026-11-16 to the hook's deployment, nearly every `remote_trigger` stub-only
record is this routine or the fixer (the record's `repos` count is 8, later 4,
for the runner and 1 for the fixer).

## If you change the environment

Removing `FLEET_GUIDANCE_SKIP` from this environment makes every fire load
the full guidance. Do that only if the routine starts doing work the guidance
is for (writing code or PRs by its own judgment), and say why here.
