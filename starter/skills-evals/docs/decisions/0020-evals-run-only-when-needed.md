# ADR 0020: Evals run only when needed

- **Status:** accepted (2026-12-29)
- **Deciders:** the owner, 2026-12-29: "Yes, test only when needed", with the
  additions listed below ("Yes to all"), and, the same day, "Run within the
  weekly limit".

## Context

From October to December 2026 the loop measured every skill and guidance
section on every roster model, re-checked the verdicts on a timer, and used
what was left of its share of the weekly allowance to rewrite texts and tune
triggers. A review on 2026-12-23 to 2026-12-29 set the results beside the
cost. No guidance section ever left because of an eval; each cut followed
something the owner ran into. No tuned trigger was accepted, and none of the last
33 rewrites. A model release wiped the evidence, and rebuilding it took most
of a week's share. The parts that had earned their place were the hard checks
and the lessons from real failures, and neither needs an eval.

## Decision

An eval runs when its answer would change something someone is about to do.

[`evals/on-demand.yml`](../../evals/on-demand.yml) is the one switch and the
one home of the limits; no other file restates them.

1. **Asked for.** A skill or guidance section about to be cut or rewritten
   gets a row in [`evals/requests.yml`](../../evals/requests.yml). The planner
   runs its evals, and no other subject's. A request lapses.
2. **A new Opus or Sonnet** gets one batch on that model alone: one run that
   shows evals work and are priced, then in one account week the high-stakes
   items ([`evals/stakes.yml`](../../evals/stakes.yml)), then the most used
   skills until the money runs out. Only something that stopped helping gets a
   full eval. Some weeks later an issue asks for a comparison of how well each
   model follows the guidance, from real sessions.
3. **Two weekly limits**, one for every week and one for a new model's single
   week. Both are inside the loop's own cap, which stays where it was. The
   spend guard refuses a fire past them, under every exception it has. A week
   runs from the account's scheduled reset, so a pressed reset gives no second
   allowance.
4. **Standing approval.** Evals inside those limits run without asking the owner
   first. Any other metered job above 1 point still needs his yes.
5. **Removals and shortening on an eval verdict** act only for a requested
   subject. The thresholds are unchanged. The removal of unused skills does not
   need a request.
6. **The monthly API credit has first call** on a requested section, for the
   days the policy sets, and on a new model's high-stakes sections.
7. **Each run records whether the skill was opened**, so a verdict can tell a
   skill that did not help from one that was never read.

Off while the mode is `on-demand`: the two-week batch, the routine re-checks,
every automatic improvement run, the eval scope pass (it still unschedules the
fixtures of deleted skills) and its weekly review, requests for harder tasks
nobody asked for, the catch-up forecast and the diagnose issues. Explorer
freshness checks and trace reviews run less often.

Unchanged: the hard checks, lessons and the skills drafted from them,
unused-skill removal, the memory jobs, triage, audits, the fleet worker, and
every past result and verdict.

## Alternatives

- **Weekly evals of the guidance alone.** About five times the cost over a
  year for a text about the same size, by a simulation of the two.
- **Pausing the scheduled tasks.** An agent cannot switch a fresh-session task
  back on, so the scope review's own instructions stop it instead.
- **Deleting the code.** Each part reads the switch, so `mode: continuous`
  brings it back. This repository starts without three parts that only the
  continuous mode used: the catch-up forecast (ADR 0018), the diagnose issues
  and the weekly eval scope review.

## Consequences

- Most verdicts will age, and a new model's column will be mostly empty. The
  pages say that no eval is planned and do not show a queue.
- A subject that quietly stops helping is found by a lesson, the rule counter
  or a new model's batch, not by a re-check.
- A new job that starts evals, or files work because evidence is old, must read
  the switch (`scripts/on_demand.py`).
- The planner and the guard date a new model by the first commit of
  `evals/roster.yml` that names it, so they need a full checkout. Without one
  the planner stops and the guard keeps the lower limit.
