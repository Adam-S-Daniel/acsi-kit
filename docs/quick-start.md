# Quick start

The easiest path is the guided one. Clone this repo outside any other git
repository (the [README](../README.md#start-here) says why), run `claude` in
the clone, and type `/adopt`. It checks your account with
[`bootstrap/status.sh`](../bootstrap/status.sh), explains the next step, and
runs each script with you, dry run first. To see where you stand without it,
run `bash bootstrap/status.sh` yourself. One command,
`bash bootstrap/setup-base.sh`, does the base's scripted work and pauses for
what only you can do ([what it
does](settings-and-apps.md#one-command-sets-up-the-base)). The table below is the same list
([`bootstrap/steps.json`](../bootstrap/steps.json)).

On Claude Pro, type `/model sonnet` before `/adopt`: Claude Code's default
model on Pro is Opus, which uses your limits faster, and Sonnet is enough
for every step. Do one sitting per session, and start a new session for the
next one. `/adopt` picks up where the account stands. On Pro it also says
the Pro value at each step that has one ([on
Pro](before-you-start.md#on-pro-what-to-set-and-what-to-leave-off)).

Each step belongs to a track. `/adopt` runs the **base** steps: guidance,
the skills registries, repo settings, git hooks, machines, and the routines
that maintain them. `/adopt-evals` adds the **evals** steps: the eval
runner, its secrets and Apps, and the loop that measures, improves, and
removes skills and guidance. Evals need Claude Max 5x or Ultra ([which
plan](before-you-start.md#which-plan)).

Start with the base alone, and add evals once you have skills or guidance
worth protecting. Until then, nothing measures, improves, or removes your
skills and guidance automatically ([with or without
evals](before-you-start.md#with-or-without-evals) lists what waits). To set
up everything at once instead, run `/adopt-evals` from the start: it runs the
base steps first.

The base never creates `skills-evals`. The first evals steps do ([adding
skills-evals](evals-and-loop.md#adding-skills-evals)). Each check runs on
its own step's track, so the base can finish without that repo, and adding
evals later doesn't undo any base step.

Run every command from the kit's folder, with your config at `./fleet.env`.
`<you>` is your `OWNER`. Every script takes `--dry-run`, so use it first
each time. Scripts are idempotent: a second run prints `Nothing to change`.

A starter pull request contains the export's whole tree, including workflows
that run as soon as it merges. Review it before you merge, especially
`.github/workflows/`. Nothing is protected until `setup-base.sh` applies
`fleet.yml`, after the merges, so a check that can't pass yet won't block a merge. [Merging
the starter pull
requests](settings-and-apps.md#merging-the-starter-pull-requests) lists the
failures to expect. Don't add collaborators before step 20 is done.

<!-- quickstart:begin -->
<!-- generated from bootstrap/steps.json by bootstrap/render-quickstart.py: edit steps.json, then rerun it -->

| Step | What | Run | Time | Track | Read |
|---|---|---|---|---|---|
| 0 | Write fleet.env | `cp bootstrap/fleet.env.example fleet.env`, fill in `OWNER`, `OWNER_TWO`, `PLAN`, `CLAUDE_PLAN` and `TIME_ZONE` | 5 min | base | [before you start](before-you-start.md#the-config-file) |
| 1 | Run setup-base.sh | Write your privacy denylist at `~/.config/privacy-denylist.txt` (docs/skills.md, "The privacy check", has a sample). On GitHub, turn on "Keep my email addresses private" (Settings, Emails: https://github.com/settings/emails) and make Name in Settings, Public profile your `OWNER_NAME` handle or leave it empty: GitHub puts both on the merge commits it makes for you, for good. Then run `bootstrap/setup-base.sh`. It sets up the base from start to finish and pauses for what only you can do (the next steps). If it stops, run it again: it resumes. It adds the recommended optional content first; pass `--items none`, or the ids you want, to choose otherwise (`--dry-run` shows what it would do and changes nothing) | 15 min | base | [settings](settings-and-apps.md#one-command-sets-up-the-base) |
| 6 | Create the base GitHub Apps (three; two on PLAN=free) | `bootstrap/setup-base.sh` pauses here. For each App, open the file it names in a browser and click Create (GitHub's App manifest flow). On `PLAN=free` it creates two: it skips `settings-admin`, whose key would live in an environment a private repo has only on a paid plan, so you apply `fleet.yml` from your machine | 10 min | base | [settings](settings-and-apps.md#github-apps) |
| 7 | Install the base Apps | Open each `https://github.com/apps/<slug>/installations/new` link `bootstrap/setup-base.sh` prints and pick the repos it names | 10 min | base | [settings](settings-and-apps.md#installing-the-apps) |
| 4 | Merge the five starter pull requests | `bootstrap/setup-base.sh` prints one pull request per repo (`bootstrap/copy-starter.sh` makes each branch), already pinned to each other and without the example repos. Review each one and merge it with a merge commit, not a squash or a rebase; the script waits and continues by itself | 90 min | base | [settings](settings-and-apps.md#merging-the-starter-pull-requests) |
| 16 | Approve and merge the cloud guidance pin | `bootstrap/setup-base.sh` opens one more pull request, in `acsi-agentskills`: it sets the `_agent-guidance` commit that cloud sessions install the guidance from, so it waits for your approval in the `plugin-runtime-review` environment. Read it, approve it on the waiting job's page, and merge it | 5 min | base | [generated files](generated-files.md#the-scheduled-run-health-pin) |
| 20 | Let setup-base.sh finish | `bootstrap/setup-base.sh`, again if it stopped (it resumes). By then it has created the five repos with their labels, environments and variables, stored the privacy denylist, pinned every generated file and applied `fleet.yml` (run `bootstrap/apply-settings.sh` with `--owner <OWNER_TWO>` yourself, signed in as that account, if `fleet.yml` names repos of a second owner). It opens a pull request for a generated file only when a starter was squashed or merged before its pins were made | 10 min | base | [settings](settings-and-apps.md#one-command-sets-up-the-base) |
| 17 | Pin the Codex Cloud bootstrap | `bootstrap/setup-base.sh` makes this pin in `wsl-automation`'s starter pull request. If it is not done (a setup begun by hand, or a squash merge), run `bootstrap/regenerate.sh codex-pin` and merge what it opens; it pins your registry's hook and your `_agent-guidance`'s guidance installer for Codex Cloud | 5 min | base | [generated files (optional)](generated-files.md#the-codex-cloud-pin) |
| 21 | Set up each durable machine | `bootstrap/setup-base.sh` has set up the machine you ran it on. On each other one: `bootstrap/install-machine.sh` (add `--with-codex` if you use Codex) | 15 min | base | [machine](machine.md#install-on-each-durable-machine) |
| 22 | Schedule the machine jobs | `bootstrap/setup-base.sh` has written `~/.config/wsl-automation/settings.env` on the machine you ran it on, from `config/settings.env.example` in the wsl-automation clone, unless the file was there; do the same by hand on another machine. It ships `SKILLS_EVALS_URL=none` and `WAITING_FEED_URL=none`, so on the base the session miner, the usage census and the waiting feed log that they skipped and exit 0 (`add-evals.sh`, on the evals track, turns the first two on; set `WAITING_FEED_URL` when you create `waiting-feed`). Windows: the tasks run from a Windows checkout of wsl-automation, so clone it there with the `git clone` line `install-machine.sh` printed under WSL (for example into `$HOME\repos\wsl-automation`), then run `./scripts/register-tasks.ps1` in an elevated PowerShell 7 in that folder; on the base the jobs that do work are the ccstatusline config sync, the WSL memory log, the Docker watchdog and memory curation, and the optional waiting feed skips each minute until you create `waiting-feed` and set `WAITING_FEED_URL`. Linux or macOS: nothing to schedule on the base (the `REPOS_DIR` clone's `scripts/unix/install-schedule.sh` schedules only the usage census and the session miner, which serve evals, and the optional waiting feed), so mark this step done, or run `bash scripts/unix/install-schedule.sh <systemd\|launchd\|cron> --jobs waiting-feed` if you use the waiting feed | 30 min | base | [machine](machine.md#scheduled-jobs-wsl-automation) |
| 23 | Set up your cloud environments | At https://claude.ai/code, give each cloud environment the setup script from acsi-agentskills' `docs/multi-repo-delivery.md`, and network access **Limited** with **Allow package managers** checked and _agent-guidance's `docs/reference/network-allowlist-claude-environments.txt` as its allowed domains | 20 min | base | [machine](machine.md#cloud-environments) |
| 27 | Create the fleet worker routine | `bootstrap/setup-base.sh` pauses here. At https://claude.ai/code/routines, create one task (the Fleet worker, maintenance role): an API trigger only (no schedule), the GitHub connector, its prompt in docs/routines.md. Paste its fire URL and bearer at the prompts (Enter skips; run the script again when you have them); it stores them as `FLEET_WORKER_FIRE_URL` and `FLEET_WORKER_FIRE_BEARER` on `_agent-guidance`, whose fleet-worker-fire.yml fires it. The fire URL is the `https://api.anthropic.com/v1/claude_code/routines/trig_<id>/fire` its API trigger shows, not the routine's own `https://claude.ai/code/routines/trig_...` page; the token is shown once. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need. The Loop worker serves the eval loop, so the evals track creates it (step 41) | 10 min | base | [routines](routines.md#fleet-worker) |
| 28 | Create the prompt-audit sweep routine | `bootstrap/setup-base.sh` pauses here. At https://claude.ai/code/routines: API trigger only, its prompt in docs/routines.md. Paste its fire URL (the `https://api.anthropic.com/v1/claude_code/routines/trig_<id>/fire` its API trigger shows, not the routine's page URL) and bearer at the prompts (Enter skips; run the script again when you have them); it stores them on `_agent-guidance` as `PROMPT_AUDIT_SWEEP_FIRE_URL` (variable) and `PROMPT_AUDIT_SWEEP_FIRE_BEARER` (secret); the token is shown once. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 15 min | base | [routines](routines.md#prompt-audit-sweep) |
| 29 | Create the agent changelog watcher routine | At https://claude.ai/code/routines: weekly, Mondays at 01:03 UTC (`3 1 * * 1`; on Ultra, daily: `3 1 * * *`), in an environment of its own with no variables. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 20 min | base | [routines](routines.md#agent-changelog-watcher) |
| 30 | Schedule memory curation and memory promotion | Memory curation: a daily task from a claude.ai project thread, and the same on each durable machine. Memory promotion: a daily task at claude.ai/code/routines, which turns curation's issues into pull requests (docs/routines.md has the prompts). Set the project's Threads model to Sonnet (Project settings > General > Threads): the task runs as threads in that project, and a new project runs Opus. If your account has no Projects yet (a public beta, rolling out gradually), the machine task alone covers curation | 15 min | base | [routines](routines.md#memory-curation) |
| 26 | Optional: set up federation so eval.yml can get an Anthropic token | In the Anthropic Console, make a workspace with a spend limit. Then run its Connect workload wizard (https://platform.claude.com/keys/workload-identity, the GitHub Actions tile), which makes the issuer, service account and federation rule together. `bootstrap/add-evals.sh`, the command the next step runs, asks for the four ids (run it again if it has already run) | 20 min | evals | [routines (optional)](evals-and-loop.md#workload-identity-federation) |
| 33 | Run add-evals.sh and create the two eval GitHub Apps | Run `bootstrap/add-evals.sh`. It adds evals from start to finish and pauses for what only you can do (this step and the next four). It creates `skills-evals`, opens its pull request, then runs GitHub's App manifest flow: for each of the two Apps, open the file it names in a browser and click Create | 10 min | evals | [settings](settings-and-apps.md#github-apps) |
| 34 | Install the eval Apps | `bootstrap/add-evals.sh` prints what to install. Open the `https://github.com/apps/<slug>/installations/new` link it shows for each new App and pick the repos it names; then add `skills-evals` to the installations of `guidance-sync`, `settings-admin` and `settings-read` | 10 min | evals | [settings](settings-and-apps.md#installing-the-apps) |
| 41 | Create the Loop worker routine | `bootstrap/add-evals.sh` pauses here. At https://claude.ai/code/routines, create one task (the Loop worker, loop role): an API trigger only (no schedule), the GitHub connector, its prompt in docs/routines.md. Paste its fire URL and bearer at the prompts; the script stores them as `LOOP_WORKER_FIRE_URL` and `LOOP_WORKER_FIRE_BEARER` on `_agent-guidance`. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 10 min | evals | [routines](routines.md#fleet-worker) |
| 36 | Merge the skills-evals pull request | Review and merge the pull request `bootstrap/add-evals.sh` opened in `<you>/skills-evals`; the script waits and continues by itself | 20 min | evals | [evals](evals-and-loop.md#what-skills-evals-holds) |
| 24 | Create the eval runner routine | `bootstrap/add-evals.sh` pauses here. At https://claude.ai/code/routines, create an API-triggered routine with the prompt in skills-evals' `docs/routine/eval-runner-prompt.md`; paste the bearer it shows once and its `trig_...` id at the prompts. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 15 min | evals | [routines](routines.md#the-eval-runner) |
| 35 | Add skills-evals | `bootstrap/add-evals.sh`, again if it stopped (it resumes). It is done once you merge the two pull requests it prints last (in `repo-settings` and `_agent-guidance`). By then it has created `skills-evals` with its labels and results branch, stored the privacy list, run `bootstrap/create-environments.sh` (only after the Loop worker's values are stored), stored the eval runner's values, declared `skills-evals` in `fleet.yml`, applied the settings, and turned on the session miner and usage census on this machine | 10 min | evals | [evals](evals-and-loop.md#adding-skills-evals) |
| 32 | Optional: your explorer and the dashboard | Create two private claude.ai artifacts, in this order: your explorer, which shows the results (`explorer/dist/artifact/index.html` with your `latest.json` beside it), then the dashboard, which links to it (skills-evals' `dashboard/README.md`, Adopting it). One refresh, weekly on Max 5x and daily on Ultra, updates both | 30 min | evals | [routines (optional)](routines.md#dashboard-refresh) |
| any | Check | `bootstrap/status.sh` for where you are; `bootstrap/verify.sh` for the fast checks, `--only settings` or `--only regen:<task>` for the slow ones | | | [quick start](#where-you-are) |
<!-- quickstart:end -->

## Where you are

`bash bootstrap/status.sh` prints one line per step: `done`, `next`, `todo`,
`optional`, or `asked: done`. Steps marked `files` or `verify` in
`steps.json` are checked against GitHub every time. Anything the script
can't see, such as a routine saved at claude.ai, a pasted setup script, or
another machine, is an `ask` step:

```bash
bash bootstrap/status.sh --mark 24     # after you saved the eval runner routine
bash bootstrap/status.sh --unmark 24   # if you marked it by mistake
```

Your answers live in a state file outside every repo
(`~/.local/state/adopt-the-whole-system/<owner>.json`). `--track base` or
`--track evals` lists one track's steps and picks the next step from them.
Every run also prints how many required steps of each track are done (an
optional step is listed but never counted). When your `fleet.env` is not
`./fleet.env`, every command it prints carries your `--config`.

`bash bootstrap/verify.sh` checks the fast groups: repos, labels, branches,
environments, variables, Apps and their installations, secrets by name, and
the shape of the Fleet worker's and the prompt-audit sweep's fire URLs.
`--only settings` and `--only regen:<task>` clone repos to check for
settings drift and the regenerated files. Without evals (no `skills-evals`
yet), it checks the base alone and says so in one SKIP line. Use
`status.sh --track base` to check the base step by step.
