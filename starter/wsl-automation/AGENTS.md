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

- Adding a workflow, changing a workflow's steps or triggers, or moving a file a workflow depends on: run `/acsi-coding-anywhere:workflow-path-audit` first, and keep each `pull_request`/`push` workflow's salient-path filter (and any table of them in this file) current.

### There is no WSL lifecycle event to trigger on

An event-driven trigger ("run a job when WSL stops") was ruled out
empirically against the modern MSI WSL package. Don't re-investigate; a fixed
daily time is the answer.

- **There is no WSL event log or provider at all.**
  `Get-WinEvent -ListLog *Lxss*,*WSL*,*Subsystem*` returns nothing.
- **There is no `LxssManager` service to watch.** Modern WSL's `WSLService`
  (`C:\Program Files\WSL\wslservice.exe`) stays `Running` while the utility VM
  comes and goes underneath it, so it never emits the SCM 7036 start/stop pair.
  Expect a handful of WSL-related SCM events per *quarter*, not one per session.
- **The only VM-lifecycle signal is the wrong VM.**
  `Microsoft-Windows-Hyper-V-VmSwitch-Operational` Id 66 (switch delete) and Id
  124/125 (restart) track the shared utility VM, not the distro — and any other
  Hyper-V consumer on the box keeps that VM alive independently of WSL. The
  classic Hyper-V-Worker / VMMS / Compute logs are not present.
- **If you ever need cold-boot vs. resume**, the discriminator that does work is
  `Kernel-Boot` Id 27: `0x0` full boot, `0x1` fast startup, `0x2` resume. With
  Fast Startup enabled (`HiberbootEnabled=1`) most "shutdowns" are a hybrid
  hibernate and surface as `0x1`, never `0x0`.
- **An at-logon trigger is no substitute for a daily time either.** It fires
  only on a real logon: not on unlock (that is a separate
  `SessionStateChangeTrigger` with `StateChange=SessionUnlock`) and not on
  resume from sleep. Measured over a multi-week window from
  `TerminalServices-LocalSessionManager/Operational` Id 21, logons clustered
  onto under half the days on a laptop that mostly sleeps, including one
  stretch of nearly two weeks with none at all.

Re-open this only if Microsoft ships a WSL event provider.

### The daily publish tasks catch up a missed run, with restarts

`Usage Census Publish` and `Session Miner` set `StartWhenAvailable` (plus
`RestartCount 3`, `RestartInterval 10 min`); a laptop asleep at their minute
otherwise skipped the day (result 2147946720, `0x800710E0`). The PowerShell
tasks stay off it (below) because a catch-up at wake lands in the post-wake
window; these scripts only need a working `wsl.exe`, and the restart interval
clears that window if a catch-up lands in it. Memory Curation and the other tasks
are unchanged.

### Don't trigger work inside WSL's post-wake transition window

WSL is fragile for a few minutes after a boot or a resume. Both observed
`exit -1` failures of `wsl --export` (the backup the adoption kit leaves out) hit WSL
mid-transition: one where a scheduled wake pulled the machine out of sleep and
the call died seconds later, and one where a `-StartWhenAvailable` catch-up
fired a few minutes after a cold boot. The corroborating signal in the same
window is SCM 7011 - "timeout (30000 ms) ... waiting for a transaction response
from the WSLService service".

- **The WSL-init window runs up to roughly 270 seconds after boot.** Anything
  triggered off boot or logon therefore needs a delay of ten minutes, not five;
  five would have cleared the observed worst case by about a minute.
- **This is why the PowerShell tasks here do not use `-StartWhenAvailable`:** a
  catch-up at wake would land in that window. A missed run stays missed. The two
  daily `wsl.exe` publish tasks do catch up, with restarts that outlast the
  window (previous section). Any work that adds a boot- or resume-adjacent trigger
  owes the same delay. (Native Linux has no such window, so the systemd timers
  there are `Persistent=true`.)

### Never leave an interactive prompt in a scheduled-task code path

`Read-Host`, `pause`, and any `-Confirm` prompt must be unreachable when a
script runs unattended. A scheduled task has no console to answer them, so the
run does not fail — it **hangs until `ExecutionTimeLimit` kills it**.

So every script wired into a task must be prompt-free when it runs unattended,
and the short-interval tasks (ccstatusline sync every 5 minutes, the waiting
feed every minute, both `-MultipleInstances IgnoreNew`) are where it bites
hardest: one hung instance suppresses every subsequent interval for the whole
execution-time limit, not just the next one.

**Recognizing it:** the run starts on time, the log stops a few seconds in, and
Task Scheduler Id 329 terminates it at *exactly* `ExecutionTimeLimit` later (5
min for ccstatusline and the waiting feed, 15 min for the census and the Codex
Cloud sync, 30 min for the session miner, 3h for the memory curation).
`LastTaskResult=267014` (`0x41306`, `SCHED_S_TASK_TERMINATED`) is the signature
— a stuck prompt, not a slow run. Note it is a *terminated* result, not an
error one, so failure-only alerting will not see it.

### Keep the PowerShell sources ASCII-only

Every tracked `.ps1` / `.psm1` / `.psd1` here is pure ASCII and carries no BOM.
Keep it that way — in comments, comment-based help, and log strings alike. Use
`-` rather than an em dash and `->` rather than an arrow character.

Windows PowerShell 5.1 reads a BOM-less file as the active ANSI code page
(Windows-1252 on a US-English install), not UTF-8. An earlier script in
this repo contained non-ASCII punctuation, and under 5.1 the three
bytes of `->` as an arrow (`E2 86 92`) decode to three cp1252 characters ending
in a smart quote — which 5.1 treats as a **string delimiter**, so the whole file
fails to parse.

What makes this latent rather than loud: pwsh 7 reads BOM-less UTF-8 correctly,
and CI runs `shell: pwsh` on `windows-latest` — so CI will never catch it. The
exposure is a human running `scripts\register-tasks.ps1` (or pasting it) from a
5.1 prompt, which is a normal thing to do on Windows.

A UTF-8 BOM also fixes it, but editors and tooling strip BOMs silently, so
staying ASCII is the invariant that actually holds. Check with:

```
LC_ALL=C git grep -nP '[\x80-\xff]' -- '*.ps1' '*.psm1' '*.psd1'
```

It must find nothing. (Scope the pathspec — the Markdown files legitimately use
em dashes.)

### Task principal is the owning user — never SYSTEM

Every task builds its principal from `$env:USERDOMAIN\$env:USERNAME`. Do
not switch one to `NT AUTHORITY\SYSTEM` to dodge an elevation or
stored-password problem — the S4U tasks in particular make it look tempting.

**Why it is not merely wrong but dangerous:** WSL distros are registered *per
Windows user account*. A task running as SYSTEM sees no distro at all, so every
`wsl.exe` call against it is meaningless. It registers cleanly, runs on
schedule, exits, and does nothing — no error to notice.

The S4U tasks run with that user principal whether or not anyone is logged on,
so the user principal costs nothing here.

### PowerShell invoked from WSL is never elevated

The rule itself — `powershell.exe` / `pwsh.exe` launched from WSL holds a
filtered token, so reads succeed while elevation-requiring writes fail with
"Access is denied", and no flag, retry or downgraded principal fixes it — and
the hand-over procedure live in the **`windows-elevation-from-wsl`** skill
(`acsi-coding-local` plugin in `acsi-agentskills`;
`/acsi-coding-local:windows-elevation-from-wsl`). This section keeps only what
is specific to this repo:

- **Both writes this repo makes need elevation.** `scripts\register-tasks.ps1`
  carries `#requires -RunAsAdministrator`, so from WSL it refuses before the
  first line runs ("The script cannot be run because it contains a '#requires'
  statement for running as Administrator") rather than failing part-way with
  "Access is denied" — and that holds for `-WhatIf` too, so even a dry run
  needs the elevated prompt. `scripts\grant-keeper-batch-logon.ps1` is an LSA
  rights grant (`SeBatchLogonRight`), the other denied shape.
- **Reads are the WSL-side tool.** `Get-ScheduledTask`, `Get-ScheduledTaskInfo`
  and `Export-ScheduledTask` against the tasks work from WSL; use them to
  investigate and to export what a re-registration will replace.
- **The line to hand over is the installer, as the README's step 3 gives it:**
  from an elevated PowerShell 7.6+ prompt in the Windows checkout
  (`<drive>:\repos\<owner>\wsl-automation`),
  `.\scripts\register-tasks.ps1` —
  re-running it updates the existing tasks in place.

### A large `/tmp` stalls WSL boot

New shells warning `XDG_RUNTIME_DIR ... is not a directory` right after a
restart, with `systemctl` unable to reach the bus, is not the dead user manager
above: boot is still running. Check `systemctl list-jobs`, or
`systemd-analyze blame` once it finishes. Ubuntu's `D /tmp` makes
`systemd-tmpfiles-setup.service` delete all of `/tmp` before D-Bus and logind
start; it once took over 8 minutes. Waiting fixes that boot;
`config/wsl/tmpfiles.d/tmp.conf` (installed by hand, see README) prevents it.
Do not restart WSL to cure it: that restarts the deletion.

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

`.github/workflows/ci.yml` has three jobs, `shell` (ubuntu), `test` (windows)
and `test-linux` (ubuntu). repo-settings' `fleet.yml` requires all three, plus
`agent-checks`. A required check
cannot use `on.paths` (a skipped check blocks the merge), so all three run on
every pull request and every push to `main` and skip early instead: each job's
`salient` step runs `.github/scripts/ci-salient.sh`, which diffs the pull
request's base and head (or the push's before and after commits) and gates
every later step; a final step reports success when nothing salient changed.

| Workflow | Trigger | Salient paths |
|---|---|---|
| `ci.yml` | `pull_request`, `push` to `main` | `src/**`, `scripts/**`, `tests/**`, `config/**`, `.github/workflows/**`, `.github/scripts/**`, `.gitattributes`, `PSScriptAnalyzerSettings.psd1`, any `*.sh`, `*.ps1`, `*.psm1`, `*.psd1` |
| `agent-checks.yml` | same | none by design (it checks commits and the pull request text); synced, change it in `_agent-guidance` |

- The extension patterns are needed: PSScriptAnalyzer and
  `tests/LineEndings.Tests.ps1` read every tracked script, and
  `tests/CiWorkflow.Tests.ps1` every workflow file.
- Any other event, or a diff that cannot be read, runs in full. Change the
  list in the script, with a case in `tests/ci-salient.test.sh`, and here.

Keep the job ids, give each STEP `timeout-minutes: 15` (never the job: these
jobs are required checks, and a job its own limit stops reports cancelled,
which blocks the merge; agent-checks' required-check rule), and add no
`name:`, `matrix` or `concurrency:`;
`tests/CiWorkflow.Tests.ps1` enforces that shape. `test-linux` runs the whole
Pester suite (Windows-only tests skip there) inside a PID namespace, because
some suites signal processes; the runner has no unprivileged user namespaces,
so `sudo unshare` creates it and `setpriv` drops back to the runner user.
`tests/CiWorkflow.Tests.ps1` needs `powershell-yaml`, which only `test-linux`
installs, so the Windows `test` job excludes it. Both test
jobs lint with `.github/scripts/ci-lint.ps1`, which annotates each finding's
file and line; Pester runs even after it fails, so one run reports both.
Linux reports about a minute sooner, but Windows stays the authority: Linux
defines fewer aliases, so it passes some alias findings Windows rejects. Both Pester
steps run `.github/scripts/ci-pester.ps1`, which writes a one-line result to
the job summary, annotates each failed test, block and container on its file
and line, and fails the step on any of them or when Invoke-Pester returns no
result. It loads the newest Pester 5.x the runner image has and installs a
fixed 5.x (`$ciPesterFallbackVersion`) only when there is none, since Pester 6
is a breaking major; bump that pin by hand. `tests/CiPester.Tests.ps1` proves
each case and runs in `test-linux` only (each case starts a child pwsh). Run
the lint script with `pwsh` to lint locally, with the same Linux caveat.

**Action pins.** Workflows name actions by release tag, locked to a commit in
`.github/workflows/actions.lock`
([ADR 0024](https://github.com/example-adopter/_agent-guidance/blob/main/docs/decisions/0024-actions-pin-through-lockfiles.md)).

- The `shell` job runs the shared
  [`Adam-S-Daniel/verify-actions-lock`](https://github.com/Adam-S-Daniel/verify-actions-lock)
  check, which verifies the lockfile only when a pull request touches workflow
  dependencies.
- After changing a `uses:`, regenerate with `gh actions-lock --no-narrow`.
- A moved or unreachable pin: find out why first, then recover with
  `gh actions-lock --accept-moved`.
- `reachability-unknown` means GitHub's API was unreachable; re-run the job.
- Cross-repo reusable workflows (`jobs.<id>.uses`) are not covered by the
  lockfile and take a full 40-character commit SHA.

### Memory curation covers both Claude homes on this machine

Claude Code on this machine keeps memory in two homes: the WSL one
(`~/.claude`) and the Windows one (`%USERPROFILE%\.claude`). The routine spec in
`_agent-guidance` (`docs/routines/memory-curation.md`) names only one, so
`scripts/run-memory-curation.sh` resolves the Windows home at run time (never a
hardcoded user name) and passes both to the headless session.

- **The log is counts-only and the summary is a local file.** Memory is private:
  the log gets directory and note counts, never a path, note name or note text,
  and Claude's summary goes to a mode-600 file (`~/.cache/memory-curation/last-summary.md`),
  not to the log.
- **An unresolvable Windows home is not a failure.** The run continues on the
  WSL home and logs `windows_home=unresolved`.

### Task start times are local, with no UTC offset

`New-ScheduledTaskTrigger` in pwsh 7 writes `StartBoundary` in UTC, and Task
Scheduler stores it with the offset in effect at registration
(`...-04:00`). Such a trigger fires at a fixed UTC instant, so every daily task
registered during daylight time ran an hour early once standard time
began. Every trigger therefore goes through the private
`ConvertTo-WslLocalTimeTrigger`, which writes the boundary back as local time
with no offset; Task Scheduler then keeps the wall-clock time across the
clock change. A new trigger must go through it too; `tests/Tasks.Tests.ps1` fails
otherwise.

### Docker Desktop WSL integration breaks after reboot; the watchdog repairs it

The `Docker WSL Integration Watchdog` task exists for it (README has the
statuses and alerts; diagnosis history in [evidence](docs/evidence/agents-md-observations.md)).

- **Symptom.** Every attempt failed with `dial unix /mnt/wsl/docker-desktop/shared-sockets/host-services/backend.sock: connect: no such file or directory`.
- **Cause.** Docker's `wsl-bootstrap` pre-bootstrap force-unmounts its
  shared-socket mounts under `/mnt/wsl`, a mount peer group shared across
  distros. Ubuntu's systemd shutdown then unmounted `host-services` for good
  (upstream issue and timing in [evidence](docs/evidence/agents-md-observations.md)).
- **"Skip WSL distro integration" removes the distro** from `IntegratedWslDistros`
  in `%APPDATA%\Docker\settings-store.json`.
- **A Docker Desktop restart re-creates the mounts, so it is the repair.**
  A missing integration entry needs the owner, so that case alerts and never restarts.
- **Interactive, not S4U:** the restart relaunches the Docker GUI, which must
  land in the user's session (and the toast needs the desktop). Hence
  `conhost.exe --headless`. Still the user, never SYSTEM.
- **Docker's start-at-login stays ON.** Starting Docker later makes it likelier
  Ubuntu is already running with sessions when the race fires.
