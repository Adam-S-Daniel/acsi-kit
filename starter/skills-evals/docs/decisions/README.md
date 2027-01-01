# Architecture Decision Records

Lightweight [Nygard-style](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)
records of the non-obvious, load-bearing decisions this repo has made — one file
per decision, numbered in the order they were taken, never rewritten once
accepted (a decision that stops holding is superseded by a later record rather
than edited into agreement with the present). Each states the context that
forced the choice, the choice itself, and the consequences the repo now lives
with, so the next session can tell a deliberate constraint from an accident.
The explorer's Evolution tab lists every record by itself; one that changes how
the loop works also adds its line to
`explorer/evolution.yml`, if you write one (it is not shipped).

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-roster-trusted-on-main.md) | The roster the harness runs on is committed on `main`; a computed roster is a proposal | accepted (2026-09-13); amended by 0003 and 0004 |
| [0002](0002-runs-bill-the-api-org-not-the-subscription.md) | Real runs bill the API organisation; subscription credentials are not adopted (shares number 0002 with the next row; distinct decisions) | accepted (2026-09-23); decision 1 superseded for routine runs only by 0010 |
| [0002](0002-roster-follows-vendor-defaults.md) | The roster seats each tier's vendor-default model at once and retires the version it superseded after a buffer (shares number 0002 with the previous row; distinct decisions) | accepted (2026-09-27; decision 1 revised 2026-09-28) |
| [0003](0003-roster-merges-automatically.md) | The roster proposal merges automatically, behind `roster_mode` | accepted (2026-09-28; round 6, the roster App, 2026-09-29); amended by 0004; extended 2026-10-26 to fixture scaffold and promotion PRs |
| [0004](0004-eval-runs-on-the-roster-its-run-merged.md) | The scheduled eval runs on the roster its own run just merged | accepted (2026-09-30) |
| [0005](0005-improvement-loop-reuses-skill-creator.md) | The improvement loop reuses skill-creator's description loop and measures with this harness | accepted (2026-10-06); amended 2026-10-06: run path moves to the ADR 0010 routine, acceptance basis becomes real-work fixtures plus tokens/cost; amended 2026-10-07: tokens are the total across every model; amended 2026-10-26: accepted improvements auto-merge behind `improve_merge_mode`; amended 2026-10-27: a guidance-improve routine mode lands guidance sections in _agent-guidance the same way |
| [0006](0006-run-objective-commands-with-isolated-process-state.md) | Run objective commands with isolated process state | accepted (2026-10-04); amended 2026-10-07: isolate workspace Git |
| [0007](0007-parse-config-and-staged-shell-guards.md) | Parse configuration values and staged shell guards before scoring | accepted (2026-10-04); amended 2026-10-05 |
| [0008](0008-run-ready-fixtures-on-the-weekly-schedule.md) | Run ready fixtures on the weekly schedule | proposed (2026-10-04); in effect (status note in the file) |
| [0009](0009-fixture-followup-turns.md) | A fixture may send scripted follow-up turns, identically in both arms | proposed (2026-10-05); in effect (status note in the file) |
| [0010](0010-run-ai-eval-steps-in-a-routine-fired-by-actions.md) | Run the AI steps of skill and guidance evals in a routine fired by Actions, and measure agent effectiveness on real work | accepted (2026-10-06); supersedes 0002 (billing) decision 1 for routine runs only |
| [0011](0011-sandbox-agent-arm-network.md) | Agent arms run behind Claude Code's network sandbox, delivered by `--settings` | accepted (2026-10-07); reads, and hooks/Chrome/managed-policy addenda 2026-10-07 |
| [0012](0012-ab-runs-in-the-deployed-context-minus-the-subject.md) | An A/B runs both arms in the context the subject deploys into, and removes only the subject | accepted (2026-10-07); in-place pairs built; bare baseline addendum 2026-10-27; addendum 2026-11-02: skill keep-or-remove runs test main's copy |
| [0013](0013-judge-policy.md) | Judge a pair only when the objective checks do not decide it, with a judge one tier above the arm | accepted (2026-10-10); supersedes the single-judge reading of the roster in 0001 and 0002 |
| [0014](0014-removal-pull-requests-merge-without-review.md) | A skill removal pull request merges automatically, with no human review; behind `retirement_mode: auto`, committed as `auto` (it was `proposal` from 2026-11-03 until the loop withdrawal was hardened, #740) | accepted (2026-10-26); addenda 2026-10-26: acsi-agentskills ADR 0021, and auto mode wired (App token, runtime and no-token fallback to an issue, one loop PR at a time, major bump); 2026-11-02: one removal rule; 2026-11-03: text-only removals, and the betting bound (automatic removal needs two headroom cells, all no-benefit) |
| [0015](0015-mine-real-sessions-only-on-the-owners-own-computer.md) | Real sessions are mined only on the owner's own computer, into redacted records and proposal files in the private registry | accepted (2026-10-26); built, not yet scheduled |
| [0016](0016-the-arm-sandboxs-network-namespace-marks-where-fleet-hooks-run.md) | The arm sandbox's own network namespace marks where the fleet hooks run; probed live on WSL and in the cloud container, and no Actions runner hosts a hooked arm | accepted (2026-11-03) |
| [0017](0017-guidance-loop-merges-wait-for-the-weekly-window.md) | The guidance loops merge only in _agent-guidance's weekly window: improvements are queued then armed, removals wait | accepted (2026-11-07) |
| [0018](0018-fade-the-forecast-basis-windows-old-edge.md) | Fade the catch-up forecast's basis window at its old edge | accepted (2026-12-05) |
| [0019](0019-allowance-weights-are-dated-data-and-every-stored-figure-names-its-table.md) | Allowance weights are dated data, and every stored points figure names its table (W1 to W7 of #1274; W0 built) | accepted (2026-12-09) |
| [0020](0020-evals-run-only-when-needed.md) | Evals run only when needed: for a subject about to be cut or rewritten, or in one capped batch after a new Opus or Sonnet, inside weekly limits | accepted (2026-12-29) |
| [0021](0021-the-loops-cap-has-no-late-week-exception.md) | The loop's weekly cap has no late-week exception: allowance left unused is not released to evals | accepted (2026-12-31) |
| [0022](0022-the-private-dashboard-keeps-only-what-the-explorer-does-not-show.md) | The private dashboard keeps only what the public explorer does not show, and links to it for results | accepted (2027-01-01) |
