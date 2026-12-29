# ADR 0018: Fade the catch-up forecast's basis window at its old edge

- **Status:** accepted (2026-12-05).
- **Deciders:** the owner, 2026-12-05: the loop guard forecasts on the AI usage
  dashboard were "still too jumpy" after the basis window
  ([#1180](https://github.com/Adam-S-Daniel/skills-evals/pull/1180)) replaced
  the extrapolated current week.

This repository starts without the forecast (ADR 0020), so the files named
below are not here. The record is kept for its reasoning.

## Context

`scripts/forecast_catch_up.py` measures each rate it takes from past data
over a basis window (`evals/forecast.yml`, 28 days by default): the non-eval
meter rate, the pace-hold replay of whole allowance weeks, dollars per point,
improve runs and arrivals. `loop_status.py collect` reruns it every 15
minutes, and the page shows the catch-up date it gives.

Replaying the forecast hourly over 2026-11-27 to 12-05 with the inputs it had
at each hour (results tree at that commit, meter readings up to that hour,
the same gates throughout) showed the catch-up date moving by up to 123 days
in one hour, 661 days in all, with the eval capacity between 9.7 and 14.8
points a week. The big steps had five causes:

1. **A hard edge.** A burst of use counts in full for 28 days, then leaves
   the rate between one reading and the next (the 2026-11-02 evening took
   the non-eval rate from 85 to 78 points a week overnight on 11-30).
2. **The Monday reset.** The replay took the newest four whole weeks, so each
   reset swapped one whole week in and another out (11-30 17:00: capacity
   10.4 to 11.9 points, catch-up 51 to 34 weeks).
3. **Arrivals ageing out.** One item leaving the window, and the eligible
   share of a kind with three items flipping from a third to none (12-03
   13:00: keep-up 7.6 to 6.1 points, 4.8 weeks).
4. **Real news.** New use, new improve records and new arrivals, which the
   forecast should show.
5. **A small room.** Catch-up weeks are the backlog over capacity less
   keep-up; with 2 to 8 points a week of room, every input's move is
   multiplied.

## Decision

Weigh past data by its age with a trapezoid instead of a box: weight 1 up to
`days − fade/2` back, then less in a straight line to 0 at `days + fade/2`
(`basis_weight`). The total weight is still `days`, so a window's length
means what it did. Every windowed rate uses it: each meter rise counts for
the mean weight between its two readings, each eval run, improve record,
measured run and arrival for its age's weight, and the days covered are the
weight summed over them.

The replay weighs each whole week by when it ended: in from 0 over the week
after it ends, then out over the fade (`replay_week_weight`), the weights
summing to about `days / 7`, and takes their weighted mean. A week that has
just ended weighs nothing yet, so no reset moves the mean at once.

New data is not faded in: it counts in full the moment it arrives, so a real
change shows as fast as before. The replay's week-long ramp in is the one
exception, and it only delays a week's shape, not its use, which the meter
rate already counts.

`evals/forecast.yml` sets the fade as a share of the window,
`basis_fade_share: 1` (a 28-day window fades over 28 days: full weight to 14
days back, none at 42). `--basis-fade-days` overrides it; 0 is the hard edge
and reproduces the old figures exactly. `loop_status.py` passes the fade to
the page as `basis_fade_days`.

## Replay

Hourly, 2026-11-27 00:00 to 12-05 15:00 UTC (208 times), the same gates
throughout; "biggest" is the largest move between two consecutive hours,
"total" the sum of every hour's move.

| Window, fade | Catch-up date, biggest | Catch-up date, total | Catch-up weeks, range | Capacity, biggest | Keep-up, biggest |
| --- | --- | --- | --- | --- | --- |
| 28, none (before) | 123 days | 661 days | 15.7 to 72.6 | 1.48 | 1.54 |
| 28, 7 days | 55 | 497 | 21.2 to 46.7 | 0.72 | 0.30 |
| 28, 14 days | 39 | 374 | 22.2 to 42.9 | 0.65 | 0.18 |
| **28, 28 days (chosen)** | **28** | **318** | **23.9 to 44.9** | **0.30** | **0.40** |
| 14, none | 35 | 424 | 12.1 to 29.3 | 1.62 | 0.07 |
| 14, 14 days | 34 | 271 | 16.3 to 26.5 | 1.79 | 0.03 |
| 56, none | 189 | 822 | 39.1 to 110.2 | 1.42 | 0.38 |
| 56, 56 days | 803 | 4344 | 56.7 to 334.4 | 0.26 | 0.86 |

Every 3 hours with the gates recomputed at each results commit (verdicts
changing too), the 28-day catch-up date's biggest move fell from 95 to 23
days and its total from 570 to 332; the 14-day one's total fell from 332 to
235.

What is left is mostly real: the 14-day window's biggest capacity step is a
burst of new use (11-30 13:00, non-eval +5.2 points a week), and the faded
28-day non-eval rate rose by the same 5.0 points as the hard one on the
12-04 evening's use.

## Consequences

- The default 28-day forecast holds steady across resets and old bursts and
  still moves at once on new use.
- Data reaches back up to one and a half windows (42 days at 28), though it
  weighs no more in total. A 56-day window reaches 84 days back, where
  keep-up was higher, and its room falls under a point a week at times: its
  inputs are steadier (capacity's biggest step 1.4 to 0.3 points), but its
  catch-up date, a backlog over almost nothing, swings more than before.
  That window's date means "not in sight", whatever the fade.
- The replay reads up to seven whole weeks instead of four.
- Cause 5 stays: when room is small, any change moves the date a lot. The
  page could say so instead of giving a date; that is a separate change.

## Alternatives considered

- **A longer hard window.** 56 days moved the date further (189 days in an
  hour) because each edge event still lands at once and the room is smaller.
- **Exponential decay.** No edge at all, but the newest data weighs the
  most, so a night's use moves the rate more than it does now, the weight
  never reaches 0 (the whole history is read), and "28 days" stops meaning a
  span.
- **A symmetric trapezoid (fading new data in too).** Steadier still, but a
  real change would show only over the fade, and the forecast should still
  move at once on real news.
- **Smoothing the output** (averaging the last few catch-up dates, or not
  moving the shown date by less than some step). Hides real changes as well
  as noise, needs state between collects, and leaves the causes in place.
- **The median week** in the replay. It was replaced by the mean before this
  because it jumps between middle weeks; a weighted mean is what makes the
  fade work.

## References

- [#1180](https://github.com/Adam-S-Daniel/skills-evals/pull/1180), the basis
  window this fades.
- `scripts/forecast_catch_up.py` `basis_weight`, `replay_week_weight`;
  `evals/forecast.yml` `basis_fade_share`.
- Tests: `test/issues/test_issue_forecast_catch_up.py` `FadedBasisWindow`.
