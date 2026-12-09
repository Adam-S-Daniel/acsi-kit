# Priced open questions about the self-improvement loop

Refreshed: 2026-12-08

Proposal 6 of the judgment-loop plan (skills-evals#1298, tracked in #1301): the
standing questions reviews keep raising, each with what is known, the cheapest
next test, its price and what it needs from the owner, so he picks from a list
instead of having to think of the question. The cross-check
`priced-questions-fresh` (evals/cross-checks.yml) opens an `agent-ready` issue
when the `Refreshed:` line above is more than 35 days old. To refresh: recompute
each "Known" figure from the sources named in its section, re-price the tests,
mark answered questions with their issue or PR, and set the date. Never restate
a rule's number here; link docs/rules.md.

Seven questions that five Nov 15 reviews raised again and again, each with the cheapest test and its price. 1 point = 1% of the weekly allowance. Price unit: one eval pair (two arms) costs about 0.063 points (mean 0.0313 per arm summary over the 1,074 run records that carry points, x 2). A Sonnet check of about 130k tokens costs about 0.02 points (a recorded Sonnet run of about 131k tokens: 0.0205 points). An Opus trace of about 200k tokens costs about 0.08 (0.02 x 200/130 x 2.6, the Opus-to-Sonnet pair cost ratio in the Nov 15 forecast). Rounded up below.

| Question | Known | Cheapest next test | Price (points) | Needs from the owner |
|---|---|---|---|---|
| 1. What does a verdict cost? | 17 verdicts; 154.5 points spent (9.1 each) | Cost per new verdict, week by week, from existing files | 0 | Nothing |
| 2. How many runs are thrown away? | 2,598 runs, $746 (43.5 points) discarded | Line up discards per week with merges to skills, fixtures and base.md | 0.1 | Nothing |
| 3. Why do subjects stay parked? | 38 of 67 subjects have no verdict | Run the catch-up forecast on today's data; name each subject's blocker | 0.1 | Nothing (skills-evals#1233 merged Dec 8) |
| 4. What can the usage count not see? | 2,351 local sessions, 12 cloud events | Count real cloud sessions for one week against recorded events | 0.1 | Nothing |
| 5. How well do evals stand for real work? | One prompt, no network, no judge calibration | Count skill calls in existing traces; rerun 10 tasks at real context size | 0.1, then 5.7 | Optional: label 30 transcripts |
| 6. Do auto-merged skill edits help? | 3 edits, 18 trials per side, none re-measured | Compare pass rates before and after each edit; 10 fresh pairs per skill | 1.9 | Nothing |
| 7. Did removals rest on the right evidence? | 3 removals Nov 12-13; one more pending | Replay each removal's cells against the skill's real job | 0.1 | Nothing |

## 1. What a verdict costs
spend/weekly.json (`eval-results`): 105.1 run points plus 49.4 scheduled points, 17 verdicts (5 skills keep, 1 retire, 1 retire-pending, 10 sections keep). 154.5 / 17 = 9.1 points per verdict; $151.91 per verdict, against $1,064.66 on Nov 15 (blind review R1). The Nov 15 figure included thread spend, which the owner keeps out on purpose. The meter column still disagrees with run points: 131 against 43.4 for the week of Nov 2 (R1 item 9, E2 item 1). Test: divide each week's points by that week's new verdicts. No model needed.

## 2. How many runs are thrown away
explorer/latest.json, `discarded_runs.all`: 2,598 runs, $745.87. At $17.16 a point (spend/weekly.json rates) that is 43.5 points, 43% of run dollars ($1,752); it was 62% on Nov 15 (R3 item 2, E1 item 7). Main reasons: subject_changed 698 runs ($205), context_unmatched 628 ($95), unpaired 383 ($82), fixture_changed 318 ($121), fixture_off_main 216 ($141). Separately, 40 of 5,617 arm records carry an error: sandbox_unavailable 12, agent_wrote_agent_config 9, budget_stop 7, workspace_git_tampered 6. Check P2 found harness errors scored as the agent's 0. Test: which reasons track a merge we chose, and which (fixture_off_main, context_unmatched) look preventable.

## 3. Why subjects stay parked
Of 34 skills and 33 sections, 17 have verdicts and 38 are insufficient. Skills: 9 parked or paused, 6 "no fixture on main", 3 with a cell missing. Sections: 19 with a cell missing, 1 parked. Another 22 are skipped by decision. On Nov 15, 388 runs had gone into 7 parked skills (R1 item 3). The Nov 15 forecast put the backlog at 841 eval pairs still to run (a forecast figure, not a rule); at 0.063 points each that is about 53 points, two weeks of the 25-point cap less loop jobs (3.96 points a week). That forecast counted subjects that cannot run (W2-2), so rerun it. Test: forecast_catch_up.py on current data, one line per blocker.

## 4. What the usage count cannot see
Local: 2,351 sessions scanned; cloud: 12 events since Oct 19 (5 on Nov 15, R1 item 8). The cloud recorder's plugin copy predates the skill-read change: 42 `skill` lines, 0 `skill-read` (check P3). Desktop skill listings were cut short in 94-99% of sessions (scored files, W3-8). Codex guidance loads have no record (_agent-guidance#680). Zero-use pauses and removals rest on this count. Test: count cloud sessions for one week from the session list and compare with recorded events. Refreshing the recorder is a separate change that waits on plugin runtime review.

## 5. How well evals stand for real work
harness_facts.md: one `-p` prompt per trial, 2 of 187 tasks have follow-ups, no network, no MCP, no real `gh`; 96 of 99 scheduled tasks time out at 180 s; no judge calibration or human labels found; no field records that the with-skill arm called the skill. Scored files (W3-14): eval context under 50k, real sessions 142k-237k. Test one: count Skill calls in the existing tool traces (0.02). Test two: 10 tasks x 3 trials x 2 arms at 3x context: 10 x 3 x (0.063 x 3) = 5.7 points. Test three: the owner labels 30 transcripts against the judge, in about 30 minutes.

## 6. Do auto-merged edits help
Three edits merged without a person: fan-out-triage (Nov 7), vendor-release-impact-issues and workflow-path-audit (Nov 10), each on 18 baseline and 18 candidate trials (R1 item 5, R3 item 4, E2 item 3). Each edit voids the skill's earlier runs. Test: compare pass rates before and after from existing runs, then 3 skills x 10 pairs x 0.063 = 1.9 points.

## 7. Did removals rest on the right evidence
github-actions-sha-pinning and consumer-repo-provisioning went on Nov 13 (R1 item 4, R2 item 7, E1 item 4); a Dec 2 review found a queued removal rested on a test of half the skill's job (W3-12). Auto removal is the owner's decision; this asks only whether the evidence matched the job. Test: three Sonnet checks, 3 x 0.02 = 0.06, rounded to 0.1.
