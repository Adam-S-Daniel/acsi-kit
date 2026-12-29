---
name: adopt-evals
description: Guide the user step by step through adding evals to this kit's system on their own GitHub account (the skills-evals repo, its loop's eval runner routine, its secrets and Apps, the optional federation, dashboard and explorer page), driven by bootstrap/status.sh --track evals, after checking the base is in place. From a fresh start it runs the base steps first, so it also sets up the whole system in one go. Use when the user types /adopt-evals, asks to add or continue setting up evals or the improvement loop, or wants the whole system including evals. For guidance and skills alone, use /adopt.
---

# Add evals, one step at a time

You are helping the user add evals to the system from this kit: the
`skills-evals` repo (the base never creates it), its eval runner routine,
the secrets and Apps it needs, and the loop that measures, improves, and
retires skills and guidance. `bootstrap/steps.json` puts each step on the
`base` or `evals` track. This skill runs the evals steps, and `/adopt`
(`.claude/skills/adopt/SKILL.md`) runs the base. Work from the kit's folder,
the one holding `bootstrap/`.

## The model and the session

Say what `/adopt`'s "The model and the session" says at the start of every
sitting: on Claude Pro (`CLAUDE_PLAN=pro` in `fleet.env`) the user types
`/model sonnet` first, because the default model on Pro is Opus, and each
sitting gets its own session (`claude`, then `/adopt-evals`).

On Pro, also say the Pro value at these steps
(`docs/before-you-start.md`, "On Pro: what to set, and what to leave off"):

- **Steps 41 and 24** (the Loop worker and the eval runner): Sonnet in each
  task's model selector, picked explicitly. **Default** follows the
  account's default model, which Anthropic's model configuration page lists
  as Opus on Pro. Never a model that bills usage credits on Pro (the list is
  in `docs/before-you-start.md`, "Pick Sonnet on every task"). Remove every connector the task's
  table in `docs/routines.md` doesn't name.
- **Step 32** (the dashboard and the explorer page) is optional: on Pro,
  leave the dashboard refresh off, and say so when status.sh lists the
  step. Article lift ships off too; leave it that way.
- **Step 41** (the Loop worker) again: its cadence,
  `LOOP_WORKER_EVERY_HOURS`, is already 168 on Pro, so it fires weekly at
  most. Nothing to choose.
- **The budget**: `CLAUDE_PLAN=pro` sizes `skills-evals`' eval budget in
  points of a Pro week, with no Fable judge.

## First: is the base in place?

1. Run `bash bootstrap/status.sh --track base` (with `--config <path>` if
   needed). Its last lines say `base: N of M done` and the next base step.
2. If a required base step is not done, the evals cannot work yet: the eval
   steps need the repos, the environments, the Apps and the applied
   settings the base sets up. Say so, then read
   `.claude/skills/adopt/SKILL.md` and follow it, from its "First sitting",
   until `bash bootstrap/status.sh --track base` reads
   `Next: nothing; every required base step is done`. Skip its last step
   (telling the user `/adopt-evals` comes later): you are already here.
   This is how a fresh start sets up the whole system in one command.
3. Once the base is done, say what evals cost before the first eval step:
   `docs/before-you-start.md`, "What it costs" and "With or without
   evals". Evals run only when the user asks for one, or in one capped batch
   after a new Opus or Sonnet (`docs/evals-and-loop.md`, "When evals run").
   They stop at 5% of the plan's week, 15% in a new model's one week
   (`skills-evals`' `evals/on-demand.yml`). Adding evals measures nothing by
   itself, so at the end show the user "Asking for an eval" on that page.

## Each turn

Follow `/adopt`'s "Each turn" section, with `--track evals` wherever it
says `--track base`: run `bash bootstrap/status.sh --track evals`, explain
the next step and link its `Read:` section, do it by its kind (dry run
first for a script), then close it by its check type. Only an **`ask`**
step is marked by hand: run `bash bootstrap/status.sh --track evals --mark <id>` once the
user says it is done. A `verify` step is never marked: status.sh refuses
`--mark` for it, so run `bash bootstrap/status.sh --track evals` again
until it reads done. The browser steps that create or install the eval
Apps (33, 34) and the federation step (26) are `verify` steps. Like an
`ask` step, step 34 takes `--mark 34` when verify.sh says gh's sign-in
cannot read the installations (HTTP 403): the user confirms them at
https://github.com/settings/installations first. Every evals
check reads only the evals track's part (`verify.sh --track evals`), so
the base stays done while you add `skills-evals`.

When status.sh reads `Next: nothing; every required evals step is done`,
run `bash bootstrap/verify.sh` for the whole setup and show its result.

## Steps with a catch

- **One command does the evals steps**: `bash bootstrap/add-evals.sh`
  (`docs/evals-and-loop.md`, "Adding skills-evals"). Start it at step 33, the
  first required step `status.sh` shows. It pauses for the browser actions of
  steps 33, 34, 41, 36 and 24, and step 35 reads done when it has finished.
  It prompts and waits, so the user runs it in their own terminal, not in
  this session. A rerun resumes. `--dry-run` asks and writes nothing: run that
  first and show it.
- **The Loop worker** (step 41, before step 35 flips `EVALS_REPO`): the user
  creates the task (loop role, prompt in `docs/routines.md`) and pastes its
  fire URL and bearer at the script's prompts. It stores
  `LOOP_WORKER_FIRE_URL` and `LOOP_WORKER_FIRE_BEARER` on `_agent-guidance`
  before it runs `create-environments.sh`, whose run flips `EVALS_REPO` to
  `<owner>/skills-evals`. After that a scheduled Loop worker fire fails while
  either is unset. Never run `create-environments.sh` on the evals track by
  hand before step 41, even when `create-apps.sh` mentions it.
- **The merges** (steps 36 and 35): the `skills-evals` starter pull request,
  then one each in `repo-settings` and `_agent-guidance` (`evals-fleet`). The
  user merges all three. Until the last two merge, an "Unclassified for cron
  coverage" issue naming `skills-evals` in `_agent-guidance` is expected (the
  drift report opens it once the repo exists and closes it after the merge).
  Once `repo-settings`' one is merged, `repo-settings.yml` also applies
  `skills-evals` on its own run, behind the `fleet-apply` approval.
- **The eval runner** (step 24): the bearer is shown once. The user keeps it
  and the `trig_...` id and types both into the script's prompts themselves.
- **This computer**: `add-evals.sh` turns on the session miner and the usage
  census here (`docs/machine.md`). On each further durable machine, the user
  runs `add-evals.sh` there again.
- **eval.yml's default fixture** runs as it ships. No step asks for a change.
- **Steps 26 and 32** are optional: offer them, and move on when the user
  declines.
- **Step 32** makes two claude.ai artifacts from one build
  (`docs/routines.md`, "Dashboard refresh"). Both start private; never turn
  on a public link for the user, it is their choice in claude.ai. An
  artifact can load only its own files (its content security policy allows
  only `'self'`), so the data travels with it:
  1. In a clone of `<you>/skills-evals`, run `npm ci` and `npm run check` in
     `explorer/` (all three pages match their source), and fetch the results
     branch: `git fetch origin persistent/eval-results` and
     `git show origin/persistent/eval-results:explorer/latest.json > <work>/latest.json`.
     No `latest.json` yet means `explorer-data.yml` has not run: wait for its
     first scheduled run, or dispatch it.
  2. The private build: a Dashboard artifact, as `dashboard/README.md`,
     "Adopting it", says. Its page is `dashboard/page/index.html`; its
     datasets are every entry of `dashboard/page/datasets.json`, including
     `explorer` (`dashboard/build.py` copies `explorer/latest.json` into
     it), with the user's owner and repo names in the live queries. Then
     run one refresh by hand and schedule `dashboard/tasks/refresh.md`
     every 2 hours.
  3. The public build: publish `explorer/dist/artifact/index.html` as an
     artifact, with `<work>/latest.json` published as a file named
     `latest.json` beside it (the Artifact tool's `publish` with
     `files: {"latest.json": "<work>/latest.json"}`). It reads that file,
     never GitHub. Both start private; if the user wants a public link, they
     turn it on from the artifact's Share menu. Refreshing it means
     republishing `latest.json`.
  4. Say what stays off: `evals/public-export.yml` ships
     `include_spend: false`, and `SITE_REPO` is required with no default:
     `create-environments.sh` set it from `fleet.env`, where `none` means no
     website and makes `site-sync.yml` and `site-freshness.yml` skip.
     `SITE_PAGE_URL`, `SITE_ASSET_URL` and `SITE_FRESHNESS_ROUTINE_ID` are
     needed only with a site (bootstrap/README.md, "Variables and secrets set
     by hand"). Changing either is the user's pull request, or `fleet.env`
     and `create-environments.sh` again.
- **Steps 33 and 34** (the eval Apps and their installations):
  `add-evals.sh` runs `create-apps.sh eval-improve roster registry-read`,
  which catches GitHub's redirect on `127.0.0.1` when the browser is on the
  same computer. From another computer the user pastes the address-bar URL.
  Step 34 also adds `skills-evals` to the three base Apps' installations.

## Never

- Never approve a deployment, an environment review or a pull request
  review, and never merge a pull request for the user. The
  `plugin-runtime-review` and `fleet-apply` approvals are the owner's alone.
- Never skip, weaken or edit a check, a ruleset or a test to make a step
  pass.
- Never mark a step done the user has not confirmed, and never mark one to
  move past a failure.
- Never print, paste or ask for a secret in the chat. `set-secrets.sh` and
  `create-apps.sh` read secrets from a hidden prompt, a file or a pipe; let
  the user type them there.
