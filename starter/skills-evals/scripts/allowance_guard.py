#!/usr/bin/env python3
"""Keep automated evals inside their share of the weekly allowance (#68).

The owner's standing decision (2026-10-10,
https://github.com/Adam-S-Daniel/skills-evals/issues/68#issuecomment-6097945979):
all automated evals stay within 30% of the Claude subscription's weekly
allowance. `evals/budget.yml` holds the numbers (read by harness/budget.py);
this script is the layer that runs BEFORE any spend:

  check  routine-eval-fire.yml runs it before the fire step, in every mode,
         and a refusal stops the fire. A fire may go only when
         spent + pending + one run's reservation <= weekly_cap, where a
         usable account reading can bound spent plus pending (2026-11-01,
         below). A refusal exits 3 and an unreadable spend exits 1 (#524:
         a refusal is the planned outcome for a surplus fire, so its run
         ends cancelled; an error stays red).
  fits   prints how many more fires fit now; scripts/plan_week.py spends
         `room` itself, at each fire's historical cost, so the weekly sweep
         plans only what fits.

What counts, since the account's last weekly reset (`window_start`, at most
seven days back; until 2026-10-26 it was a rolling seven days, which charged
one week's sanctioned push to the next):

  * spent: every ingested routine run on `persistent/eval-results`
    (`routine-results/<run id>/`, scripts/ingest_routine_results.py) whose
    run id's timestamp falls in the window, each invocation charged its own
    estimated points (no `per_run_overrun` since 2026-11-25): its trial summaries' token
    counts by type priced with the weight table evals/usage-weights.lock pins
    (harness/allowance_points.py; since 2026-11-20, replacing dollars at a
    flat rate, which charged eval runs about twice their real use). A role
    recorded without token counts is charged its dollars at
    `legacy_usd_per_point`. The weekly meter's delta is not used when the run
    can be priced: it is the whole ACCOUNT's movement while the run went, so
    it charges a run with every other thread's use, and overlapping runs are
    charged the same movement twice (2026-11-04: 116 points booked against
    about 23 real). When some role has neither tokens nor dollars, the
    charge is the old one: the measured
    `usage.meter_delta.windows.seven_day.delta` plus `per_run_overrun` (the
    meter is read as a call begins, so the last call is outside the delta),
    or `per_run_cap + per_run_overrun` when there is no measured delta (null,
    a window reset, a run of one agent call, an unreadable summary). Every
    summary of one run_eval invocation carries the same run-level block, so
    an invocation is counted once however many summaries it wrote.
    Two ways to price (skills-evals#1274, section 4.2): the window charges a
    run at the table in force when it fired (`run_table`, as charged), so a
    table added later never changes what an earlier run was charged; the mean
    fire cost below (`eval_fire_cost`, `improve_charge`) prices every run at the
    current table, the newest accepted one whose `effective` has passed. With
    one table in the index the two are the same.
    While the plan's limits count use at a share of the usual rate
    (`rate_periods` in evals/account-week.yml), every charge made from tokens
    takes that share: a run's at its fire time (`run_share`), an improve
    fire's likewise, the loop reserve's averaged over the week. The points
    then match the account's own meter, which already counts that way.
  * pending: successful runs of routine-eval-fire.yml in the window that
    have no ingested results yet. One younger than `PENDING_FULL_HOLD` (90
    minutes) is reserved at `per_run_cap + per_run_overrun`; an older one is
    charged `per_run_overrun` only for the rest of the week. A routine run
    finishes within minutes (healthy runs take 4-12, ingest a few more) and
    the routine stops each run_eval command 40 minutes after it starts, two
    of them in a pair fire, so a fire with no results 90 minutes later
    failed or never started (or is a
    scaffold or improve run, which never lands in routine-results/), and the
    in-run stops (`per_run_cap`,
    `stop_when_account_above` in harness/run_eval.py) still bound what it
    could have spent. An ingested run is matched to a fire by its run id's
    timestamp (the fire workflow stamps it at fire time), so a run from the
    last `PENDING_FULL_HOLD` frees one recent fire; runs older than that free
    old fires.

Improve fires (thresholds doc, plumbing gap 2): an improve run's results
never land in `routine-results/`, so until 2026-10-26 it was held at one
eval fire's reservation for `PENDING_FULL_HOLD` and the overrun after that,
while it runs about twelve eval fires' worth of agent trials. Now every
successful improve fire of the window (its run title, `Fire eval routine:
improve <skill>`, says so; scripts/improve_outcomes.py reads it) is charged
`improve_charge` for the whole window and is not matched against ingested
runs: `IMPROVE_FIRE_UNITS` times the mean measured cost of the ingested eval
runs (`eval_fire_cost`, never more than one reservation each), or times the
full reservation while nothing is measured. `check --mode improve` needs room
for that charge before an improve fire goes. A guidance section's improve
fire (`Fire eval routine: guidance-improve <section>`,
scripts/propose_guidance_edit.py: the same baseline-and-candidate loop at
three trials per fixture, and its results never land in `routine-results/`
either) is counted, held and checked exactly as an improve fire
(`improve_outcomes.charged_fires`, `IMPROVE_MODES`).

Measured improve cost (#577, 2026-11-13): ingest lands each improve run's
cost record at `improve-costs/<run id>.json` (scripts/improve_cost.py). A
fire is matched to one by mode, target and a run id stamp from 2 minutes
before to 30 minutes after its `run_started_at`, one-to-one, oldest first,
and is charged in `spent` like an ingested eval run: the record's `points`,
priced from token counts by type (scripts/improve_cost.py schema 2, since
2026-11-20), plus the rest of its dollars (agent + judge + guard + proposal)
at `legacy_usd_per_point`; a record from before tokens were kept, all its
dollars at that rate. In the reading bound
it is inside the reading when it started `IMPROVE_MAX_RUN` before it and
charged in full after. When that is only a floor (the trigger loop's
`claude -p` calls report no tokens or dollars, and a failed proposal call no
dollars), the charge is the larger of it and the top of the meter delta's
range in a clean bracket (busy/span at least `CLEAN_BRACKET`; the CLI
truncates each reading, so a delta of d is anything below d plus a point),
else `improve_charge`. An unmatched fire, or dollars left to price with no
`legacy_usd_per_point`, keeps the rule above. `IMPROVE_FIRE_UNITS` is recomputed
from the records by `allowance_guard.py units --results-tree <tree>`.

That charge is an estimate and was never corrected by measurement: on
2026-10-27 two improve fires were held at 21 points against a 30-point cap
while the account meter last read 5% used, and every fire was refused for
the rest of the week. An improve fire that started `IMPROVE_MAX_RUN` or more
before the newest usable meter snapshot had finished, so its real cost is
already inside that snapshot's account-wide `utilization`: those "covered"
fires are held together at no more than that reading. The meter covers the
whole account, so the bound overcounts, the safe direction. Fires not yet
covered, and every fire when no snapshot is usable, keep the full charge.

That reading also holds the measured weekly delta of every ingested eval run
whose snapshots all precede it, and `spent` already charges those runs, so
the covered fires are held at the reading less those deltas (never below
zero). Without that, on 2026-10-28 the eval runs were counted twice and a
guidance-improve fire was refused at 28% account use against a 55-point
cap. It stays safe even when runs overlapped and their deltas count the
same use twice: spent plus the hold is still at least the eval runs' own
`per_run_overrun` plus the whole reading, and each run's unmeasured last
call is what that overrun is for.

The same double count remained for eval runs with no measured delta: `spent`
charges each one the full reservation, while the hold subtracts only measured
deltas. On 2026-11-01 the guard counted 29.5 points spent over 41 ingested
runs plus 67.5 pending (8 improve fires held at the 72.0% reading less 9.0)
while the account meter itself read 72% of the week, and refused every fire
although the account had room (the owner: "Seems like there is room for more runs
now; the week is almost over"). So when the newest snapshot is usable, the
reading also bounds what the evals have committed: `used` (everything the
account used before the reading, the evals' own runs and the owner's use
included), plus the full `run_cost` of every ingested run not entirely inside
the reading (an unread summary, no snapshot, or a snapshot after it), plus
`per_run_overrun` for each run inside it that may still have been running
then (it started less than `PENDING_FULL_HOLD` before the reading: its last
call began at its last snapshot and can end after it), plus the eval-fire
part of pending, plus the full charge of every improve fire the reading does
not cover. `committed` is the smaller of that bound and spent plus pending,
and `room` takes the cap's share from it. It is safe because `used` already
holds every eval run's real use before the reading, so the bound is never
below what the evals have truly committed: the minimum only removes double
counting, and everything after the reading is still charged at its full
estimate. In a normal week the owner's own use makes the bound the larger
one, and nothing changes.

One limit (the owner, 2026-11-01, "Unify the limit"): the in-run
`stop_when_account_above` stop is also a fire limit. On 2026-11-01 the guard
found 22.5 points of room under the cap while the account meter was already
past the 80% stop, so every fire it let go stopped on its first reading. Now
`room` is never more than `stop_left`, the stop less that same bound (the
reading plus everything charged after it), and the refresh fire is refused
once the reading is at or past the stop. Without a usable reading only the
in-run stop applies, as before.

Fires without results (2026-11-01): the bound still charged every eval fire
without an ingested run, so 15 fires that had stopped hours before the 84%
reading held 7.5 points it already held, and three fires were refused 3
points under the 95% stop. A fire that started `PENDING_FULL_HOLD` or more
before the reading has finished inside it (an eval fire, a pair fire's two
runs included, has stopped by then), so when the fires' start times are
known the bound charges only the fires after that cut that no ingested run accounts for: a recent one the
full reservation, an older one the overrun. An ingested run inside the
reading whose summaries say it had ended by then (`usage.ended_at`) has no
call after it, so it is not charged the overrun either (2026-11-01 13:54
UTC: seven one-minute runs that had all ended held 3.5 points that way).

Improve cap (#572, 2026-11-02): in the week of 2026-10-26 eight improve and
guidance-improve fires went, every one dispatched by hand or by an agent, not
by the planner, and each passed this check because it asked only for room
for one charge. Held together they exceeded the whole cap, and nearly every
eval fire was refused for the rest of the week. So the guard, which runs for
every dispatcher, now also caps how many go: the owner's improve share of the
weekly cap, `IMPROVE_WEEKLY_SHARE` (0.20) x weekly_cap as configured, allows
`floor(share / improve_charge)` fires of both kinds together, and each kind
(skill `improve`, `guidance-improve`) has a floor of one per account week, so
the ACSI loop never stops outright when one charge exceeds the share
(`improve_cap`). The count is the window's successful fires of each kind plus
its not-completed ones with a lower run id than the caller's (two fires
dispatched together never refuse each other; the earlier goes). A refused
fire prints `IMPROVE_CAP_REFUSAL` and exits 3. Known limit until #572 part
(1) measures each improve run: a fire that passed the guard but whose run
then ended other than success (a failure after the guard) uses no slot, as
it is not charged either.

Only an ingested eval run brings a newer snapshot, so when those full
charges leave no room for one, one eval fire may still go to bring it
(`refresh`); without that the holds lasted the week (2026-10-27).

Bare fires (ADR 0012, bare baseline addendum, 2026-10-27): `arms: bare`
runs one arm of an in-place fixture. Nothing here is costed per arm: a fire
is one run, reserved at `per_run_cap + per_run_overrun`, the most the in-run
stop lets one run_eval invocation spend whatever its arms, and an ingested
run is charged its own measured delta. So a bare fire is held, checked and
charged as one run, exactly as an eval fire of both arms, never as two.
Its title (`Fire eval routine: eval bare <fixture> <model>`) is not an
improve title, so it is never charged `improve_charge`.

Pair fires (scripts/plan_week.py, PAIR FIRES): one eval fire may run a
fixture on two models (`model: m1,m2`, title `... <fixture> m1,m2`), two
run_eval invocations in sequence under one run id. It is still one fire:
counted, held and matched to its one ingested run directory as any eval
fire, so while pending it is reserved once. Once ingested, `run_cost` sums
its two invocations' run-level blocks, so each is charged on its own.

No late-week exception (the owner, 2026-12-31): the cap is the cap, however far the
account is behind its weekly pace. From 2026-10-25 (#400) a fire could pass it
late in a week with allowance to spare. The owner removed that because the week of
2026-12-07 reached about 37% against a 25% cap. What the loop leaves unused at
a week's end stays unused; only a dated window the owner sets ("Cap exception",
below) lifts the cap.

Loop reserve (the owner, 2026-11-15): every automated part of
ACSI fits inside the 25% weekly cap, not only the evals. So
`account` reserves the loop's own automatic scheduled jobs out of it: the cap
the state carries is `weekly_cap` less `loop_jobs.points_per_week` / 100 from
`<results tree>/spend/weekly.json` (measured by dashboard/build.py --spend from
scripts/automatic_spend.py; no typed-in number), floored at 0. The state keeps
`cap_configured` (`weekly_cap`) and `loop_reserve`. A missing file or key, or
an `as_of` more than `LOOP_RESERVE_MAX_AGE` (3 days) old, refuses with a
message naming the file and the fix: no hidden default. The account stop is
unchanged.

Loop reserve estimate (the owner, 2026-12-31, for ACSI Kit: "Estimate at setup"):
only the private dashboard refresh measures `loop_jobs`, so an account without
it could start no eval. A budget may set `loop_jobs_estimate`, and `account`
reserves that while `loop_jobs` has never been written: no spend file, or a
readable one without the key. Once the key is there, a block older than
`LOOP_RESERVE_MAX_AGE` reserves the larger of its own figure and the estimate
(the owner, 2027-01-01, for a weekly refresh on Max 5x: "Weekly, with a safe
fallback"), never less than an account with no refresh reserves. A malformed
block, or one ahead of the clock, refuses as before. The state's
`loop_reserve_note` and `describe` say which figure it is. A budget without
the key refuses in every one of these cases.

Eval routine session (the owner, 2026-11-24: "Make this measured cost thing
automated and dynamic"): the routine session that runs an eval has calls of
its own that no trial summary records. A run priced from its own calls is
charged, once per ingested run, `eval_routine.points_per_fire` / 100 from the
same spend file: the median priced fire of the eval runner routine over the
fire ledger's last 14 days (dashboard/build.py `eval_routine`, from
scripts/automatic_spend.py `fire_points`), so the charge follows the measured
fires with no number typed in. When the block is missing, malformed or older
than `LOOP_RESERVE_MAX_AGE`, each such run is charged the configured
`per_run_overrun` instead, and the state's `eval_routine_source` and
`describe` say so: the fallback is named, never hidden. A run charged by its
meter delta or its reservation already carries `per_run_overrun`, which
covers the routine session, so it gets no second charge.

Pace hold (the owner, 2026-11-20: "I am far ahead of usage pace", put "the
kibosh on such runs"): the cap above is the loop's share of the week whatever
the account's pace, so with the whole account well ahead of it the loop still
spent its share (2026-11-20: 74% used with 57.5% of the week gone, and the
guard still let two fires through). Now `account` sets `pace_hold` when the
newest usable reading (`account_reading`), taken from the top of its range, is
above the pace line, `stop_when_account_above` times the share of the week
gone. While it holds, `room` is at most zero, `fits` is 0 and `check` refuses
every mode with `PACE_REFUSAL`, the improve per-kind floor included: the owner's own
work comes first. It lifts by itself once the reading falls back under the line (time
passing raises the line) or the week resets.

It fails safe: no usable reading (none ingested, older than `PACE_MAX_AGE`,
from the week before the reset, or out of range) holds too. Only an eval
fire's ingested results bring a reading, so that hold would never lift; one
eval fire may go as the pace probe (`pace_probe`, through `refresh`, so the
weekly planner plans it) when there is no usable reading, no eval fire is
still without results from the last `PENDING_FULL_HOLD`, and no eval fire
started in the last `PACE_PROBE_INTERVAL`. The probe's own run still stops at
`stop_when_account_above`, and its results bring the reading that decides the
hold. With the start times of the week's eval fires unknown, no probe goes.

Pace exception (the owner, 2026-12-22, "Let evals run ahead of your weekly pace line
until Jan 3?": "Yes, until the 2x ends Jan 3"): before the instant in
evals/budget.yml's `evals_ahead_of_pace_until`, the hold does not refuse an
eval fire. The hold itself is unchanged, so improve, scaffold and draft fires
and the Loop worker (`hold`) still wait for the line; callers that plan eval
fires say so (`room`, `fits` with mode "eval"). Two limits stay: the week's
cap and `stop_when_account_above`. A missing reading still holds, and the pace
probe that ends it may go while the last reading is under the account stop, not
only under the line, and only when it fits the cap.

Cap exception (the owner, 2026-12-23: "Resume evals until I reset on the 24th or
usage gets past 90%"): inside evals/budget.yml's `evals_past_weekly_cap`
window an eval fire is bounded by the account reading alone: the block's own
`stop_when_account_above`, less everything committed past the reading
(`bound`), and not `weekly_cap`. It needs a usable reading, so with none only
the pace probe goes. It ends at `until`, at any listed reset since `from`
(`budget.cap_exception`) and at the first reading that shows a pressed reset
the calendar lacks (`reset_carry`), whichever is first; then the week's cap
and stop apply again and what the window spent counts against them. Every
other mode keeps the cap and the plain stop throughout, unless the block says
`improve_fires: true` (the owner, 2026-12-23: "Get improvements and running evals
accelerated"): then an improve or guidance-improve fire has the same bound,
with no pace hold and no improve cap, and `hold` lets the Loop worker fire
while a reading under the plain account stop is in hand (it counts no fire in
flight, so it does not use the block's own).

No probe when an old reading already settles it (2026-11-21: a probe fired
with the account at 83%, above the 80% stop, and spent a full Opus arm and a
routine session to learn what the last reading already said). The weekly
meter only rises inside an account week, so a reading too old for
`account_reading` but from this week (`window_start`, a manual reset included)
is a floor on use now. The CLI truncates, so the reading itself is the bottom of its range.
When that floor is above the pace line now (`stale_ahead`), the hold is
certain and no probe goes; it is needed only when the floor could now be
under the line, or there is no reading from this week at all.

An unlisted reset (skills-evals#1265, phase 0.4): the owner can press the
weekly reset, and the calendar (`manual_resets`, evals/account-week.yml) lists
it only on the owner's yes. Until then the meter falls, `resetsAt` keeps its
Monday, and the newest reading is a few points while the account has spent the
week: the reading's bound on booked spend, the pace hold and the account stop
would all read it as a fresh week (2026-11-04: 100% to 0%). Inside one
guard window a reading below an earlier one by more than the reader's range
whose own reset time had not come is a reset the calendar lacks
(`reset_carry`), and the guard adds the earlier reading back to the later ones
before it uses them (`account_reading`, `stale_ahead`). For the loop an
unlisted press did not happen; it may be held until the calendar's reset, which errs safe. A fall
the calendar lists (`account_week.reset_listed`: the Monday reset or a
`manual_resets` entry between the two readings, five minutes of slack) is read
as before: the window starts there. The charges (`role_records`,
`estimate_blocks`, `run_cost`) are not touched, and the add-back only ever
adds, so no figure gives the loop more room than without it.

The meter is account-wide, so the owner's own use during a run is counted as eval
spend: an overcount, the safe direction.

The results branch is bot-written and untrusted (AGENTS.md, "Automation vs
branch protection"): files are read as data, never executed; a symlink, an
oversize file or a summary that does not parse is charged the full
reservation rather than trusted. Output is numbers only. The GitHub API call
is isolated in `count_successful_fires` (called once per age bound), so tests
pass the counts in; an API
error refuses the fire (fail closed) and prints only the status code. Tests
pass `now` in too: nothing here reads the clock except `main`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from itertools import pairwise
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import account_week  # noqa: E402
import allowance_points  # noqa: E402
import budget as budget_file  # noqa: E402
import improve_cost  # noqa: E402
import improve_outcomes  # noqa: E402
import routine_deadlines  # noqa: E402

#: The routine run id the fire workflow generates (routine-eval-fire.yml's
#: validate step), and the directory ingest names after it.
RUN_ID_RE = re.compile(r"(?P<stamp>[0-9]{8}T[0-9]{6}Z)-[0-9a-f]{6}")
DEST_ROOT = "routine-results"
WINDOW = timedelta(days=7)
#: The account's weekly reset, and the manual resets the owner pressed, are
#: evals/account-week.yml (harness/account_week.py), shared with the forecast,
#: the dashboard and the explorer.
#: A fire without results younger than this is held at the full reservation;
#: an older one failed or never started, and is charged per_run_overrun only.
#: It was 24 hours until 2026-10-26, when fires whose routine never started
#: held a day's reservation each and kept a week-end ramp from using the
#: allowance the owner had left; healthy runs land within about 15 minutes. It was
#: 2 hours until 2026-10-27, when three fires that failed at startup held
#: about 31 points against a 30-point cap while measured use was about 5, and
#: blocked every fire for two hours. It was 45 minutes until 2026-11-07, when
#: an eval fire's stop became 40 minutes per model
#: (scripts/routine_deadlines.py): a pair fire still running its second model
#: past 45 minutes was charged the overrun alone. It is now the latest a pair
#: fire can deliver.
PENDING_FULL_HOLD = routine_deadlines.deadline("eval", 2)
#: ingest_routine_results.SIZE_CAPS["summary.json"]: a bigger file was never
#: ingested by that validator, so it is not read here either.
SUMMARY_MAX_BYTES = 64 * 1024
FIRE_WORKFLOW = "routine-eval-fire.yml"
#: Float noise, not spend: the meter's readings carry six decimals
#: (run_eval._meter_delta rounds to them), so a sum within this of the cap is
#: an exact fit. 0.3 - 0.2 is 0.0999... in floats.
EPSILON = 1e-9
#: A fall must clear the reader's range by more than this many points, so a
#: float's last digit never decides it (`reset_carry`).
FALL_EPSILON = 1e-6
#: A meter snapshot older than this says too little of the account now to
#: fire on; one more than PACE_CLOCK_SKEW ahead of `now` is not read.
PACE_MAX_AGE = timedelta(hours=12)
PACE_CLOCK_SKEW = timedelta(minutes=5)
#: With no usable reading, one eval fire may go as the pace probe at most this
#: often (module docstring, "Pace hold"): a reading lasts `PACE_MAX_AGE`, so
#: a held account sees about two probes a day.
PACE_PROBE_INTERVAL = timedelta(hours=6)
#: What one improve fire costs, in eval runs' dollars, for a fire no cost
#: record matches. Recomputed 2026-11-13 (#577) by `allowance_guard.py units`
#: from the records on persistent/eval-results: (agent + judge + guard +
#: proposal dollars of an improve run) / (mean dollars of an ingested eval
#: run, $0.8574372249019608 over 1122 priced runs). Five of the 18 records
#: measured anything (the 13 from 2026-11-07 stopped before a trial), so the
#: largest ratio stands until a sixth does, then the 75th percentile. It
#: was 8 (a ceiling over three meter brackets, #572) and 12 before that.
IMPROVE_FIRE_UNITS = 12.20868985621301
#: The longest an improve fire runs: the routine's improve step gets 90
#: minutes, plus setup, the push and the ingest. A fire that started this long
#: before a meter snapshot is finished, so the snapshot already counts it.
IMPROVE_MAX_RUN = timedelta(hours=2)
#: A cost record belongs to a fire when its run id's stamp, minted a few
#: seconds into the fire job, falls this far before and after the fire's
#: `run_started_at` (#577).
MATCH_BEFORE = timedelta(minutes=2)
MATCH_AFTER = timedelta(minutes=30)
#: The directory ingest lands improve cost records in, and the most one may
#: weigh (improve_cost.RECORD_CAP).
IMPROVE_COST_DIR = "improve-costs"
#: A record's meter bracket is usable only when its trials were busy at
#: least this share of the bracket; a lower ratio means other use filled it.
CLEAN_BRACKET = 0.5
#: From this many measured records the units are their 75th percentile;
#: before that, the largest.
UNITS_MIN_RECORDS = 6
UNITS_PERCENTILE = 0.75
#: The fire modes charged `improve_charge`, held all week (see above).
IMPROVE_MODES = ("improve", "guidance-improve")
#: The fire modes that are not evals: the on-demand limit leaves them out.
OTHER_MODES = ("draft", "scaffold")
#: Their fire runs' titles (routine-eval-fire.yml `run-name`). A draft fire has
#: no target, so `improve_outcomes.parse_title` reads none of its titles.
OTHER_TITLE_RE = re.compile(rf"Fire eval routine: (?:{'|'.join(OTHER_MODES)})(?:\s|$)")
#: the owner's improve share of the weekly cap (#572, 2026-11-02): the same 0.20
#: plan_week.SHARES gives the improve band, but there it is a share of the
#: room left in one sweep, and here of weekly_cap as configured, for the
#: whole account week. Following weekly_cap means a temporary raise loosens
#: this cap too, the owner's lever. `improve_cap` enforces it for every dispatcher.
IMPROVE_WEEKLY_SHARE = 0.20
#: The loop reserve (the owner, 2026-11-15, module docstring): where the measured
#: figure is read from under the results tree, and how old its `as_of` may be.
LOOP_RESERVE_FILE = "spend/weekly.json"
LOOP_RESERVE_MAX_AGE = timedelta(days=3)
LOOP_RESERVE_MAX_BYTES = 64 * 1024
#: The limits key `account` sets to the eval routine session's per-run charge
#: (module docstring, "Eval routine session"); `run_cost` falls back to
#: `per_run_overrun` without it.
ROUTINE_CHARGE = "eval_routine_per_fire"
# A refusal exits 3, apart from 1 (an unreadable spend, fail closed): the
# weekly planner plans surplus fires at their historical cost, so the guard
# refusing one at full reservation is the planned outcome (#524). The fire
# workflow ends a refused run cancelled; an error stays red.
REFUSED_EXIT = 3
REFUSAL = ("::error::the weekly eval allowance cap would be exceeded by this "
           "fire; nothing was fired (evals/budget.yml, #68)")
#: The improve cap's refusal (#572): numbers only, never a skill or section.
IMPROVE_CAP_REFUSAL = ("::error::improve cap: share allows {allowed}, used {used} "
                       "(this kind {mine}); nothing was fired (#572)")


#: The 5-hour stop's refusal (skills-evals#921): no number, only which limit.
SESSION_REFUSAL = ("::error::the account's 5-hour window is at or above "
                   "its stop (stop_when_session_above, or working_hours.session_stop "
                   "in working hours); nothing was fired (evals/budget.yml, #921)")


#: The pace hold's refusal (the owner, 2026-11-20): no number, only which limit.
PACE_REFUSAL = ("::error::the account is ahead of its weekly pace, or has no recent "
                "reading; nothing was fired (allowance_guard.py, pace hold)")


class GuardError(Exception):
    """The guard could not tell what has been spent. Its message is fixed
    text and, for an API failure, a status code: never a response body."""


def _parse_stamp(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def _summary_paths(run_dir: Path) -> list[Path]:
    return sorted(path for path in run_dir.rglob("summary.json"))


def _load_summary(path: Path):
    """The parsed summary, or None for a symlink, an oversize file or one
    that does not parse: data that is not trusted."""
    try:
        if path.is_symlink() or path.stat().st_size > SUMMARY_MAX_BYTES:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return None


def _own_points_cost(measured: list, limits: dict,
                     table_id: str | None = None) -> float | None:
    """The charge from an invocation's own calls, or None when it cannot be
    made: its trial summaries' `usage.measured` blocks priced from their
    token counts by type (harness/allowance_points.py, the table
    evals/usage-weights.lock pins; a role without token counts at
    `legacy_usd_per_point`), as a fraction of the week, with no
    `per_run_overrun`: every call is in those blocks, so the run is charged
    its measured cost (the owner, 2026-11-25, approving "count runs at their
    measured cost": the overrun on every invocation, capped at the whole
    account's reading, had the guard booking 13 of an account's 13% and
    allowing 7 runs where measured costs left room for about 11). The
    routine session that ran the eval is not in the blocks; it is small
    beside the runs (evals/budget.yml, `per_run_overrun`). None when no
    trial block records a call, or some role has neither tokens nor
    dollars: nothing of the run's own was priced.

    `table_id` is the weight table that prices the blocks: the window's charge
    names the table in force when the run fired (`run_table`, as charged), a
    forward-looking mean the current one (None; module docstring, "Two ways to
    price")."""
    estimate = allowance_points.estimate_blocks(
        measured, limits.get(budget_file.LEGACY_RATE),
        scale=budget_file.allowance_scale(limits), table_id=table_id)
    if estimate["unpriced_roles"] or not (estimate["roles_from_tokens"]
                                          or estimate["legacy_roles"]):
        return None
    return estimate["points"] / 100


def _invocation_charge(usage, limits: dict, measured: list = (),
                       table_id: str | None = None) -> tuple[float, bool]:
    """(One run_eval invocation's charge from its run-level `usage` block and
    its trial summaries' `usage.measured` blocks, whether it was priced from
    the invocation's own calls, so with no `per_run_overrun` in it)."""
    own = _own_points_cost(list(measured), limits, table_id)
    if own is not None:
        return own, True
    return _fallback_cost(usage, limits), False


def _fallback_cost(usage, limits: dict) -> float:
    """An invocation's charge when its own calls cannot be priced: its
    measured weekly delta plus `per_run_overrun`, or the reservation."""
    reserve = budget_file.run_reservation(limits)
    delta = usage.get("meter_delta") if isinstance(usage, dict) else None
    windows = delta.get("windows") if isinstance(delta, dict) else None
    week = windows.get("seven_day") if isinstance(windows, dict) else None
    moved = week.get("delta") if isinstance(week, dict) else None
    if isinstance(moved, bool) or not isinstance(moved, (int, float)) \
            or not math.isfinite(moved) or week.get("window_reset") is not False:
        return reserve
    # A meter that went down in a window that did not reset spent nothing
    # measurable; the overrun is still charged.
    return max(0.0, float(moved)) + limits["per_run_overrun"]


def _add_invocation(blocks: dict, usage: dict) -> None:
    """File one summary's `usage` under its invocation (the run-level block
    every summary of one run_eval invocation shares), keeping its
    `measured` block when it is a trial's own (an arm aggregate's is a sum
    of those, so it is not counted again)."""
    level = {key: value for key, value in usage.items() if key != "measured"}
    entry = blocks.setdefault(json.dumps(level, sort_keys=True), (usage, []))
    measured = usage.get("measured")
    if isinstance(measured, dict) and measured.get("scope") == "trial":
        entry[1].append(measured)


def run_table(run_dir: Path) -> str | None:
    """The weight table in force when an ingested routine run fired (its run id's
    stamp): the one that prices what the run is charged and what the pages
    report for its week (`allowance_points.charged_table`, "as charged"). None
    for a directory with no run id, which is then priced at the current
    table."""
    match = RUN_ID_RE.fullmatch(run_dir.name)
    return None if match is None else allowance_points.charged_table(
        _parse_stamp(match.group("stamp")))


def run_share(run_dir: Path) -> float:
    """The share of the usual rate the plan's limits counted a run at, from its
    fire time (`account_week.rate_share`); 1 for a directory with no run id.
    A figure priced as charged (`run_table`) is multiplied by it; one that
    compares runs or looks forward is not."""
    match = RUN_ID_RE.fullmatch(run_dir.name)
    return 1.0 if match is None else account_week.rate_share(_parse_stamp(match.group("stamp")))


def run_cost(run_dir: Path, limits: dict) -> float:
    """What one ingested routine run is charged: the sum over its run_eval
    invocations (one run-level block each, however many summaries carry it),
    or the full reservation when nothing in it can be read. Priced as
    charged, at the table in force when the run fired (`run_table`) and the
    share of the usual rate the limits counted then (`run_share`)."""
    reserve = budget_file.run_reservation(limits)
    blocks = {}
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        if summary is None:
            return reserve
        usage = summary.get("usage") if isinstance(summary, dict) else None
        if not isinstance(usage, dict):
            # A summary from before #370 says nothing of its spend.
            return reserve
        _add_invocation(blocks, usage)
    if not blocks:
        return reserve
    return _with_routine(blocks, limits, run_table(run_dir), run_share(run_dir))


def _with_routine(blocks: dict, limits: dict, table_id: str | None = None,
                  share: float = 1.0, meter_share: float = 1.0) -> float:
    """The invocations' charges summed, plus the eval routine session's
    per-run charge (`ROUTINE_CHARGE`, else `per_run_overrun`) once when every
    invocation was priced from its own calls: otherwise some invocation
    already carries `per_run_overrun`, which covers the session. `share`
    (`run_share`) multiplies what is priced from tokens; a charge from the
    meter's own movement already has it. For a figure at the usual rate the
    other way round: `share` stays 1 and `meter_share` divides the movement."""
    charges = [_invocation_charge(usage, limits, measured, table_id)
               for usage, measured in blocks.values()]
    total = sum(cost * share if own else cost / meter_share for cost, own in charges)
    if all(own for _, own in charges):
        total += limits.get(ROUTINE_CHARGE, limits["per_run_overrun"]) * share
    return total


def _unmeasured(usage) -> bool:
    """Whether one run-level `usage` block has no measured weekly delta."""
    delta = usage.get("meter_delta") if isinstance(usage, dict) else None
    windows = delta.get("windows") if isinstance(delta, dict) else None
    week = windows.get("seven_day") if isinstance(windows, dict) else None
    moved = week.get("delta") if isinstance(week, dict) else None
    return isinstance(moved, bool) or not isinstance(moved, (int, float)) \
        or not math.isfinite(moved) or week.get("window_reset") is not False


def measured_cost(run_dir: Path, limits: dict, table_id: str | None = None) -> float | None:
    """`run_cost` of one ingested run when every invocation in it carries a
    measured weekly delta, else None: the runs a historical cost is taken
    from. For a figure that looks forward or compares runs, so priced at
    `table_id`, the current table without it (not the run's own), and at the
    usual rate whenever it ran (`run_share`)."""
    blocks = {}
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        usage = summary.get("usage") if isinstance(summary, dict) else None
        if not isinstance(usage, dict) or _unmeasured(usage):
            return None
        _add_invocation(blocks, usage)
    if not blocks:
        return None
    return _with_routine(blocks, limits, table_id, meter_share=run_share(run_dir))


def run_points(run_dir: Path, legacy_usd_per_point, scale=1,
               table_id: str | None = None) -> dict | None:
    """What the pages show one ingested routine run used of the weekly
    allowance: `points` (all-models meter, percent of the week), the sum of
    its trial summaries' `usage.measured` blocks priced from token counts by
    type (a role with none at `legacy_usd_per_point`), with no overrun, plus
    the `usd` those blocks record and whether every role was priced from
    tokens (`from_tokens`). None when a summary cannot be read or some role
    has neither tokens nor dollars: the caller then prices the run another
    way, never as zero.

    `table_id` is the table that prices the run: `run_table(run_dir)` for a
    figure reported by week (as charged), None for the current table, for a
    forward-looking figure."""
    blocks = []
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        usage = summary.get("usage") if isinstance(summary, dict) else None
        if not isinstance(usage, dict):
            return None
        measured = usage.get("measured")
        if isinstance(measured, dict) and measured.get("scope") == "trial":
            blocks.append(measured)
    if not blocks:
        return None
    estimate = allowance_points.estimate_blocks(blocks, legacy_usd_per_point, scale=scale,
                                                table_id=table_id)
    if estimate["unpriced_roles"] or not (estimate["roles_from_tokens"]
                                          or estimate["legacy_roles"]):
        return None
    usd = sum(float(block[role]["cost_usd"]) for block in blocks
              for role in allowance_points.ROLES
              if isinstance(block.get(role), dict) and block[role].get("calls")
              and allowance_points._number(block[role].get("cost_usd")))
    return {"points": estimate["points"], "usd": usd, "from_tokens": estimate["complete"]}


def delta_inside(run_dir: Path, at: datetime) -> float:
    """The measured weekly delta of one ingested run with at least one meter
    snapshot, all of them readable and no later than `at`: use the reading at
    `at` already holds. 0.0 for anything else (an unread summary, an
    unmeasured delta), so nothing unread is subtracted."""
    blocks, seen = {}, 0
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        usage = summary.get("usage") if isinstance(summary, dict) else None
        if not isinstance(usage, dict) or _unmeasured(usage):
            return 0.0
        measured = usage.get("measured")
        reading = measured.get("meter") if isinstance(measured, dict) else None
        snapshots = reading.get("snapshots") if isinstance(reading, dict) else None
        for snapshot in snapshots if isinstance(snapshots, list) else ():
            stamp = _snapshot_time(snapshot)
            if stamp is None or stamp > at:
                return 0.0
            seen += 1
        level = {key: value for key, value in usage.items() if key != "measured"}
        blocks[json.dumps(level, sort_keys=True)] = usage
    if not seen:
        return 0.0
    return sum(max(0.0, float(usage["meter_delta"]["windows"]["seven_day"]["delta"]))
               for usage in blocks.values())


def inside_reading(run_dir: Path, at: datetime) -> bool:
    """Whether one ingested run is entirely inside the reading at `at`: every
    summary readable with a `usage` block, at least one meter snapshot, and
    every snapshot readable and no later than `at` (the test `delta_inside`
    uses, measured or not). Anything else is outside, charged in full."""
    seen = 0
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        usage = summary.get("usage") if isinstance(summary, dict) else None
        if not isinstance(usage, dict):
            return False
        measured = usage.get("measured")
        reading = measured.get("meter") if isinstance(measured, dict) else None
        snapshots = reading.get("snapshots") if isinstance(reading, dict) else None
        for snapshot in snapshots if isinstance(snapshots, list) else ():
            stamp = _snapshot_time(snapshot)
            if stamp is None or stamp > at:
                return False
            seen += 1
    return seen > 0


def ended_before(run_dir: Path, at: datetime) -> bool:
    """Whether one ingested run had ended by `at`: every summary readable
    with a run-level `usage.ended_at` no later than it. A run that ended
    before the reading has its last call inside it too."""
    seen = 0
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        usage = summary.get("usage") if isinstance(summary, dict) else None
        ended = _snapshot_time({"at": usage.get("ended_at")}) \
            if isinstance(usage, dict) else None
        if ended is None or ended > at:
            return False
        seen += 1
    return seen > 0


def all_runs(tree: Path) -> list[Path]:
    """Every run directory under `<tree>/routine-results/`, any age."""
    root = tree / DEST_ROOT
    if not root.is_dir():
        return []
    return [run_dir for run_dir in sorted(root.iterdir())
            if RUN_ID_RE.fullmatch(run_dir.name) and not run_dir.is_symlink()
            and run_dir.is_dir()]


def repeat_rounds(run_dir: Path) -> int:
    """How many times one ingested fire ran its models (`repeats`,
    scripts/routine_eval.py): the most timestamps any one set of models has
    in it, at least 1. A pair fire's two models are one round."""
    stamps: dict = {}
    for path in _summary_paths(run_dir):
        summary = _load_summary(path)
        if isinstance(summary, dict) and isinstance(summary.get("models_used"), list):
            key = json.dumps(sorted(map(str, summary["models_used"])))
            stamps.setdefault(key, set()).add(str(summary.get("timestamp")))
    return max(map(len, stamps.values()), default=1)


def eval_fire_cost(tree: Path, limits: dict, table_id: str | None = None) -> float:
    """The mean measured cost of one ingested eval run, any age, at most one
    reservation; the reservation when no run is measured. A forward-looking
    figure: every run is priced at `table_id`, the current table without it,
    so the mean compares runs of different weeks at one table. A fire that
    repeated its models counts as its cost per round (`repeat_rounds`):
    IMPROVE_FIRE_UNITS was measured against fires of one round."""
    reserve = budget_file.run_reservation(limits)
    costs = [cost / repeat_rounds(run_dir)
             for run_dir, cost in ((run_dir, measured_cost(run_dir, limits, table_id))
                                   for run_dir in all_runs(tree))
             if cost is not None]
    if not costs:
        return reserve
    return min(reserve, sum(costs) / len(costs))


def improve_charge(tree: Path, limits: dict, table_id: str | None = None) -> float:
    """What one improve fire is charged, for the whole window.

    The fallback for a fire with no cost record. `eval_fire_cost` is the mean
    over every ingested run, skill and guidance alike, so a skill improve and
    a guidance-improve fire are charged the same. Left as is on purpose
    (2026-12-08): matching each kind's own mean would lower the
    guidance-improve charge (guidance runs measured about 0.00092 against
    0.00106 for skill runs), and the spend guard is the owner's to loosen."""
    return IMPROVE_FIRE_UNITS * eval_fire_cost(tree, limits, table_id)


def improve_records(tree: Path) -> list[dict]:
    """The valid improve cost records under `<tree>/improve-costs/`, oldest
    run id first. The branch is bot-written and untrusted: a symlink, an
    oversize file, one that does not parse or meet `improve_cost.check_record`,
    or one whose name is not its own run id is left out (its fire then keeps
    the unit charge, the safe direction)."""
    root = tree / IMPROVE_COST_DIR
    if not root.is_dir():
        return []
    records = []
    for path in sorted(root.iterdir()):
        try:
            if path.is_symlink() or not path.is_file() \
                    or path.stat().st_size > improve_cost.RECORD_CAP:
                continue
            doc = json.loads(path.read_text(encoding="utf-8"))
            improve_cost.check_record(doc)
        except (OSError, ValueError, UnicodeDecodeError, RecursionError,
                improve_cost.Invalid):
            continue
        if path.name == f"{doc['run_id']}.json":
            records.append(doc)
    return sorted(records, key=lambda r: (_parse_stamp(r["run_id"][:16]), r["run_id"]))


def record_dollars(record: dict) -> tuple[float, bool]:
    """(dollars, complete) of one cost record: agent + judge + guard +
    proposal dollars, and whether that is the whole cost. It is not when the
    proposal call reported no dollars or the trigger loop's `claude -p` calls
    ran (they report none, #577 notes, 2026-11-02): the dollars are a floor."""
    proposal = record["proposal"]
    total = record["agent_usd"] + record["judge_usd"] + record["guard_usd"]
    complete = not record["trigger_calls"]
    if proposal is not None:
        if proposal["usd"] is None:
            complete = False
        else:
            total += proposal["usd"]
    return total, complete


def bracket_clean(record: dict) -> bool:
    """Whether the record's meter bracket is mostly this run's own use:
    busy_seconds / span_seconds at least `CLEAN_BRACKET`. A low ratio is
    contaminated by other use; no bracket is not clean."""
    busy, span = record["busy_seconds"], record["span_seconds"]
    return busy is not None and span is not None and span > 0 \
        and busy / span >= CLEAN_BRACKET


def record_charge(record: dict, limits: dict, unit_charge: float) -> float | None:
    """What a matched fire is charged, as a fraction of the week, or None
    when dollars are left to price and there is no rate. The record's
    `points` (priced from token counts by type) plus its other dollars at
    `legacy_usd_per_point`; when that is only a floor, the larger of it and
    the top of a clean bracket's meter delta range (an account-wide figure,
    so a ceiling on the run's own use; a sub-point delta alone never sets the
    charge below it), and with no clean bracket the unit charge. At the usual
    rate, `unit_charge` too: a meter delta is divided by the share the limits
    counted the run at, and `account` multiplies the result by it."""
    rate = limits.get(budget_file.LEGACY_RATE)
    scale = budget_file.allowance_scale(limits)
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) \
            or not math.isfinite(rate) or rate <= 0:
        rate = None
    dollars, complete = record_dollars(record)
    tokens = record.get("points")
    if tokens is not None:
        rest = max(0.0, dollars - tokens["usd"])
        if rest > EPSILON and rate is None:
            return None
    if rate is not None:
        # As charged: the rate of the table that priced the record, or for one with no
        # table (no tokens, or schema 2) the table in force when its run id was stamped.
        table_id = (tokens or {}).get("table") or allowance_points.charged_table(
            _parse_stamp(record["run_id"][:16]))
        rate = allowance_points.record_rate(rate, table_id)
    if tokens is not None:
        # The record's points and the legacy rate are Ultra-table points.
        charge = (tokens["points"] + (rest / rate if rest > EPSILON else 0.0)) \
            * scale / 100
        complete = tokens["complete"] and not record["trigger_calls"]
    elif rate is None:
        return None
    else:
        charge = dollars / rate * scale / 100
    if complete:
        return charge
    if bracket_clean(record) and record["delta"] is not None:
        # The CLI truncates each reading, so the true movement is below the
        # delta plus one point (allowance_points.delta_range).
        _, high = allowance_points.delta_range(
            record["first"]["utilization"] * 100, record["last"]["utilization"] * 100,
            allowance_points.CLI)
        return max(charge, high / 100 / account_week.rate_share(_parse_stamp(record["run_id"][:16])))
    return max(charge, unit_charge)


def match_fires(fires: list[dict], records: list[dict]) -> list[tuple]:
    """[(fire, record or None)], oldest fire first: each fire takes the oldest
    unclaimed record of its mode and target whose run id stamp is within
    `MATCH_BEFORE` before to `MATCH_AFTER` after its start; a record serves
    one fire (#577)."""
    free = list(records)
    matches = []
    for fire in sorted(fires, key=lambda f: f["started"]):
        found = None
        for record in free:
            offset = _parse_stamp(record["run_id"][:16]) - fire["started"]
            if record["mode"] == fire["mode"] and record["target"] == fire["target"] \
                    and -MATCH_BEFORE <= offset <= MATCH_AFTER:
                found = record
                break
        if found is not None:
            free.remove(found)
        matches.append((fire, found))
    return matches


def eval_run_dollars(tree: Path) -> float | None:
    """The mean dollars of an ingested eval run, any age: each run_eval
    invocation's `usage.cost_estimate.usd` summed per run and divided by its
    `repeat_rounds`, as `eval_fire_cost` is, over the runs whose every invocation carries one; None when there is none."""
    totals = []
    for run_dir in all_runs(tree):
        blocks = {}
        for path in _summary_paths(run_dir):
            summary = _load_summary(path)
            usage = summary.get("usage") if isinstance(summary, dict) else None
            if not isinstance(usage, dict):
                blocks = None
                break
            level = {key: value for key, value in usage.items() if key != "measured"}
            blocks[json.dumps(level, sort_keys=True)] = usage
        if not blocks:
            continue
        dollars = [(u.get("cost_estimate") or {}).get("usd") if isinstance(
            u.get("cost_estimate"), dict) else None for u in blocks.values()]
        if all(isinstance(d, (int, float)) and not isinstance(d, bool)
               and math.isfinite(d) and d >= 0 for d in dollars):
            totals.append(sum(dollars) / repeat_rounds(run_dir))
    return sum(totals) / len(totals) if totals else None


def recompute_improve_units(records: list[dict], eval_dollars: float) -> dict:
    """What `IMPROVE_FIRE_UNITS` should be: each measuring record's dollars
    over `eval_dollars`, the mean dollars of an eval run (a mean on both sides,
    as `eval_fire_cost` is). A record with no trial measured nothing and is
    left out (its trigger loop's calls report no dollars, so it is no
    measurement of zero); `UNITS_MIN_RECORDS` of the rest give the 75th
    percentile (linear between ranks), fewer the largest. `contaminated` names
    the measuring records whose bracket is not clean (`bracket_clean`)."""
    measuring = [r for r in records if r["stage_reached"] != "none"]
    ratios = sorted(record_dollars(r)[0] / eval_dollars for r in measuring)
    if not ratios:
        return {"units": None, "basis": "none", "measured": 0, "records": len(records),
                "ratios": [], "contaminated": []}
    if len(ratios) >= UNITS_MIN_RECORDS:
        rank = UNITS_PERCENTILE * (len(ratios) - 1)
        low = math.floor(rank)
        high = min(low + 1, len(ratios) - 1)
        units = ratios[low] + (ratios[high] - ratios[low]) * (rank - low)
        basis = "75th percentile"
    else:
        units, basis = ratios[-1], "maximum"
    return {"units": units, "basis": basis, "measured": len(ratios),
            "records": len(records), "ratios": ratios,
            "contaminated": [r["run_id"] for r in measuring if not bracket_clean(r)]}


def ingested_runs(tree: Path, now: datetime,
                  since: datetime | None = None) -> list[Path]:
    """The run directories under `<tree>/routine-results/` whose run id's
    timestamp is at or after `since` (default: seven days before `now`; a
    later one, from a clock ahead of this one, counts too: the safe
    direction)."""
    root = tree / DEST_ROOT
    if not root.is_dir():
        return []
    if since is None:
        since = now - WINDOW
    found = []
    for run_dir in sorted(root.iterdir()):
        match = RUN_ID_RE.fullmatch(run_dir.name)
        if match is None or run_dir.is_symlink() or not run_dir.is_dir():
            continue
        try:
            stamp = _parse_stamp(match.group("stamp"))
        except ValueError:
            continue
        if stamp >= since:
            found.append(run_dir)
    return found


def _snapshot_time(snapshot):
    """A snapshot's `at` as an aware datetime, or None."""
    at = snapshot.get("at") if isinstance(snapshot, dict) else None
    if not isinstance(at, str):
        return None
    try:
        stamp = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None


def _snapshots(runs: list[Path]):
    """Every `(at, snapshot)` of the runs' summaries with a readable `at`. A
    summary `run_cost` would not trust is skipped."""
    for run_dir in runs:
        for path in _summary_paths(run_dir):
            summary = _load_summary(path)
            usage = summary.get("usage") if isinstance(summary, dict) else None
            measured = usage.get("measured") if isinstance(usage, dict) else None
            reading = measured.get("meter") if isinstance(measured, dict) else None
            snapshots = reading.get("snapshots") if isinstance(reading, dict) else None
            if not isinstance(snapshots, list):
                continue
            for snapshot in snapshots:
                at = _snapshot_time(snapshot)
                if at is not None:
                    yield at, snapshot


def newest_snapshot(runs: list[Path]):
    """`(at, snapshot)` for the account meter snapshot with the newest `at`
    in the runs' summaries, or None. A snapshot without a readable `at`, and
    a summary `run_cost` would not trust, are skipped."""
    newest = None
    for at, snapshot in _snapshots(runs):
        if newest is None or at > newest[0]:
            newest = (at, snapshot)
    return newest


def _number(value) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) \
        and math.isfinite(value)


def reset_carry(runs: list[Path], high: bool = True) -> float:
    """The use, as a fraction of the week, that readings after an unlisted
    reset must add back (module docstring, "An unlisted reset"): the sum, over
    every fall in the runs' weekly readings that the calendar does not list, of
    the reading before the fall, at the top of its range (the bottom with
    `high` False, for `stale_ahead`, which holds on a floor). 0.0 when there
    is none.

    A fall is a usable reading (`utilization` a fraction, `resetsAt` a
    number, as `account_reading` takes it) below the one before it in time by
    more than the reader's range, with that earlier reading's own reset time after the
    later reading's time (a weekly reset moves the meter and `resetsAt`
    together) and no calendar reset between the two
    (`account_week.reset_listed`). That is wider than
    `account_week.pressed_resets`, which waits for a third reading to confirm
    and asks for a fall to about zero: the guard must act on the first reading
    after the press, and a wrong guess only holds the loop longer. After a
    fall the meter counts from zero, so the use before it is the earlier
    reading, and a second fall adds the readings before both. A week that
    ends between two readings (the earlier one's `resetsAt` had come, or the
    calendar lists a reset between them: a Monday, or a pressed one) ends the
    carry too, whether or not that pair fell: the readers that look back a
    rolling seven days (`hold`, fixture_queue's `pace_held`) would otherwise
    carry last week's use into the new one."""
    rows = []
    for at, snapshot in _snapshots(runs):
        info = snapshot.get("info")
        windows = info.get("unifiedWindows") if isinstance(info, dict) else None
        week = windows.get("seven_day") if isinstance(windows, dict) else None
        used = week.get("utilization") if isinstance(week, dict) else None
        resets = week.get("resetsAt") if isinstance(week, dict) else None
        if _number(used) and 0 <= used <= 1 and _number(resets):
            rows.append((at, float(used), resets))
    rows.sort(key=lambda row: row[0])
    carry = 0.0
    for (before_at, before, resets), (after_at, after, _) in pairwise(rows):
        before_low, before_top = allowance_points.reading_range(
            before * 100, allowance_points.CLI)
        _, after_top = allowance_points.reading_range(after * 100, allowance_points.CLI)
        if resets <= after_at.timestamp() or account_week.reset_listed(before_at, after_at):
            # A week ended between the two readings, by the meter's own reset
            # time or the calendar's: use from before it is not this week's.
            carry = 0.0
            continue
        # Below by more than the range: its top sits under the earlier bottom.
        if before_low - after_top <= FALL_EPSILON:
            continue
        carry += (before_top if high else before_low) / 100
    return carry


def window_start(now: datetime) -> datetime:
    """When the window the cap applies to began: the account's last weekly
    reset at or before `now`.

    The owner's caps are per allowance week (the owner, 2026-10-26: the budget follows
    "the weekly reset day/time on my account"), so a sanctioned push in one
    week is not charged to the next. The reset is a fixed instant every seven
    days, the account week's `anchor` plus whole weeks: Monday 17:00 UTC,
    which is 1 PM Eastern in summer time and 12 PM after the clocks change.
    It is taken from the committed calendar (evals/account-week.yml), not
    from the meter snapshots on the bot-written
    results branch, so a forged `resetsAt` cannot shorten the window. A
    manual reset the owner pressed (`manual_resets`) starts the window at
    that instant for the rest of its week."""
    return account_week.week_start(now)


def account_reading(runs: list[Path],
                    now: datetime) -> tuple[float, float] | tuple[None, None]:
    """`(utilization, week_elapsed)`, both fractions, from the newest snapshot,
    or `(None, None)` when there is none usable: the account's weekly meter
    reading, with any use before an unlisted reset added back (`reset_carry`),
    and the share of its week gone at `now`. The CLI truncates the reading, so
    a reading of 0.40 may be up to 0.41 used (`ahead_of_pace`)."""
    found = newest_snapshot(runs)
    if found is None:
        return None, None
    at, snapshot = found
    if not now - PACE_MAX_AGE <= at <= now + PACE_CLOCK_SKEW:
        return None, None
    info = snapshot.get("info")
    windows = info.get("unifiedWindows") if isinstance(info, dict) else None
    week = windows.get("seven_day") if isinstance(windows, dict) else None
    used = week.get("utilization") if isinstance(week, dict) else None
    resets = week.get("resetsAt") if isinstance(week, dict) else None
    if not _number(used) or not 0 <= used <= 1 or not _number(resets):
        return None, None
    left = resets - now.timestamp()
    if left <= 0 or resets - at.timestamp() > WINDOW.total_seconds():
        return None, None
    elapsed = min(1.0, max(0.0, 1 - left / WINDOW.total_seconds()))
    # Readings after an unlisted reset count the use before it (`reset_carry`).
    return float(used) + reset_carry(runs), elapsed


def ahead_of_pace(used, elapsed, limits: dict, reader: str = allowance_points.CLI) -> bool:
    """Whether the account reading `used` (a fraction, as
    `account_reading` returns it) is above the pace line,
    `stop_when_account_above` times `elapsed`, from the top of its range as
    `reader` reports it (the CLI's truncated snapshot by default; module
    docstring, "Pace hold").
    No reading (`used` or `elapsed` None) counts as ahead: fail safe."""
    if used is None or elapsed is None:
        return True
    _, top = allowance_points.reading_range(used * 100, reader)
    return top / 100 > limits["stop_when_account_above"] * elapsed + EPSILON


def evals_held(used, elapsed, limits: dict, now: datetime) -> bool:
    """Whether the pace hold refuses an eval fire: `ahead_of_pace`, except
    that a usable reading does not hold evals before the budget's
    `evals_ahead_of_pace_until` (module docstring, "Pace exception")."""
    if used is not None and elapsed is not None and budget_file.pace_exception(limits, now):
        return False
    return ahead_of_pace(used, elapsed, limits)


def stale_ahead(runs: list[Path], limits: dict, now: datetime) -> bool:
    """Whether the newest snapshot, even one too old for
    `account_reading`, proves the account above the pace line now (module
    docstring, "Pace hold"): it is from this account week (at or after `window_start`, not ahead of the
    clock), its weekly window has not reset, and its reading, the bottom of
    its truncated range, is above `stop_when_account_above` times the share
    of the week gone now, or at the stop or above it under the pace exception.
    False whenever that cannot be shown."""
    found = newest_snapshot(runs)
    if found is None:
        return False
    at, snapshot = found
    if not window_start(now) <= at <= now + PACE_CLOCK_SKEW:
        return False
    info = snapshot.get("info")
    windows = info.get("unifiedWindows") if isinstance(info, dict) else None
    week = windows.get("seven_day") if isinstance(windows, dict) else None
    used = week.get("utilization") if isinstance(week, dict) else None
    resets = week.get("resetsAt") if isinstance(week, dict) else None
    if not _number(used) or not 0 <= used <= 1 or not _number(resets):
        return False
    left = resets - now.timestamp()
    if left <= 0 or resets - at.timestamp() > WINDOW.total_seconds():
        return False
    elapsed = min(1.0, max(0.0, 1 - left / WINDOW.total_seconds()))
    used += reset_carry(runs, high=False)
    if budget_file.pace_exception(limits, now):
        # At the stop, not only above it, the probe would stop at once.
        return used + EPSILON >= budget_file.eval_account_stop(limits, now)
    return used > limits["stop_when_account_above"] * elapsed + EPSILON


def pace_probe(used, recent: int, eval_started, now: datetime) -> bool:
    """Whether one eval fire may go only to bring a reading while there is
    none (module docstring, "Pace hold"): no usable reading, no eval fire
    from the last `PENDING_FULL_HOLD` still without results, and the week's
    eval fire start times known with none in the last `PACE_PROBE_INTERVAL`."""
    if used is not None or recent or eval_started is None:
        return False
    return not any(start > now - PACE_PROBE_INTERVAL for start in eval_started)


def session_hold(runs: list[Path], limits: dict, now: datetime) -> bool:
    """Whether the newest snapshot's 5-hour window reads at or above the
    5-hour stop in force at `now` (`budget.session_limit`: the lower
    `working_hours.session_stop` in the owner's working hours, else
    `stop_when_session_above`) and has not reset yet (skills-evals#921).
    False when the budget sets no such stop or no snapshot carries a
    readable 5-hour window: the weekly checks still apply."""
    limit = budget_file.session_limit(limits, now)
    found = newest_snapshot(runs) if limit is not None else None
    if found is None:
        return False
    info = found[1].get("info")
    windows = info.get("unifiedWindows") if isinstance(info, dict) else None
    session = windows.get("five_hour") if isinstance(windows, dict) else None
    used = session.get("utilization") if isinstance(session, dict) else None
    resets = session.get("resetsAt") if isinstance(session, dict) else None
    if not _number(used) or not _number(resets):
        return False
    return used >= limit and resets > now.timestamp()


class LoopReserveUnwritten(GuardError):
    """No `loop_jobs` block was ever written: a budget's `loop_jobs_estimate`
    stands in for it."""


class LoopReserveStale(GuardError):
    """A well-formed `loop_jobs` block older than `LOOP_RESERVE_MAX_AGE`:
    the larger of its `fraction` and a budget's `loop_jobs_estimate` stands in."""

    def __init__(self, message: str, fraction: float) -> None:
        super().__init__(message)
        self.fraction = fraction


def reserve_loop_jobs(tree: Path, limits: dict, now: datetime) -> tuple[float, str]:
    """(the loop reserve, a note when it is not a fresh measured figure): the
    measured `loop_reserve_fraction`; or, when the budget sets
    `loop_jobs_estimate`, that while none was ever written, and the larger of
    the two once the measured one is stale. Raises GuardError as that does."""
    estimate = limits.get(budget_file.LOOP_JOBS_ESTIMATE)
    try:
        return loop_reserve_fraction(tree, now), ""
    except LoopReserveUnwritten:
        if estimate is None:
            raise
        return estimate, "the budget's estimate until the dashboard refresh measures it"
    except LoopReserveStale as stale:
        if estimate is None:
            raise
        return max(stale.fraction, estimate), (
            f"the larger of the budget's estimate and a figure measured over "
            f"{LOOP_RESERVE_MAX_AGE.days} days ago")


def loop_reserve_fraction(tree: Path, now: datetime) -> float:
    """The loop's automatic jobs' weekly meter use as a fraction of the
    allowance (points / 100), from `LOOP_RESERVE_FILE`'s `loop_jobs`. Raises
    GuardError (`LoopReserveUnwritten` when the file or the key is not there
    at all, `LoopReserveStale` when its `as_of` is older than
    `LOOP_RESERVE_MAX_AGE`), saying how to fix it, when the file or key is
    missing, unreadable, malformed, stale or ahead of `now` by more than an
    hour."""
    fix = ("run the dashboard refresh (dashboard/README.md, Refresh step 9) with "
           "ROUTINE_FIRES_LEDGER set so spend/weekly.json carries a fresh loop_jobs block, "
           "and let routine-eval-ingest.yml place it on the results branch")
    path = tree / LOOP_RESERVE_FILE
    where = f"{LOOP_RESERVE_FILE} on the results branch"
    try:
        if path.is_symlink() or path.stat().st_size > LOOP_RESERVE_MAX_BYTES:
            raise GuardError(f"{where} is a symlink or too large; {fix}")
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LoopReserveUnwritten(
            f"the loop reserve cannot be read: {where} is missing; {fix}") from None
    except (OSError, UnicodeDecodeError, ValueError):
        raise GuardError(f"the loop reserve cannot be read: {where} is not readable JSON; "
                         f"{fix}") from None
    if isinstance(doc, dict) and "loop_jobs" not in doc:
        raise LoopReserveUnwritten(
            f"the loop reserve cannot be read: {where} has no loop_jobs block; {fix}")
    jobs = doc.get("loop_jobs") if isinstance(doc, dict) else None
    if not isinstance(jobs, dict):
        raise GuardError(f"the loop reserve cannot be read: {where} has no loop_jobs block; {fix}")
    points = jobs.get("points_per_week")
    if not _number(points) or points < 0:
        raise GuardError(f"{where}: loop_jobs.points_per_week is not a non-negative number; {fix}")
    as_of = jobs.get("as_of")
    try:
        if not isinstance(as_of, str) or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", as_of):
            raise ValueError
        measured = datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise GuardError(f"{where}: loop_jobs.as_of is not a UTC timestamp; {fix}") from None
    if now - measured > LOOP_RESERVE_MAX_AGE:
        raise LoopReserveStale(
            f"the loop reserve is stale: {where} was measured {as_of}, more than "
            f"{LOOP_RESERVE_MAX_AGE.days} days before this check; {fix}", points / 100)
    if measured - now > timedelta(hours=1):
        raise GuardError(f"{where}: loop_jobs.as_of is ahead of the clock; {fix}")
    return points / 100


def eval_routine(tree: Path, now: datetime) -> tuple[dict | None, str]:
    """(the spend file's `eval_routine` block, a one-line source) for the
    routine session's per-run charge (module docstring, "Eval routine
    session"). The block is None, and the line says why, when the file or
    block is missing, malformed, older than `LOOP_RESERVE_MAX_AGE` or ahead
    of the clock by over an hour.
    Never raises: the loop reserve already refuses on a missing file."""
    where = f"{LOOP_RESERVE_FILE} eval_routine"
    path = tree / LOOP_RESERVE_FILE
    try:
        if path.is_symlink() or path.stat().st_size > LOOP_RESERVE_MAX_BYTES:
            return None, f"{LOOP_RESERVE_FILE} is a symlink or too large"
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None, f"{LOOP_RESERVE_FILE} is missing or unreadable"
    block = doc.get("eval_routine") if isinstance(doc, dict) else None
    if not isinstance(block, dict):
        return None, f"{where} is missing"
    points, fires, as_of = block.get("points_per_fire"), block.get("fires"), block.get("as_of")
    if not _number(points) or points < 0 or isinstance(fires, bool) \
            or not isinstance(fires, int) or fires < 1:
        return None, f"{where} is malformed"
    try:
        if not isinstance(as_of, str) or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", as_of):
            raise ValueError
        measured = datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None, f"{where}.as_of is not a UTC timestamp"
    if now - measured > LOOP_RESERVE_MAX_AGE:
        return None, (f"{where} was measured {as_of}, more than "
                      f"{LOOP_RESERVE_MAX_AGE.days} days ago")
    if measured - now > timedelta(hours=1):
        return None, f"{where}.as_of is ahead of the clock"
    return block, f"measured: median of {fires} eval runner fire(s), as of {as_of}"


def account(tree: Path, limits: dict, now: datetime,
            fires: tuple[int, int], improve: tuple[int, int] = (0, 0),
            since: datetime | None = None,
            improve_started: list | None = None,
            eval_started: list | None = None,
            improve_by_kind: dict | None = None,
            improve_in_flight: dict | None = None,
            improve_fires: list | None = None,
            loop_reserve: bool = True) -> dict:
    """{spent, pending, runs, fires, recent, reservation, cap, account_used,
    week_elapsed, improve_fires, improve_charge, improve_covered, eval_inside}
    for the window from `since` (default `window_start`) up to `now`, given
    `fires`, a pair: the successful fires of that window and of the
    last `PENDING_FULL_HOLD`. An ingested run is matched to a fire by its run
    id's timestamp (the fire workflow stamps it at fire time), so a run from
    the last `PENDING_FULL_HOLD` frees one recent fire and runs older than
    that free old fires; the unresulted recent fires are held in full and the
    rest are charged `per_run_overrun`. `account_used` and `week_elapsed`
    are `account_reading` of the same runs' newest meter snapshot, None when
    there is no usable one; `account_used` is the reading plus `account_carried`,
    the use before a reset the calendar lacks (`reset_carry`; 0.0 without one).
    `improve` is the same pair for the improve
    fires among them: each is charged `improve_charge` for the whole window
    and is never matched against ingested runs, except that `improve_started`,
    their start times, lets those that started `IMPROVE_MAX_RUN` or more
    before the newest usable snapshot (`improve_covered` of them) be held
    together at no more than its account-wide `account_used`, less
    `eval_inside`, the measured deltas of the ingested runs inside that
    reading. `committed` is spent plus pending, or no more than `bound`, what
    the newest usable reading bounds the evals' committed use at (None
    without one; module docstring, 2026-11-01). `eval_started`, the start
    times of the window's successful eval fires (improve fires left out),
    lets the bound charge only the fires the reading cannot hold: those
    started less than `PENDING_FULL_HOLD` before it with no ingested run
    (module docstring, 2026-11-01 fires without results).
    `improve_by_kind` and `improve_in_flight`, dicts keyed by improve mode
    (`improve_kind_counts`), are the successful and the not-completed
    improve fires of each kind, stored for `improve_cap` only (#572).
    `cap` is `weekly_cap` less the loop reserve (`loop_reserve_fraction`,
    module docstring, 2026-11-15), with `cap_configured` and `loop_reserve`
    kept beside it; `loop_reserve=False` (the dashboard page, which must still
    build when the file is stale) leaves the cap as configured and the
    reserve 0. `eval_routine_per_fire` and `eval_routine_source` are the
    routine session's per-run charge and where it came from (`eval_routine`).
    `improve_fires`, one {mode, target, started} per successful improve fire
    of the window (`improve_details`; as many as `improve`'s count), lets each
    be matched to its cost record (`match_fires`, #577): a matched fire is
    charged `record_charge` in `spent`, like an ingested eval run, and in the
    reading bound is inside the reading when it started `IMPROVE_MAX_RUN` or
    more before it, charged in full after it; the unmatched keep
    `improve_charge`."""
    try:
        fires_7d, fires_24h = fires
        improve_7d, improve_24h = improve
    except (TypeError, ValueError):
        raise GuardError("fire counts are not a pair") from None
    for count in (fires_7d, fires_24h, improve_7d, improve_24h):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise GuardError("fire count is not a non-negative integer")
    # Improve fires are among the fires; they never produce routine-results.
    fires_7d = max(0, fires_7d - improve_7d)
    fires_24h = max(0, fires_24h - improve_24h)
    if eval_started is not None and (
            not isinstance(eval_started, list)
            or any(not isinstance(start, datetime) or start.tzinfo is None
                   for start in eval_started)):
        raise GuardError("eval fire start times are not aware datetimes")
    if improve_fires is not None and (
            not isinstance(improve_fires, list) or len(improve_fires) != improve_7d
            or any(not isinstance(f, dict) or f.get("mode") not in IMPROVE_MODES
                   or not isinstance(f.get("target"), str)
                   or not isinstance(f.get("started"), datetime)
                   or f["started"].tzinfo is None for f in improve_fires)):
        raise GuardError("improve fire details do not match the improve count")
    if improve_started is not None and (
            not isinstance(improve_started, list)
            or any(not isinstance(start, datetime) or start.tzinfo is None
                   for start in improve_started)):
        raise GuardError("improve start times are not aware datetimes")
    kinds = []
    for given in (improve_by_kind, improve_in_flight):
        given = {} if given is None else given
        if not isinstance(given, dict) or any(
                mode not in IMPROVE_MODES or isinstance(count, bool)
                or not isinstance(count, int) or count < 0
                for mode, count in given.items()):
            raise GuardError("improve counts by kind are not non-negative integers")
        kinds.append({mode: given.get(mode, 0) for mode in IMPROVE_MODES})
    # The file's points a week are at the usual rate; the limits may count part of
    # this week at less (`rate_periods`).
    week = account_week.scheduled_week_start(now)
    reserved, reserve_note = reserve_loop_jobs(tree, limits, now) if loop_reserve else (0.0, "")
    reserved *= account_week.mean_rate_share(week, week + WINDOW)
    routine, routine_source = eval_routine(tree, now)
    per_fire = routine["points_per_fire"] / 100 if routine else limits["per_run_overrun"]
    if routine is None:
        routine_source = f"configured per_run_overrun, as a fallback: {routine_source}"
    limits = {**limits, ROUTINE_CHARGE: per_fire}
    if since is None:
        since = window_start(now)
    runs = ingested_runs(tree, now, since)
    reserve = budget_file.run_reservation(limits)
    spent = sum(run_cost(run_dir, limits) for run_dir in runs)
    unresulted = max(0, fires_7d - len(runs))
    # A run id stamped after `now` (a clock ahead) counts as recent too, as
    # in ingested_runs. More recent runs than recent fires (a manual run)
    # leave no recent fire unresulted, never a negative count.
    held_since = now - PENDING_FULL_HOLD
    recent_runs = sum(
        1 for run_dir in runs
        if _parse_stamp(RUN_ID_RE.fullmatch(run_dir.name).group("stamp"))
        >= held_since)
    recent = max(0, min(fires_24h - recent_runs, unresulted))
    # A fire with no cost record is charged at the share now in force: for one from
    # just before a rate period ends that is the larger charge, never the smaller.
    unit = improve_charge(tree, limits, allowance_points.current_table(now))
    charge = unit * account_week.rate_share(now)
    used, elapsed = account_reading(runs, now)
    # What `used` holds beyond the reading itself (`reset_carry`), so a text
    # can say so instead of showing the sum as a reading.
    carried = reset_carry(runs) if used is not None else 0.0
    # Match each improve fire to its measured cost record (#577).
    matched = []
    if improve_fires:
        for fire_row, found in match_fires(improve_fires, improve_records(tree)):
            cost = None if found is None else record_charge(found, limits, unit)
            if cost is not None:
                matched.append((fire_row["started"],
                                cost * account_week.rate_share(fire_row["started"])))
        unmatched = sorted(row["started"] for row in improve_fires)
        for started, _ in matched:
            unmatched.remove(started)
        improve_started = unmatched
        improve_7d -= len(matched)
    spent += sum(cost for _, cost in matched)
    covered = 0
    eval_inside = 0.0
    matched_outside = 0.0
    if used is not None and matched:
        at = newest_snapshot(runs)[0]
        for started, cost in matched:
            if started + IMPROVE_MAX_RUN <= at:
                # Finished inside the reading, and already charged in `spent`.
                eval_inside += cost
            else:
                matched_outside += cost
    if improve_started and used is not None:
        # `account_reading` accepted the newest snapshot, so there is one.
        at = newest_snapshot(runs)[0]
        covered = min(improve_7d,
                      sum(1 for start in improve_started if start + IMPROVE_MAX_RUN <= at))
        # Already charged in `spent` (module docstring, 2026-10-28).
        eval_inside += sum(delta_inside(run_dir, at) for run_dir in runs)
    improve_held = (improve_7d - covered) * charge + (
        min(covered * charge, max(0.0, used - eval_inside)) if covered else 0.0)
    eval_pending = recent * reserve + (unresulted - recent) * limits["per_run_overrun"]
    pending = eval_pending + improve_held
    # The reading bounds what is committed (module docstring, 2026-11-01).
    bound = None
    if used is not None:
        at = newest_snapshot(runs)[0]
        outside = 0.0
        for run_dir in runs:
            if not inside_reading(run_dir, at):
                outside += run_cost(run_dir, limits)
            elif _parse_stamp(RUN_ID_RE.fullmatch(run_dir.name).group("stamp")) \
                    + PENDING_FULL_HOLD > at and not ended_before(run_dir, at):
                # Maybe still running at the reading: its last call is after it.
                outside += limits["per_run_overrun"]
        late_pending = eval_pending
        if eval_started is not None:
            # A fire that started `PENDING_FULL_HOLD` or more before the
            # reading has finished (or stopped) inside it, results or not.
            cut = at - PENDING_FULL_HOLD
            late_runs = sum(
                1 for run_dir in runs
                if _parse_stamp(RUN_ID_RE.fullmatch(run_dir.name).group("stamp")) >= cut)
            late = max(0, sum(1 for start in eval_started if start >= cut) - late_runs)
            late_recent = min(recent, late)
            late_pending = min(eval_pending, late_recent * reserve
                               + (late - late_recent) * limits["per_run_overrun"])
        bound = used + outside + late_pending + (improve_7d - covered) * charge \
            + matched_outside
    committed = spent + pending if bound is None else min(spent + pending, bound)
    # One limit (the owner, 2026-11-01, "Unify the limit"): the in-run stop is
    # also a fire limit, so no fire starts that the stop would end at once.
    stop_left = None if bound is None else limits["stop_when_account_above"] - bound
    # Finished (IMPROVE_MAX_RUN or more ago) but newer than the reading, so
    # still held in full until an ingested run brings a newer snapshot.
    finished = 0
    if improve_started:
        finished = min(improve_7d - covered, max(0, sum(
            1 for start in improve_started if start + IMPROVE_MAX_RUN <= now) - covered))
    hold = ahead_of_pace(used, elapsed, limits)
    exception = budget_file.pace_exception(limits, now)
    cap = max(0.0, limits["weekly_cap"] - reserved)
    # Cap exception (module docstring): over at the first sign of a reset.
    past_cap = budget_file.cap_exception(limits, now) and not reset_carry(runs)
    eval_stop = budget_file.eval_account_stop(limits, now) if past_cap \
        else limits["stop_when_account_above"]
    return {"session_hold": session_hold(runs, limits, now),
            "pace_hold": hold,
            "evals_held": evals_held(used, elapsed, limits, now),
            "pace_probe": hold and pace_probe(used, recent, eval_started, now)
            and not stale_ahead(runs, limits, now)
            # Under the exception the probe pays the cap like any eval fire.
            and (not exception or past_cap or cap - committed + EPSILON >= reserve),
            "spent": spent, "pending": pending, "committed": committed,
            "bound": bound, "stop_left": stop_left,
            "cap_window": past_cap, "cap_exception": past_cap and bound is not None,
            "improve_exception": past_cap and bound is not None
            and budget_file.improve_exception(limits, now),
            "eval_stop": eval_stop,
            "eval_stop_left": None if bound is None else eval_stop - bound,
            "stop": limits["stop_when_account_above"], "runs": len(runs),
            "fires": fires_7d, "recent": recent, "reservation": reserve,
            "cap": cap,
            "cap_configured": limits["weekly_cap"], "loop_reserve": reserved,
            "loop_reserve_note": reserve_note,
            "eval_routine_per_fire": per_fire, "eval_routine_source": routine_source,
            "account_used": used, "account_carried": carried, "week_elapsed": elapsed,
            "improve_fires": improve_7d + len(matched), "improve_charge": charge,
            "improve_matched": len(matched),
            "improve_matched_cost": sum(cost for _, cost in matched),
            "improve_started_unmatched": list(improve_started or []),
            "improve_covered": covered, "eval_inside": eval_inside,
            "improve_finished": finished,
            "improve_finished_held": finished * charge,
            "improve_by_kind": kinds[0], "improve_in_flight": kinds[1]}


def on_demand_used(tree: Path, limits: dict, now: datetime, rows: list) -> float:
    """What evals have used, as a fraction of the allowance, since the
    account's SCHEDULED weekly reset (`rows`: the fire runs of at least the
    last seven days): the ingested runs, the improve fires at their recorded
    or estimated cost, and the fires still without results. Counted from the
    scheduled reset, not `window_start`, so a reset pressed by hand gives no
    second allowance. Draft and scaffold fires are not evals and are left out."""
    since = account_week.scheduled_week_start(now)
    evals = [row for row in rows if isinstance(row, dict)
             and not OTHER_TITLE_RE.match(str(row.get("display_title") or ""))]
    started = eval_fire_starts(evals, now, since)
    improve = improve_counts(rows, now, since)
    recent = sum(1 for start in started if start >= now - PENDING_FULL_HOLD)
    state = account(tree, limits, now, (len(started) + improve[0], recent + improve[1]),
                    improve, since, improve_starts(rows, now, since), eval_started=started,
                    improve_fires=improve_details(rows, now, since), loop_reserve=False)
    return state["spent"] + state["pending"]


def with_on_demand(state: dict, limit: float, used: float) -> dict:
    """`state` with the on-demand limit (evals/on-demand.yml) in force:
    `limit` and `used` are fractions of the weekly allowance. `room`, and so
    `fits` and `check`, then never pass it for an eval or improve fire, and
    neither the pace probe nor the refresh fire goes past it."""
    held = {"limit": limit, "used": used}
    probe = bool(state.get("pace_probe")) \
        and limit - used + EPSILON >= state["reservation"]
    return {**state, "on_demand": held, "pace_probe": probe}


def on_demand_left(state: dict, mode: str | None) -> float | None:
    """What the on-demand limit leaves for a fire of `mode`, or None when it
    does not apply: no limit in force, or a draft or scaffold fire."""
    held = state.get("on_demand")
    if held is None or mode in OTHER_MODES:
        return None
    return held["limit"] - held["used"]


def improve_numbers(state: dict, mode: str) -> tuple:
    """(allowed, used, mine) for the improve cap (#572): the fires the share
    allows (None when `improve_charge` is not positive: every measured cost
    was zero, so the share sets no limit), the fires of both kinds counted,
    successful or not completed, and those of `mode`'s kind. A hand-built
    state without the counts reads as none used."""
    charge = state["improve_charge"]
    allowed = None if charge <= 0 else math.floor(
        IMPROVE_WEEKLY_SHARE * state["cap"] / charge + EPSILON)
    by_kind = state.get("improve_by_kind") or {}
    in_flight = state.get("improve_in_flight") or {}
    used = sum(by_kind.get(m, 0) + in_flight.get(m, 0) for m in IMPROVE_MODES)
    mine = by_kind.get(mode, 0) + in_flight.get(mode, 0)
    return allowed, used, mine


def improve_cap(state: dict, mode: str) -> bool:
    """Whether one more fire of improve `mode` may go under the improve cap
    (#572, module docstring): fewer than the share allows are counted, or
    none of its own kind is (the per-kind floor of one per account week).
    Never while the pace hold holds: the pace exception is for evals only.
    No cap under the improve exception (module docstring, "Cap exception").
    The guard's `check` and the weekly planner both call this."""
    if state.get("improve_exception"):
        return True
    if state.get("pace_hold"):
        return False
    allowed, used, mine = improve_numbers(state, mode)
    return allowed is None or used < allowed or mine == 0


def pace_held(state: dict, mode: str | None = None) -> bool:
    """Whether the pace hold refuses a fire of `mode`: `evals_held` for an
    eval fire, `pace_hold` for any other and when no mode is given. An
    improve fire under the improve exception is not held."""
    if mode in IMPROVE_MODES and state.get("improve_exception"):
        return False
    held = bool(state.get("pace_hold"))
    return held and (mode != "eval" or bool(state.get("evals_held", held)))


def room(state: dict, mode: str | None = None) -> float:
    """The points left now for a fire of `mode`: `_loop_room`, and never more
    than the on-demand limit leaves (`on_demand_left`), under any exception."""
    left = _loop_room(state, mode)
    asked = on_demand_left(state, mode)
    return left if asked is None else min(left, asked)


def _loop_room(state: dict, mode: str | None = None) -> float:
    """The points left now: the cap less what is committed, where committed is
    spent plus pending, never more than the account reading's `bound` when
    there is one (`account`; module docstring, 2026-11-01). Never more than
    `stop_left`, what the account has below `stop_when_account_above` once the
    bound is counted (one limit for fires and runs, the owner, 2026-11-01). However
    far the account is behind its pace, that adds nothing (module docstring,
    "No late-week exception"). It is taken from the state's spent and pending
    here, not from its `committed`, so a state built or changed by hand stays
    consistent. The weekly planner (scripts/plan_week.py) spends it at each
    fire's historical cost. `mode` "eval" applies the pace exception (module
    docstring): no hold. Under the cap exception the room is what the account
    has below that exception's own stop, and no cap."""
    if (mode == "eval" and state.get("cap_exception")) \
            or (mode in IMPROVE_MODES and state.get("improve_exception")):
        return min(state["eval_stop_left"], 0.0) if pace_held(state, mode) \
            else state["eval_stop_left"]
    committed = state["spent"] + state["pending"]
    if state.get("bound") is not None:
        committed = min(committed, state["bound"])
    left = state["cap"] - committed
    if state.get("stop_left") is not None:
        left = min(left, state["stop_left"])
    if pace_held(state, mode):
        # Ahead of pace, or no reading: nothing for the loop (Pace hold).
        left = min(left, 0.0)
    return left


def fits(state: dict, mode: str | None = None) -> int:
    """How many more fires, each reserved in full, fit: the largest n with
    n * reservation <= `room` (within EPSILON)."""
    if state.get("session_hold") or pace_held(state, mode):
        return 0
    left = room(state, mode) + EPSILON
    if left < state["reservation"]:
        return 0
    # Counted by comparison, not trusted from a float quotient alone.
    count = int(left // state["reservation"])
    while (count + 1) * state["reservation"] <= left:
        count += 1
    while count and count * state["reservation"] > left:
        count -= 1
    return count


def count_successful_fires(repo: str, since: datetime, token: str,
                           api: str = "https://api.github.com",
                           opener=urllib.request.urlopen, sleep=time.sleep) -> int:
    """Successful runs of routine-eval-fire.yml created at or after `since`:
    isolated so tests never make the call. `improve_outcomes.github_get`
    retries a passing fault; any failure left is a GuardError carrying at most
    the HTTP status code."""
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo or ""):
        raise GuardError("repository name is missing or malformed")
    query = urllib.parse.urlencode({
        "created": ">=" + since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "success", "per_page": "1"})
    try:
        doc = improve_outcomes.github_get(
            f"/repos/{repo}/actions/workflows/{FIRE_WORKFLOW}/runs?{query}",
            token, api=api, opener=opener, sleep=sleep)
    except improve_outcomes.EvidenceError as exc:
        raise GuardError(str(exc)) from None
    if doc is None:
        raise GuardError("the GitHub API answered 404")
    total = doc.get("total_count") if isinstance(doc, dict) else None
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise GuardError("the workflow runs API answered without a run count")
    return total


def describe(state: dict) -> str:
    """One non-identifying line, in points (percent of the weekly allowance)."""
    def points(value):
        return f"{value * 100:.1f}"
    hold_hours = f"{PENDING_FULL_HOLD.total_seconds() / 3600:g}"
    line = (f"weekly eval allowance: spent {points(state['spent'])} points over "
            f"{state['runs']} ingested run(s), pending {points(state['pending'])} "
            f"points over {max(0, state['fires'] - state['runs'])} fire(s) without "
            f"results ({state['recent']} from the last {hold_hours}h held in full), this run reserves {points(state['reservation'])}, cap "
            f"{points(state['cap'])} ("
            + (f"{points(state['cap_configured'])} configured less "
               f"{points(state['loop_reserve'])} reserved for the loop's automatic jobs"
               + (f", {state['loop_reserve_note']}" if state.get("loop_reserve_note") else "") + "; "
               if "cap_configured" in state else "")
            + "since the account's weekly reset, at most 7 days)")
    if state.get("on_demand"):
        held = state["on_demand"]
        line += (f"; EVALS ONLY WHEN NEEDED: {points(held['used'])} of this week's "
                 f"{points(held['limit'])} points used (evals/on-demand.yml)")
    if "eval_routine_source" in state:
        line += (f"; each run priced from its own calls also charged "
                 f"{state['eval_routine_per_fire'] * 100:.2f} points for its routine session, at the usual rate "
                 f"({state['eval_routine_source']})")
    if state.get("improve_fires"):
        line += (f"; {state['improve_fires']} improve fire(s) held at "
                 f"{points(state['improve_charge'])} points each")
        if state.get("improve_matched"):
            line += (f", {state['improve_matched']} matched to a cost record and "
                     f"charged their measured {points(state['improve_matched_cost'])} "
                     f"points instead")
        if state.get("improve_covered"):
            line += (f"; {state['improve_covered']} of them finished before the "
                     f"account reading, so held at most at its "
                     f"{points(state['account_used'])} points")
            if state.get("eval_inside"):
                line += (f" less {points(state['eval_inside'])} already charged "
                         f"to eval runs inside it")
    if state.get("improve_finished"):
        line += (f"; {state['improve_finished']} finished after it, held in full "
                 f"until a newer reading")
    if "improve_charge" in state:
        allowed, used, _ = improve_numbers(state, IMPROVE_MODES[0])
        line += (f"; improve cap {'none' if allowed is None else allowed}, "
                 f"used {used}")
    if state.get("pace_hold"):
        line += (("; PACE HOLD: no fire goes" if pace_held(state, "eval") else
                  "; PACE HOLD: only eval "
                  + ("and improve " if state.get("improve_exception") else "")
                  + "fires go (evals_ahead_of_pace_until)")
                 + (" but one pace probe, to bring a reading"
                    if state.get("pace_probe") else ""))
    if state.get("cap_exception"):
        line += (f"; CAP EXCEPTION: eval {'and improve ' if state.get('improve_exception') else ''}"
                 "fires may pass the cap while the account is under "
                 f"{points(state['eval_stop'])}%, {points(max(0.0, state['eval_stop_left']))} "
                 "points left (evals_past_weekly_cap)")
    used = state.get("account_used")
    if used is not None:
        carried = state.get("account_carried") or 0.0
        reading = (f" (the {points(used - carried)}% reading plus the {points(carried)}% "
                   f"before a reset the calendar lacks, added back)" if carried else "")
        return (f"{line}; account at {points(used)}%{reading} with "
                f"{points(state.get('week_elapsed') or 0.0)}% of its week gone"
                + (f"; the account reading bounds committed use at "
                   f"{points(state['bound'])} points, "
                   f"{points(max(0.0, state['stop_left']))} below the "
                   f"{points(state['stop'])}% stop"
                   if state.get("bound") is not None else ""))
    return f"{line}; no recent account reading"


def check(state: dict, mode: str = "eval") -> str | None:
    """None when one more fire, reserved in full (an improve fire at
    `improve_charge`), stays within the cap and, for an improve mode, the
    improve cap (#572); otherwise the one refusal line `main` prints. A 5-hour
    window at its stop (`session_hold`, #921) refuses every mode first."""
    if state.get("session_hold"):
        return SESSION_REFUSAL
    if pace_held(state, mode):
        # Only the pace probe goes: an eval fire, to bring a reading.
        return None if mode == "eval" and state.get("pace_probe") else PACE_REFUSAL
    if mode in IMPROVE_MODES:
        if not improve_cap(state, mode):
            allowed, used, mine = improve_numbers(state, mode)
            return IMPROVE_CAP_REFUSAL.format(allowed=allowed, used=used, mine=mine)
        return None if room(state, mode) + EPSILON >= state["improve_charge"] else REFUSAL
    # Only an eval fire's ingested results carry a meter snapshot.
    return None if fits(state, mode) >= 1 or (mode == "eval" and refresh(state)) else REFUSAL


def refresh(state: dict) -> bool:
    """Whether one eval fire may go only to bring a newer meter snapshot.

    Improve fires that finished after the newest snapshot keep their full
    charge until an ingested run brings a newer one, and only eval fires
    bring one. On 2026-10-27 two refused improve fires held 21 points that
    way, which left 3.1 points of room against a 3.5-point eval reservation:
    no fire could go, so no snapshot could come, for the rest of the week.
    So an eval fire goes when it fits with those finished fires left out,
    and no eval fire from the last `PENDING_FULL_HOLD` is still without
    results. Its own reservation is held in full, and the in-run stop
    still bounds it."""
    asked = on_demand_left(state, "eval")
    if asked is not None and asked + EPSILON < state["reservation"]:
        return False  # a refresh fire is an eval like any other
    if pace_held(state, "eval"):
        # Held: only the pace probe, when there is no reading at all.
        return bool(state.get("pace_probe"))
    if state.get("pace_hold"):
        # Ahead of the line under the pace exception: evals get the cap and
        # no more, and this fire may pass it. The probe brings a reading.
        return False
    if not state.get("improve_finished") or state.get("recent"):
        return False
    # A reading at or past the in-run stop: the fire would stop at once.
    if state.get("account_used") is not None and state.get("stop") is not None \
            and state["account_used"] >= state["stop"]:
        return False
    left = room(state, "eval") + state["improve_finished_held"] + EPSILON
    return left >= state["reservation"]


def _live_fires(now: datetime, since: datetime | None = None) -> tuple[int, int]:
    """(successful fires since `since`, default seven days before `now`; in
    the last `PENDING_FULL_HOLD`)."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    api = os.environ.get("GITHUB_API_URL") or "https://api.github.com"
    return (count_successful_fires(repo, since or now - WINDOW, token, api=api),
            count_successful_fires(repo, now - PENDING_FULL_HOLD, token, api=api))


def improve_counts(runs: list, now: datetime,
                   since: datetime | None = None) -> tuple[int, int]:
    """(successful improve and guidance-improve fires since `since`, default
    seven days before `now`; in the last `PENDING_FULL_HOLD`) among the runs
    API's rows."""
    since = since or now - WINDOW
    fires = [f for f in improve_outcomes.charged_fires(runs) if f["conclusion"] == "success"]
    return (sum(1 for f in fires if f["started"] >= since),
            sum(1 for f in fires if f["started"] >= now - PENDING_FULL_HOLD))


def improve_starts(runs: list, now: datetime,
                   since: datetime | None = None) -> list[datetime]:
    """The `started` times of the successful improve and guidance-improve
    fires since `since` (default seven days before `now`) among the runs
    API's rows."""
    since = since or now - WINDOW
    return [f["started"] for f in improve_outcomes.charged_fires(runs)
            if f["conclusion"] == "success" and f["started"] >= since]


def improve_kind_counts(runs: list, now: datetime, since: datetime | None = None,
                        own_id: int | None = None) -> tuple:
    """({mode: successful fires}, {mode: fires not completed}) of each
    improve mode since `since` (default seven days before `now`) among the
    runs API's rows, for the improve cap (#572). A not-completed fire counts
    only when its run id is lower than `own_id`, the caller's own run
    (GITHUB_RUN_ID), so the guard never counts itself and of two fires
    dispatched together the earlier goes; with no `own_id` (the planner)
    every not-completed fire counts. Its window is the success count's."""
    since = since or now - WINDOW
    by_kind = {mode: 0 for mode in IMPROVE_MODES}
    in_flight = {mode: 0 for mode in IMPROVE_MODES}
    for fire in improve_outcomes.charged_fires(runs):
        if fire["started"] < since:
            continue
        mode = "improve" if "skill" in fire else "guidance-improve"
        if fire["status"] not in (None, "completed"):
            if own_id is None or fire["id"] < own_id:
                in_flight[mode] += 1
        elif fire["conclusion"] == "success":
            by_kind[mode] += 1
    return by_kind, in_flight


def _live_improve_runs(now: datetime) -> list:
    """The fire runs of the last seven days, fetched once."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    api = os.environ.get("GITHUB_API_URL") or "https://api.github.com"
    try:
        runs = improve_outcomes.fetch_fire_runs(
            repo, token, now - WINDOW,
            get=lambda path, tok, **kw: improve_outcomes.github_get(path, tok, api=api, **kw))
    except improve_outcomes.EvidenceError as exc:
        raise GuardError(str(exc)) from None
    return runs


def improve_details(runs: list, now: datetime,
                    since: datetime | None = None) -> list[dict]:
    """{mode, target, started} of each successful improve and guidance-improve
    fire since `since` (default seven days before `now`) among the runs API's
    rows, oldest first, for matching to cost records (#577)."""
    since = since or now - WINDOW
    return [{"mode": "improve" if "skill" in f else "guidance-improve",
             "target": f["skill"] if "skill" in f else f["section"],
             "started": f["started"]}
            for f in improve_outcomes.charged_fires(runs)
            if f["conclusion"] == "success" and f["started"] >= since]


def eval_fire_starts(runs: list, now: datetime,
                     since: datetime | None = None) -> list[datetime]:
    """The start times of the successful fires since `since` (default seven
    days before `now`) among the runs API's rows that are not improve or
    guidance-improve fires."""
    since = since or now - WINDOW
    improve_ids = {f["id"] for f in improve_outcomes.charged_fires(runs)}
    starts = []
    for run in runs:
        if not isinstance(run, dict) or run.get("conclusion") != "success" \
                or run.get("id") in improve_ids:
            continue
        started = improve_outcomes.parse_time(run.get("run_started_at")) \
            or improve_outcomes.parse_time(run.get("created_at"))
        if started is not None and started >= since:
            starts.append(started)
    return starts


def _own_run_id() -> int | None:
    """This run's id (GITHUB_RUN_ID), or None outside Actions or when it is
    not a number; then every not-completed fire counts, this one included:
    the safe direction."""
    value = os.environ.get("GITHUB_RUN_ID", "")
    return int(value) if value.isdigit() else None


def _live_improve_both(now: datetime, since: datetime | None = None):
    """(`improve_counts`, `improve_starts`, `eval_fire_starts`,
    `improve_kind_counts`, `improve_details`) of one fetch of the fire runs."""
    runs = _live_improve_runs(now)
    return (improve_counts(runs, now, since), improve_starts(runs, now, since),
            eval_fire_starts(runs, now, since),
            improve_kind_counts(runs, now, since, _own_run_id()),
            improve_details(runs, now, since))


def print_units(tree: Path) -> int:
    """Print how `IMPROVE_FIRE_UNITS` follows from the records under `tree`
    (#577): the eval-run mean, each measuring record's ratio, the percentile
    or maximum, and the contaminated brackets. Exit 1 when it cannot be made."""
    records = improve_records(tree)
    eval_dollars = eval_run_dollars(tree)
    if not eval_dollars:
        print("no priced eval runs: units cannot be computed")
        return 1
    result = recompute_improve_units(records, eval_dollars)
    print(f"mean eval run: ${eval_dollars!r}")
    print(f"{result['records']} improve cost record(s), {result['measured']} measured "
          f"(a record with no trial measured nothing)")
    for record in records:
        if record["stage_reached"] == "none":
            continue
        dollars, complete = record_dollars(record)
        flag = "" if bracket_clean(record) else " [bracket contaminated: low busy/span]"
        flag += "" if complete else " [dollars a floor: unpriced calls]"
        print(f"  {record['run_id']} {record['mode']} {record['target']}: ${dollars!r} = "
              f"{dollars / eval_dollars!r} units{flag}")
    if result["units"] is None:
        print("no measured record: units cannot be computed")
        return 1
    print(f"IMPROVE_FIRE_UNITS = {result['units']!r} ({result['basis']} of "
          f"{result['measured']}); {result['units']:.1f} units")
    return 0


def live_state(tree: Path, limits: dict, now: datetime, fire_count=None,
               improve_count=None, improve_starts=None, eval_starts=None,
               improve_kinds=None, improve_details=None) -> dict:
    """`account` for `now` with the fires read live from the GitHub API
    (GITHUB_REPOSITORY, GH_TOKEN), as `check` and `fits` see it; `main`'s
    stand-ins replace the API in tests. scripts/loop_status.py reads the
    guard's state through this, so the status page never recomputes it.
    Raises GuardError when the spend cannot be read."""
    since = window_start(now)
    fires = fire_count(now) if fire_count else _live_fires(now, since)
    if improve_count:
        improve = improve_count(now)
        started = improve_starts(now) if improve_starts else None
        evals = eval_starts(now) if eval_starts else None
        by_kind, in_flight = improve_kinds(now) if improve_kinds else (None, None)
        details = improve_details(now) if improve_details else None
    else:
        # One fetch feeds the counts and the start times.
        improve, started, evals, (by_kind, in_flight), details = _live_improve_both(
            now, since)
    return account(tree, limits, now, fires, improve, since, started,
                   eval_started=evals, improve_by_kind=by_kind,
                   improve_in_flight=in_flight, improve_fires=details)


def apply_on_demand(state: dict, root: Path, tree: Path, limits: dict, now: datetime,
                    rows: list) -> dict:
    """`state` under `root`'s evals/on-demand.yml: unchanged in continuous
    mode, else `with_on_demand` at the week's limit. A roster history that
    cannot be read (a shallow checkout) keeps the ordinary limit; a policy
    that cannot be read is a GuardError, which refuses every fire."""
    import on_demand  # noqa: PLC0415 - it imports plan_week, which imports this
    try:
        policy = on_demand.load_policy(root)
        if not policy.on:
            return state
        try:
            models = on_demand.new_models(policy, root)
        except on_demand.OnDemandError as exc:
            print(f"::warning::allowance guard: {exc}; the ordinary on-demand limit applies")
            models = []
    except on_demand.OnDemandError as exc:
        raise GuardError(str(exc)) from None
    return with_on_demand(state, on_demand.weekly_limit(policy, models, now) / 100,
                          on_demand_used(tree, limits, now, rows))


def main(argv: list[str] | None = None, now: datetime | None = None,
         fire_count=None, improve_count=None, improve_starts=None,
         eval_starts=None, improve_kinds=None, improve_details=None,
         fire_rows=None) -> int:
    """`fire_count` and `improve_count`, functions of `now` returning
    `(fires_7d, fires_24h)` (all fires, and the improve fires among them),
    stand in for the API in tests, and `improve_starts`, a function of `now`
    returning the improve fires' start times (used with `improve_count`), and
    `improve_kinds`, one returning `improve_kind_counts`' pair (none counted
    when it is not given), and `improve_details`, one returning `improve_details`'
    rows (no fire is matched to a cost record when it is not given)."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    # `hold` (2026-11-21): only whether the pace hold is on, from the results
    # tree alone, with no GitHub API call, for loop jobs fired outside this
    # repository (_agent-guidance's fleet-worker-fire.yml, the Loop worker).
    parser.add_argument("command", choices=("check", "fits", "units", "hold"))
    parser.add_argument("--results-tree", type=Path, required=True,
                        help="a checkout of persistent/eval-results")
    parser.add_argument("--budget", type=Path, default=None,
                        help="the budget file (default: evals/budget.yml)")
    parser.add_argument("--on-demand", type=Path, default=None, metavar="ROOT",
                        help="a full checkout of this repository: apply its "
                             "evals/on-demand.yml weekly limit to eval and improve fires")
    # Every mode routine-eval-fire.yml passes: draft was missing until
    # 2026-10-27, so argparse refused every draft fire at this step.
    parser.add_argument("--mode", choices=("eval", "scaffold", "draft", *IMPROVE_MODES),
                        default="eval",
                        help="the fire's mode: an improve or guidance-improve fire "
                             "needs room for improve_charge and a slot under the "
                             "improve cap")
    args = parser.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    if args.command == "units":
        return print_units(args.results_tree)
    if args.command == "hold":
        try:
            limits = budget_file.load_budget(args.budget)
            runs = ingested_runs(args.results_tree, now)
            used, elapsed = account_reading(runs, now)
        except (GuardError, budget_file.BudgetError) as exc:
            print(f"::error::allowance guard: {exc}; refusing")
            return 1
        # No usable reading holds too (fail safe); the eval lane's pace probe
        # brings one. This command counts no fire in flight, so under the
        # improve exception it stops at the plain account stop, below the
        # exception's own.
        held = ahead_of_pace(used, elapsed, limits)
        if held and used is not None and budget_file.improve_exception(limits, now) \
                and not reset_carry(runs) and used < limits["stop_when_account_above"]:
            held = False
        print(f"pace_hold={'true' if held else 'false'}")
        return 0
    try:
        limits = budget_file.load_budget(args.budget)
        state = live_state(args.results_tree, limits, now, fire_count, improve_count,
                           improve_starts, eval_starts, improve_kinds, improve_details)
        if args.on_demand is not None:
            state = apply_on_demand(state, args.on_demand, args.results_tree, limits, now,
                                    (fire_rows or _live_improve_runs)(now))
    except (GuardError, budget_file.BudgetError) as exc:
        # Fail closed: an unknown spend is never read as room to spend.
        print(f"::error::allowance guard: {exc}; refusing")
        return 1
    line = describe(state)
    print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### Weekly allowance guard\n\n- {line}\n")
    if args.command == "fits":
        print(f"fires={fits(state)}")
        return 0
    refusal = check(state, args.mode)
    if refusal is not None:
        print(refusal)
        return REFUSED_EXIT
    if pace_held(state, args.mode):
        print("allowed as the pace probe: its results bring an account reading")
    elif args.mode not in IMPROVE_MODES and fits(state, args.mode) < 1:
        print("allowed as the one refresh fire: its results bring a newer account reading")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
