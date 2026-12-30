# Machines and cloud environments

The repos hold the system, but each machine you work on needs some one-time
setup, and so does each claude.ai cloud environment.

## Install on each durable machine

A durable machine is one you keep, such as a laptop, a desktop, or a WSL
distro. A cloud session, by contrast, starts from a snapshot. On each
durable machine, run:

```bash
bash bootstrap/install-machine.sh             # add --dry-run to see it first
bash bootstrap/install-machine.sh --with-codex  # also wire Codex, if ~/.codex exists
```

`setup-base.sh` runs it on the machine you run that on, so these commands are
for your other ones.

It clones your `acsi-agentskills` and `_agent-guidance` into the `REPOS_DIR`
from `fleet.env`, or fast-forwards them when the clone is clean and on its
default branch. It refuses a clone whose `origin` is not your repo, then
runs each repo's installer:

1. `acsi-agentskills`' `setup.sh --owner-machine` registers both
   marketplaces and enables the plugins in `~/.claude/settings.json`. It
   also sets `syncClaudeAiSkills: false` there, so your claude.ai account's
   skills stop loading in terminals, and `disableSkillShellExecution: true`.
   It writes the fleet-guidance owner marker and installs the launcher that
   step 4 registers. On Windows, run the installer in both Git Bash and WSL,
   because each has its own home.
2. `acsi-agentskills`' `scripts/install-agent-hooks.sh` installs the
   config-based git hooks (Git 2.54+) that run `.githooks/agent-checks` on
   every commit and push. They apply only in clones of your two owners'
   repos (one `includeIf` per owner). `setup.sh --owner-machine`
   already runs this script, so this second run changes nothing.
3. `_agent-guidance`'s `scripts/register-memory-home-hook.sh` registers the
   user-level `memory-home.sh` hook
   ([memory](guidance.md#memory-that-points-at-its-home)).
4. With `--with-codex`, `_agent-guidance`'s `scripts/register-codex-hook.sh`
   registers the launcher from step 1, and refuses to run without it. Then
   run `codex`, type `/hooks`, and trust the hook once.

Every installer is idempotent, so run it again after a plugin is added or
moved. The fleet guidance itself needs nothing more: step 1 also writes the
owner marker (`~/.config/fleet-guidance/owner`), and with it the
`fleet-memory` hook (delivered by the plugin, not carried by each repo) installs the guidance into
`~/.claude/CLAUDE.md` at the first session in any fleet repo. Without the
marker the hook does nothing on a durable machine
([guidance](guidance.md#the-sync)).

## What every session carries

The fleet guidance and each installed skill's name and description are in
the context of every session, on every turn, whether or not the task uses
them. This is what the kit ships, in bytes (a token is about four bytes of
English):

<!-- generated:always-loaded by export/doc_regions.py; it counts the files, so run it with --write -->
| What | Items | Bytes | Loaded when |
|---|---|---|---|
| Core guidance (`agents-md/base.md` as shipped) | 11 | 13,709 | always |
| Recommended guidance, safety | 4 | 3,420 | your choice in step 1 |
| Recommended guidance, habits | 3 | 2,059 | your choice in step 1 |
| Opinionated guidance: `finding-your-unknowns` | 1 | 1,014 | your choice in step 1 |
| Opinionated guidance: `anything-you-name-gets-its-link` | 1 | 885 | your choice in step 1 |
| Opinionated guidance: `subagent-delegation` | 1 | 2,643 | your choice in step 1 |
| Opinionated guidance: `dependency-updates` | 1 | 536 | your choice in step 1 |
| Core skills (name and description) | 4 | 2,664 | always |
| Recommended skills (name and description) | 2 | 678 | your choice in step 1 |
| Opinionated skills (name and description) | 2 | 765 | your choice in step 1 |
<!-- /generated:always-loaded -->

A skill's body loads only when the skill is used. Each repo's `AGENTS.md`
adds its short stub and that repo's own notes on top. Sections and skills
you add later count the same way, and on Pro the context you carry is part
of what each turn costs, so choose the optional content in step 1 with this
table in view ([choosing optional
content](skills.md#choosing-optional-content)).

To turn parts off:

- **The guidance, on one machine:** set `FLEET_GUIDANCE_SKIP=1` in that
  machine's environment. The next session removes the installed block from
  `~/.claude/CLAUDE.md` (and from `~/.codex/AGENTS.md`) and installs
  nothing; unset it to get the guidance back. Your repos' `AGENTS.md` stubs
  still load.
- **An optional section or skill:** don't choose it in step 1, or remove it
  later in a pull request on `_agent-guidance` or `acsi-agentskills`.
- **Your claude.ai account's skills:** `setup.sh --owner-machine` (step 1
  of the installer above) already turns these off in terminals with
  `syncClaudeAiSkills: false`. That includes the document skills Anthropic
  provides on the account, so a terminal session no longer lists them. Set
  it back to `true` in `~/.claude/settings.json` if you want them, at the
  cost of every one of their descriptions.
- **Shell lines in skills:** the installer also sets
  `disableSkillShellExecution: true`, so a `` !`command` `` line in a
  `SKILL.md` is not run when the skill loads. No skill in the kit uses that
  syntax. This one costs no context; it closes a path from a skill's text
  to a command.

## Scheduled jobs (wsl-automation)

**What a base-only machine schedules** (no `skills-evals`, so
`SKILLS_EVALS_URL=none`):

- **Windows:** `register-tasks.ps1` registers every task. The ones that do
  work on the base are the ccstatusline config sync, the WSL memory log, the
  Docker watchdog and memory curation. The session miner, the usage census
  and the waiting feed (`WAITING_FEED_URL=none`) log that they skipped and
  exit 0. To use the feed, create `waiting-feed` and set `WAITING_FEED_URL`
  (optional).
- **Linux and macOS:** nothing. `scripts/unix/install-schedule.sh` schedules
  the usage census and the session miner, which serve evals, and the
  optional waiting feed. Skip it on the base (mark the quick start's step 22
  done), or schedule `--jobs waiting-feed` if you use the feed.

[`wsl-automation`](../starter/wsl-automation/README.md) schedules the jobs
that must run on your machine because they read its transcripts or use its
login:

| Job | When | What it does |
|---|---|---|
| session miner | daily at 07:17 | turns your transcripts into short, redacted lesson records on `acsi-agentskills-private`'s `persistent/lessons` |
| usage census | daily at 12:37 | publishes which models and skills you ran each week to `skills-evals`' `persistent/eval-results`; the roster picks eval models from it and the planner improves the most used skills first |
| memory curation | daily at 13:47 (Windows with WSL only) | curates the memory notes of both homes, WSL's and the Windows profile's ([routines](routines.md#memory-curation)) |
| waiting feed | every minute | publishes the sessions waiting on you to a private `waiting-feed` repo. Optional on Linux and macOS; on Windows the task is always registered, and skips (logs one line, exits 0) while `WAITING_FEED_URL=none`, which the settings example ships |

On Windows, `register-tasks.ps1` also registers three housekeeping tasks: a
ccstatusline config sync and a WSL memory log, both every 5 minutes, and a
Docker Desktop WSL integration watchdog. It registers a Codex Cloud
environment sync too, which stays disabled unless you pass
`-EnableCodexTasks`.

**Where the clone is.** `install-machine.sh` (step 21) clones
`wsl-automation` into `REPOS_DIR` beside the other two (default
`~/repos/wsl-automation`): that is the clone to copy the settings example
from, and the one Linux and macOS schedule from. On Windows the tasks run
from a Windows checkout instead (the Bash tasks reach it through its `/mnt`
path, as the repo's README says), so clone it once on the Windows side, in
PowerShell 7, with the line `install-machine.sh` prints under WSL:
`git clone https://github.com/<you>/wsl-automation.git $HOME\repos\wsl-automation`.

**On Windows** (WSL), from that Windows checkout, once per machine:

1. Install PowerShell 7.6 or newer from the MSI, not the Microsoft Store
   (`winget install --id Microsoft.PowerShell --scope machine`).
2. From an elevated prompt, run `.\scripts\grant-keeper-batch-logon.ps1`. It
   gives your account the "Log on as a batch job" right the background tasks
   need.
3. From an elevated PowerShell 7 prompt, run `.\scripts\register-tasks.ps1`.
   Add `-WhatIf` to preview the change, or `-DistroName <name>` if your
   distro is not `Ubuntu`.
4. From a normal prompt, run `.\scripts\install-ccstatusline.ps1`.

**On Linux or macOS**, run
`bash scripts/unix/install-schedule.sh <systemd|launchd|cron>`. Add
`--jobs usage-census,session-miner,waiting-feed` to choose jobs, or
`--print` to change nothing. macOS needs `brew install flock coreutils`.
The installer checks the tools (and, for systemd, a user bus) first and, if
any is missing, lists them all with the fix and writes nothing. The waiting
feed is Linux and WSL only (macOS keeps Claude Code's login in the Keychain),
so the installer skips it on a Mac.
systemd needs `loginctl enable-linger "$USER"` so jobs keep running while
you are logged out.

**Every Bash job reads its settings from one file** and has no built-in
repository, so a job whose key is missing exits 2 and names it. Before you
register the jobs, copy the repo's `config/settings.env.example` to
`~/.config/wsl-automation/settings.env`, in the distro or on Linux or macOS.
On the machine you ran it on, `setup-base.sh` has written that file unless it
existed; check it. `copy-starter.sh` has already put your owner in it. It ships
`SKILLS_EVALS_URL=none`: the usage census and the session miner run code
from `skills-evals`, so without it they log that they skipped and exit 0.
`bootstrap/add-evals.sh` (quick start step 35) sets it to your
`skills-evals` URL on the machine you run it on, runs the session miner once
with `--dry-run`, and schedules the two jobs. On each further durable machine,
run `bash bootstrap/add-evals.sh` there again: it skips what is done on GitHub
and sets up that machine.
It ships `WAITING_FEED_URL=none` the same way: with no `waiting-feed`
repository the every-minute feed task logs that it skipped and exits 0.
Unset, it exits 2 naming the key.
Check `LESSONS_CLONE` (session miner),
`WAITING_FEED_URL` (waiting feed), `MEMORY_MAP_URL` (memory map refresh),
`AGENT_GUIDANCE_URL` (memory curation),
and `CODEX_CLOUD_GUIDANCE_REPOSITORY` (Codex Cloud sync, as `owner/name`).
Set `WSL_AUTOMATION_AGENT_OWNER_ROOTS` to the folder that holds your clones
(several separated by `:`): the agent workspace trust scripts read it off
Windows and have no default. On Windows they read the user environment
variable of that name instead, with `;` between folders.
The README's "Settings file for the Bash tasks" has the format.

**The session miner refuses to run** until you set it up and run it once by
hand, in the distro. It needs:

- a privacy denylist outside every repo (`~/.config/privacy-denylist.txt`,
  with the same patterns as the `PRIVACY_DENYLIST` secret);
- a clone of `acsi-agentskills-private` (for example at
  `~/repos/acsi-agentskills-private`), with a git credential that works
  without a desktop session (`gh auth setup-git` with a file-stored token);
- `python3-yaml`;
- `LESSONS_CLONE` and `SKILLS_EVALS_URL` in `settings.env`. Both are
  required and have no default, so the wrapper exits 2 and names whichever
  is unset; `SKILLS_EVALS_URL=none` turns the miner off instead.

Then run `bash scripts/run-session-miner.sh --dry-run`. It files no issues
until you set `FILE_ISSUES=on`, so read a sample of its records first. The
README's "Session miner task" has every setting.

**The waiting feed** needs its own private repo:
`bash bootstrap/create-repos.sh --with-optional` creates `waiting-feed`; then
set `WAITING_FEED_URL` in `settings.env` to its clone URL (replacing `none`).

## Cloud environments

A claude.ai cloud environment (https://claude.ai/code, the environment
menu) sets the network access and a setup script for every session started
in it. Create one for your fleet work and give it:

- **Network access:** **Limited**, with **Allow package managers** checked
  (a new environment starts that way), and the domains in `_agent-guidance`'s
  [`docs/reference/network-allowlist-claude-environments.txt`](../starter/agent-guidance/docs/reference/network-allowlist-claude-environments.txt)
  in **Allowed domains**. Anthropic's [cloud environments
  page](https://code.claude.com/docs/en/cloud-environments) says: "While
  **Allow package managers** is checked, sessions in this environment reach
  the default allowlist as well as the domains you list." Keep it checked:
  the setup script below downloads the guidance installer from
  `raw.githubusercontent.com` and may install packages with `apt-get`, and
  that default allowlist holds both (the file lists
  `raw.githubusercontent.com` as well, so the download keeps working if the
  box is ever cleared). An environment saved earlier as "Custom" opens as
  **Limited** with its list and that box as you set them, by the same page.
  The file names none of your own hosts: add your website's, if a session
  needs them, and record every change in its sidecar,
  `network-allowlist-claude-environments.CHANGELOG.md`, as
  `docs/reference/network-allowlists.md` there says. A line is a bare
  domain, with no room for a comment.
- **Setup script:** the one in `acsi-agentskills`'
  [`docs/multi-repo-delivery.md`](../starter/agent-skills/docs/multi-repo-delivery.md),
  "The wiring (cloud only)", with its project directory set to the one your
  sessions open. A single-repo session doesn't need it, because the repo's
  `skills-bootstrap.sh` hook installs its locked skills. A session opened on
  several repos does, because hooks are read only from the working directory
  and `~`. The script must end with `exit 0`, because a failed setup script
  stops the session from starting.

A cloud session installs the fleet guidance only once the pull request
from quick start step 16 is merged in `acsi-agentskills`: until then
`scripts/cloud-env-setup.sh` names a commit your `_agent-guidance` doesn't
have, and the session prints `fleet-guidance: setup skipped` ([the
pin](generated-files.md#the-scheduled-run-health-pin)).

Each routine names its environment ([routines](routines.md)).
`wsl-automation`'s `scripts/sync-codex-cloud-environments.sh` keeps Codex
Cloud environments in step (see its README, "Codex Cloud environment sync
task"), once you have set [the Codex Cloud
pin](generated-files.md#the-codex-cloud-pin).
