# Quick start

The easiest path is the guided one. Clone this repo outside any other git
repository (the [README](../README.md#start-here) says why), run `claude` in
the clone, and type `/adopt`. It checks your account with
[`bootstrap/status.sh`](../bootstrap/status.sh), explains the next step, and
runs each script with you, dry run first. To see where you stand without it,
run `bash bootstrap/status.sh` yourself. The table below is the same list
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
retires skills and guidance.

Start with the base alone, and add evals once you have skills or guidance
worth protecting. Until then, nothing measures, improves, or retires your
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
`.github/workflows/`. Nothing is protected until step 20 applies
`fleet.yml`, so a check that can't pass yet won't block a merge. [Merging
the starter pull
requests](settings-and-apps.md#merging-the-starter-pull-requests) lists the
failures to expect. Don't add collaborators before step 20.

<!-- quickstart:begin -->
<!-- generated from bootstrap/steps.json by bootstrap/render-quickstart.py: edit steps.json, then rerun it -->

| Step | What | Run | Time | Track | Read |
|---|---|---|---|---|---|
| 0 | Write fleet.env | `cp bootstrap/fleet.env.example fleet.env`, fill in `OWNER`, `OWNER_TWO`, `PLAN`, `CLAUDE_PLAN` and `TIME_ZONE` | 5 min | base | [before you start](before-you-start.md#the-config-file) |
| 1 | Choose optional skills, guidance and git hooks | `bootstrap/add-content.sh --items recommended --dry-run`, then the same without `--dry-run` (or name the items you want, or `--items none`) | 10 min | base | [skills](skills.md#choosing-optional-content) |
| 2 | Create the five base repos | `bootstrap/create-repos.sh` (all but `skills-evals`, which only evals use: the evals track creates it) | 5 min | base | [settings](settings-and-apps.md#the-six-repos) |
| 3 | Store the privacy denylist | `bootstrap/set-secrets.sh --only privacy --denylist ~/.config/privacy-denylist.txt` (the file this machine's pre-push check and write-marker hook read); commit in these repos as the kit does, under `OWNER_NAME` and your GitHub noreply address, and keep your email private on GitHub (the linked section says how) | 10 min | base | [skills](skills.md#the-privacy-check) |
| 4 | Copy repo-settings and merge it | `bootstrap/copy-starter.sh starter/repo-settings <you>/repo-settings`, then review and merge the pull request | 20 min | base | [settings](settings-and-apps.md#merging-the-starter-pull-requests) |
| 5 | Create the environments | `bootstrap/create-environments.sh` (its `routine-fire` environment waits for the evals track's `skills-evals`) | 3 min | base | [settings](settings-and-apps.md#environments) |
| 6 | Create the base GitHub Apps (three; two on PLAN=free) | `bootstrap/create-apps.sh guidance-sync settings-admin settings-read` (GitHub's App manifest flow, once per App, in the browser). On `PLAN=free` it creates two: it skips `settings-admin`, whose key would live in an environment a private repo has only on a paid plan, so you apply `fleet.yml` from your machine (step 20) | 20 min | base | [settings](settings-and-apps.md#github-apps) |
| 7 | Install the base Apps | Open each `https://github.com/apps/<slug>/installations/new` link `create-apps.sh` printed and pick the repos it names | 10 min | base | [settings](settings-and-apps.md#installing-the-apps) |
| 8 | Copy the App id into repo-settings | `bootstrap/create-environments.sh` again | 2 min | base | [settings](settings-and-apps.md#github-apps) |
| 9 | Drop the example repos from fleet.yml | In a pull request on `<you>/repo-settings`, remove the three `example-site-*` entries from `repo-settings/fleet.yml` (unless you have those repos); the tests read that file, so none needs changing. Start the pull request's description with a `## TLDR` heading, or its agent-checks fail | 15 min | base | [settings](generated-files.md#example-repos-in-fleetyml) |
| 10 | Copy _agent-guidance and merge it | `bootstrap/copy-starter.sh starter/agent-guidance <you>/_agent-guidance`, then review and merge | 30 min | base | [guidance](guidance.md#what-_agent-guidance-holds) |
| 11 | Drop the example repos from repos.yml | In a pull request on `<you>/_agent-guidance`, remove the `example-site-*` names from `repos.yml` `cron_coverage.fleet` and `skills_bootstrap.repos`, and from the attached-repos list in `docs/routines/fleet-worker.md`, which a test holds to the first (unless you have those repos), and `skills-evals` too if an older kit's copy lists it before you have that repo. This step's check is that both lists name only repos one of your owners has. Start the pull request's description with a `## TLDR` heading, or its agent-checks fail | 10 min | base | [guidance](generated-files.md#example-repos-in-fleetyml) |
| 12 | Copy the two registries and merge them | `bootstrap/copy-starter.sh starter/agent-skills <you>/acsi-agentskills` and `bootstrap/copy-starter.sh starter/agent-skills-private <you>/acsi-agentskills-private`, then review and merge | 30 min | base | [skills](skills.md#the-registry) |
| 13 | Copy wsl-automation and merge it | `bootstrap/copy-starter.sh starter/wsl-automation <you>/wsl-automation`, then review and merge | 20 min | base | [machine](machine.md#scheduled-jobs-wsl-automation) |
| 14 | Pin every skills.lock to your registry | `bootstrap/regenerate.sh skills-locks`, merge, then run it again for the other four repos | 15 min | base | [generated files](generated-files.md#the-skills-locks) |
| 15 | Pin the skills-bootstrap hook | `bootstrap/regenerate.sh hook-pin`, then merge | 5 min | base | [generated files](generated-files.md#the-skills-bootstrap-hook-pin) |
| 16 | Pin the scheduled-run-health reusable | `bootstrap/regenerate.sh run-health-sha`, then merge the three pull requests; the one in `acsi-agentskills` also sets the `_agent-guidance` commit that cloud sessions install the guidance from and that its CI checks out, so it waits for your approval in the `plugin-runtime-review` environment: read it and approve it on the waiting job's page | 5 min | base | [generated files](generated-files.md#the-scheduled-run-health-pin) |
| 17 | Pin the Codex Cloud bootstrap | `bootstrap/regenerate.sh codex-pin`, then merge; it pins your registry's hook and your `_agent-guidance`'s guidance installer for Codex Cloud | 5 min | base | [generated files (optional)](generated-files.md#the-codex-cloud-pin) |
| 18 | Regenerate the action lockfiles | `gh extension install github/gh-actions-lock`, then `bootstrap/regenerate.sh actions-lock` and merge what it opens | 10 min | base | [generated files](generated-files.md#the-action-lockfiles) |
| 20 | Apply fleet.yml: protect every repo | `bootstrap/apply-settings.sh` (and `--owner <OWNER_TWO>` signed in as that account; `fleet.yml` declares no `skills-evals` until the evals track adds it) | 5 min | base | [settings](settings-and-apps.md#the-first-apply) |
| 21 | Set up each durable machine | On each one: `bootstrap/install-machine.sh` (add `--with-codex` if you use Codex) | 15 min | base | [machine](machine.md#install-on-each-durable-machine) |
| 22 | Schedule the machine jobs | First, in the distro (or on Linux or macOS), copy `config/settings.env.example` from the wsl-automation clone `install-machine.sh` made beside the others in `REPOS_DIR` (step 21; default `~/repos/wsl-automation`) to `~/.config/wsl-automation/settings.env` (every job reads it) and check its repositories, `LESSONS_CLONE` and `WSL_AUTOMATION_AGENT_OWNER_ROOTS` (the folder that holds your clones). It ships `SKILLS_EVALS_URL=none` and `WAITING_FEED_URL=none`: the session miner and the usage census run code from skills-evals, and the waiting feed pushes to a feed repository the base does not create, so on the base they log that they skipped and exit 0 (step 42 turns the first two on; set `WAITING_FEED_URL` when you create `waiting-feed`). Windows: the tasks run from a Windows checkout of wsl-automation, so clone it there with the `git clone` line `install-machine.sh` printed under WSL (for example into `$HOME\repos\wsl-automation`), then run `./scripts/register-tasks.ps1` in an elevated PowerShell 7 in that folder; on the base the jobs that do work are the ccstatusline config sync, the WSL memory log, the Docker watchdog and memory curation, and the optional waiting feed skips each minute until you create `waiting-feed` and set `WAITING_FEED_URL`. Linux or macOS: nothing to schedule on the base (the `REPOS_DIR` clone's `scripts/unix/install-schedule.sh` schedules only the usage census and the session miner, which serve evals, and the optional waiting feed), so mark this step done, or run `bash scripts/unix/install-schedule.sh <systemd\|launchd\|cron> --jobs waiting-feed` if you use the waiting feed | 30 min | base | [machine](machine.md#scheduled-jobs-wsl-automation) |
| 23 | Set up your cloud environments | At https://claude.ai/code, give each cloud environment the setup script from acsi-agentskills' `docs/multi-repo-delivery.md`, and network access **Limited** with **Allow package managers** checked and _agent-guidance's `docs/reference/network-allowlist-claude-environments.txt` as its allowed domains | 20 min | base | [machine](machine.md#cloud-environments) |
| 27 | Create the fleet worker routine | At https://claude.ai/code/routines, one task (the Fleet worker, maintenance role): an API trigger only (no schedule), the GitHub connector, its prompt in docs/routines.md; set FLEET_WORKER_FIRE_URL and FLEET_WORKER_FIRE_BEARER on _agent-guidance, whose fleet-worker-fire.yml fires it (create-environments.sh left the URL `none`, which skips the fire with a "not set up yet" notice; set it to the fire URL the routine's API trigger shows, `https://api.anthropic.com/v1/claude_code/routines/trig_<id>/fire`, not the routine's own `https://claude.ai/code/routines/trig_...` page. This step's check is that the URL has that shape and the bearer is set; the token is shown once, and bootstrap/README.md has the commands). Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need. The Loop worker serves the eval loop, so the evals track creates it (step 41) | 10 min | base | [routines](routines.md#fleet-worker) |
| 28 | Create the prompt-audit sweep routine | At https://claude.ai/code/routines: API trigger only; store its fire URL (the `https://api.anthropic.com/v1/claude_code/routines/trig_<id>/fire` its API trigger shows, not the routine's page URL) and bearer on _agent-guidance as PROMPT_AUDIT_SWEEP_FIRE_URL (variable) and PROMPT_AUDIT_SWEEP_FIRE_BEARER (secret); this step's check is that the URL has that shape and the bearer is set; the token is shown once, and bootstrap/README.md has the commands. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 15 min | base | [routines](routines.md#prompt-audit-sweep) |
| 29 | Create the agent changelog watcher routine | At https://claude.ai/code/routines: daily at 01:03 UTC (on Pro, weekly: `3 1 * * 1`), in an environment of its own with no variables. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 20 min | base | [routines](routines.md#agent-changelog-watcher) |
| 30 | Schedule memory curation and memory promotion | Memory curation: a daily task from a claude.ai project thread, and the same on each durable machine. Memory promotion: a daily task at claude.ai/code/routines, which turns curation's issues into pull requests (docs/routines.md has the prompts). Set the project's Threads model to Sonnet (Project settings > General > Threads): the task runs as threads in that project, and a new project runs Opus. If your account has no Projects yet (a public beta, rolling out gradually), the machine task alone covers curation | 15 min | base | [routines](routines.md#memory-curation) |
| 35 | Create skills-evals | `bootstrap/create-repos.sh skills-evals` (with its labels and its `persistent/eval-results` branch), then `bootstrap/set-secrets.sh --only privacy --denylist ~/.config/privacy-denylist.txt` again: it stores `PRIVACY_DENYLIST` in `skills-evals`, whose required `test` job fails closed without it, and leaves the base repos' copies alone | 5 min | evals | [evals](evals-and-loop.md#adding-skills-evals) |
| 36 | Copy skills-evals and merge it | `bootstrap/copy-starter.sh starter/skills-evals <you>/skills-evals`, then review and merge | 20 min | evals | [evals](evals-and-loop.md#what-skills-evals-holds) |
| 42 | Turn on the session miner and the usage census | On each durable machine, in `~/.config/wsl-automation/settings.env`, change `SKILLS_EVALS_URL=none` to `SKILLS_EVALS_URL=https://github.com/<you>/skills-evals.git`; then, in your wsl-automation clone, run `bash scripts/run-session-miner.sh --dry-run` once (a scheduled miner run refuses until one dry run has succeeded). Windows: the tasks are already registered. Linux or macOS: `bash scripts/unix/install-schedule.sh <systemd\|launchd\|cron> --jobs usage-census,session-miner` | 20 min | evals | [machine](machine.md#scheduled-jobs-wsl-automation) |
| 33 | Create the three eval GitHub Apps | `bootstrap/create-apps.sh eval-improve roster registry-read` (GitHub's App manifest flow, once per App, in the browser) | 10 min | evals | [settings](settings-and-apps.md#github-apps) |
| 34 | Install the eval Apps | Open the `https://github.com/apps/<slug>/installations/new` link `create-apps.sh` printed for each and pick the repos it names; then add `skills-evals` to the installations of `guidance-sync`, `settings-admin` and `settings-read` | 10 min | evals | [settings](settings-and-apps.md#installing-the-apps) |
| 41 | Create the Loop worker routine | At https://claude.ai/code/routines, one task (the Loop worker, loop role): an API trigger only (no schedule), the GitHub connector, its prompt in docs/routines.md; set LOOP_WORKER_FIRE_URL (replacing the `none` create-environments.sh wrote) and LOOP_WORKER_FIRE_BEARER on _agent-guidance (create-environments.sh already set LOOP_WORKER_EVERY_HOURS from CLAUDE_PLAN). fleet-worker-fire.yml skips its fire while EVALS_REPO is none and fires it once the next step flips EVALS_REPO to skills-evals, so this comes first. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 10 min | evals | [routines](routines.md#fleet-worker) |
| 37 | Create its environment and copy the roster App's id | `bootstrap/create-environments.sh` again (the `routine-fire` environment in `skills-evals`, `ROSTER_WRITER_APP_ID` in `repo-settings`, and `EVALS_REPO` on `_agent-guidance`, which flips from `none` to `<owner>/skills-evals`) | 3 min | evals | [evals](settings-and-apps.md#environments) |
| 38 | Pin skills-evals' generated files | `bootstrap/regenerate.sh run-health-sha` and `bootstrap/regenerate.sh actions-lock` again, then merge what they open in `skills-evals` | 10 min | evals | [evals](evals-and-loop.md#adding-skills-evals) |
| 40 | Declare skills-evals in fleet.yml and the coverage list | `bootstrap/regenerate.sh evals-fleet`, then merge the pull requests it opens: in `repo-settings` it moves `skills-evals`' element from `repo-settings/fleet.evals.yml` into `repo-settings/fleet.yml`, and in `_agent-guidance` it adds `skills-evals` to `repos.yml` `cron_coverage.fleet` and to the attached-repos list in `docs/routines/fleet-worker.md` | 5 min | evals | [evals](evals-and-loop.md#adding-skills-evals) |
| 39 | Apply fleet.yml to skills-evals | `bootstrap/apply-settings.sh` again: it now includes `skills-evals` | 5 min | evals | [evals](settings-and-apps.md#the-first-apply) |
| 19 | Decide eval.yml's default fixture | `.github/workflows/eval.yml`'s `fixture` default, `evals/workflow-path-audit/required-check-routing`, ships with the kit and runs as it is: keep it, or change it to a fixture of your own in a pull request on `<you>/skills-evals` | 10 min | evals | [generated files](generated-files.md#the-evalyml-fixture-default) |
| 24 | Create the eval runner routine | At https://claude.ai/code/routines: an API-triggered routine with the prompt in skills-evals' `docs/routine/eval-runner-prompt.md`; keep the bearer it shows once and its `trig_...` id for the next step. Pick the model its table in docs/routines.md names (Sonnet on Pro) instead of leaving the selector on Default, which follows the account default (Opus on Pro, by Anthropic's model page); remove the connectors it does not need | 15 min | evals | [routines](routines.md#the-eval-runner) |
| 25 | Store the eval runner's bearer and trigger id | `bootstrap/set-secrets.sh --only routine-fire` | 5 min | evals | [routines](routines.md#the-eval-runner) |
| 26 | Optional: let eval.yml trade OIDC for an Anthropic token | In the Anthropic Console, set up workload identity federation for `skills-evals`, put its four ids in fleet.env, then `bootstrap/create-environments.sh` | 20 min | evals | [routines (optional)](evals-and-loop.md#workload-identity-federation) |
| 32 | Optional: the dashboard and the explorer page | Create two claude.ai artifacts: the private build as a Dashboard artifact (skills-evals' `dashboard/README.md`, Adopting it), refreshed every 2 hours, and the public build `explorer/dist/artifact/index.html` as an artifact with your `latest.json` beside it; both start private | 30 min | evals | [routines (optional)](routines.md#dashboard-refresh) |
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
