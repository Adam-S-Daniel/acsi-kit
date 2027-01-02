# Before you start

## What you need

| Need | Why |
|---|---|
| A paid Claude plan: Pro, Max 5x or Ultra | Every paid plan can run cloud sessions and scheduled tasks ([Anthropic's routines page](https://code.claude.com/docs/en/routines), read 2026-11-25). They draw on your plan's limits like any session. The kit's numbers were measured on Ultra (formerly Max 20x), so a smaller plan runs the same system more slowly. Set `CLAUDE_PLAN` and read [which plan](#which-plan) before you start. Nothing here has been tested on a Team plan. |
| Claude Code, current release | Needed for hooks, plugins, and skills. The eval harness doesn't pin the CLI, so it fails loudly when a release changes behavior. |
| A GitHub account, and optionally a second | The exports name two owners throughout ([one owner or two](#one-owner-or-two)). |
| A GitHub account on any plan, **Free included** | Set `PLAN=free` in `fleet.env` and every step works on a free account. A paid plan (Pro for a personal account, Team for an organization) only adds rulesets and environments on the three private repos and lets you make three more repos private. See [free or paid](#free-or-paid-github-plan). |
| One durable machine | The session miner, the waiting-on-you feed, and machine memory curation never run in the cloud. |
| git 2.54 or newer on that machine | Needed for config-based git hooks, which older git silently ignores. |
| `gh`, `git`, `jq`, `python3` with PyYAML, bash 4.4+ | The bootstrap scripts use them on Linux, WSL, or macOS. macOS ships bash 3.2, so install a current one (with Homebrew, for example) and run the scripts with it. The scripts avoid GNU-only flags, but the kit's test suites (`run-all-tests.sh`, `bootstrap/tests/`) run on Linux and assume GNU `sed` and coreutils. Sign `gh` in as the owner with `gh auth login`, run `gh auth refresh -s workflow` so a push can add workflow files, then run `gh auth setup-git`. |
| `node` and `npm` | Step 1's `add-content.sh` runs them to rebuild the generated guidance files, so the setup needs them from the start. `_agent-guidance`'s tests and the guidance improve lane use them too. |
| PowerShell 7 (Windows only) | Runs `wsl-automation`'s scheduled tasks. |

`bash bootstrap/preflight.sh` checks all of this on your machine, read-only, and prints the install command for your OS next to anything missing.

## With or without evals

The kit has two tracks. The **base** (`/adopt`) uses five repos and covers
the fleet guidance and its sync, the skills registries, repo settings as
code, the hard checks, each machine's install, and the routines that
keep guidance and memory current. **Evals** (`/adopt-evals`, usually later)
add a sixth repo, `skills-evals`, along with the eval runner routine, its
secrets, two more Apps, and the loop that acts on what it finds. Evals run
only when you ask for one, or in one capped batch after a new Opus or Sonnet
([when evals run](evals-and-loop.md#when-evals-run)).

**Evals need Claude Max 5x or Ultra** ([which plan](#which-plan)). On Pro, run
the base alone.

**Start without evals.** Add them once you have skills or guidance worth
protecting: ones you use often, where a bad edit or a wrong removal would
cost you real work. A new setup has little of its own to measure yet, and
waiting puts off about a third of the setup steps. Nothing is lost by
waiting, because adding evals later undoes no base step.

These come only with the evals track, so they wait too:

- evals of a skill or guidance section, and the edits and removals they
  lead to;
- removal of skills nobody uses, which needs the usage census;
- lessons mined from your sessions on your machine, and the Loop worker that
  turns lessons into agent-checks and hook proposals into checks.

The base still has the hard checks it ships with, and memory curation and
promotion, which turn facts from Claude's memory into pull requests. Until
you add evals, a change to a skill or rule is only as good as your own
review, and one that stops helping stays until you notice.

The eval budget below applies only to evals. The base's
routines still draw on your plan's allowance, like any session: about 7% of a
Max 5x or Ultra week, and about 18% of a Pro week ([which
plan](#which-plan)).

## What it costs

- **Hands-on setup:** the [quick start](quick-start.md)'s 23 steps (15 base,
  8 evals) come to roughly one to two days. Two of the evals steps are
  optional. One command, `bootstrap/setup-base.sh`, runs the base's scripted
  work ([what it does](settings-and-apps.md#one-command-sets-up-the-base)).
  Most of the time goes to the browser steps (creating and
  installing five GitHub Apps, saving seven routines) and to reviewing six
  starter pull requests. On GitHub Free it is four Apps, because
  `create-apps.sh` skips `settings-admin`: its key would live in an
  environment of the private `repo-settings`, and Free has none there.
- **Calendar time:** setting up evals starts none. When you [ask for
  one](evals-and-loop.md#asking-for-an-eval), the next Tuesday plan (07:00
  UTC) runs it, or sooner if you start `routine-eval-weekly.yml` by hand. A
  verdict takes many runs, so a request can take more than one week. The
  guard reserves 0.0105 for one eval fire (`per_run_cap` plus
  `per_run_overrun`) until it has measured some, so the first evals are few.
  An improvement run costs about twelve eval fires and needs four fixtures
  for its skill. The kit's core skills ship with fixtures, but your own
  skills need their own before you can measure them.
- **Running it:** evals run as routines on your plan, so they draw down the
  weekly allowance like any session. They stop at 5% of your plan's week, or
  15% in a new model's one week (`evals/on-demand.yml`). The whole loop stays
  within 30%, with a hard stop when the account meter reads 80%
  (`stop_when_account_above` in `evals/budget.yml`). skills-evals scales its
  estimates by the `claude_plan` the kit sets ([which plan](#which-plan)).
  In a week when you ask for no eval and no new model arrives, evals use
  nothing.
- **What evals add even then:** the Loop worker, and the private [dashboard
  refresh](routines.md#dashboard-refresh) if you choose to run it. Evals run
  without it: setup writes an estimate of what the loop's own tasks use
  ([the budget](evals-and-loop.md#the-budget)).
- **Hourly limits:** the fire API allows 30 fires an hour per routine and
  100 an hour per account.
- **API credit:** if you set up the optional federation, `credit-lane.yml`
  also spends your organization's API credit, up to `soft_cap_usd` a month,
  on the guidance evals you ask for ([how to stop
  it](evals-and-loop.md#workload-identity-federation)).

## Which plan

Set `CLAUDE_PLAN` in `fleet.env` to `pro`, `max5x`, or `ultra`. Ultra is
the plan Anthropic used to call Max 20x, and `max20x` still means it. It is
required because the kit's numbers come from the owner's Ultra account,
and a smaller plan has a smaller week. **Evals need Max 5x or Ultra.** On
Pro the kit runs the base alone ([why](#on-pro-and-max-5x)). `copy-starter.sh` uses it to size the
`skills-evals` tree it copies (`bootstrap/lib/plan_sizing.py`), and
`create-environments.sh` uses it to set how often the fleet worker fires. A
point is 1% of the plan's own weekly allowance.

| `CLAUDE_PLAN` | `pro` ($20) | `max5x` ($100) | `ultra` ($200) |
|---|---|---|---|
| `claude_plan` in `evals/budget.yml` | no evals | `max5x` | `ultra` |
| Allowance scale skills-evals applies (`ALLOWANCE_SCALE`) | no evals | 2 | 1 |
| `stop_when_session_above` (5-hour window) | no evals | `0.90` | not set |
| `loop_jobs_estimate`, the loop's own tasks, as a fraction of the week | no evals | `0.053` | `0.034` |
| Fleet worker (`FLEET_WORKER_EVERY_HOURS` on `_agent-guidance`) | weekly (`168`) | every 12 hours | every 3 hours |
| Loop worker, with evals (`LOOP_WORKER_EVERY_HOURS` on `_agent-guidance`) | no evals | daily (`24`) | daily (`24`) |
| Agent changelog watcher (you set its schedule, [routines](routines.md#agent-changelog-watcher)) | weekly | weekly | daily |
| Dashboard refresh, optional, with evals (you set its schedule, [routines](routines.md#dashboard-refresh)) | no evals | weekly | daily |
| One week of the plan, in API-equivalent dollars (model) | about $200 ($120 to $370) | about $980 ($620 to $1,300) | about $2,000 ($1,200 to $2,200) |
| Base routines, a week | about $35 | about $58 | about $140 |
| Base routines, share of the week (model) | ~18% (10% to 28%) | ~6% (5% to 9%) | ~7% (6% to 11%) |
| With evals, the Loop worker, a week | no evals | about $8: ~0.9% | about $8: ~0.4% |
| With evals, the optional dashboard refresh, a week | no evals | about $5: ~0.5% | about $34: ~1.7% |
| Evals, at most, in an ordinary week | no evals | about $31 to $49: 26 to 42 runs | about $62 to $98: 53 to 84 runs |
| Evals, at most, in a new model's one week | no evals | about $93 to $150: 79 to 126 runs | about $190 to $300: 158 to 253 runs |

The two eval limits (5 and 15 points), the loop's 30% cap and the 80% account
stop are the same on Max 5x and Ultra. A run is one task on one model, with and
without the skill or section. The lower count is what fits when the guard
has no token weights for the model and charges its dollars instead; the
higher is what fits once it has them.

The guard also takes the loop's own tasks out of the 30% cap before any
eval: the changelog watcher, the two daily memory tasks in the cloud and the
Loop worker. Setup sets aside 5.3 points on Max 5x and 3.4 on Ultra, an
estimate from the owner's measured costs. If you run the dashboard refresh,
the figure it measures, its own use included, replaces the estimate for 3
days. After that, until the next refresh, the guard takes the larger of the
two.

Why each setting differs:

- **`claude_plan` and the allowance scale.** The budget's numbers are
  fractions of your own plan's weekly allowance, so a Max 5x budget is
  in points of that smaller week. skills-evals prices a run from its token
  counts as if it ran on Ultra and multiplies by `ALLOWANCE_SCALE` for the
  budget's `claude_plan` (`harness/budget.py`): 2 on Max 5x, because
  Anthropic gives Ultra 10 times Pro's weekly allowance and Max 5x 5 times.
  The kit no longer rewrites a per-plan rate. For calls recorded without token counts, `legacy_usd_per_point` (an
  exported $12.35 per Ultra point) stands in, divided by the same scale.
- **The 5-hour stop.** A sweep fires many runs in a few hours, which can use
  up a smaller plan's whole 5-hour window. Once the window reads 90%, no new
  fire starts, and a run already going stops taking on work. Max 5x has a
  5-hour window; a verified Ultra account does not
  ([What is the Ultra plan?](https://support.claude.com/en/articles/17728952)),
  so Ultra sets no 5-hour stop. skills-evals' `harness/budget.py` checks
  `claude_plan` against the stop and fails, saying which key to fix, when a
  plan with a window has none.
- **Working hours (optional).** On Max 5x you can keep the loop from
  leaving you a nearly spent window when your day starts. Add a
  `working_hours` block to `evals/budget.yml` in your skills-evals repo, with
  `timezone` (an IANA name such as America/New_York), `days` (such as
  `[mon, tue, wed, thu, fri]`), `start` and `end` (such as `"09:00"` and
  `"18:00"`), and `session_stop` (such as `0.50`). From 5 hours before
  `start` until `end`, no fire starts and runs stop taking on work once the
  window reads `session_stop`. At other times the 90% stop applies. Without
  the block, the 90% stop applies at all hours.
- **The fleet worker.** One fire costs about $1.74. Every 3 hours, that is 56
  fires and about $97 a week, or half of a Pro week at the middle estimate.
  Even daily it would take 6%, which is still more than a smaller plan needs,
  so Pro fires it once a week, on Tuesday at 00:20 UTC, after the allowance
  week turns over.
- **The changelog watcher.** One fire costs about $1.47, so running it daily
  costs about $10 a week: 5% of a Pro week at the middle estimate, or about 1%
  of a Max 5x week. So both run it weekly, and that run reads the week's vendor
  releases all at once. Only Ultra runs it daily.
- **The memory tasks.** They run daily on every plan: memory curation in your
  project, the same on one machine, and memory promotion. Together they cost
  about $30 a week. That is 2% of an Ultra week, 3% of a Max 5x week, and 15%
  of a Pro week, where they are most of what the base uses. They cost less
  when you have fewer notes than the owner.

### What the shares rest on

The dollar figures are the owner's, on Ultra, and are API-equivalent: what the
same tokens would cost at API list prices, not a charge. Each is the mean of
the runs recorded from 2026-12-16 to 2026-12-31, on Sonnet 5.5 and 5.6 unless
noted:

| One run of | Cost | Runs measured |
|---|---|---|
| Fleet worker | $1.74 ($1.13 to $3.49) | 13 |
| Changelog watcher | $1.47 ($0.82 to $3.53) | 16 |
| Memory curation, project task | $1.83 ($1.42 to $3.25) | 15 |
| Memory curation, machine task | about $1.09 | 7, from 2026-12-19 to 2026-12-25 |
| Memory promotion | $1.37 ($0.52 with nothing waiting, to $2.52) | 11 |
| Prompt-audit sweep, its own session | $1.81 ($1.40 to $2.63) | 9, since 2026-11-10 |
| Loop worker | $1.20 ($0.92 to $1.74) | 4 |
| Dashboard refresh, an Opus thread with cheaper helpers | $4.85 ($3.37 to $10.73) | 15 |
| One eval run, with the session that starts it | $1.17 ($0.92 and $0.25) | 1,489 and 10 |

The owner's record keeps about one run a day of each task, so these are
samples. An eval run is mostly on Opus 5.6 and Sonnet 5.6.

Two things are unknown, and each share's range covers both:

- **Dollars per point.** No flat rate holds, because the meter weighs each
  kind of token differently. The exported `legacy_usd_per_point` of $12.35 is
  the low end of what was measured (a quiet night of evals on Sonnet 5.5),
  which suits a guard because it overcharges rather than undercharges. The
  middle estimate uses $19.70, from the eval runs above, priced from their
  token counts. The high end is $22, what the owner's own sessions came to
  against the account's meter. These are dollars per Ultra point; a point of
  a smaller plan's week costs them divided by the plan's scale.
- **How the plans' weeks compare.** Anthropic gives Ultra 10 times Pro's
  weekly allowance and Max 5x 5 times, which skills-evals turns into its
  scale of 10 for Pro and 2 for Max 5x. The worst end and the guard treat Max
  5x as half of Ultra's week and Pro as a tenth. The weekly hours Anthropic
  gave in 2025 (40 to 80, 140 to 280, and 240 to 480) would make them 0.58
  and a sixth, the favorable end of each range.

The figures also come from the owner's fleet of 19 repos, while the kit
starts you with 5, or 6 with `skills-evals`. Two routines grow with the repo
count, and neither has been measured across fleet sizes:

- **The fleet worker** lists pull requests and issues in every repo. From one
  fire's tool calls and starting context (2026-11-13), a repo adds $0.02 to
  $0.09 a fire: about $0.57 to $1.48 a fire for 6 repos, and $1.96 to $2.73
  for 30. The open pull requests and issues it finds matter more than the
  repo count.
- **The prompt-audit sweep** audits each repo in a child session, which the
  $1.81 leaves out. One small repo's child cost $0.46, so a sweep is closer
  to $5 for 6 repos and $9 for 15.

At the kit's starting size that makes the base routines about 5% to 7%
dearer than the table on Pro, and 1% to 20% cheaper on Max 5x and 8% to 45%
cheaper on Ultra, where the fleet worker is most of the cost. Each repo you
add costs about $0.50 a week on Pro, about a quarter of a percent of the week
at the middle estimate, and a smaller share of a larger plan. A fleet of 30
repos puts the base routines about 40% above the table on Pro, and a fifth to
a half above it on the Max plans.

### On Pro and Max 5x

Max 5x runs the whole kit, and Pro runs the base, both more slowly than Ultra:

- **Max 5x.** The fleet worker fires twice a day, and the changelog watcher
  and the optional dashboard refresh run weekly. At the worst end of the
  ranges, the base routines, the Loop worker and a full 5 points of evals
  together take about 16% of an ordinary week, with or without the refresh.
  A daily refresh would bring that to about 21%.
- **Pro.** The fleet worker fires once a week, and the base routines take
  about 18% of the week, 28% at the worst end. Evals need a bigger plan. The
  loop's own tasks would take about 20 of the 30 points the loop may use, and
  the weekly limit on evals would fit 5 to 8 runs, too few to settle most
  questions. So `add-evals.sh` and `copy-starter.sh` stop on
  `CLAUDE_PLAN=pro`, and `status.sh` lists only the base's steps. To add evals
  after you upgrade, change `CLAUDE_PLAN` and run `/adopt-evals`. [What to set, and what to leave
  off](#on-pro-what-to-set-and-what-to-leave-off) is below.

### On Pro: what to set, and what to leave off

These are the settings that keep the kit inside a Pro week. "Every task on
this page" means every routine and scheduled task in [routines](routines.md).

- **`CLAUDE_PLAN=pro` in `fleet.env`.** It sets a weekly fleet worker (see the [table
  above](#which-plan)) and keeps the kit to the base.
- **Pick Sonnet on every task on this page.** When you save each scheduled
  task, choose Sonnet in its model selector instead of leaving the default.
  Claude Code's default model on Pro has been Opus since CLI v2.1.280
  ([model configuration](https://code.claude.com/docs/en/model-config), read
  2026-11-25). Every routine cost in [what the shares rest
  on](#what-the-shares-rest-on) was measured on Sonnet, except the dashboard
  refresh, and Opus costs more per token. Never pick a
  Fable model ([Fable on your plan](https://support.claude.com/en/articles/15424964-claude-fable-models-on-your-plan),
  read 2026-11-25) or a 1M-context variant of a 4.6 model: on Pro they bill
  usage credits (the model configuration page, read 2026-11-25).
- **Check usage credits before the first routine runs.** Open
  [claude.ai/settings/usage](https://claude.ai/settings/usage). Either leave
  usage credits off or set a monthly cap you accept
  ([manage usage credits](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans),
  read 2026-11-25). With credits off, a routine that reaches your limit is
  rejected until the window resets, which is the safe failure. With them on,
  it keeps running and bills the overage
  ([routines](https://code.claude.com/docs/en/routines), read 2026-11-25).
- **Schedule and leave off.** Schedule the changelog watcher weekly (`3 1 * * 1`).
  For memory curation, set the project's **Threads** model to Sonnet
  (**Project settings > General**): a scheduled task made in a project runs
  as threads in that project, a new project runs Opus, and that setting is
  the one that sets the model for new threads
  ([memory curation](routines.md#memory-curation)). Pick Sonnet on the memory
  promotion task too. Leave the dashboard refresh off: it comes with the evals
  track, and daily it would take about 17% of a Pro week.
- **Run the base track only.** At the worst end the base routines take 28% of
  a Pro week. Evals need Max 5x or Ultra ([why](#on-pro-and-max-5x)).
- **What Pro changes about pace.** A weekly fleet worker takes at most three
  `agent-ready` issues a week, so press **Run now** on its routine when you
  want a pass sooner.
- **What is the same on every plan.** The limits are hourly: 100 scheduled
  runs per account, 30 API fires per task and 100 API fires per account.
  There is no daily cap, and a schedule can't run more often than hourly.
  Scheduled tasks are a research preview, so these limits may change
  ([routines](https://code.claude.com/docs/en/routines), read 2026-11-25).
  Cloud sessions count toward your plan's limits, with no separate charge
  for the cloud VM ([Claude Code on the web](https://code.claude.com/docs/en/claude-code-on-the-web),
  read 2026-11-25).

If the first week's meter shows the worst end, turn things off in this
order: first evals, on Max 5x (the base works without `skills-evals`), then the fleet
worker (disable `fleet-worker-fire.yml` in `_agent-guidance` and press **Run
now** when you want a pass), and finally the changelog watcher.

## The config file

`fleet.env` is the only file you fill in. Start from
[`bootstrap/fleet.env.example`](../bootstrap/fleet.env.example):

```bash
cp bootstrap/fleet.env.example fleet.env
```

| Key | Meaning |
|---|---|
| `OWNER` | Your user or organization, exactly as in your clone URLs. Required. |
| `OWNER_TWO` | The second owner the exports name, or the same as `OWNER` ([one owner or two](#one-owner-or-two)). |
| `OWNER_TYPE` | `user` or `org` (default `user`). An org creates Apps under `organizations/<OWNER>/settings/apps`. |
| `PLAN` | `free` or `paid`. Required. |
| `CLAUDE_PLAN` | `pro`, `max5x` or `ultra` (`max20x` is its old name): your Claude plan. Required. Sizes the eval budget and the fleet worker's schedule; evals need `max5x` or `ultra` ([which plan](#which-plan)). |
| `TIME_ZONE` | Your IANA time zone, such as `Europe/Berlin`. Required, no default. It is the zone of the weekly window (Monday noon to 2 PM) in which fleet guidance changes may merge; `copy-starter.sh` writes it into `_agent-guidance`'s `scripts/base-md-merge-window.yml`. Find yours with `timedatectl show -p Timezone --value` (Linux), `readlink /etc/localtime` (macOS; the name after `zoneinfo/`) or the [tz database list](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). **Already copied the starter?** The key is new. Your `fleet.env` still loads, `verify.sh` stays green and `status.sh` keeps step 0 done once the copy step (4) is done (while it is not, step 0 asks for `TIME_ZONE`, because `copy-starter.sh` refuses without it), but your `_agent-guidance` has the previous kit's zone in that file: change the one `timezone:` line in `scripts/base-md-merge-window.yml` by pull request, and set `TIME_ZONE` so a later `copy-starter.sh` run does not refuse (`preflight.sh` warns while it is empty). If your python3 has no time zone database, the name is checked for shape only, with a warning to `pip install tzdata`. |
| `WEEKLY_RESET` | Evals only. The day and 24-hour time your weekly allowance resets, as claude.ai's Settings, Usage shows it, in your `TIME_ZONE`, such as `Mon 13:00`. `add-evals.sh` asks for it and writes your allowance week into `skills-evals`' `evals/account-week.yml`, which ships with the source owner's; step 35 stays not done until then. |
| `REVIEWER` | Who approves `fleet-apply` and `plugin-runtime-review` (default `OWNER`). |
| `OWNER_NAME` | Fills `Example Adopter` and `<your name>` in public plugin manifests and notices (default `OWNER`). Letters, digits, spaces, `.` and `-` only (no apostrophe). Use a public handle, not your legal name, or the privacy check will flag it. |
| `VISIBILITY_AGENT_GUIDANCE`, `VISIBILITY_SKILLS_EVALS`, `VISIBILITY_WSL_AUTOMATION` | Paid plan only: `public` (default) or `private`. |
| `APP_NAME_PREFIX` | Apps are named `<prefix>-<app>` (default `OWNER` lowercased). App names are unique across GitHub, at most 34 characters. |
| `REPOS_DIR` | Where `install-machine.sh` keeps its clones (default `~/repos`). |
| `*_APP_ID` | Filled by `create-apps.sh`. |

**Never put a secret in `fleet.env`.** Private keys, client secrets,
bearers, and denylists go into GitHub secrets on stdin, through
`create-apps.sh` and `set-secrets.sh`. The scripts parse the file strictly
(it is never `source`d) and refuse an unknown key or malformed value.

Keep `fleet.env` and the `app-manifests/` folder that `create-apps.sh`
writes out of every repo you push. They hold no secrets, but they do hold
your App ids and names, and no repo needs them.

## One owner or two

The owner's fleet spans two GitHub accounts, so the exports name a second
owner wherever a workflow or registry lists the fleet: `_agent-guidance`'s
`SYNC_OWNERS`, `repo-settings.yml`'s per-owner token steps and matrix,
`fleet.yml`'s `example-site-b`, the git-hook installer's `includeIf` list,
and more. `copy-starter.sh` replaces the second owner's name with
`OWNER_TWO`, and refuses a tree that names that owner while `OWNER_TWO` is
empty.

- **Two accounts:** set `OWNER_TWO` to the second account. Install the three
  fleet-wide Apps there too (`create-apps.sh` makes them public for this and
  prints the steps), and run `apply-settings.sh --owner <OWNER_TWO>` signed
  in as that account.
- **One account:** set `OWNER_TWO` to the same login as `OWNER`. Before it
  fills in your name, `copy-starter.sh` removes the second owner from every
  YAML file (`lib/substitute.py`, which needs PyYAML for this step): the
  second token and plan steps, that owner's env keys, its matrix entry, and
  its word in `SYNC_OWNERS` and `OWNERS`. What remains names you once, so no
  workflow repeats a key or step id. Prose and scripts inside `run:` blocks
  keep their two-owner wording. A check for "either owner" still reads both
  tokens, which are now the same token, and `fleet.yml`'s `example-site-b`
  is copied under your login, and `setup-base.sh` removes it with the other
  [example repos](generated-files.md#example-repos-in-fleetyml) you don't have.

## Free or paid GitHub plan

You don't need a paid plan. Set `PLAN=free` if you are on GitHub Free, and
every step works. `create-repos.sh`
applies this from `PLAN`:

- **Free:** every repo is public except `acsi-agentskills-private`,
  `repo-settings`, and the optional `waiting-feed`. Those stay private and,
  on Free, unprotected: GitHub doesn't enforce rulesets there and offers no
  environments. The `fleet-apply` environment is skipped, so you run the
  settings apply from your own machine (`apply-settings.sh`) instead of
  through `repo-settings.yml`'s approved job. The engine logs the skip.
- **Paid:** the private repos get rulesets and environments too, and
  `_agent-guidance`, `skills-evals` and `wsl-automation` may be private.

GitHub Actions minutes are the other difference. These are estimates from the
shipped schedules, counting each job as at least one minute (estimated
2026-12-24, not measured). On Free, only private repos count against the 2,000
included minutes a month. Those are `repo-settings` (one daily workflow and
two weekly, about 40 minutes a month from schedules, and 100 to 175 with pull
requests) and `acsi-agentskills-private` (the Dependabot sweep that
`_agent-guidance`'s sync delivers to every repo: weekly, and on a day a
Dependabot pull request is open, at most about 30 minutes a month), so
Free has ample room. Standard-runner minutes in public repos are free. On a paid plan,
think before you make a repo private. `skills-evals`' schedules alone come to
roughly 4,500 to 4,700 minutes a month (two workflows run every 30 minutes and
one hourly), more than GitHub Pro's 3,000. `_agent-guidance` comes to roughly
800.

## Where to work

Work from a copy of this kit outside any repo you push, with `fleet.env`
beside it. Run every quick start command from the kit's folder. Every script
takes `--dry-run`, which makes the same reads and prints each write instead
of making it, so use it first each time. Scripts are idempotent: a second
run prints `Nothing to change`.

To keep your copy current afterwards, see the README's "Update your copy of the
kit" and, for a weekly workflow that opens the starter pull requests for you,
[Getting kit updates by workflow](kit-updates.md).
