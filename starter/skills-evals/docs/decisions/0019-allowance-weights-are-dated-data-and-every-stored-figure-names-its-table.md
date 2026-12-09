# ADR 0019: Allowance weights are dated data, and every stored figure names its table

- **Status:** accepted (2026-12-09). W0 (a stored figure names its table) is
  built with this record; W1 to W7 below are the plan's rules, built in the
  phases [#1274](https://github.com/Adam-S-Daniel/skills-evals/issues/1274)
  section 5 lists.
- **Deciders:** the owner, 2026-12-08 (the direction in #1274 section 1): all
  weights are dynamic by design; a past cost does not change when the
  current weights change; locking each past week to its own weights once is
  fine; nothing waits on the owner.

## Context

Every number that turns tokens or dollars into allowance points comes from
one of seven places (#1274 section 3): the token weights of the pinned table
(`evals/usage-weights.lock`), the dollars-per-point rate for a record with no
token counts (`evals/budget.yml` `legacy_usd_per_point`), list prices, the
rates `dashboard/build.py` pools over all complete weeks at each refresh, the
stand-alone usage dashboard's own display scale, the plan scale and the
Claude Duet credit ratio. The first is dated and never edited, but each
consumer holds one id for all time. So a second table would reprice every
past week, and nothing in a stored cost says which table priced it: a week
row of `spend/weekly.json` and an improve cost record carry points and no
name for the table behind them.

## Decision

Seven rules govern allowance weights. W0 is built now; the rest are the
design the later phases (W1 to W7 of #1274 section 2, built in its
phases W1 to W5) follow, recorded here so each phase can cite one place.

- **W1. Weights are dated data with one home.** Token weights, the
  dollars-per-point rate and list prices live in dated, never-edited files in
  the estimator package. A consumer's copy is generated from its pin or tied
  to it by a test.
- **W2. A stored cost keeps its quantities and names its table.** Token
  counts by model and type, or dollars where no token counts exist, plus the
  table id.
- **W3. A table prices what happens from its effective time on.** Adding a
  table never changes an earlier week.
- **W4. A closed week is locked once.** After the lock, no new table, no
  later rate, no code change and no late data changes its week row.
- **W5. Looking forward and comparing across weeks use one table.** The
  guard's reservation, the planner, the forecast, cost per verdict and the
  value score price stored token counts at the current table, as they do
  today.
- **W6. The guard charges the table.** The table is the measured price of the
  loop's kind of work. The live meter keeps the two roles it has in the guard
  today and gains none (#1274 section 4.1 gives the reasons a ratio of the
  whole account's meter rise to its logged estimate is not applied).
- **W7. No step waits on the owner.** Every rule has a mechanical trigger and
  a default for missing input.

### What W0 changes

Rule W2 begins with the name. Every stored points figure that has a place
for it now carries the id of the weight table it was priced with, read from
`evals/usage-weights.lock` and never written into code (the unchanged
`harness/allowance_points.py` is the one reader):

- **`spend/weekly.json`**: each week row gains `table`
  (`scripts/spend_weeks.py` `points_table`, written by
  `dashboard/build.py` `spend_file`). `explorer/schema.json` requires it in
  `$defs.spend_file` and in the public `$defs.spend_week`, and the ingest's
  `SPEND_WEEK_KEYS` and `check_spend` require it on the pushed file. `locked_at`
  is not added: it belongs to W4.
- **The explorer's spend data** (`scripts/explorer_public.py` `build_spend`):
  each published week carries `table`, the file's own, or the lock's for a row
  the file gave none and for a week the build adds.
- **Improve cost records**: `schema_version` 3 adds `table` to `points`
  (`scripts/improve_cost.py`), the id the estimate used. A record with no
  `points` has no figure and so no table.

No figure changes: the new key is the only difference in a week row, a
published spend week or a cost record, and tests state it.

### The transition, and why the gates require the key now

The file on the results branch today has no `table`. Three facts make a
strict gate safe:

1. The gate checks the file a refresh pushes, never the file already on the
   branch, and the refresh recomputes every week from its inputs on each run.
   So a refresh running this code writes `table` on every row, old ones
   included. No row can be "from before the change" in a new push.
2. The same pull request changes the writer and the gate, and the refresh
   works from `origin/main` at each run. The only push the gate can refuse is
   one from a refresh that started before the merge; the guard reads the
   file's `as_of` against a three-day limit (`LOOP_RESERVE_MAX_AGE`), and the
   next refresh, a day later, writes the key. One refused push never makes
   the guard refuse a fire.
3. Until that next refresh, readers meet a file with no `table`. The
   explorer's build gives each such row the lock's table, which is true: the
   one table `evals/usage-weights.lock` has pinned is the only one that has
   priced a stored cost (#1274 section 4.2: the earlier prior priced
   nothing). A reader that instead refused the row would hide a week.

For improve cost records, `check_record` (which the ingest and the guard
share) accepts versions 1 and 2 as before and requires `table` in the
`points` of version 3. A run that started before the merge and pushes a
schema 2 record after it is therefore still accepted, so the merge turns no
ingest red; new records are schema 3 because `summarize` writes it. No stored
record is dropped and no fire's charge changes.

## Consequences

- A second table (W1 to W3) can be added without a stored figure losing its
  meaning: each week row and cost record says which table priced it.
- The locked-week rule (W4) has the key it needs on every row; it adds
  `locked_at` and the write-once check at the gate without another change to
  the row's shape.
- A week row's `table` is the table of its figures when they were produced.
  While one table exists, that is also the table the explorer recomputes the
  eval columns with; when a second exists, W2 and W4 decide which a
  recomputed column is priced with.
- `table` is in the public explorer document. It is an id of a dated
  package file in the estimator, already named by `evals/usage-weights.lock`.
- Other stored points figures (`loop_jobs`, `eval_routine`, the `total`)
  are not named here: they are current figures read forward (W5), not
  closed weeks.

## Alternatives considered

- **Accept a row without `table` at the gate.** It would keep the one-refresh
  window safe at the cost of a check that can never be tightened without
  another change. A new push never lacks the key (fact 1), so leniency buys
  nothing but a hole.
- **Add the key to `weekly.json` only after the ingest accepts it.** Two
  merges for one change, with the same failure window in between.
- **Put the table at the top of the file, once.** It would be wrong the day
  two tables share a file: the lock (W4) and the as-charged pricing (#1274
  4.2) both work by week.

## References

- [#1274](https://github.com/Adam-S-Daniel/skills-evals/issues/1274), the
  plan (sections 2, 4.3 and 5, W0), and
  [#1265](https://github.com/Adam-S-Daniel/skills-evals/issues/1265), its
  companion.
- `evals/usage-weights.lock`, `harness/allowance_points.py`,
  `scripts/spend_weeks.py` `points_table`, `scripts/explorer_public.py`
  `build_spend`, `scripts/improve_cost.py` `check_record`,
  `scripts/ingest_routine_results.py` `check_spend` and `validate_cost`.
- Tests: `test/issues/test_issue_spend_ingest.py`,
  `test_issue_spend_weeks.py`, `test_issue_public_data_contract.py`,
  `test_issue_dashboard_build.py`, `test_issue_572_improve_cost.py`,
  `test_issue_routine_eval_ingest.py`.
