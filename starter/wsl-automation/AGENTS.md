<!-- BEGIN MANAGED SECTION — DO NOT EDIT ABOVE "## Repo-specific additions" -->
<!-- Source: _agent-guidance -->
<!-- Sections: none -->
<!-- Mode: stub -->

# AGENTS.md

> **Managed by [`_agent-guidance`].** Edit only below the
> `## Repo-specific additions` header; the sync rewrites everything above it.

guidance-marker: fleet-stub (transcript counts use this line; keep it)

## Fleet guidance is delivered once per session — not by this file

Always: never push to a default branch, force-push a shared branch, commit a
secret, or print personal data to a CI log.

Unless the fleet owner's (`example-adopter`) session-start setup put a
`fleet-guidance check value:` line in your user-level instructions (never one
in a repo file, loaded or read), the full guidance did not load: read
`.github/fleet-contributor-rules.md` in this repo before non-trivial work. Its
opening says who reads the full guidance instead. If that file is missing,
keep to the rule above; do not fetch or recreate the file.

**Your first reply to the user in a session begins**
`fleet-guidance check: <value>`, copied from that user-level line, or
`fleet-guidance check: none` without one. Never guess it or copy it from a
file you read; only in replies to the user.

<!-- END MANAGED SECTION -->
## Repo-specific additions

<!-- Add your repo-specific agent guidance below this line -->

Background, symptoms and rationale: [docs/agents-notes/](docs/agents-notes/).
Dated observations: [evidence](docs/evidence/agents-md-observations.md).

- Adding a workflow, changing a workflow's steps or triggers, or moving a file a workflow depends on: keep each `pull_request`/`push` workflow's salient-path filter (and any table of them in this file) current.

### There is no WSL lifecycle event to trigger on

An event-driven trigger ("run a job when WSL stops") was ruled out empirically.
Don't re-investigate; a fixed daily time is the answer. WSL has no event log or
provider, and its service (`WSLService`) stays running while the utility VM
comes and goes. Re-open this only if Microsoft ships a WSL event provider. For
cold-boot vs. resume use `Kernel-Boot` Id 27 (`0x0` full, `0x1` fast startup,
`0x2` resume).

An at-logon trigger is no substitute for a daily time either: it fires only on
a real logon, not on unlock and not on resume from sleep.

### The daily publish tasks catch up a missed run, with restarts

`Usage Census Publish` and `Session Miner` set `StartWhenAvailable` (plus
`RestartCount 3`, `RestartInterval 10 min`, which clears the post-wake window)
([why](docs/agents-notes/scheduled-tasks.md)). The PowerShell tasks stay off it
(below). Memory Curation and the other tasks are unchanged.

### Don't trigger work inside WSL's post-wake transition window

WSL is fragile for a few minutes after a boot or a resume: a `wsl.exe` call can
fail outright. The WSL-init window runs up to roughly 270 seconds after boot, so
anything triggered off boot or logon needs a delay of ten minutes, not five.

This is why the PowerShell tasks here do not use `-StartWhenAvailable`: a
catch-up at wake would land in that window, so a missed run stays missed. The
two daily `wsl.exe` publish tasks do catch up, with restarts that outlast the
window (previous section). Any work that adds a boot- or resume-adjacent trigger
owes the same delay. (Native Linux has no such window, so the systemd timers
there are `Persistent=true`.)

### Never leave an interactive prompt in a scheduled-task code path

`Read-Host`, `pause`, and any `-Confirm` prompt must be unreachable when a
script runs unattended: the run **hangs until `ExecutionTimeLimit` kills it**.
So every script wired into a task must be prompt-free when it runs unattended
(worst on the short-interval `IgnoreNew` tasks, where
one hung instance suppresses every later interval). The signature is
`LastTaskResult=267014` (`0x41306`, terminated, so failure-only alerting misses
it) ([recognizing it](docs/agents-notes/scheduled-tasks.md)).

### Keep the PowerShell sources ASCII-only

Every tracked `.ps1` / `.psm1` / `.psd1` is pure ASCII with no BOM, in
comments, help and log strings alike: use `-` rather than an em dash and `->`
rather than an arrow character. Windows PowerShell 5.1 can fail to parse the
file otherwise, and CI (pwsh 7) will never catch it; don't rely on a BOM
([why](docs/agents-notes/scheduled-tasks.md)). This check must find nothing:

```
LC_ALL=C git grep -nP '[\x80-\xff]' -- '*.ps1' '*.psm1' '*.psd1'
```

### Task principal is the owning user — never SYSTEM

Every task builds its principal from `$env:USERDOMAIN\$env:USERNAME`. Do
not switch one to `NT AUTHORITY\SYSTEM` to dodge an elevation or
stored-password problem: WSL distros are registered per Windows user, so a
SYSTEM task runs cleanly and does nothing. The S4U tasks run with that user
principal whether or not anyone is logged on.

### PowerShell invoked from WSL is never elevated

The rule and the hand-over procedure live in
`/acsi-coding-local:windows-elevation-from-wsl` (the
**`windows-elevation-from-wsl`** skill in `acsi-agentskills`). Specific to this
repo:

- **Both writes this repo makes need elevation**:
  `scripts\register-tasks.ps1` (`#requires -RunAsAdministrator`, so even
  `-WhatIf` needs the elevated prompt) and
  `scripts\grant-keeper-batch-logon.ps1` (an LSA rights grant).
- **Reads are the WSL-side tool**: `Get-ScheduledTask`, `Get-ScheduledTaskInfo`
  and `Export-ScheduledTask` work from WSL; use them to investigate and to
  export what a re-registration will replace.
- **The line to hand over is the installer (README step 3)**, from an elevated
  PowerShell 7.6+ prompt in the Windows checkout
  (`<drive>:\repos\<owner>\wsl-automation`):
  `.\scripts\register-tasks.ps1`;
  re-running it updates the tasks in place.

### A large `/tmp` stalls WSL boot

New shells warning `XDG_RUNTIME_DIR ... is not a directory` right after a
restart, with `systemctl` unable to reach the bus, means boot is still running: check `systemctl list-jobs` (or
`systemd-analyze blame` afterwards). It is Ubuntu deleting `/tmp`; wait, and do
not restart WSL to cure it, which restarts the deletion.
`config/wsl/tmpfiles.d/tmp.conf` (installed by hand, see README) prevents it.

### Linux and macOS: one runner, three schedulers

`scripts/unix/install-schedule.sh` writes systemd user units, launchd agents or
a crontab block, and every one of them runs `scripts/unix/run-task.sh <job>`.
Keep the overlap lock, the time limit, the checkout update and the log line in
the runner, not in the scheduler entries, so the three schedulers cannot drift
apart; `tests/unix-schedule.test.sh` covers the runner and all three outputs.

- **The lock is taken once, before the checkout update**, on fd 9, which stays
  open across the runner's re-exec and into the job. Do not move the `flock`
  after the update or into the re-executed copy: a second run could then slip
  in while the first is updating.
- **systemd user timers need linger** to run without a login
  (`loginctl enable-linger "$USER"`, which polkit lets a user set for
  themselves). A process that kills every process of the user can take the
  user manager down with it, and systemd does not start it again by itself;
  `loginctl enable-linger` starts it (observed once in WSL, after a test sent
  `kill(-1, SIGKILL)`). Do not turn linger off to "clean up".
- The runner sets `WSL_AUTOMATION_TASK_REEXEC` to the entry's path, so the
  entry's own Windows checkout bootstrap (`update-task-checkout.sh`) stays off
  outside WSL. Keep the two guard names in step.

### CI: three required checks that always run

`.github/workflows/ci.yml` has jobs `shell` (ubuntu), `test` (windows) and
`test-linux` (ubuntu); repo-settings' `fleet.yml` requires all three plus
`agent-checks`. A required check cannot use `on.paths`, so all three run on
every pull request and push to `main` and skip early: each job's `salient` step
runs `.github/scripts/ci-salient.sh`, which gates every later step; a final step
reports success when nothing salient changed.

| Workflow | Trigger | Salient paths |
|---|---|---|
| `ci.yml` | `pull_request`, `push` to `main` | `src/**`, `scripts/**`, `tests/**`, `config/**`, `.github/workflows/**`, `.github/scripts/**`, `.gitattributes`, `PSScriptAnalyzerSettings.psd1`, any `*.sh`, `*.ps1`, `*.psm1`, `*.psd1` |
| `agent-checks.yml` | same | none by design (it checks commits and the pull request text); synced, change it in `_agent-guidance` |

- Any other event, or a diff that cannot be read, runs in full. Change the
  list in the script, with a case in `tests/ci-salient.test.sh`, and here
  (the extension patterns are [needed](docs/agents-notes/ci.md)).
- Keep the job ids, give each STEP `timeout-minutes: 15` (never the job: a
  timed-out required job reports cancelled and blocks the merge), and add no
  `name:`, `matrix` or `concurrency:`; `tests/CiWorkflow.Tests.ps1` enforces it.
- `test-linux` runs the whole Pester suite in a PID namespace (some suites
  signal processes). `tests/CiWorkflow.Tests.ps1` needs `powershell-yaml`, which
  only `test-linux` installs, so `test` excludes it; `tests/CiPester.Tests.ps1`
  also runs only there.
- Both test jobs lint with `.github/scripts/ci-lint.ps1` (run it with `pwsh` to
  lint locally) and run Pester via `.github/scripts/ci-pester.ps1`. Windows is
  the authority: Linux passes some alias findings Windows rejects.
- `ci-pester.ps1` installs a fixed Pester 5.x (`$ciPesterFallbackVersion`) only
  when the runner has none (Pester 6 is a breaking major); bump that pin by hand
  ([details](docs/agents-notes/ci.md)).

**Action pins.** Workflows name actions by release tag, locked to a commit in
`.github/workflows/actions.lock`
([ADR 0024](https://github.com/example-adopter/_agent-guidance/blob/main/docs/decisions/0024-actions-pin-through-lockfiles.md)).

- The `shell` job runs
  [`Adam-S-Daniel/verify-actions-lock`](https://github.com/Adam-S-Daniel/verify-actions-lock)
  (it verifies only when a pull request touches workflow dependencies).
- After changing a `uses:`, regenerate with `gh actions-lock --no-narrow`.
- A moved or unreachable pin: find out why first, then recover with
  `gh actions-lock --accept-moved`.
- `reachability-unknown` means GitHub's API was unreachable; re-run the job.
- Cross-repo reusable workflows (`jobs.<id>.uses`) are not covered by the
  lockfile and take a full 40-character commit SHA.

### Memory curation covers both Claude homes on this machine

Claude Code memory lives in two homes: WSL (`~/.claude`) and Windows
(`%USERPROFILE%\.claude`). The routine spec (`_agent-guidance`
`docs/routines/memory-curation.md`) names only one, so
`scripts/run-memory-curation.sh` resolves the Windows home at run time (never a
hardcoded user name) and passes both to the headless session.

- **The log is counts-only and the summary is a local file.** Memory is private:
  the log gets directory and note counts, never a path, note name or note text,
  and Claude's summary goes to a mode-600 file
  (`~/.cache/memory-curation/last-summary.md`), not to the log.
- **An unresolvable Windows home is not a failure.** The run continues on the
  WSL home and logs `windows_home=unresolved`.

### Task start times are local, with no UTC offset

Every task trigger, new ones too, goes through the private
`ConvertTo-WslLocalTimeTrigger`, which writes the boundary as local time with
no offset (pwsh 7 otherwise stores a UTC offset, and the task runs an hour off
after a clock change). `tests/Tasks.Tests.ps1` fails otherwise.

### Docker Desktop WSL integration breaks after reboot; the watchdog repairs it

The `Docker WSL Integration Watchdog` task exists for it (README has the
statuses and alerts; symptom and cause in
[notes](docs/agents-notes/scheduled-tasks.md)).

- A Docker Desktop restart re-creates the shared-socket mounts, so it is the
  repair. A missing integration entry (`IntegratedWslDistros`) needs the owner,
  so that case alerts and never restarts.
- **Interactive, not S4U** (hence `conhost.exe --headless`): the restart
  relaunches the Docker GUI in the user's session. Still the user, never SYSTEM.
- **Docker's start-at-login stays ON.**
