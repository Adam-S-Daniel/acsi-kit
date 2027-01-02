# Evals and the loop

## What skills-evals holds

[`skills-evals`](../starter/skills-evals/README.md) measures skills and
guidance sections and acts on the numbers:

- `harness/` runs an eval. `run_eval.py` loads a fixture, runs the agent
  with and without the subject (a skill or guidance section), scores each
  arm with scripted checks (`harness/scorers/objective.py`) and a judge
  model (`harness/scorers/judge.py`), and writes a summary.
- `evals/` holds the fixtures and these policy files: `on-demand.yml` (when
  evals run, and the weekly limits), `requests.yml` (the skills and sections
  you asked about), `budget.yml` (the allowance cap), `scheduled.yml` (which
  fixtures an eval may use),
  `roster.yml` and `roster-policy.yml` (which models), `gate-policy.yml`
  (keeping and retiring), `removal-policy.yml` and `scope-policy.yml`
  (unused skills and paused evals), and `improve-policy.yml` (whether
  accepted improvements merge on their own). The generated
  [`docs/rules.md`](../starter/skills-evals/docs/rules.md) spells out their
  rules. After editing a YAML file, run `python3 scripts/build_rules.py`. CI
  fails while the page is stale.
- `scripts/` holds the planner (`plan_week.py`), the allowance guard, the
  gates, ingest, and the improve, draft, scaffold and retire lanes.
- `.github/workflows/` holds the workflows that fire the eval runner routine
  and turn what it pushes into pull requests.
- `explorer/` is the source of three pages, built with esbuild
  (`npm run build`): the public ACSI Explorer for a website
  (`tool/index.html`), the same Explorer as a claude.ai artifact
  (`explorer/dist/artifact/index.html`), and the optional private project
  dashboard (`dashboard/page/index.html`). `dashboard/` holds the
  dashboard's datasets, build, and refresh tasks, and
  [routines](routines.md#dashboard-refresh) explains how to publish them.

For the full account, read its
[`docs/how-it-works.md`](../starter/skills-evals/docs/how-it-works.md).
[`DESIGN.md`](../starter/skills-evals/DESIGN.md) covers the method.

## Adding skills-evals

Evals need Claude Max 5x or Ultra, and the command below stops on
`CLAUDE_PLAN=pro` ([which plan](before-you-start.md#which-plan)).

The base never creates `skills-evals`. Only the evals track needs it, and on
a base-only account its scheduled workflows would run with no routine to
fire. One command adds it, once the base is done:

```bash
bash bootstrap/add-evals.sh
```

It runs the same scripts as the base, which include the repo once it exists.
It asks for what only you have, waits while you merge, and never merges for
you. Every stage skips what is done, so after a failure or Ctrl-C, run it
again. `--dry-run` shows what it would do, `--denylist <path>` names your
privacy list (default `~/.config/privacy-denylist.txt`), and `--no-machine`
leaves this computer alone.

**What it pauses for**

- The two eval Apps, `eval-improve` and `registry-read`: click
  Create for each in the browser, install them, and add `skills-evals` to the
  three base Apps' installations.
- The [Loop worker](routines.md#fleet-worker) routine's fire URL and bearer.
- The four [federation ids](#workload-identity-federation). This is optional.
  Press Enter to skip.
- The [eval runner](routines.md#the-eval-runner) routine's bearer and trigger
  id.
- The day and time your weekly allowance resets, as claude.ai's Settings,
  Usage shows it, in your `TIME_ZONE` (such as `Mon 13:00`). `skills-evals`
  ships with the source owner's week, and a pull request makes it yours.
- The merges: the `skills-evals` starter pull request, the one for your
  allowance week, then one pull request each in `repo-settings` and
  `_agent-guidance`.

**What it does**

1. `create-repos.sh skills-evals`: the repo, its labels and its
   `persistent/eval-results` branch.
2. `set-secrets.sh --only privacy`: `skills-evals`' required `test` job fails
   closed without the list.
3. `copy-starter.sh starter/skills-evals`: the starter pull request. It
   already names your `_agent-guidance` commit in
   `scheduled-run-health.yml`, with the daily schedule.
4. `create-apps.sh` for the two eval Apps.
5. It stores `LOOP_WORKER_FIRE_URL` and `LOOP_WORKER_FIRE_BEARER` on
   `_agent-guidance` before the next flip of `EVALS_REPO`. From then on a
   scheduled Loop worker fire needs both.
6. Once the starter is merged, `create-environments.sh`: the `routine-fire`
   environment, `repo-settings`' `ROSTER_WRITER_APP_ID`, and
   `_agent-guidance`'s `EVALS_REPO`, which flips from `none` to
   `<you>/skills-evals`.
7. `set-secrets.sh --only routine-fire`.
8. `regenerate.sh account-week`, `run-health-sha` and `actions-lock` for
   `skills-evals`, each only if its check fails, with a pull request to merge
   for each that changes something.
9. `regenerate.sh evals-fleet`. The starter's `fleet.yml` declares only the
   base repos. The `skills-evals` element waits in
   `repo-settings/fleet.evals.yml`, which nothing applies. The task appends
   that element to `fleet.yml`'s `repos:` list (leaving it alone if
   `fleet.yml` already declares it) and deletes the fragment. That pull
   request's `drift` check is red by design: it lists the settings that the
   next step applies. Merge it anyway. In
   `_agent-guidance` it adds `skills-evals` to `repos.yml`
   `cron_coverage.fleet`, the list of repos the Dependabot health check, the
   fleet worker and the prompt-audit sweep cover. The starter's list leaves
   the name out, because that health check fails on a repo neither owner has.
   Until that pull request merges, the daily drift report may open an
   "Unclassified for cron coverage" issue naming `skills-evals`. The first
   report after the merge closes it.
10. `apply-settings.sh`, which now protects `skills-evals` too.
11. On this computer: `SKILLS_EVALS_URL` in
    `~/.config/wsl-automation/settings.env` goes from `none` to your
    `skills-evals`, the session miner runs once with `--dry-run`, and on
    Linux or macOS the session miner and usage census are scheduled
    ([machines](machine.md#scheduled-jobs-wsl-automation)).

Each evals step's check reads only the evals track's part
(`verify.sh --track evals`), so the base steps stay done throughout. The one
value both tracks read, `EVALS_REPO`, passes the base track as `none` or
`<you>/skills-evals`, and the evals track only as `<you>/skills-evals`.

## Fixtures

A fixture is a directory with a `fixture.yaml` (the prompt, the arms, the
objective checks, and the judge rubric) and a `seed/` the agent starts from.
The kit ships two groups. The first tests the machinery:
`evals/guidance/_delivery` (guidance delivery),
`evals/guidance-bridge-canary`, `evals/propagation`, the orchestrator
scenarios, and test-only fixtures under `test/fixtures/`. The second covers
the core skills and guidance sections (`evals/<skill>/`,
`evals/guidance/<section>/`).

`evals/scheduled.yml` starts with a row for each core item's fixture, so an
eval you ask for has something to run. `bootstrap/add-content.sh` adds each
optional item's fixtures and rows along with the item ([choosing optional
content](skills.md#choosing-optional-content)). For your next skill, write a
fixture under `evals/<skill>/<name>/`, run it locally
(`python3 harness/run_eval.py evals/<skill>/<name> --arm both --registry ../acsi-agentskills`;
see the [README's "Running"](../starter/skills-evals/README.md#running)),
and add it to `scheduled.yml` in a pull request. An improve fire needs four
fixtures for its skill.

The loop also asks for fixtures, for a skill or section you
[asked about](#asking-for-an-eval). The plan files `needs-fixtures` and
`needs-harder-fixtures` issues, the fleet worker builds each fixture from
real merged work in your fleet, and a draft joins the schedule after two
clean ingested runs (`routine-fixture-supply.yml`, daily). An older lane
that mined merged pull requests in the routine is paused, but its gate stays
in the table below.

## The eval runner and its lanes

Evals run inside a Claude routine on your plan, not on API dollars
([ADR 0010](../starter/skills-evals/docs/decisions/0010-run-ai-eval-steps-in-a-routine-fired-by-actions.md)).
`routine-eval-fire.yml` is the only workflow that fires it. The workflow
validates the dispatch, runs the allowance guard, and POSTs to the routine's
API trigger with the bearer and trigger id from the `routine-fire`
environment ([routines](routines.md#the-eval-runner)). The routine does the
AI work in its own sandbox and pushes the result to a `skills-evals` branch.
Each lane has a no-permission workflow listening for that branch. A gate
workflow, which always runs the default branch's copy, then validates the
branch without running it and acts:

| Lane | Branch | The gate |
|---|---|---|
| eval results | `claude/eval-*` (files under `eval-results/`) | `routine-eval-ingest.yml` writes `routine-results/<run id>/` to `persistent/eval-results` |
| improve | `claude/eval-improve-*` (`eval-improve/`) | `routine-improve-gate.yml` opens a pull request in `acsi-agentskills` from `eval-improve/<skill>` with the `eval-improve` App |
| guidance improve | `claude/eval-guidance-improve-*` (`eval-guidance-improve/`) | `routine-guidance-improve-gate.yml` opens one in `_agent-guidance` |
| scaffold (paused: nothing fires it) | `claude/scaffold-*` | `routine-scaffold-gate.yml` opens a fixtures pull request here with the `eval-improve` App |
| improve cost | `claude/eval-cost-*` (`improve-cost/`) | `routine-eval-ingest.yml` validates the cost record of an improve or guidance-improve run |
| draft skill | `claude/draft-skill-*` (`draft-skill/`, `evals/`) | `routine-draft-skill-gate.yml` opens a skill pull request in `acsi-agentskills` and a fixtures one here, or a hook-proposal issue |
| weekly spend | `claude/spend-*` (`spend/`) | `routine-eval-ingest.yml` validates `spend/weekly.json` and writes it to `persistent/eval-results`. This lane is the private dashboard refresh's (`dashboard/build.py --spend`), not the routine's; the public document carries it only with `include_spend: true` |

An improve or cost branch also matches `claude/eval-*`, but the lanes' path
filters don't overlap and the results lane excludes cost branches, so only
one lane fires. `skills-evals`'
[`docs/workflows.md`](../starter/skills-evals/docs/workflows.md) has the
full workflow table.

Other loop pull requests come from workflows rather than a routine branch:
`retire-skill/<skill>` and `retire-guidance/<section>` removals,
`eval-scope/<run id>` (a removed skill's fixtures taken off the schedule),
`fixture-promotion/<run id>`, and the `roster/proposal` roster change.

## Workload identity federation

This is optional, so skip it if you run evals only through the routine.
`eval.yml` is a dispatch-only workflow that runs one fixture on GitHub's
runners instead of in the routine, and it pays with API credit. Each leg
trades the runner's GitHub OIDC token for a short-lived Anthropic access
token (an RFC 7523 jwt-bearer exchange), so no API key is stored anywhere.

1. In the Anthropic Console, create a workspace for these runs and give it a
   spend limit. That limit, not the workflow, is the hard ceiling.
2. On the Console's [Workload identity](https://platform.claude.com/keys/workload-identity)
   page, click **Connect workload** and pick the **GitHub Actions** tile. The
   wizard makes the issuer, a service account and the federation rule
   together. Give the service account that workspace, and the rule the issuer
   `https://token.actions.githubusercontent.com`, the audience
   `https://api.anthropic.com` and the subject
   `repo:<you>/skills-evals:ref:refs/heads/main`, so only the default branch
   gets a token.
3. Paste the four ids when `bootstrap/add-evals.sh` asks for them:
   `ANTHROPIC_FEDERATION_RULE_ID` (`fdrl_...`), `ANTHROPIC_ORGANIZATION_ID`
   (a uuid), `ANTHROPIC_SERVICE_ACCOUNT_ID` (`svac_...`) and
   `ANTHROPIC_WORKSPACE_ID` (`wrkspc_...`). It writes them to `fleet.env` and
   sets them as `skills-evals` repository variables. They are ids, not
   secrets, but they name your account, so they don't go in the workflow
   file. `bootstrap/verify.sh --only federation` checks them.

`skills-evals`' `credit-lane.yml` ships switched on (`enabled: true` in
`evals/credit-policy.yml`). Every three hours, in the days that file's
`grant_day` and `window_days` allow each month, it can dispatch `eval.yml` for
waiting guidance subjects, spending up to `soft_cap_usd` of your API credit. It dispatches only the
guidance sections you asked about, plus the high-stakes ones in a new
model's week, and the credit pays before your plan's allowance does.
With the ids below unset, each run ends with a notice and dispatches nothing. To stop it, set
`enabled: false` there.

If you leave these unset, the daily
`roster-refresh.yml` dispatch (`roster_only`) skips the exchange with a
notice and publishes no roster. An eval leg does need the token, so a
dispatched eval fails and names the first unset variable. If any of the four
is set, the workflow checks each value's shape before the exchange and names
any variable that is missing or malformed. A failed exchange logs only its
HTTP status and error type, never the response body.

## When evals run

Evals run only when their answer would change something you are about to do
(`skills-evals`' [ADR
0020](../starter/skills-evals/docs/decisions/0020-evals-run-only-when-needed.md)).
`evals/on-demand.yml` ships with `mode: on-demand`, so nothing starts an eval
by itself except these two:

1. **You ask.** A skill or guidance section you are about to cut or rewrite
   gets a row in `evals/requests.yml`.
2. **A new Opus or Sonnet joins the roster.** It gets one capped batch: a
   check that evals work on it, then the high-stakes items
   (`evals/stakes.yml`), then your most used skills until the limit. The
   models your roster starts with are not new, so setting up evals starts no
   batch. The first roster refresh can seat a newer model than the kit
   shipped, and that one gets its batch.

### Asking for an eval

Add a row in a pull request on `skills-evals`:

```yaml
requests:
  - skill: my-skill            # or `section: <id>`, one of the two
    purpose: removal           # or `rewrite`, which also allows one improvement run
    asked_on: "2027-01-15"
    reason: one line, public
    link: https://github.com/<you>/skills-evals/issues/1
```

The next Tuesday plan runs its evals. To start sooner, run
`routine-eval-weekly.yml` by hand. A request lapses after `request_days` (28).
Delete the row once you have decided.

### The older, continuous way

`mode: continuous` in the same file measures everything all the time: the
two-week batch, routine re-checks, automatic improvement runs, and pausing
and resuming fixtures. Evals may then use the whole `weekly_cap`. The kit
leaves out three parts of it: the catch-up forecast, the diagnose issues, and
the weekly eval scope review.

## The budget

Evals may use 5 points of the weekly allowance in an ordinary week
(`weekly_points` in `evals/on-demand.yml`) and 15 in a new model's one week
(`raised_points`). A point is 1% of your own plan's week. These are limits,
not what evals normally use: with nothing asked for and no new model, no eval
runs.

Above both limits, `evals/budget.yml` caps the whole loop, the Loop worker
included, at 30% of the weekly allowance and one run at 0.01 plus a 0.0005
overrun, and it stops a run when the account meter reads 80%. Each run is
charged from its token counts: skills-evals scales every estimate by the
`claude_plan` the kit sets, so a Max 5x budget needs no rate of its
own ([which plan](before-you-start.md#which-plan)). Three layers enforce the
limits: the in-run stop in the harness, the pre-fire check
(`scripts/allowance_guard.py`, which refuses a fire that won't fit or when it
can't read the GitHub API), and the plan, which spends only the room left.
[What it costs](before-you-start.md#what-it-costs) turns these numbers into
runs.

The 30% covers more than evals. The guard first takes out what the loop's
own scheduled tasks use in a week, and charges each eval run the session that
started it. Setup writes an estimate of the first, `loop_jobs_estimate` in
`evals/budget.yml`, sized for your plan ([which
plan](before-you-start.md#which-plan)), and the second is `per_run_overrun`
in the same file. So evals run without the private dashboard.

If you run the optional [dashboard refresh](routines.md#dashboard-refresh), it
writes measured figures to `spend/weekly.json` on `persistent/eval-results`,
and the guard uses those while they are fresh. Once the tasks' measured figure
is more than 3 days old, it takes the larger of that figure and the estimate,
so evals go on between two weekly refreshes, and after you stop the refresh.
Without `loop_jobs_estimate` in the budget it refuses every eval instead.

Those figures also feed one cost question. When a part of the loop uses more
than 1 point a week, a daily check opens an issue in `skills-evals` that asks
for the simplest version that would still do the job (`simplest_version` in
`evals/automatic-spend.yml`). A point is 1% of your own plan's week, so a
smaller plan is asked about more parts. Without the refresh there are no
figures, and the check asks nothing.

An improve fire is charged about twelve eval fires at their measured mean
(`IMPROVE_FIRE_UNITS` in `scripts/allowance_guard.py`), or that many full
reservations before any run is measured. So a requested rewrite's one
improvement run waits until some evals have been measured.

## The loop

- **The plan** (`routine-eval-weekly.yml`) runs Tuesdays at 07:00 UTC, and
  again after every ingest to spend any room a finished run freed.
  `plan_week.py` computes the retirement verdicts, then plans the evals you
  asked for and a new model's batch, within the room left. With neither
  waiting, it plans nothing. It dispatches the fires one at a time.
- **The usage census** from your machine
  ([machines](machine.md#scheduled-jobs-wsl-automation)) feeds the rest:
  which models the roster runs (`roster-refresh.yml`, daily), which skills
  a new model's batch takes first, and which skills nobody uses. Without a
  current census, the roster falls back to the newest model per tier, and nothing is paused
  or removed for lack of use.
- **Improve:** a request with `purpose: rewrite` allows one improve fire. It runs the skill-creator loop on one skill
  against a fixed holdout, and an accepted candidate becomes a pull request.
  With `improve-policy.yml`'s `improve_merge_mode: auto`, the pull request
  is marked ready with auto-merge on. With `draft`, it waits for you. Even
  on `auto`, a change the registry's plugin runtime review would hold opens
  as a draft, and one that would fail the one-way-door check opens an issue
  instead.
- **Removed skills:** `eval-scope.yml`, daily and after every ingest, takes a
  removed skill's fixtures off the schedule, and puts them back if the skill
  returns. The change is an `eval-scope/<run id>` pull request that merges on
  its own.
- **Draft evals for uncovered skills:** off until you set the repository
  variable `SKILL_GAP_PARENT_ISSUE` to the number of an open issue in
  `skills-evals`. `skill-coverage.yml` then files up to three drafts a day under it.
- **Remove:** every day, `skill-coverage.yml` computes each skill's verdict.
  A `retire` verdict on a skill or section you asked about gets a removal pull request (`retirement_mode: auto`)
  or an issue. The pull request merges only after a fresh-context agent
  reviews it and writes `Adversarial-review: pass` into its body. Any other
  result leaves it open for you. A skill nobody has used is removed the same
  way, with no request. The generated
  [`docs/rules.md`](../starter/skills-evals/docs/rules.md) says when a
  verdict is `retire`, when an unused skill goes, and which removals file an
  issue instead, for you or for the fleet worker. The core items in
  `evals/retirement-exempt.yml` are never retired: their verdict reads
  `retire-exempt`, and nothing is opened.
- **New skills:** once a day, `routine-draft-skill.yml` picks a proposal,
  hooks first, from the new-skill lessons on `acsi-agentskills-private`'s
  `persistent/lessons` and the `skill-proposal` issues you file in
  `acsi-agentskills` (with a "Skill name:" line).
- **New fixtures:** `routine-fixture-supply.yml`, daily.
- **Guidance waits for its window:** an accepted guidance improvement opens
  without auto-merge, and `guidance-merge-window.yml` turns auto-merge on
  Monday between 17:00 and 19:00 UTC. A guidance removal opens only during
  that window ([guidance](guidance.md#the-sync)).

These pull requests auto-merge once required checks pass, with no human
review, within the limits in `acsi-agentskills`' [ADR
0021](../starter/agent-skills/docs/decisions/0021-automated-skill-changes-merge-without-review.md).
To review each one first, set `improve_merge_mode: draft` in
`evals/improve-policy.yml` and `retirement_mode: proposal` in both blocks
(`skills` and `guidance`) of `evals/gate-policy.yml`.

## Where results land

`persistent/eval-results` in `skills-evals` holds every ingested run, the
verdicts, the coverage census, and the usage census your machine publishes.
A deletion-only ruleset protects the branch, so it is never deleted. The
plan's ranking is that run's `improve-ranking` artifact.
