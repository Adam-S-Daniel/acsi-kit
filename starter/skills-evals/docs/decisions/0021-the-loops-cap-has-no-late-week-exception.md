# ADR 0021: The loop's weekly cap has no late-week exception

- **Status:** accepted (2026-12-31)
- **Deciders:** the owner, 2026-12-31: "Yes" to removing the rule that let evals
  pass the cap when a week had allowance to spare.

## Context

The loop has a weekly cap (`weekly_cap` in
[`evals/budget.yml`](../../evals/budget.yml)). On 2026-10-25 the owner asked for more
room when the account nears the end of its week behind its pace, because
allowance left at the reset is lost.
[#400](https://github.com/Adam-S-Daniel/skills-evals/pull/400) built that as
"pace room": late in such a week a fire could pass the cap, by as much as the
account was behind its pace line. On 2026-11-11 it was narrowed to weeks that
really were behind pace.

In the week of 2026-12-07 the loop used about 37% of the weekly limit against a
25% cap. The guard's log on 2026-12-13 shows why: the cap was spent, and "pace
allows 30.1 points". The rule worked as built, so the cap was not a cap in the
weeks when it had room to matter. Nothing said so until the owner asked on
2026-12-31.

## Decision

[`scripts/allowance_guard.py`](../../scripts/allowance_guard.py) gives no room
for being behind pace, in any mode. The room left is the cap less what is
committed.

The pace line still works the other way: the pace hold refuses fires while the
account is ahead of it.

## Consequences

- Allowance the loop has not used by the reset stays unused by the loop.
- Only the owner lifts the cap, through the dated window in `evals/budget.yml`
  (`evals_past_weekly_cap`), which ends by itself.
- The `loop-share-within-its-cap` check in
  [`evals/cross-checks.yml`](../../evals/cross-checks.yml) reports a week past
  the cap with no such window open.
- Dashboard rows stored before this carry `pace_room_points`. Readers ignore it.
