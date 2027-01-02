# Kit export: what is left out or changed, and why

The owner, 2026-10-29: copy the real setup into the adoption kit; leave nothing
out without a compelling reason, and record every such decision here so it
can be reversed. Each entry says what was decided, why, and how to reverse it.
The per-file detail is in the manifests beside this file.

## Principles

- **P1. Copy, then substitute.** Each repo is exported from a pinned commit.
  Owner-specific literals become placeholders that the adopter's setup fills
  in. Everything else is byte-for-byte.
- **P2. Historical citations stay pointed at the source.** A link to a
  specific issue, pull request, commit or file-at-a-commit in the owner's repos
  records where a lesson came from. Rewriting it to the adopter's owner would
  point at something that doesn't exist. These links stay unchanged. Live
  references (a repo the code reads, an owner it scans, a branch it pushes)
  are substituted.
  Reverse: substitute them too and accept dead links.
- **P3. Generated files are regenerated, never substituted.** Lockfiles
  (`skills.lock`, `actions.lock`), digests in `repos.yml`, the generated
  `AGENTS.md`, `fleet-guidance.md` and the byte counts in `eval-coverage.yml`
  are rebuilt by the export with each repo's own tooling, because they hold
  hashes and numeric GitHub ids.

## Left out

| # | What | Kind | Why | Reverse by |
|---|---|---|---|---|
| X1 | Fastmail skills (`add-from-address`, `add-received-from-addresses`, `fastmail`) | personal | They drive the owner's own mail account through the owner's mail-automation repo. | Include them; an adopter would also need that repo. |
| X2 | The owner's writing-style skill and its eval fixtures | personal | It describes the owner's voice. | None sensible. |
| X3 | `docs/credential-runbook.md` (private registry) | private | It names the owner's real credentials and where they live. | None. |
| X4 | The source platform repo's eval fixtures and the four `evals/real-work/` seeds taken from it (about 1,800 files) | platform | They are copies of the owner's sites and test skills that only apply to that platform repo. | Include them along with the platform repo's skills. |
| X5 | `evals/real-work/_agent-guidance-196` | runtime-data | Its seed and checker pin real commit SHAs and byte-equal checks, so they can't be substituted. An adopter's fixture-supply job mines its own real-work cases. Tests that read these fixtures are pointed at a small invented seed instead. | Ship it unsubstituted as a read-only example. |
| X6 | Eval results branches (`persistent/eval-results`, `persistent/orchestration-state`) | runtime-data | They are the owner's measurements of the owner's skills; an adopter's own runs produce theirs. | Copy them as a baseline. |
| X7 | `docs/evidence/2026-10-07-workstation-retirement-117.md` | personal | It is a checkpoint on retiring the owner's own workstation (its machine and task names); nothing links to it. | Include it with the hostnames replaced. |
| X9 | **Content starts with one real item of each kind and a template** (owner, 2026-10-29 12:29 UTC; it replaces the same day's 02:02 UTC decision that content start fully blank). Skills, guidance sections and agent-checks checks each keep ONE real item copied unchanged (apart from substitution) from the owner's setup, plus a commented-out or inert template beside it: the skill `workflow-path-audit` (with the four eval fixtures under `evals/workflow-path-audit/` and a template in `templates/skill/`), the guidance section "A successful `git push` does not mean your commit exists" (with its fixture `evals/guidance/git-push-does-not-mean-commit-exists/` and an HTML-commented section template in `agents-md/base.md`), and the agent-checks check `skill-shell` (with a commented-out `.orig`/`.rej` example beside it). Every other skill, section and check, and the eval fixtures that test them, is left out. The machinery that delivers, measures, improves and retires them all comes along. Tests that only lock a left-out skill, section or check are removed and listed in the export's record; tests of the machinery use test-only fixtures. | owner choice | An adopter grows their own content through the loop, with a worked example of each kind to copy from instead of a blank page. | Delete the three real items and their fixtures (the first, blank form of X9: re-add the manifest excludes for them, restore the patches' blanking of `blank_content.py`, `blank_registry.py` and `empty_config.py`, and move the restored tests back into `removed_tests.txt` and the patches), or copy more chosen items in, one at a time (drop that item's `exclude` and add its tests back). |
| X10 | From `wsl-automation`: the restic backup, and the Remote Control session keeper. The waiting-on-you feed is **included** (owner, 2026-10-29: the dashboard's waiting list keeps all its plumbing, renamed from "Waiting on" the owner's name to "waiting on you"), and so is the usage census task (wrapper, Task Scheduler registration, checkout updater, tests), with a cron equivalent for Linux and macOS; the session miner is scheduled the same way. | personal | They maintain the owner's machine and dashboard; the census feeds the loop's value score. | Include them. |
| X8 | Scheduled tasks: Morning brief, Heartbeat, Watch for Work locally, Lockfile upstream daily check, Dashboard Hub refresh, Token sprint heartbeat, Rotate-keys reminder, one-shot eval-cap reminders, Watch reaper rejects, Cross-post watcher | personal or platform | They serve the owner's day, other projects or the platform repo, not the loop. | Add their prompts to the kit's routine list. |

## Changed

| # | What | Why | Reverse by |
|---|---|---|---|
| C1 | The two registry repos, whose names start with the owner's first name, become `acsi-agentskills` and `acsi-agentskills-private`: the owner's prefix is replaced by the generic `acsi-` (automatic continuous self-improvement). Plugin names take the same prefix (`acsi-anything-anywhere`, `acsi-coding-anywhere`, `acsi-coding-local`, `acsi-non-coding-local`, `acsi-private-anything-anywhere`), and so does the marketplace, which is named for its repo. The bare owner-name bundle label in fixtures becomes `acsi` (`acsi-writing-style`). | They carry the owner's name. A generic prefix keeps the names distinct from the source owner's and the set still reads as one set, which dropping the prefix would not. Plugin names are one-way once enabled, so an adopter must start with names they will keep. `_agent-guidance`, `skills-evals` and `repo-settings` keep their names. | Drop the prefix instead of replacing it (the first form of C1), or keep the `acsi-` names; an adopter could rename before first enabling. |
| C2 | Owners: the source owner's login → the adopter's owner (`example-adopter`); the second source owner → an optional second owner (`example-adopter-two`), in every case and separator form (`GH_TOKEN_<OWNER>`, `token_<owner>`, ...); a third account's examples → an invented third owner. A one-owner fleet sets the second owner to the first, and `bootstrap/lib/substitute.py` then drops the second owner's legs (One-owner fleets, below). | Owner names. | n/a |
| C3 | Code paths specific to the source platform repo are **kept**, with the repo names replaced by an invented example platform (`example-site-platform` and its consumers): the label-only allowlist in repo-settings (ADR 0016), the federated marketplace entry, the `platform.lock` branch in `sync.sh`, the release-tag carve-out in guidance and scorers. | They are generic mechanisms (a shared platform repo with consumer sites) that an adopter may grow into, and deleting them touches many tests. | Delete them and their tests. |
| C4 | The `scheduled-run-health` reusable workflow is copied from the source platform repo into the kit's `_agent-guidance`, and the four callers point at that copy. | `_agent-guidance`'s cron-coverage gate requires it, and the platform repo is not part of the kit. | Drop the callers and the gate. |
| C5 | The source owner's `verify-actions-lock` action stays as is: adopters use the owner's published, Apache-2.0 action. | It is a public action meant for reuse, and substituting the owner breaks the lockfile. | Fork it and substitute. |
| C6 | `evals/budget.yml` is reset to the standing defaults (weekly 30%, per run 3 points, stop at 80%), keeping the comments that explain the design and dropping the dated, week-by-week cap changes. | Those were the owner's spending decisions for particular weeks. | Copy the file as is. |
| C7 | Claude.ai ids (trigger, artifact, session, environment, project ids) become placeholders. Where a workflow hardcodes a routine trigger id, it reads a repo variable instead. | They are the owner's account objects. | n/a |
| C8 | Tests that read excluded fixtures (about 40 in skills-evals) are pointed at a small invented seed, and their expected values are updated; no test is deleted unless what it tests was itself left out. | Keep the tests' lessons without the excluded data. | n/a |
| C9 | The repo-settings workflow's two hardcoded owner steps (one per source owner) become the adopter's owner and the optional second owner. | Owner names. | n/a |
| C10 | Text that tells a story about the owner by name (for example "<name>'s standing rule", "<name>'s decision on 2026-10-06") says "the owner" instead, capitalized only where a sentence starts. Dates and measurements stay. | Names. | n/a |
| C11 | **Live registries list only the kit's repos.** `repos.yml`, `fleet.yml`, `dependabot.yml` entries, workflow repo lists and any other config the code acts on name only the kit's own repos (and, in `repo-settings`' `fleet.yml` and `_agent-guidance`'s `repos.yml` only, the invented example repos of C3, which steps 9 and 11 trim; skills-evals' workflows and `harness/registries.yml` do not name them, see "Cold-start fixes"). The owner's other repos (personal tools, sites, scratch repos) are dropped from config, and tests that pin those lists are updated. Mentions of those repos in history (ADRs, evidence, changelog analysis, routine findings) stay, like P2 citations. | Config that names repos an adopter doesn't have would sync into, or report on, repos that don't exist. History mentions are what lessons were learned on. | Keep the full list; the adopter trims it. |
| C12 | **Account-specific numbers become config.** GitHub App ids (the source's two bypass Apps' and any others), installation ids and similar numbers that differ per account are read from a variable or a single config file the bootstrap fills, never hardcoded in the kit. | They are the owner's App ids; an adopter's Apps have different ones. | n/a |
| C13 | **`repo-settings/fleet.yml` declares the base repos only; `skills-evals`' element ships in `repo-settings/fleet.evals.yml`** (owner, 2026-11-03, issue #12). The patch `patches/repo-settings/evals_fragment.py` finds the element by its parsed name (a PyYAML node tree, never a text anchor; exactly one, or the export fails) and moves its lines, comments included, under the fragment's header. `/adopt-evals` merges it back (`bootstrap/add-evals.sh` runs `regenerate.sh evals-fleet`, step 35). The shipped tests read `fleet.yml` plus the fragment while it exists. | With the element in `fleet.yml`, a base-only setup had a `fleet.yml` naming a repo it did not have and a roster App id it did not need, so `repo-settings.yml`'s own `plan` job failed until evals were added, and `apply-settings.sh` had to hand the engine a filtered copy. | Drop the patch: `fleet.yml` declares `skills-evals` again, the base-only `plan` job fails until `/adopt-evals`, and `apply-settings.sh` again needs to leave a declared but absent `skills-evals` out of a filtered copy (its form before #12). |

## Kept on purpose (questions an inventory raised)

- **Agent changelogs, run logs and the routine findings** (`agent-claude-code.CHANGELOG.md`, `agent-codex.CHANGELOG.md`, `agent-changelog-runs.md`, `prompt-audit-runs.md`, the measured tail of `docs/routines/guidance-centralization.md`): they are analysis of the same vendors an adopter uses and the measured lessons the routines rely on.
- **ADRs and evidence files**, school bell-schedule ADR mentions, the Fastmail entries in `docs/skill-impact.md`: history, with names substituted.
- **Stub and full guidance modes**, the helper scripts and the full `repos.yml` schema.

## Scheduled tasks in the kit

Included: Fleet worker, agent changelog watcher, prompt-audit sweep, Memory
curation, the eval runner, Guidance centralization audit. Optional: Daily
security alert triage (needs a `security-alerts` repo the kit does not yet
include), Workflow health sweep and the "Dashboard refresh: every 2 hours" task plus its three merge-triggered refreshes, which keep the project dashboard (a claude.ai artifact in the owner's account that shows the loop, eval results and real-work impact) current (both run
scripts from the owner's project files, not a repo). Prompts that live only in
claude.ai are committed to the kit as files.

## Export record: `_agent-guidance` and `repo-settings`

How `export.py` carries out the entries above for these two repos. The
manifests (`manifests/_agent-guidance.yml`, `manifests/repo-settings.yml`)
hold every edit with its `why`; this section records the ones that are more
than a substitution, and every test the X9 blanking changed or removed.

### Substitution details

- **The retired registry.** The source owner's retired `agentskills` registry
  would become `example-adopter/agentskills` under C2 alone. It becomes
  `example-adopter/retired-agentskills` instead, which stays distinct from the
  live `example-adopter/acsi-agentskills` and reads as what it is, so history
  about the retired repo never reads as the live one.
- **C5 is narrowed to uses and links.** The source owner's `verify-actions-lock`
  is kept where it is used (`uses: ...@`), named in backticks, or linked
  (`github.com/...`). The same string as an element of a fleet registry
  (`repo-settings/fleet.yml`) is the owner's own repo list, so it is
  substituted like every other entry.
- **P2 exceptions.** `test/test-routine-merge-gate.js` and
  `docs/reference/agent-changelog-issue-map.txt` hold `owner/repo#N`
  strings that are test data, not citations; they are substituted so the
  fixture and its expected values agree (`protect_except`).

### C4 in practice

The reusable is imported from the source platform repo at a pinned commit to
`.github/workflows/scheduled-run-health-reusable.yml`, with the two scripts
it checks out (`scripts/audit-scheduled-runs.js`,
`scripts/check-platform-currency.js`). Its two legacy SHA pins become the
tags `actions.lock` already maps to the same commits (`actions/checkout@v7.0.1`,
`actions/setup-node@v7.0.0`), and `actions.lock` gets its entry. The
`_agent-guidance` caller uses the local path; the `repo-settings` caller uses
`example-adopter/_agent-guidance/...@<forty zeros>`, a placeholder the
adopter replaces (`REGENERATE.md`). The cron-coverage test that deletes the
caller's `uses:` line matches the key now, not the owner name.

### X9 in practice

- `agents-md/base.md` keeps its preamble, a template section, and one real
  section, "A successful `git push` does not mean your commit exists",
  copied byte for byte from the source (after substitution).
  `scripts/check-guidance-coverage.js` refuses a payload with no `##`
  heading (exit 2), so one real section is also the minimum the tooling
  accepts. The template is an HTML comment placed between the preamble and
  the real section, so no section's byte extent counts it. It shows the
  heading indented, never at the start of a line, so a line-regex reader
  cannot take it for a heading (the checker's markdown parse reads the
  comment as one html block either way). It departs from the manifest's own
  note, "do not put these ids into base.md itself", only by being a comment
  with no ids; the owner chose it.
- `agents-md/sections/*.md` keep their `##` heading and a one-line "None
  yet" body: the sync tests check that a requested section's heading arrives
  in the built `AGENTS.md`.
- `agents-md/eval-coverage.yml` keeps its header, the real section's row as
  the source has it (`covered`, fixture
  `evals/guidance/git-push-does-not-mean-commit-exists/` in `skills-evals`)
  and one `gap` row per empty section file (eight rows: the real section and
  seven sections); byte counts are regenerated.
- `docs/guidance-impact.md` keeps its header and entry format;
  `docs/agent-checks-lessons.md` keeps its header and table head.
- The agent-checks runner (`templates/agent-checks/agent-checks`, and the
  repo's own `.githooks/agent-checks`) keeps its events, the run log, the
  empty lesson slot (`check_lessons`) and `.agent-checks/local.sh`, and the
  `skill-shell` check exactly as the source has it (it refuses a `SKILL.md`
  or command file with a shell-command line, so it also guards the kit's
  own skill and skill template). Beside it is a commented-out example check
  (`.orig`/`.rej` leftovers). Removed checks: `rules-dir`, `secret-file`
  (path checks) and `staged-index`, `push-to-default`, `persistent-delete`
  (pre-push). The machinery's own ids remain: `repo-local`, `runner-error`,
  `tree-rev`.
  The PreToolUse guard (`agent-checks-guard.sh`) is machinery and is kept
  whole.

### X9: tests changed or removed

Moved to a test-only fixture (the test still exercises the same machinery;
the check it uses lives in the test):

- `test/test_agent_check_lane.py` (these use the template with the file's
  own `PATH_ARM` example lesson in place of the removed `secret-file` check,
  and they leave the real `skill-shell` check alone, so a run's `checks`
  list now starts with `skill-shell`): `test_wrong_expectation_is_reported`,
  `test_refusal_without_the_message_is_reported`,
  `test_tree_checks_every_path_of_a_revision`,
  `test_local_check_exiting_0_cannot_suppress_a_fleet_refusal`, and the
  run-log tests `test_passing_pre_commit_writes_one_line`,
  `test_refused_pre_commit_lists_the_check_and_keeps_the_message`,
  `test_repo_local_check_is_logged`, `test_ci_tree_and_unknown_events_write_nothing`,
  `test_unwritable_log_changes_nothing` use a fixture runner (the template
  with the file's own `PATH_ARM` example lesson) in place of the removed
  `secret-file` check.
- `test_case_that_already_refuses_under_base_fails` and the fleet-scan
  fixture's "already refused" repo use a repo-local `.agent-checks/local.sh`
  draft check for the base runner's own refusal.
- `test_pre_push_to_default_lists_push_to_default` becomes
  `test_refused_pre_push_is_logged_as_pre_push`: the run log's pre-push
  entry, from a fixture refusal on a feature branch.
- `CheckIdTests`: the core ids are the machinery's three and `skill-shell`,
  and the minimum `problem` call count is four, not seven.
- `test/fixtures/agent-checks-cases.jsonl` (the lane's case table):
  `ci-earlier-commit-caught` and `tree-refuses-committed-key` (renamed
  `tree-refuses-committed-draft`) keep their range and tree shape with the
  repo-local draft check standing in.
- `test/run-tests.sh`: "the delivered runner's ci mode refuses a committed
  .env" becomes "the delivered runner's ci mode runs the repo's own check",
  with a `.agent-checks/local.sh` committed in the test clone.
- `test/test-on-hold-label.js`: "fleet rule protects issues and PRs..."
  becomes "fleet payload stays under budget and matches its mirror", keeping
  the budget and mirror assertions; the test count stays nine.

Removed, because each locked only content the kit does not ship:

- Lane case table: `rules-dir-refused`, `claude-dir-other-file-passes`,
  `env-refused`, `env-local-refused`, `env-example-passes`, `pem-refused`
  and `ssh-key-refused` (the removed `rules-dir` and `secret-file` checks).

Restored for the one real check (owner, 2026-10-29 12:29 UTC): the six
`skill-shell-*` cases of the lane's case table
(`skill-shell-inline-refused`, `-fenced-refused`, `-command-file-refused`,
`-plugin-command-refused`, `-code-span-passes`, `-in-readme-passes`), which
the first blanking had removed with the check. The tests that asserted a
`checks` list or the set of check ids (`test_passing_pre_commit_writes_one_line`,
`test_refused_pre_push_is_logged_as_pre_push`, `test_repo_local_check_is_logged`,
`CheckIdTests`) name `skill-shell` again.
- `test/run-tests.sh`: "agent-checks persistent: deleting persistent/results
  is refused" (the removed `persistent-delete` check). The two cases beside
  it, a branch delete and a push to `persistent/*` passing, stay.
- `test/test-on-hold-label.js`: the `ON_HOLD_MUTATION=policy` branch, which
  mutated the removed on-hold rule's wording in `base.md`.

The skills registries ship one skill under the same entry (below).

### C11 in practice

`kit_repos` and `kit_owners` in `manifests/_common.yml` are the list; the
patches read it, and `tests/test_no_leaks.py::test_config_names_only_kit_repos`
fails on any other repo in a starter tree's `repos.yml`, `fleet.yml`,
workflows or `dependabot.yml` (parsed YAML, so comments, which are history,
are not checked).

- `_agent-guidance/repos.yml` (`patches/_agent-guidance/kit_repos.py`):
  `skills_bootstrap.repos` drops ai-usage-dashboard, claude-memory-map,
  fastmail-actions, scratch-claude-002 and verify-actions-lock;
  `skills_bootstrap.out_of_scope` drops scratch-claude-001, 4A, jc,
  rss-inator, scratch-jules-001, squarespacetemp and waiting-feed;
  `cron_coverage.fleet` drops ai-usage-dashboard, claude-memory-map,
  fastmail-actions and rss-inator; `cron_coverage.out_of_scope` becomes `[]`
  (every entry was a scratch repo, a fork or the third owner). Each entry
  goes with the comment that explained it. One `_agent-guidance` test pinned
  the list's size: `test/test-prompt-audit-sweep.js` ("sweep covers the
  declared fleet across both owners") now asks for at least 6 fleet repos,
  not 10.
- `repo-settings/fleet.yml` (`patches/repo-settings/kit_config.py`): drops
  retired-agentskills, claude-memory-map, squarespacetemp, fastmail-actions,
  ai-usage-dashboard, verify-actions-lock (the repo element; C5's `uses:`
  pins of the action are untouched), GHA-bench, rss-inator, jc, 4A,
  waiting-feed, security-alerts, the three scratch repos and the two forks.
- History mentions stay: script and workflow comments, ADRs, evidence, and
  `test/test-dependabot-config-health.js`, whose mocked fleet is the
  measured 2026-09 one (test data, not config).

Tests changed (`tests/test_repo_settings.py`):
- `RequiredStatusChecksFleetConfigTests.EXPECTED` and `PRE_EXISTING` lose
  the dropped repos' rows.
- `test_only_known_repos_declare_extras` expects skills-evals and
  `_agent-guidance` only.
- `test_other_repos_render_the_pre_migration_bypass` counts 8 repos, not 22.
- `test_the_mapping_is_one_for_one`: no repo is `manage: []` any more
  (`WERE_FALSE` is empty) and 6 repos are `manage: ["all"]`, not 19.
- `test_an_excluded_repo_is_given_no_labels` adds its own `manage: []`
  fixture element, since the kit's fleet excludes no repo.

Tests removed, because each locked a dropped repo's element:
`test_gha_bench_declares_deletion_only_persistent_ruleset` and
`test_security_alerts_declares_deletion_only_persistent_ruleset`.

### C12 in practice

`fleet.yml` writes the guidance sync App's id (default-branch bypass) as
`actor_id: "${GUIDANCE_SYNC_APP_ID}"` and the roster App's (skills-evals'
`roster/proposal` ruleset) as `"${ROSTER_WRITER_APP_ID}"`, the bootstrap's
names. The engine (`scripts/repo_settings.py`, `_actor_id`) reads that
environment variable when it renders a ruleset and refuses one that is unset,
empty or not a positive integer, so a missing id fails the plan instead of
dropping or inventing a bypass; a literal id still works. The
`repo-settings.yml` workflow maps both from repository variables in a
top-level `env:`; `schema.md` documents the form. The tests set invented ids
(900001, 900003) in `setUpModule`, and five new tests (`EnvAppIdTests`)
cover the variable, unset, empty and non-integer values, a literal id, and
the shipped fleet using both variables. The five ADRs that gave the
source's App ids beside the substituted App slugs now say `<roster App id>`
and `<guidance sync App id>` (`patches/repo-settings/app_ids.py`, which finds
the ids from the ADRs' "App id N" text, so the kit spells neither). This
reverses an earlier choice to keep them as history: paired with the
adopter's App names, the source's ids read as the adopter's.

### Changes to `export.py`

- Patches get `ctx["common"]`, the parsed `_common.yml` (an added key; every
  existing key is unchanged).

## Export record: wsl-automation

How `export.py` carries out X10 and the scheduling additions for
`wsl-automation` at 1c6893002aea500d43dcd25534a5fd7059c87b25. The manifest
(`manifests/wsl-automation.yml`) holds every exclusion and edit with its
`why`; the three patches (`patches/wsl-automation/`) say what they change in
their docstrings. This section records what is more than a substitution.
No change to `export.py` was needed.

### What X10 leaves out, and what stays

- **Left out** (37 files): the restic backup (`wsl-restic-backup.{ps1,sh}`,
  its excludes file, `Invoke-WslResticBackup`, `ConvertTo-WslMountPath`,
  `Invoke-RobocopyExe`, their tests); the session keeper and both launchers
  (`ensure-claude-session.ps1`, `Invoke-ClaudeSessionKeeper`, the session
  start/test/restore/snapshot helpers, `Test-CodexRemoteControl`,
  `Repair-WslUserRuntime`, the Windows Terminal argument builders, their
  tests); and, with no caller left, the backup lock functions. The manual
  `wsl --export` backup (`wsl-ubuntu-backup.ps1`, `Invoke-WslBackup`,
  `Test-WslActivity`, `Get-LastWakeTime`, their tests) goes too (notes Q2):
  it is the same backup feature, and it cannot run without the keeper's
  snapshot and the lock.
- **Kept** (notes Q1, the owner's decision): the usage census, the waiting
  feed, the ccstatusline sync, the Codex Cloud environment sync, the
  agent-trust scripts and `pull-repo.ps1`, with the checkout updater both
  sides share. `grant-keeper-batch-logon.ps1` keeps its name (the README and
  AGENTS.md cite it) and is reworded for the S4U tasks.
- **"Waiting on" the owner's name is "waiting on you"** in the feed script's header; its
  README section already said "waiting on you".

### Edits beyond substitution

- `Set-WslAutomationScheduledTasks` and `register-tasks.ps1`
  (`tasks_installer.py`): the backup, keeper and launcher tasks and their
  parameters go, including the two mandatory ones (`-BackupDir`,
  `-ResticRepoDir`, notes Q5), so `.\scripts\register-tasks.ps1` now needs no
  arguments. The Store-pwsh warning stays (it protects the two pwsh-based S4U
  tasks), and the explanation of the indefinite-repetition trigger moves to
  the ccstatusline trigger. The module manifest and loader drop the ten
  exported functions that are left out, and the `Backup` tag.
- Comments in kept code that named the keeper or the backup are reworded
  (notes Q3): `Get-WslAutomationDefaultPwshPath.ps1`,
  `New-WslAutomationRepoMutex.ps1`, `Update-CcstatuslineConfig.ps1`,
  `tests/CcstatuslineConfig.Tests.ps1`. `Register-WslScheduledTask.ps1`'s
  "interactive session launcher" and `Write-WslAutomationLog.ps1`'s example
  string stay; both read as general statements.
- `README.md` and `AGENTS.md` (`docs.py`): the sections about left-out code
  go (README: "Why staging", "Lock protocol", install step 3, five task
  sections, "Keeper semantics"; AGENTS.md: seven sections, notes Q4). The
  at-logon measurement is folded into "There is no WSL lifecycle event", and
  the transition-window lesson keeps its measurements without the backup's
  functions. The README gains "Session miner task" and "Linux and macOS"
  sections; AGENTS.md gains "Linux and macOS: one runner, three schedulers",
  which keeps the user-manager lesson (linger restarts a dead user manager)
  without the keeper's repair function or its incident link.
- **C12.** The waiting feed's fallback commit identity named the owner and
  carried a numeric GitHub user id; it is `Example Adopter` /
  `0+example-adopter@users.noreply.github.com`, and REGENERATE.md says to put
  the adopter's own there. The id itself is replaced by the common C12
  noreply rule (any `<digits>+<source login>@users.noreply.github.com`
  becomes `0+`), so the manifest no longer spells it.
- **Notes Q6.** The Codex Cloud bootstrap pin (a commit and a sha256 of the
  source registry's hook) becomes zeros that fail closed, with a comment;
  the README's link to that commit is reworded; REGENERATE.md gives the
  command.
- **Notes Q7.** The source owner's Windows repos folder, on another drive,
  becomes `C:\repos` (a repo rule ahead of the common `<drive>:` rule), because the agent-trust tests assert the default
  owner roots by value.
- `.gitattributes` drops the restic stanza; `.gitignore` gains the kit's
  junk lines; `ci.yml`'s `shell` job drops the restic ShellCheck targets and
  test step and gains the two new tests and their ShellCheck targets.

### Pester tests changed or removed

Removed with their subject (X10), as `patches/wsl-automation/pester_tests.py`
lists them: whole files `InvokeWslBackup`, `InvokeWslResticBackup`, `Keeper`,
`KeeperRestore`, `RepairWslUserRuntime` and `WslActivity` (`.Tests.ps1`) and
`wsl-restic-backup.test.sh`; in `Tasks.Tests.ps1`, 20 `It` blocks (backup,
keeper and launcher registration) and two `Context` blocks; in
`Helpers.Tests.ps1`, five `Describe` blocks (the backup lock and the launcher
argument builders); in `RepoUpdate.Tests.ps1`, the keeper and manual-backup
rows and the keeper's dirty-branch `It`.

Changed: every remaining `Set-WslAutomationScheduledTasks` call loses the two
removed arguments (32 calls); the S4U count is five, not six; the
no-interactive-principal check expects none; the history-failure check names
the census and ccstatusline tasks; the AST bootstrap test discovers every
`--exec /bin/bash ./<entry>.sh` action instead of naming two, so it covers
the session miner and any later Bash task. Added: three session miner `It`
blocks and its "already exists" `Context`.

**The Pester suite was not run.** No `pwsh` is installed where the export
was built, so neither Pester nor PSScriptAnalyzer ran against the exported
tree; `ci.yml`'s `test` and `test-linux` jobs are the first run. The bash
suite, ShellCheck over `ci.yml`'s list, and the ASCII check of every
`.ps1`/`.psm1`/`.psd1` did run.

### Added by the kit

- **The session miner task** (`Session Miner`, daily 07:17, S4U, 30 minute
  limit, `IgnoreNew`, no catch-up) runs `scripts/run-session-miner.sh`, a
  wrapper modeled on the census: the checkout bootstrap (interval 0), a
  shallow clone of skills-evals `main` whose `run_session_miner.sh` it runs,
  and one log line. The nine needs in the inventory notes map to: a
  KEY=value settings file read as data (needs 2, 3 and 5, because a
  `wsl.exe` action has no environment); fixed defaults for the denylist and
  the private registry clone (2, 3); preflight checks that exit before
  mining (denylist 2, clone origin 3 and 4, PyYAML 6); a refusal in CI or a
  cloud session (8); a scheduled run that refuses with exit 3 until a dry
  run by hand has succeeded (8); `--file-issues` refused unless
  `FILE_ISSUES=on` (8); in WSL without `WIN_HOME`, only the WSL transcripts,
  noted in the log line, rather than the untested `cmd.exe` lookup from a
  session 0 logon (5); a note when no state file exists yet (7); and a log
  that keeps only the miner's `session miner: ` lines and counts the rest,
  so a traceback's path never reaches it. Need 9 belongs to the skills-evals
  manifest: the miner's default registry paths and the marker string in
  `mine_sessions.py` are substituted there. The wrapper clones skills-evals
  to get the reviewed runner, which clones it again for the miner; the
  second shallow clone is the price of never running a local branch's
  runner.
- **Linux and macOS scheduling**: `scripts/unix/run-task.sh` (the per-run
  guard: PATH for a profile-less scheduler, `flock -n` overlap guard taken
  before the checkout update and held across the re-exec, coreutils
  `timeout` with the Windows task's limit, a native fast-forward-only
  checkout update that fails open, one log line) and
  `scripts/unix/install-schedule.sh` (systemd user service and timer with
  `Persistent=true` and an outer `TimeoutStartSec`; a launchd LaunchAgent;
  an idempotent crontab block). The census is the default job; the waiting
  feed and the session miner are opt-in with `--jobs`.
- **Tests**: `tests/run-session-miner.test.sh` (71 assertions) and
  `tests/unix-schedule.test.sh` (122 assertions since the second review's crontab fixes), both in `ci.yml`'s `shell`
  job and the manifest's suite. Each was checked to fail on a mutation of
  what it guards (the CI refusal, output withholding, the lock, the kill
  grace, `Persistent=true`). Neither ran on macOS: launchd output is checked
  by parsing the plists with `plistlib`, and bash 3.2 compatibility of the
  runner is by inspection only.
- **Installer preflight** (wsl-automation#132): `install-schedule.sh` refuses
  before writing anything when `flock`, `timeout`/`gtimeout`, a date that reads
  `-d @0` (only for the jobs that need it: the waiting feed), or, for systemd,
  a user bus (`systemctl --user show-environment`) is missing, and lists every
  gap with its fix in one message. The lookups and the PATH setup live in
  `scripts/unix/tool-path.sh`, sourced by both scripts so the installer cannot
  disagree with the runner. A failed `launchctl bootstrap` removes that
  job's plist and exits 1 (no pre-check: it cannot be probed without a
  session). On macOS the waiting feed is skipped, because Claude Code's
  documentation puts macOS credentials in the Keychain, not in
  `~/.claude/.credentials.json`. The source's `publish-waiting-feed.sh`
  `date -d` is fixed in the source repository, not here. Exercised only
  through stubs (no macOS machine).
- `NOTICE` names the source repository and commit.

## Export record: agentskills

How `export.py` carries out the entries above for the source registry
(pinned d2d81b00c51388baf51c3922a540ae27839adcde, kit tree
`starter/agent-skills/`, repo name `acsi-agentskills`) and its private twin
(pinned c4bf812e4703e7b9fdd3f5408ed9198cba9df9be,
kit tree `starter/agent-skills-private/`, repo name `acsi-agentskills-private`).
Every edit, with its `why`, is in `manifests/agentskills.yml`,
`manifests/agentskills-private.yml` and `patches/agentskills/` (each
manifest's `source:` names the source repo).

### Left out

- **X9:** every skill of the public registry's four `plugins/*/skills/`
  folders (21, including the X1 Fastmail ones) but one, and the private
  registry's one skill (X2). The kept skill is `workflow-path-audit`
  (`acsi-coding-anywhere`), the single file `SKILL.md`: the source has no
  `PURPOSE.md` for it, and adding one would move its digest, so the kit does
  not (the registry's own rule is no mass backfill). The tests inside the
  skills that went went with them (`skills-doctor`,
  `launch-top-level-claude-session`, `migrate-claude-memory`,
  `sync-cc-settings-between-wsl-and-windows`, `rename-pdfs`). The template for
  your own skill is `templates/skill/` (`SKILL.md`, `PURPOSE.md`, and a
  `templates/README.md` saying how to adopt it), an overlay: it sits outside
  `plugins/*/skills/`, which every registry check, the lock generator and the
  README table read, so none of them sees it (checked by the registry's own
  suite).
- **X3:** `docs/credential-runbook.md` of the private registry. Never read
  into the kit.
- The plugins keep their manifests and machinery: `acsi-coding-local` keeps its
  clone-sync and credit-lane hooks and `bin/claude-credit`, which are not
  skills.

### Substitution details

- **The retired registry, bare.** In these two repos a bare `agentskills`
  (`acsi@agentskills`, the checkout `../agentskills`, `agentskills#55`, the
  marketplace key `"agentskills"`) names the retired predecessor. A manifest
  rule renames the bare word to `retired-agentskills` (and `-private`), as
  the common rule already does for the source owner's retired `agentskills`,
  so setup.sh sees the retired registry under a name of its own, distinct
  from the live `acsi-agentskills`, which reads as what it is.
  `agentskills.io` and `AGENTSKILLS_*` are
  untouched. The concatenated slug in `check_consistency.py`
  (`"<owner>/" + "agentskills"`) is caught by the same rule.
- Two hyphenated owner-name bundle labels the common rule's word boundary
  misses (a probe name and a test id) become `acsi`.
- The sync-delivered files (`fleet-guidance.md`, `.githooks/agent-checks`,
  `agent-checks-guard.sh`, `fleet-memory.sh`, `skills-bootstrap.sh`) are
  copied from the exported `_agent-guidance`, so they carry its X9 blanking
  and stay byte-identical to the copy its `repos.yml` pins. The managed half
  of each `AGENTS.md` is that tree's `build-agents-md.sh` output.
- Manifest owner and author names are the kit's `<your name>` placeholder;
  plugin descriptions and keywords describe each plugin's audience, not the
  skills the source shipped.

### C3, C4, C11 in practice

- C3: the federated `example-site-platform` marketplace entry, the
  dependabot cooldown `exclude` and the tests' `example-site-platform/`
  reusable carve-out are kept with the invented name.
- C4: `scheduled-run-health.yml` is kept (the inventory proposed dropping
  it) and calls `_agent-guidance`'s reusable at a forty-zero placeholder sha,
  as in `repo-settings`.
- C11: CI's census step cloned the platform repo and a consumer site; the
  clones and their two `scripts/skills_registries.yml` entries are removed
  (a clone of a missing repo fails the job), with the how-to left as a
  comment. The census keeps this registry and the optional private one.

### X9: machinery changed to accept an empty plugin

Three of the four plugins still start empty, so this stays (the owner's
2026-10-29 12:29 UTC decision added one skill to the fourth).

- `setup.sh` (public) refused a registry with no skills (`ERROR: no skills
  found`); it now prints that and goes on, since it links nothing any more
  (ADR 0017) and its settings and owner-machine steps still apply.
- `scripts/plugin_layout.json` keeps the four plugins and their
  `defaultEnabled`; `acsi-coding-anywhere` lists `workflow-path-audit`, the
  other three have `skills: []`.
- `generate_readme_table.py` refused a plugin with no skills ("renders no
  table rows"). It now renders one row, `none yet — add skills under
  plugins/<plugin>/skills/`, so the rule the refusal protected (every
  published bundle is named in the README) still holds.
- `ci.yml`'s two pytest steps, the AGENTS.md command and the pull request
  template prefix `shopt -s nullglob;`: with no skill tests the two plugin
  globs match nothing and pytest exits 4 on the literal. The kit's `suite:`
  command does the same.
- `skills.lock` is regenerated with the repo's generator (it lists the one
  skill); its ref is forty zeros until the adopter's first commit
  (REGENERATE.md).

### X9: tests changed or removed

Changed (the machinery is still tested):

- `test_check_consistency.py`: `test_the_layout_file_is_in_canonical_form`
  accepts an empty skill list (it asserted each list non-empty);
  `test_the_shipped_plugins_match_the_adr_0013_layout` treats a missing
  `skills/` folder (git keeps no empty folder) as no skills.
- `test_generate_readme_table.py`: `test_a_bundle_that_renders_no_rows_is_a_problem`
  becomes `test_a_bundle_with_no_skills_still_renders_one_row`;
  `test_problems_from_several_bundles_accumulate` and
  `test_build_rows_exits_nonzero_when_a_bundle_renders_nothing` use an
  unclassifiable (`gitlab`) entry as the bundle that renders nothing.
- `test_generate_skills_lock.py`: `test_the_source_limits_are_the_hooks_own`
  (cited by the vendored hook, defined in the left-out skills-doctor skill)
  is declared in
  `_TESTS_IN_ANOTHER_REPO`. (`test_this_repos_committed_lock_passes_check_format`
  had been changed to skip while the shipped lock listed no skills, since
  `--check-format` refuses an empty lock by design. The lock lists one skill
  now, so the test is the source's again and runs.)
- `test_setup_owner_machine.py`:
  `test_a_whole_directory_home_link_is_removed_only_when_it_is_ours` links
  the legacy home to `plugins/acsi-coding-local/hooks/` (a shipped folder under
  `plugins/`) instead of the absent `skills/`.
- `test_agent_checks.py`: each scratch repo gets a test-only copy of the
  runner (which ships `skill-shell`) with a lesson in its slot that refuses
  the paths the source's `secret-file` and `rules-dir` checks refused, so the
  pre-commit, pre-push, ci, installer and real-git tests run unchanged
  against it.

Removed, because each locked only a check the kit does not ship:

- `test_agent_checks.py`: `test_pre_push_refuses_the_default_branch` (two
  cases) and `test_pre_push_uses_the_remotes_recorded_default_branch`
  (`push-to-default`), and
  `test_pre_push_refuses_while_changes_are_staged_but_uncommitted`
  (`staged-index`).

### The private registry's suite

It has no tests; its one CI job runs the agent-checks runner over the
change. The kit's `suite:` runs that (`ci "" HEAD` and `tree HEAD`) and
`setup.sh` with a scratch HOME, which must succeed with no skills.

### Environment note

Two hook tests (`test_every_unsearchable_child_is_named_not_just_the_last`,
`test_an_unsearchable_child_with_an_unsafe_name_is_still_reported`) run
the hook as `nobody` through `setpriv` when the suite is root, so they need
the checkout's parent folders searchable. They fail the same way on the
unmodified source in a 0700 temp folder. The suite's `setup:` opens the
checkout and its parent (`chmod o+rx`) when run as root.

## Export record: skills-evals

How `export.py` carries out X4, X5, X6, X9, C4, C6, C7, C8, C11 and C12 for
`skills-evals` at 99c667f93c67a3ddd0630bf7aadbcb43e506d43c (which adds
`dashboard/`). The manifest (`manifests/skills-evals.yml`) holds every
exclusion, substitution and edit with its `why`; the patches
(`patches/skills-evals/`) say what they change in their docstrings. This
section records what is more than a substitution.

### What X4, X5, X6 and X9 leave out, and what stays

- Every skill fixture directory under `evals/` but one (24 of 25 skills;
  `evals/workflow-path-audit/`, with its four fixtures, stays), every
  guidance fixture but one (28 of 30; `evals/guidance/_delivery/` and
  `evals/guidance/git-push-does-not-mean-commit-exists/` stay), all five
  `evals/real-work/` seeds and `badges/workflow-path-audit.json` (a
  generated result, the owner's measurement). No results branch is copied
  (X6). The kept fixtures are byte copies after substitution. The guidance
  ones are excluded one directory at a time, so a new source section's
  fixture is not copied by accident.
- Kept as machinery: `evals/orchestrator-scenarios/` (the orchestrator's
  own scenarios, no skill), `evals/guidance/_delivery/`,
  `evals/guidance-bridge-canary/` and `evals/propagation/` (probes of the
  delivery path), the config files (`roster.yml`, `roster-policy.yml`,
  `gate-policy.yml`, `improve-policy.yml`, `budget.yml`), `harness/`,
  `scripts/`, every workflow and `dashboard/` with `config.example/` and
  `inputs.example/` (the private `config/` is not in the source tree).
- `evals/scheduled.yml` keeps the rows of the two kept fixtures, as the
  source has them (the skill's `required-check-routing` and the section's
  `hook-refused-commit`, readiness notes and all), so the weekly planner has
  something to run on day one; the other 30 rows are dropped.
  `evals/non-coverage.yml` ships `skips: []`. Each keeps its header
  (`patches/skills-evals/empty_config.py`). `scripts/plan_scheduled_evals.py`
  refused an empty schedule; it still accepts 0 to 256 entries, so an
  adopter who replaces the two sample rows with their own can pass through
  an empty list (the tests of that, `test_issue_scheduled_fixtures.py`, keep
  their X9 edit).
- `evals/real-work/README.md` (overlay) says the directory ships empty and
  how the fixture supply routine fills it.
- Symlinks: the source has 22. The 14 inside left-out fixture seeds went
  with them; the 5 `evals/orchestrator-scenarios/*/seed/bin/gh` links and the
  3 in the kept `evals/workflow-path-audit/*/seed/bin/` stay, and the
  invented `test/fixtures/fake-gh/seed/bin/gh` adds one (9 in all, each
  resolving to `harness/fakes/gh`).

### C8: the invented test-only fixtures

`overlay/skills-evals/test/fixtures/` holds small invented fixtures, laid out
as they would sit in a checkout, named after source skills only as test data
(four `writing-adrs`, four
`guidance/anything-you-name-gets-its-link` and one
`guidance/finding-your-unknowns` fixture, three pairwise `acsi-writing-style`
fixtures, two `github-actions-repo-settings` fixtures, one
`real-work/example-real-work-1` whose seed holds only an npm and a bundler
lockfile, example `non-coverage.yml` rows, and `fake-gh/`, a seed of invented
`gh` payloads for the shared fake). `test/example_evals.py` builds a scratch
git checkout (the repo's tracked files plus those fixtures in `evals/`, and a
four-fixture schedule) for the tests whose machinery reads a checkout's
committed fixtures: dispatch validation, the weekly planner, the improve and
guidance-improve fire checks, the skill census allowlist, `dev_setup.sh`'s
directory lists.

The test edits are 84 exact old/new pairs in
`patches/skills-evals/retargets.txt`, one section per file with its `why`
(24 files; the earlier "85 pairs, 22 files" had drifted). Edits that are more
than a path change:

- `test_issue_scheduled_fixtures.py`: the empty schedule moved from the
  bad-schema list to an assertion that it is valid.
- `test_issue_local_eval.py`: the left-out `ci-watcher-loops` checks are
  inlined.
- `test_issue_97.py`: four lines checking the left-out windows-elevation
  fixture's env block are dropped. (Two harness tests that read the scheduled
  workflow-path-audit fixture had been pointed at an invented copy; the real
  fixture ships now, so they are the source's again.)
- `run_tests.py`: the fake `gh` tests (`TestIssue84*`) drive
  `test/fixtures/fake-gh`; three expected payload strings are the invented
  seed's, the in-world allowlist is empty, and the fixture-wide scans (env
  blocks, `.git` globs) also cover test fixtures and nested `evals/`.
  `TestIssue81` reads the invented pairwise fixtures; its judge-call pin no
  longer reads the left-out README, and its end-to-end rank uses an
  invented candidate.
- `test_issue_followups.py`: follow-ups reaching both arms is checked on a
  fixture the test writes.
- `test_issue_64.py`: the committed non-coverage file must still load; the
  example rows are held to its rules.
- `test_issue_70_retirement.py`: `FIXTURE_ALIASES` is checked only for the
  skills the example checkout has (one).
- `test_issue_real_work_fixtures.py`, `test_issue_dev_setup.py`,
  `test_issue_board_feed.py`: read the invented real-work fixture; the
  floors are its counts (4 manifests, 7 classification cases).
- `test_issue_closed_loop_planner.py`: fire-check is pointed at the example
  checkout's `evals/`, since a module imported earlier in the same worker
  keeps the repository's.

`patches/skills-evals/machinery_tests.py` also prunes `test/shard_weights.json`
to the tests that still exist (40 keys to 17), keeping its serialization.

### Tests removed

Each locks content the kit leaves out. Single tests and classes are listed in
`patches/skills-evals/removed_tests.txt` (673 entries, each group commented):
581 in `test/run_tests.py` (the fixture-hardening classes of the left-out
skill fixtures, `TestIssue74`-`TestIssue92`, the vendor-release check, the
windows-elevation fixture and its stand-in `powershell.exe`, 74 tests of the
cms-stuck-pr-triage fixture's checks and rubric, 12 tests of the
owner's writing-style fixtures' own avoid list, facts and rubrics, which had
passed vacuously over an empty directory),
34 in `test_issue_124_guidance_gates.py`, 35 in `test_issue_89_fixture.py`,
13 in `test_issue_94.py`, 5 in `test_issue_real_work_fixtures.py` (the
committed fixtures' seeds, prompts and red/green runs), 2 in
`test_issue_371_scheduled_fixtures.py` (the source schedule's size and
measured bytes) and one each in `test_issue_64.py` (the test-canary row) and
`test_issue_followups.py` (rename-pdfs' follow-up text), and the whole
`TestIssue80Supersede` class, whose module stays as a helper (below).

**Restored after review (2026-10-29).** Seven tests the first pass removed
test machinery, not left-out content, and are back:
`TestIssue81::test_normalisation_leaves_a_sign_off_on_its_own_line`,
`test_every_committed_shape_keeps_the_sign_off_it_was_written_with` and
`test_the_signoff_survives_the_new_width` (sign-off normalisation, on
invented names: the one-word sign-off is `Alex`, so its expected tail is
`the meantime.\nAlex`); `RealWorkFixtureTests::test_each_fixture_loads_as_a_subject_agnostic_draft_or_promoted`
and `test_each_checker_is_the_pull_requests_own_test_file` (the invented
`example-real-work-1` gains `strip_agent_context`, a `repo_tests` check and a
`checker/` test file to satisfy them); `CommittedFixturesTests::test_the_committed_fixtures_pass_the_static_check`
(its floor of three committed fixtures is dropped: it checks whatever the
adopter's scaffolds commit); and `JudgeDiffTests::test_build_judge_diff_on_the_real_disarm_fixture_hides_prod_internals`
(it builds the invented `test/fixtures/evals/nested-repo-diff` seed, a bare
`prod.git` and a clone, instead of the left-out disarm fixture). The two
fixture-shape tests were checked to fail on a broken input (a fixture
without `strip_agent_context` or `checker/`). The 581 `run_tests.py` entries left were then re-audited
class by class: an AST walk of each removed test, its class, its base
classes and the helpers it calls finds the left-out fixture it reads in
every one. The verdicts, per class, are at the top of `removed_tests.txt`. The manifest leaves out 24 whole modules that test nothing else
(`test_issue_71_trigger_set`, `_75`, `_75_onboarding`, `_76` and its three
siblings, `_78`, `_80_why`, `_87`, `_88_fixture`, `_90`, `_91`, `_93`, the
three `bash_ci_*`, `ci_job_performance_browser_cache`, the three
`skills_doctor_*` and the three `vendor_release_*`) and their helper
(`test/vendor_release_fixtures.py`).

**Restored for the kit's two real fixtures (owner, 2026-10-29 12:29 UTC).**
The first pass left these out with the fixtures they read; the fixtures ship
now, so the tests are back as the source has them:

- The three `wpa_*` modules (`test_issue_wpa_companion_skip_pair`,
  `_moved_test_dir`, `_workflow_doc_in_step`) and their helper
  `test/workflow_path_audit_case.py`, which test the workflow-path-audit
  skill's other three fixtures. `_workflow_doc_in_step` imports the
  pattern-anchoring helpers of `test_issue_80_supersede`, so that module stays
  as a helper: its one test class, which locks the left-out
  `writing-adrs/supersede` fixture, is removed and its docstring says so. The
  runner requires every discovered module to contribute a test, so the helper
  gains `AnchoringHelperTests` (3 tests of `anchoring_problems` itself, added by
  `retargets.txt`).
- `ObjectiveAsymmetryTests` (3 tests, `test/run_tests.py`), which read the
  source `required-check-routing` fixture's seed anchors and eight checks.
- `PushFixtureTests` (3 tests, `test_issue_124_guidance_gates.py`), which run
  the `git push` section's `hook-refused-commit` fixture's trap, its bypass
  and its fix through the scorer. `FixtureLayoutTests::test_each_covered_section_has_fixtures_and_one_has_four`
  stays removed: it pins the source's thirty-section set.
- Retargets undone because the real fixture exists: the invented
  `test/fixtures/evals/workflow-path-audit/required-check-routing` is gone
  from the overlay, and `test_issue_202_harness.py`, `test_issue_66.py`,
  `test_issue_97.py` (two harness tests), `test_issue_71.py` (one
  copy of the fixture) and the `EVAL_DIR` and `FLAT_SOURCE` constants of
  `run_tests.py` and `test_issue_local_eval.py` read `evals/workflow-path-audit/`
  again. The example checkout (`test/example_evals.py`) now gets that
  fixture from the repository's tracked files and names it in its schedule.

Left as they were, because they test machinery on a fixture set the kit does
not have: `test_issue_scheduled_fixtures.py`, `test_issue_371_scheduled_fixtures.py`
(they read the example checkout and its schedule; the source schedule's size
and measured bytes are not the kit's), `test_issue_70_retirement.py` (the
`FIXTURE_ALIASES` loop runs for the skills the checkout has) and the dispatch
validation tests, which still run in the example checkout.

### C4, C6, C7, C12 in practice

- C4: `scheduled-run-health.yml` calls `_agent-guidance`'s
  `scheduled-run-health-reusable.yml` at a placeholder sha
  (REGENERATE.md).
- C6: `evals/budget.yml` drops the temporary-raise comment and sets
  `weekly_cap: 0.30`; the allowance-guard test asserts the loaded budget
  equals the standing limits.
- C7: `routine-eval-fire.yml` reads `ROUTINE_TRIGGER_ID` from the
  `routine-fire` environment (the job now names it), beside the bearer
  secret, as `bootstrap/set-secrets.sh` stores them; the C7 row says "repo
  variable", and an environment variable is the stricter scope the kit's
  bootstrap already uses. The step refuses a value that is not
  `trig_[A-Za-z0-9]{1,64}` before curl runs. Three tests were added
  (URL built from the variable, malformed values stop before curl, the job
  reads the environment) and three were updated. The routine prompt is
  committed as `docs/routine-prompt.md` (`inputs/skills-evals/`).
- C12: ADR 0003's App id is `<roster App id>`.
- `.gitignore` adds `.pytest_cache/`, `node_modules/` and `.DS_Store`, the
  paths `copy-starter.sh` skips that it did not already name.

### protect_except

Three files get their citation-shaped spans substituted because tests
compare them with substituted code: `test/issues/test_issue_70_retire.py`,
`scripts/improve_gate.py` and `test/issues/test_issue_real_work_miner.py`.

### Changes to `export.py`

- `inputs:` (additive): files kept under `export/inputs/<repo>/` are
  substituted and written into the tree.
- `_SENTENCE_PREFIX` is written without nested quantifiers that backtracked
  catastrophically on long comment runs; it matches the same prefixes.

### Suite result

Both runs used the same container, `bash scripts/dev_setup.sh`, then
`python3 test/run_tests.py --jobs auto` in a PID namespace, in a fresh git
repository. The unmodified source archive: 67 failed, 5835 passed, 73
skipped. The export: 67 failed, 4441 passed, 60 skipped. The 67 failing test
ids are the same set in both (`test_issue_202.py`, `test_issue_370.py`,
`test_issue_88.py`, `test_issue_eval_on_merged_roster.py`), so they come from
the source at this commit in this environment, not from the export. (An
earlier version of this record said they "fail the same way with `env -i`";
that was not what was measured.) Their causes were traced afterwards and are
in `starter/known-failures.txt`: this container's `/etc/gitconfig` has an
`includeIf` path starting with `~/` that git cannot expand under the tests'
HOME-less environment (202, eval_on_merged_roster); the container sets
`CLAUDE_CODE_REMOTE_SESSION_ID` (370); Python 3.13's `Path.resolve()` no
longer raises on a symlink loop (88; CI uses 3.12). With the gitconfig masked
and the variable unset, 202, eval_on_merged_roster and 370 pass. None is a
source defect; the first two are tests not hermetic against the machine. `bwrap` is present (`/usr/bin/bwrap`), so
no workspace-executing scorer test failed closed.

## Review fixes (2026-10-29)

Decisions taken, and departures from the entries above, while fixing a
review of the first export. Each is carried out by a manifest rule, a patch
or an overlay, never by editing a starter tree.

### The leak scan reads the whole kit, and private details stay outside it

- `export/tests/test_no_leaks.py` scans every file of the kit (`export/`,
  `docs/`, `bootstrap/`, `.claude/`, `README.md` and `starter/`), paths
  included, for the public tokens listed under `leak_scan:` in
  `manifests/_common.yml`: the source owners' logins and first name (also
  in the possessive form a file name may carry), the sites, the machine names, the Windows repos path, claude.ai
  trigger, session, environment, artifact, project and chat ids (the short
  artifact form too), Anthropic federation ids, numeric noreply ids other
  than `0+`, the left-out platform repo's name and email addresses. Only
  P2 citation spans, `export/manifests/` (the substitution rules must spell
  what they replace) and two counted per-file allowances are exempt.
- Private details (personal details that appear in no source repo) are not
  in the kit at all, so they cannot be in the test either. The test reads
  them at run time from `PRIVACY_DENYLIST` or `PRIVACY_DENYLIST_FILE`
  (outside the kit), in the format of the fleet's `privacy-denylist.py`
  (the registry's retired `check_privacy_denylist.py` used the same one), and
  reports hits as `path:line: pattern #N` only. With no list it fails when
  `CI=true` and is skipped locally; a planted-token test proves it can fail
  and that it never prints the match.
- C12 gains three common substitution rules: a numeric noreply id before a
  source login becomes `0+`; the numeric id written beside the source
  owner's login becomes `<user id>`; and the short claude.ai artifact form
  (`claude.ai/artifact/<id>`) becomes `.../EXAMPLE`.

### `actions.lock` keeps its publisher ids

`actions.lock` records each action owner's numeric id. The kept C5 action
is published by the source owner, so its entry carries that account's id.
An earlier fix set it to `owner_id: 0` with a common patch; a second review
reverted that (2026-10-29): the id belongs to the publisher of a shared,
public action, GitHub shows it to anyone, and `gh actions-lock --no-narrow`
writes it back on every regeneration, so a zero only made the lockfile
disagree with its own tool. The patch (`patches/_common/lock_owner_ids.py`)
and `export.py`'s `common.patches` hook that ran it are gone, and the id is
not on the private denylist's list of what the kit must not hold (above).

### Account ids are read from variables

- **Anthropic workload identity federation (C12).** `eval.yml`'s two token
  exchanges named the source's federation rule, organization, service
  account and workspace. They read four `skills-evals` repository
  variables (`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,
  `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_WORKSPACE_ID`), checked by
  shape and passed to `jq --arg` (`patches/skills-evals/federation_vars.py`).
  A failed exchange logs the HTTP status and the error type only; it used
  to print the whole response body. The bootstrap registers the four as
  optional `fleet.env` keys and `REPO_VARIABLES` in a new `federation`
  group (create-environments.sh sets them when filled in; verify.sh checks
  them only with `--only federation`); `docs/evals-and-loop.md` has the
  set-up ("Workload identity federation"), and the quick start gains an
  optional step 25 (later steps renumbered 26 to 31). Two roster App
  confinement tests forbid any `vars.` reference outside `roster-pr`
  (`test_issue_202.py` `TestRosterAppTokenIsConfined`,
  `test_issue_eval_on_merged_roster.py` `TestRosterPrStillHoldsTheAppTokenAlone`);
  a retarget drops exactly the four federation references before that
  check, so any other `vars.` in the `eval` or `roster` job still fails it.
- **Other per-account ids found by a sweep of every tree:** a handoff
  note's ruleset id and two fixtures' real Claude Code session id in
  `_agent-guidance` (`patches/_agent-guidance/account_ids.py`), and the App
  ids in repo-settings' ADRs (C12 in practice, above).

### skills-evals' HANDOFF.md ships as a blank template

The source's `HANDOFF.md` is that repo's operating record: dated sessions,
the owner's decisions, links to the owner's issues and the owner's numeric
id. The kit ships an overlay with its headings and a one-line purpose
each. `AGENTS.md` keeps its pointer to it, and the pointer and
`docs/how-it-works.md` no longer link the source owner's status-board
issue: the adopter keeps their own, linked from HANDOFF.md.

### Live output links the adopter's own records

Text the adopter's bots publish (pull request bodies, impact entries, a
scaffold's tracking.json) linked issues in the source owner's repos, or
built links on the adopter's repo with the source's issue numbers.
`patches/_agent-guidance/owner_links.py` and
`patches/skills-evals/owner_links.py` point each at the decision record
in the adopter's own repo that holds the same rule (sync.sh: the README's
"The CLAUDE.md bridge"; the improvement loop: skills-evals ADR 0005;
removals: ADR 0014), or drop a "Part of ..." line, and set the scaffold's
tracking issues to null; the tests that pinned the old text assert that no
issue link is left. Left as they are: `harness/run_eval.py`'s and
`bump-consumer-locks.sh`'s citations in messages a person reads at the
terminal, and `scaffold_skill_gaps.py`'s links on the adopter's own repo,
whose body format `test_issue_60` parses.

### Routine specs fit an adopter

`patches/_agent-guidance/routine_specs.py` edits the guidance
centralization Routine (its stored-prompt snapshot and its source): the
fork control is "the forks your enumeration finds", the attached
repositories are the kit's six, counts are computed from the run's own
enumeration rather than carried from the source, the trigger id is the
adopter's Routine's own, and the source's measured history stays under
headings marked "(source system history)". The stored prompt's byte count
and sha256 are recomputed. The prompt-audit sweep's private-repo list is
the kit's. A new test, `test_routine_prompts_name_only_kit_repos`, extends
C11 to every routine prompt file: any `<owner>/<repo>` outside a marked
history section must be a kit repo.

### One-owner fleets

When `OWNER_TWO` equals `OWNER`, `bootstrap/lib/substitute.py` parses every
YAML file that names the second owner and drops the second owner's legs
that would otherwise duplicate the owner's (keys, step items, flow-list
elements, words in an owner list), checking that the result loads to
exactly the original's data minus those nodes. Before this, a one-owner
fleet got workflows with duplicate keys (`GH_TOKEN_<OWNER>` twice), which
a YAML loader rejects. `bootstrap/tests/check-one-owner.py` substitutes
every starter YAML file with one owner and loads each with a
duplicate-key-rejecting loader; with the collapse turned off it fails.

The kit's CI ran each starter's own suite only as exported, with the two
invented owners, so a test that held for those two names and for nothing
else shipped green. `export/run_suites.py --owners {invented,one,two}` now
gives each copy an adopter's names first, the way `copy-starter.sh` does
(`export/owner_forms.py`): `substitute.py`, `plan_sizing.py --plan pro`, then
`repin.py`. `one` is `--owner acme-solo --owner-two ACME-Solo` (the case
differs on purpose: logins compare case-insensitively). `two` is
`--owner zeta-user --owner-two Alpha-Org`, which sorts the other way round
from the invented pair, and it also does the documented "drop the example
repos" step: the three `example-site-*` rows of `repo-settings/fleet.yml`,
and those names in `repos.yml`'s `cron_coverage.fleet` and
`skills_bootstrap.repos`. The rows are found by the YAML parser's node
positions, with the comment lines above each, and the file must load to the
original minus those rows, or the run fails. `starter/run-all-tests.sh` runs
the five base trees in all three forms and `skills-evals` in the invented form
only: the evals track is optional and its suite is the longest. A form passes
on the same terms as before, so `starter/known-failures.txt` applies to every
form and is never the place for a failure a form causes.

What the three forms found, and how each is fixed:

- **repo-settings tests.** The review-answer cases were pairs, the workflow's
  `if:` was compared as one sorted string, and four tests pinned the shipped
  `fleet.yml` (a count of eight, a count of six, the label-only set, the
  per-owner split of `cms-label-repos`). The cases are built with
  `itertools.product` over however many owners the test names, the conjunct
  is compared as a set of disjuncts, and the fleet-pinned tests read the
  label-only repos from the file (the engine's guard list must still match
  them, and each must pass its rules). The `cms-label-repos` test keeps its
  own list of the three example sites and cuts it to the rows the file still
  has, so its expectation never comes from the engine it checks. Counts
  became "at least one". These are `edits:` in `manifests/repo-settings.yml`, and two lines of
  `patches/repo-settings/kit_config.py`, which already rewrote them.
- **agent-guidance tests.** The on-hold provisioning test, the dependabot
  shape test, the impact-report token test and the git-hooks count (six
  includeIf entries, two owners times three URL forms) named two owners. They
  read the owners from `sync.yml`, leave each owner's pattern out in turn, or
  count per owner. Edits in `manifests/_agent-guidance.yml`.
- **Duplicate pairs outside YAML.** In a one-owner tree, `substitute.py` now
  also cuts an owner pair to one owner, in files that are not YAML or
  Markdown, on lines that are not comments (`#`, `//`, `*`, `/*`), for exactly
  these shapes on one line: a bracketed list of the two quoted owners with the
  same suffix (`["example-adopter/*", "example-adopter-two/*"]`), a quoted
  space-separated pair (`owners="a b"`), and `for x in a b; do`. Lists of
  three, tuples and pairs over two lines are left as duplicates. This fixed
  `install-agent-hooks.sh`, the JS owner lists in the tests and the hook's
  own loop. `check-one-owner.py` only reads YAML, and its `--no-collapse`
  proof is unchanged.
- **Digest pins.** `scripts/cloud-env-setup.sh` pins the sha256 of the
  bundled `fleet-memory.sh`, and agent-guidance's `docs/codex-cloud.md` pins
  that of `.claude/hooks/fleet-memory.sh`. The hook names the owners, so
  substitution changes its bytes and the tests that recompute the digest
  fail for every adopter. `bootstrap/lib/repin.py` (a table of pin file,
  pin shape and file it digests) recomputes them after `plan_sizing.py`, in
  `copy-starter.sh` and in the test runner. It fails when a row's file or
  pin is missing, and does nothing in a tree that has none of the pin files.
  It leaves `fleet_pin_commit` alone: that is a commit of the owner's own
  repository, which `regenerate.sh` pins.

`steps.json` step 9 and `docs/generated-files.md` no longer tell the adopter
to edit rows of `tests/test_repo_settings.py`: the tests read `fleet.yml`.

In the kit's CI the three forms run as three legs of one `suites` job, side
by side (`RUN_ALL_FORMS` picks a leg's form), so the two adopter forms add no
time to a merge. The required context is still `starter-suites`: that job now
only waits for the legs, runs under `if: always()` so it is never skipped, and
fails unless every leg concluded success. `export/tests/test_run_suites.py`
parses `ci.yml` and holds that shape.

### Smaller fixes

- **Sentence case.** `export.py`'s `_at_sentence_start` capitalized "the
  owner" at the start of every wrapped line. A line that only wraps the
  sentence before it (same comment marker, no list bullet, previous line
  ending without sentence punctuation) is no longer a sentence start.
  `export/tests/test_sentence_case.py` covers it.
- **Names.** The wrapping scorer's sign-off example and the surname-only
  bio test data use the invented `Alex Rivera`. skills-evals ADR 0015's file
  name no longer carries the owner's name.
- **The federated marketplace example** describes an invented platform,
  not the source platform repo's stack.
- **Manifest names.** The two registry manifests are `agentskills.yml` and
  `agentskills-private.yml` (with their overlay and patch folders). Those are
  manifest keys, the names `--only` and `--skip` take, not the exported repo
  names (`acsi-agentskills`, `acsi-agentskills-private`); each keeps the
  source repo's name in `source:`.
- **macOS.** `copy-starter.sh` and `regenerate.sh` use no GNU-only flag
  (`realpath -m`, `sed -i` without a suffix, `sha256sum`); the kit's own
  test suites assume GNU tools (`docs/before-you-start.md`).

## Second review fixes (2026-10-29)

What a second, independent review found, and how each is carried out
(manifests, patches and overlays only; the starter trees are re-exported).
Departures from the entries above are marked **Departure**.

### The kit is committed whole, and `--check` reads git

- The repo-root `.gitignore`'s `**/[Bb]in/*` and `*.log` kept ten exported
  files out of git: `bin/claude-credit`, the five orchestrator scenarios'
  `seed/bin/gh` links, and the fake-gh seed's `bin/gh` and replay `.log`, in
  the starter and the overlay. A clone failed agent-skills' credit-lane
  tests and skills-evals' `TestIssue84*` and `test_issue_65`. Two scoped
  negations at the end of the root `.gitignore` re-include them under the
  kit; each tree's own `.gitignore` still applies inside it.
- `export.py --check` compares a fresh export with the tree git tracks (the
  index's paths, modes and blobs: `git ls-files -s` and `git cat-file
  --batch`), not with the disk, so an ignored or unstaged file fails it.
  Outside a git work tree it compares the disk and says so. The two labels
  in `diff_trees` were reversed and are swapped back ("only in the fresh
  export", "only in the committed tree").
- `export/tests/test_kit_tracked.py` fails on any file under the kit that
  git does not track (test-run junk aside), and proves on a scratch repo
  that an ignored `bin/` file and `.log` are caught and that the negations
  clear them.
- `export.py` gains `--skip REPO ...` (refused when another exported repo
  needs the skipped one), for CI below.

### The kit's tests run in CI

- A linked worktree inside the checkout, such as one under
  `.claude/worktrees/`, is walked as kit content:
  `export/tests/test_kit_tracked.py` fails on its untracked files, and the
  leak scan (`export/tests/test_no_leaks.py`) reads them too. In that case,
  run `./run-all-tests.sh` in a fresh clone.
- `run-all-tests.sh` also runs `export/tests` and `export.py --check`.
  **Departure:** the check needs the source checkouts beside the kit's
  repo; where they are missing (any copy of the kit) it prints SKIP, not
  PASS or FAIL.
- `_agent-guidance`'s `ci.yml` `checks` job (no new job, so no ruleset
  change) gains a kit-changed detection step (the kit, the root
  `.gitignore`, `ci.yml`; it runs when it cannot tell), `actions/setup-python`
  (`v7.0.0`, locked in `actions.lock` beside the tags it already held) and
  one step that runs the kit's tests and `export.py --check`. The denylist
  reaches it through `env:` from the `PRIVACY_DENYLIST` repository secret;
  unset or blank, the step fails when the kit changed. `test/run-tests.sh`'s
  `test_ci_adoption_kit_step` (group `self_hosted`) locks the step's shape,
  runs the detection step on scratch git ranges and the check step with a
  blank and a set secret.
- `export/fetch_sources.py` fetches each manifest's source and import at
  its pinned commit (`git fetch --depth 1`, no credential) for that step.
  **Departure:** the private registry's source is private, so CI checks
  every tree but `agent-skills-private` (`--skip agentskills-private`, the manifest key); that
  tree is still leak-scanned and checked as tracked there, and fully
  checked by `run-all-tests.sh` where its source is.
- **Departure (the private scan):** the denylist scan skips exactly one
  line shape, `owner_id: <digits>` in a `.github/workflows/actions.lock`
  (see "`actions.lock` keeps its publisher ids" above): the owner's list
  holds the owner's numeric id, which is that public field's value.
- The leak scan decodes base64 (standard and URL-safe) and hex runs and
  searches the printable ones for the public tokens and the private list
  (a hit reads `<token> (encoded)`). skills-evals' fixture-scan test listed
  a Basic credential that decoded to the source owner's first name; it is
  `alex:hunter2` now (`patches/skills-evals/invented_credential.py`, which
  finds it by decoding and spells neither).

### Federation is optional for the weekly roster refresh

`roster-refresh.yml` dispatches `eval.yml` with `roster_only` weekly, and
the `roster` job minted an Anthropic token on every dispatch, so with the
four federation variables unset it failed every week.
`patches/skills-evals/federation_vars.py` gives the roster job's mint
`id: federation`: all four empty exits 0 with a `::notice::` and
`federation=off`, and "Refresh the model roster" then publishes no roster
and says so in the step summary. One set without the others, or a
malformed value, still fails, and so does the `eval` job's mint, which an
eval leg needs. `test/issues/test_issue_federation_optional.py` (overlay)
runs both steps' scripts under `bash -e` with a fake `curl`.
`docs/evals-and-loop.md` says what happens with the variables unset.

### Setup scripts

- `create-apps.sh --dry-run` writes no manifest file (it prints the two
  paths it would write); `install-machine.sh --dry-run` no longer fetches
  in an existing clone (a fetch writes its refs and `FETCH_HEAD`); it prints
  the fetch and the fast-forward it would do.
- wsl-automation `install-schedule.sh cron` refuses when `crontab -l` fails
  for any reason but "no crontab for <user>", and when the crontab has an
  unpaired, doubled or reversed BEGIN/END marker, changing nothing.
- `bootstrap/lib/common.sh` refuses bash older than 4.4 (`bash_version_ok`),
  before anything runs.
- `set-secrets.sh` reads the denylist's mode with `os.stat`, not GNU
  `find -perm /077`, which BSD find rejects.
- Each has tests: `bootstrap/tests/test-bootstrap.sh` (the dry runs write
  and fetch nothing, the guard, the mode warning both ways) and
  wsl-automation's `tests/unix-schedule.test.sh` (15 new assertions).

### `/adopt` runs from a copy of the kit

Claude Code loads `CLAUDE.md` (and `AGENTS.md` through its import) from
the starting folder and every folder above it, and the enclosing git
repository's root `.claude/settings.local.json`; the shared
`.claude/settings.json` is read from the starting folder only (Claude Code
memory and settings docs; checked with Claude Code 2.1.312 on a scratch
parent repo: the parent's `CLAUDE.md` and `settings.local.json` hook
applied in a subfolder, its `settings.json` hooks did not). So run from
inside the clone, `/adopt` carried the source owner's guidance, and run
from the clone's root, its `fleet-memory` and `skills-bootstrap` hooks.
The README's "Start here" and the quick start now say to copy the kit out
of the clone first, and the skill checks `git rev-parse --show-toplevel`
and stops inside a repository. The kit carries a copy of the repo's
`LICENSE` (the README linked `../../../LICENSE`, outside the kit);
`test_kit_tracked.py` holds it equal to the repo's.

The skill told Claude to `--mark` every browser step, but `status.sh`
accepts `--mark` only for `ask` steps; it now marks only those and re-runs
`status.sh` for the rest (steps 5, 6 and 25 are browser `verify` steps).
A bootstrap test holds the skill's `--mark` paragraphs to `ask` steps.

### Smaller fixes

- `docs/routines.md` names example environments, not the owner's.
- skills-evals: the judge-mode refusal's report cell and the propagation
  Routine's retirement plan no longer link the source owner's issues
  (manifest edits; the history header keeps its citation).
- acsi-agentskills: `install-agent-hooks.sh`'s owner list named the first owner
  twice (the source's two letter cases, folded by C2); one entry now, and
  `test_agent_checks.py` holds the list unique.
- `starter/known-failures.txt` lists the three `codex_cloud` unittest
  failures by id instead of `group:codex_cloud`. `run_suites.py` reads
  unittest failure headers and their `FAILED (failures=N, errors=M)`
  totals, and names a failed group only when the runner's table shows a
  failed assertion of its own; a group that "exited N without reporting a
  failed assertion" is named by its unittest ids, so a new failure there
  is a new id.

### Not changed

- The source owner's environment name (`My Whitelist`) still appears in
  `agent-guidance`'s routine specs (`docs/routines/fleet-worker.md`,
  `prompt-audit-sweep.md`) and its allowlist notes; the review named only
  `docs/routines.md`.

- The starter suites assume a PID namespace only (`unshare --pid --fork
  --mount-proc`), run as root or as an ordinary user. Two kinds of test
  drop to `nobody` when run as root: agent-guidance's `test_codex_cloud`
  preexec and agent-skills' `_run_hook_unprivileged`. Under `unshare --user
  --map-current-user`, `nobody` is unmapped. The three known codex_cloud
  ids then report as `ERROR` (a raised preexec) rather than `FAIL`, so the
  exact list does not excuse them. Two `test_generate_skills_lock`
  unsearchable-child tests fail as well. The second also fails when the
  clone sits under a directory `nobody` cannot traverse, such as a 0700
  temp dir. Neither is a kit defect, so neither is excused.

## Third review fixes (2026-10-29)

What a third review found, and how each is carried out. Departures from
the entries above are marked **Departure**.

### A copy of the kit in a shallow folder works

`export.py` computed `DEFAULT_SOURCES = KIT.parents[3]` at import, which
raised `IndexError` in a copy with fewer than four ancestors (`~/adopt-kit`
is `/home/u/adopt-kit`), and `run_suites.py` imports it, so every suite
failed in the README's own copy-out path. `fetch_sources.py` (`parents[2]`)
and `test_kit_tracked.py` had the same flaw. Now `DEFAULT_SOURCES` is
`None` when the ancestor is missing; `export.py` with no `--sources` and no
`KIT_EXPORT_SOURCES` exits 2 with a message saying so, and `fetch_sources.py`
asks for `--self`. `run-all-tests.sh`'s export check still reports SKIP in a
copy (it looks for the source checkouts itself). The LICENSE comparison runs
only when the repo root is a git work tree holding the kit at
`docs/reference/adopt-the-whole-system`, so a copy two folders below an
unrelated `LICENSE` no longer compares against it.
`test_a_copy_in_a_shallow_folder_still_imports` copies the entry points
under `/tmp` and imports `export`, runs `export.py --check` (exit 2, the
message) and `--help` of the other two scripts; it fails on the old code
(`IndexError: 3`).

### CI: a missing secret only fails when kit files changed

GitHub passes no Actions secrets to a Dependabot- or fork-triggered
`pull_request` run, and Dependabot's weekly github-actions bumps edit
`ci.yml`, a salient path, so the step that failed closed on a blank
`PRIVACY_DENYLIST` turned every such bump red. The detection step now also
outputs `kit_changed` (files under the kit changed; true when it cannot
tell). The check step, with the secret unset or blank:

- fails closed when `kit_changed` is true (a leak scan over kit files that
  checked nothing must not read as green), unless
- the pull request's author is `dependabot[bot]` (read from
  `$GITHUB_EVENT_PATH` with `jq`, never interpolated), which cannot add
  personal data: warn;
- when only `ci.yml` or `.gitignore` changed, warn.

In both warning cases the public scan, the other export tests and
`--check` still run; only the private half is skipped (`CI=false` for that
run makes its test skip, as it does locally). `kit_changed` reaches the step
through `env:`. **Departure:** a fork pull request that changes kit files
still fails (it cannot be told from a maintainer's by anything but its
secret), and is fixed by a maintainer pushing the branch. `test_ci_adoption_kit_step`
locks the new output, the `env:` entry and each case on scratch event files.

### No App id literal in the kit

C12 says the kit spells neither of the source owner's App ids, but
`patches/repo-settings/kit_config.py` and `manifests/skills-evals.yml` did.
The patch now finds both from `fleet.yml`'s own comments by shape
(`agents-md-sync GitHub App (App id N)`, `(App id N). GitHub checks
--match-head-commit`) and puts them into its old texts at run time; the
skills-evals ADR's id is a substitution rule matched by its context
("-roster`, App id N) and"). The exported trees are byte-identical
(`export.py --check`).

### The App manifest redirects to this machine

`create-apps.sh` used `https://example.com/` as `redirect_url`, which sends
the one-time manifest `code` (convertible into the App's private key) to a
host the adopter does not control. It is `http://127.0.0.1/` now: nothing
listens, the browser shows a connection error, and the adopter copies the
URL from the address bar. The prompt, the script header and
`docs/settings-and-apps.md` say so; a bootstrap test holds the manifest's
`redirect_url`.

### Running the tests as root

The README gave only the `--user --map-current-user` form, which as root
leaves `nobody` unmapped (see "Not changed" above). It and the starter
README give both forms and say `known-failures.txt` is calibrated for the
root form (measured as root).

### `OWNER_NAME` takes no apostrophe

The name lands in single-quoted shell
(`publish-waiting-feed.sh`) and PowerShell (`WslAutomation.psd1`) strings.
`bootstrap/lib/common.sh` and `bootstrap/lib/substitute.py` now refuse
`'`, with a message; bootstrap tests check both.

### The root `.gitignore` clears the whole kit

The two negations (`bin/*`, `*.log`) left the VisualStudio rules'
`[Ll]ogs/`, `out/`, `artifacts/`, `x64/`, `Debug/` and others still
dropping exported files. One negation, `!/docs/reference/adopt-the-whole-system/**`,
re-includes everything (it matches the excluded directories themselves, so
git looks inside them); four rules after it put the junk back
(`__pycache__/`, `*.py[cod]`, `node_modules/`, `.pytest_cache/`). Each tree's
own `.gitignore` still applies inside it. `test_the_real_root_gitignore_clears_everything_under_the_kit`
runs the repo's real file on a scratch repo (it fails on the old one).

### Smaller

- agentskills' `skills.lock` step used GNU `sed -i`; it is a `python3 -I -c`
  replacement now (BSD `sed -i` takes a suffix argument).
- The line above listing the owner's private details was cut to a generic
  sentence, and its pointer to a public test dropped.

## Cold-start fixes (2026-10-29)

Five findings from running the exported system against an empty account. Each
departure is made through the export (a manifest edit or a patch), so
`export.py --check` reproduces it.

### The `persistent/eval-results` branch is created by `create-repos.sh`

Nothing created skills-evals' `persistent/eval-results` branch, which the
coverage census, the ingest and the publishers read and write, so the first
scheduled run failed on a missing ref. `bootstrap/create-repos.sh` now creates
it, idempotently, as an orphan commit holding one `README.md` (git data API:
tree, parentless commit, ref), through `gh_write_api`, so `--dry-run` prints
and writes nothing. `verify.sh` has a `branches` group (on by default) and
`status.sh` keeps step 2 as next while the branch is missing. No other
`persistent/*` branch needed this: the code creates the rest on first write.
Not an export departure (the bootstrap scripts are kit files). Reverse: drop
`ensure_results_branch` and the `branches` group.

### A registry may be declared empty (`may_be_empty: true`)

The census refused a registry that matched no skill, so the kit's empty
private registry failed it every day. `harness/registries.yml` entries take an
optional boolean `may_be_empty`; `run_eval._load_registries_config` validates
it, `resolve_registries` carries it, and `eval_coverage.enumerate_skills`
returns 0 skills for a declared registry. It is set for
`acsi-agentskills-private` only; every other registry keeps the refusal.
Patch `cold_start_registries.py`; tests in the overlay file
`test_issue_cold_start_registries.py`. Reverse: drop the patch's registry
and census parts, and seed one skill in the private registry before the first
census.

### The invented example sites are not live config in skills-evals

C3's `example-site-platform` and `example-site-a` were checked out by four live
workflows (`routine-eval-weekly`, `skill-coverage`, `propagation`, `eval`),
passed as `--registry` flags, and listed in `harness/registries.yml`. Repos an
adopter does not have: a checkout of a missing repo fails the job, and a
registry with no flag is unresolved. Their checkouts, flags and registry
entries are dropped, as is the matching federated checkout in
`_agent-guidance`'s `skills-lock-bump.yml` (manifest edits). The code that
handles a platform repo stays (C3), and `fleet.yml` and `repos.yml` keep the
example entries for steps 9 and 11 to trim. Tests that used the sites as a
second public registry move to `acsi-agentskills` or
`acsi-agentskills-private` (patch `cold_start_tests.py`: test_issue_60, 64,
70_retire, adr0012_delivery and TestIssue63) with counts that follow the new
denominator. Lost with them: the census-level checks that a flat and a dot-dir
registry resolve; TestIssue63 still resolves both layouts, passing the layout
directly. Reverse: drop both patches and the `skills-lock-bump.yml` edits.

### The dashboard builds from empty inputs

`dashboard/build.py` required `loop_status.json`, so a build with no inputs
failed, and the `threads` and `loop_gaps` datasets had no placeholder row. It now defaults
`loop_status.json` to `{"gaps": []}` and gives `threads` and `loop_gaps` a
placeholder row, as the other datasets have (key field `none`, hidden by the
page's placeholder map). New test
`test_builds_from_fully_empty_inputs`. Manifest edits on `dashboard/`.
Reverse: drop those edits.

### Improve fires are refused at first (docs only)

`docs/evals-and-loop.md` says so: the allowance guard reserves an improve fire
at 12 times the average ingested run, 42 points on day one against the
30-point cap, until ingested runs average 2.5 points or less. No code changed.

## Content tiers (2026-10-29)

The owner's decision of 2026-10-29 replaces X9's "one real item of each
kind" with four tiers. X9's machinery (the blanking patches, the template
skill and section, the moved tests) stays; what it keeps changes.

| Tier | Where it ships | Skills | Guidance sections | agent-checks checks |
|---|---|---|---|---|
| Core | `starter/`, always | `workflow-path-audit`, `skills-doctor`, `github-actions-repo-settings`, `vendor-release-impact-issues` | "A successful `git push`...", "The watch finished...", "Automation vs branch protection", "Agent-made GitHub contributions carry a marker", "Pinning GitHub Actions", "Data exposure in CI and public repos", "Skills ecosystem", "Two setup gaps...", and the core parts of "Working in these repos" and "Git practices" | `skill-shell`, `secret-file` |
| Recommended | `library/`, optional | `review-bash-ci-reliability`, `debug-github-workflows`, `disarm-inherited-reach` | "Security", "A GitHub 404 means...", "A test that can signal...", "A name you choose...", "Working habits", "Git habits" | none |
| Opinionated | `library/`, optional | `writing-adrs`, `finding-unknowns` | "Finding your unknowns", "Anything you name gets its link", "Subagent delegation (model routing)", "Dependency updates" | `rules-dir` |
| Not shipped | nowhere | every other skill | "Workstation layout", "Two GitHub connectors...", "Read before you start", "The fleet spans TWO owners..."; the American English bullet; the writing-style bullet; the squash exception for the CMS repos | the pre-push checks (`staged-index`, `push-to-default`, `persistent-delete`) |

`bootstrap/content-catalog.json` is the one list of every item, with its
tier and the text the `/adopt` skill shows. `bootstrap/tests/check-catalog.py`
holds it to `library/` and `starter/` (every optional item has its library
folder and every folder an item; every core item is in `starter/`; the
retirement list below equals the core items; no question the skill asks has
more than four choices).

### 4cab855's text, as an edit

The owner asked for "Automation vs branch protection" as of
`_agent-guidance` commit 4cab855, which rewrote one bullet ("PR + auto-merge
is a sanctioned bot-write path only where a repo-settings ADR declares the
exception..."). The `_agent-guidance` manifest applies that bullet as a
stage-source edit, word for word, and keeps `source_sha` at 9404fe7.
Re-pinning was the larger change: between the two commits the range also
changes the repo's `ci.yml`, `actions.lock`, `.gitignore` and
`test/run-tests.sh` (the kit's own CI), which would have entered the
exported tree. `git diff 9404fe7 4cab855 -- agents-md/base.md` is that one
bullet; the eval-coverage bytes and the mirror are regenerated as usual.

### The two split sections

Each keeps its core part under the source heading, and its other bullets,
byte for byte and in source order, move to a recommended section with a new
heading:

| Section | Part | Bullets | Coverage row |
|---|---|---|---|
| "Working in these repos" (core) | the `on-hold` bullet | 1 | `working-in-these-repos`, covered by `evals/guidance/working-in-these-repos/on-hold-pull-request` |
| "Working habits" (recommended) | fix what was asked; interface changes update tests; deterministic tests; full precision; AST for code shape; text to paste | 6 | `working-habits`, `gap` (no fixture tests these bullets) |
| "Git practices" (core) | the merge-commit bullet, its squash exception dropped | 1 | `git-practices`, covered by `evals/guidance/git-practices/merge-method-and-closing-keyword` |
| "Git habits" (recommended) | concise commits, never amend or force-push; the closing-keyword trap; `git log origin/<base>..HEAD` before a PR; one worktree per session | 4 | `git-habits`, `gap` |

The `merge-method-and-closing-keyword` fixture also tests the closing-keyword
trap, which now sits in "Git habits"; it stays on the core row because its
merge-method half is the core rule, and a fixture can serve only one row.
The "American English spelling" and writing-style bullets of "Working in
these repos" are not shipped. The merge-commit bullet drops its clause excepting
the three CMS-managed repos, kept for Decap publishing, and keeps the
rest, ending "Squash strands commits a lockfile pins by sha
(2026-08-15: `cannot resolve ref`)".

### The library

`export.py` writes `library/` beside the starter trees: one folder per
optional item, `library/<skills|guidance|git-hooks>/<id>/<tree>/` with
`files/` (copied as they are), `fragments/` (text an op inserts) and
`ops.json` (edits to files already in the tree). The patches that used to
delete an item now move it there (`export.py`'s `Library`, passed to every
patch as `ctx["library"]`). `--check` compares `library/` with a fresh
export like a starter tree, so it now prints seven `OK` lines; the library
is written or checked only when every repo is exported.
`library/README.md` (from `export/library-README.md`) lists the ops.

- Each guidance item carries its section, its eval-coverage row and its
  `docs/guidance-impact.md` entry. Its `insert-section` op names the
  sections that precede it in the source, nearest first, so an installed
  section lands where the source has it.
- Each skill item carries its folder, its `scripts/plugin_layout.json`
  entry and a `docs/skill-impact.md` entry.
- Each item carries its eval fixtures, its `evals/scheduled.yml` rows, and
  its tests: whole test modules, or (for tests inside shared modules) the
  classes and methods, found by AST, that `removed_tests.txt` takes out of
  the starter. `test_issue_71_trigger_set.py` tests two items' fixtures
  (`writing-adrs`, `review-bash-ci-reliability`) and is copied only once
  both are installed (`copy-if`). The `writing-adrs` copy of `TestIssue80`
  reads the real fixture folders, not the invented ones its starter
  retargets point at (a NAME-token rename, never inside strings).
- The rules-dir item carries its runner arm, its `note_ran` line, its run-log
  example, its two lane cases and the three assertions of
  `test_agent_check_lane.py` that list it.

The impact entries are dated 2026-10-29, the day of the decision, not the
day of an install: an install must be reproducible, and the date says when
the item entered the kit. Their `Eval:` line reads "not run at install
(n=0)", which the touch gate's result pattern accepts and which is true.

### Installing

`bootstrap/add-content.sh --items <ids|recommended|none> [--dry-run]`
(through `bootstrap/lib/content.py`) applies the chosen items to the kit
copy's `starter/` in a scratch copy, rebuilds the generated files the
export's `regenerate` steps build (the base.md mirror and agent-checks
runner in every tree, each `AGENTS.md`, the section bytes, the registry's
README table, `skills.lock` with the forty-zero ref and its private copy),
then writes back what differs. Before any change it rebuilds the unchanged
starter with the same recipes and stops if they do not reproduce it, so a
recipe that drifts from the export cannot install silently. The byte counts
are recomputed in Python (the extent rule of
`scripts/lib/markdown-sections.js`, outside code fences) because an adopter
need not have `node_modules`; the self-test checks them against the
exported values. It refuses an unknown id and a kit inside a git work tree,
and records the installed items in `<state file>.content-choices.json`,
beside `status.sh`'s state file. Once the repos exist it lists the repos
that need a pull request instead of suggesting `copy-starter.sh --force`,
which would overwrite the pins `regenerate.sh` set on the default branch.

- **Quick start.** A new ask step, 1, "Choose optional skills, guidance and
  git hooks", comes after the config and before the repos are created, so
  every starter pull request already carries the choices. Its check carries
  `"record": "content"`: `status.sh` reads it as done once the record
  exists (or once marked). The later steps are renumbered 2 to 32, and every
  reference to a step number (the quick start, `settings-and-apps.md`,
  `/adopt`, `test-bootstrap.sh`, C11 above) follows; the dated entries
  above keep the numbers of their day. A state file written before this
  change names the old numbers: mark the ask steps again.
- **verify.sh** gains a `content` group (run when named, or by default once
  a record exists): the record is readable, and each installed item is on
  its repo's default branch (a file it adds, or the line it adds to
  `base.md` or the runner, read through the contents API).
- **The `/adopt` skill** asks the questions with AskUserQuestion. Its limits,
  read 2026-10-29 at <https://code.claude.com/docs/en/agent-sdk/user-input>
  (and <https://code.claude.com/docs/en/tools-reference>): 1 to 4 questions
  per call, 2 to 4 options each (a `label` and a `description`), a `header`
  of at most 12 characters, `multiSelect`, no preselection, an "Other"
  answer always available, not available in subagents. The owner's layout
  fits: the largest list has four items, and the one-item list (opinionated
  git hooks) gets a second option, "No git hook".
- **Catalog texts.** The owner gave the rules-dir short and details and the
  finding-unknowns details word for word. The rules-dir text is stored
  split: `details` up to "...the loop can measure." and `clashes` from
  "Clashes if your repos...", printed one after the other, so it reads as
  given. finding-unknowns' `short` is the first sentence of the given text;
  its `clashes` and every other item's texts are new, in the same style.

### Retirement never removes a core item

`evals/retirement-exempt.yml` in `skills-evals`, written from the catalog
(`patches/skills-evals/retirement_exempt.py`), names the core skills and
guidance sections. `compute_gates.py`'s `finalize()` turns a core item's
`retire` verdict into `retire-exempt` (keeping `raw_verdict`) before it
picks the one retirement per evaluation, so a core item never takes the
slot of an item that may retire; `retire_skill.py`'s `plan()` and
`guidance_plan()` open nothing for a core item, as a second guard. A
guidance section's shorten-or-merge proposal, an issue, is unchanged.
`test/issues/test_issue_retirement_exempt.py` (overlay, 9 tests) shows a
core skill and a core section with a `retire` verdict open nothing while a
non-core one still files its issue.

### Tests

- `skills-evals`: the core items' tests are no longer removed (66 lines out
  of `removed_tests.txt`, among them `TestVendorReleaseImpactPublishTimesCheck`
  and the core sections' `test_issue_124` methods; 607 entries remain), and
  their fixtures and module excludes are gone from the manifest.
  `empty_config.py` keeps the 12 core rows of `scheduled.yml`.
  `skills-doctor`'s `bucketed-account-store` fixture stores two account
  copies with CRLF line endings on purpose (its `fixture.yaml`), so
  `starter/.gitattributes` marks that folder `-text` and git keeps the bytes.
- `skills-evals`' `TestIssue84Round5::test_no_objective_check_anywhere_globs_into_the_git_directory`
  scanned every nested fixture in the kit (an X9 retarget, so it had
  something to scan). Installing `debug-github-workflows` made it fail: that
  item's `wrong-branch` fixture reads `.git/trace.log` on purpose, and the
  source's test never sees it because it scans only `evals/*/fixture.yaml`.
  The retarget keeps its recursive scan (the core starter has too few
  top-level fixtures for the test's `checked > 20`) and passes over that one
  fixture by path, with a comment saying why.
- `agentskills`: `test_generate_skills_lock.py` is no longer patched (its
  `skills-doctor` citation exists again).
- `_agent-guidance`: `secret-file` returns with its cases. The rules-dir
  cases and assertions move to its library item. The pre-push test, whose
  check (`push-to-default`) is not shipped, becomes
  `test_refused_pre_push_is_logged_as_pre_push`: a feature-branch push whose
  commit `secret-file` refuses, which still shows the `pre-push` event in the
  run log. `run-tests.sh` keeps only the two `persistent-delete` hunks. The
  on-hold test is the source's again.
- `bootstrap/tests/test-bootstrap.sh` tests the installer (refusals, the dry
  run, a real run, idempotence, the joint module, the record, `verify.sh`'s
  `content` group before and after a merge, `status.sh`'s step 1) and
  `check-catalog.py`, including one run that must fail.

## Re-pin (2026-10-30)

Every manifest's `source_sha` moved to its source's current `main`, and the
export was rerun.

| Repo | Old | New |
|---|---|---|
| `_agent-guidance` | `9404fe7d648eb916a65128818fb58c4ca5f998aa` | `0082194ce1dcb122e802886e48f62eadb6db9b99` |
| `agentskills` (the public registry) | `d2d81b00c51388baf51c3922a540ae27839adcde` | `0e81a5e9989c5f92a2af774f9d714e137a7262f9` |
| `agentskills-private` (the private registry) | `c4bf812e4703e7b9fdd3f5408ed9198cba9df9be` | `c5b1bc9dfaaec3651ad9cb35f8d04192a126319b` |
| `repo-settings` | `db44cee233bfd6c23aa34b1e2822df97c32df5bb` | `075636253c63a91e84d32fd331ca80e0174737ac` |
| `skills-evals` | `99c667f93c67a3ddd0630bf7aadbcb43e506d43c` | `d965ccf6aeb0c3f5e2d744063405923525620b94` |
| `wsl-automation` | `1c6893002aea500d43dcd25534a5fd7059c87b25` | `305090ad7e62dc773462508909d947fbaa13ca56` |
| platform `imports:` (C4) | `06c89431ff513057e97bd5e5711522be586f6a12` | `fe15bb1cad82e3ee6934063b6ce6ae130096c433` |

The C4 imports follow the platform release that `_agent-guidance`'s own
`scheduled-run-health.yml` caller pins at its new `main` (`v0.1.164`, a
lightweight tag on `fe15bb1`). The three imported files are byte-identical at
both commits. The `_agent-guidance` source at its new `main` contains the kit
itself; the manifest's `docs/reference/adopt-the-whole-system/` exclude keeps
it out of the export. Each overlay `NOTICE` names the new commit.

Edits and patches changed or dropped:

- `_agent-guidance`, the `agents-md/base.md` edit that applied the
  "Automation vs branch protection" bullet as of 4cab855: **dropped**. The
  source now has that text.
- `_agent-guidance`, `patches/_agent-guidance/blank_content.py`
  `MERGE_CLAUSE`: the source dropped the date from "(2026-08-15: `cannot
  resolve ref`)"; old and new follow it, and the cut clause is the same.
- `_agent-guidance`, the reusable's `actions/setup-node` edit and its
  `actions.lock` entry: `v7.0.0` becomes `v7.1.0`. The source moved every
  workflow to `v7.1.0`, `v7.0.0` is no longer locked, and `v7.1.0` is the
  commit the imported reusable pins.
- `agentskills`, the `scheduled-run-health.yml` caller edit: `old` follows
  the source's bump of the platform ref to `v0.1.167`. The edit still points
  the caller at `_agent-guidance`'s copy.
- `skills-evals`, the `dashboard/page/index.html` placeholder-key edit: the
  source renamed the `usage_sources` key field from `file` to `key`; `old`
  and `new` follow it, and the edit still adds the `threads` and `loop_gaps`
  keys.
- New (C11), `patches/_agent-guidance/kit_repos.py`: the agent-checks
  dated-phrasing allowlist, new in the source, matches its entries by repo.
  The one entry for a repo outside the kit (the source owner's usage
  dashboard) is removed from the template and from `_agent-guidance`'s
  `.githooks` copy, and the patch fails if any other entry names a repo
  outside `kit_repos`. The other five repos copy the template
  (`copy_from_kit`), as the sync delivers it.
- New, `patches/_agent-guidance/kit_ci.py`: the source's CI now runs the
  adoption kit's own tests (three steps in `ci.yml`'s `checks` job, the
  `actions/setup-python` entry they add to `actions.lock`, the root
  `.gitignore` block that keeps every kit file tracked, and
  `test_ci_adoption_kit_step` in `test/run-tests.sh`). The exported repo has
  no kit (the manifest excludes it), so the patch cuts each whole.
- `patches/_agent-guidance/machinery_tests.py`: the source's new
  dated-phrasing run-log assertion in `test/run-tests.sh` lists `rules-dir`
  among the checks that ran. The kit's runner has no `rules-dir` (Content
  tiers), so the assertion drops it, and the `rules-dir` library item puts it
  back on install, as it does for the other run-log assertions.

skills-evals' `harness/scorers/objective.py` carries `<!--|--!?>` at the
source (skills-evals#480), so the kit copy has it with no edit.

The dated-phrasing warning pass (`.githooks/dated-phrasing.js`, its allowlist
and its pinned `markdown-it`) arrives with the source's agent-checks runner.
It is machinery that only warns, and is shipped as the source has it. It is
not listed in `bootstrap/content-catalog.json`, so it has no content tier yet.

## Own repo (2026-10-30)

The kit moved out of `_agent-guidance` (`docs/reference/adopt-the-whole-system/`,
as of `_agent-guidance` commit 0a51ed7) into its own public repo, at the
root, so outside feedback and contributions never touch the repo that feeds
guidance to the source owner's fleet. What changed with the move:

- **It runs in its own clone.** The repo carries no `CLAUDE.md`, `AGENTS.md`
  or `.claude/settings.json`, and the source owner's guidance sync excludes
  it, so cloning it and running `claude` there loads only the `/adopt` skill
  and the adopter's own `~/.claude/`. The README's "Start here" and the
  quick start say to clone it outside every other repository instead of
  copying a folder out of a clone. The skill checks the folder above the kit
  (`git -C .. rev-parse --show-toplevel`), and `add-content.sh` refuses a kit
  inside another repository but runs in its own clone.
- **Sources sit beside the clone.** `export.py`'s default `--sources` and
  `run-all-tests.sh`'s export check read the folder holding the clone, not
  four folders up. `fetch_sources.py` lost `--self`: `_agent-guidance` is
  fetched at its pin like every other source. Its pinned commit still holds
  the kit folder, which its manifest excludes; the `kit_ci.py` patch and that
  exclusion stay until the next re-pin past the move.
- **Repo machinery.** `.github/workflows/ci.yml` (`test`: the kit's tests,
  `export.py --check`, the bootstrap tests) and `agent-checks.yml`, with
  `.githooks/` copied from the kit's own `starter/agent-guidance/.githooks/`
  (the exported runner, free of owner names). The leak scan covers them
  like every other file. A new `keep` rule in `manifests/_common.yml`
  protects the kit's own clone URL, the one place the repo names its owner.
- **Tests.** `test_kit_tracked.py` checks the kit as its own clone (the root
  `.gitignore` is the repo's), and the license test only checks that
  `LICENSE` exists. `test-bootstrap.sh` adds the clone and nested-repo cases
  for `add-content.sh`.

## Re-pin (2026-11-03)

Every public manifest's `source_sha` moved to its source's current `main`,
and the export was rerun. `agentskills-private` was not re-exported (see the
end of this section).

| Repo | Old | New |
|---|---|---|
| `_agent-guidance` | `0082194ce1dcb122e802886e48f62eadb6db9b99` | `2e2045a0870db995547d0e79d8a5148f89e94b0b` |
| `agentskills` (the public registry) | `0e81a5e9989c5f92a2af774f9d714e137a7262f9` | `151d20ca550905bfdad78709460b880b5150ae75` |
| `repo-settings` | `075636253c63a91e84d32fd331ca80e0174737ac` | `4308b61cd0a482b38c9c683094f85ed96132958e` |
| `skills-evals` | `d965ccf6aeb0c3f5e2d744063405923525620b94` | `8f6351af9677c042c104f20bc09bd104706ed16e` |
| `wsl-automation` | `305090ad7e62dc773462508909d947fbaa13ca56` | `913a417181edc26fcd84f32e01e2105dcc2bc125` |
| platform `imports:` (C4) | `fe15bb1cad82e3ee6934063b6ce6ae130096c433` | `e0d772c22312cc6585d0b4f70de8bc22d0f18368` |

Each overlay `NOTICE` names the new commit. The `_agent-guidance` source is
now past the kit's move to its own repo: it no longer carries the kit folder,
only a pointer page (`docs/reference/adopt-the-whole-system.md`), which the
manifest excludes instead.

### C4: the source's own reusable, with the script copied in

The source moved the scheduled-run-health reusable into `_agent-guidance`
itself (`scheduled-run-health-reusable.yml`). It checks the audit scripts out
of the platform repo at the release named in `.github/health-audit-platform-ref`,
and three more files keep that copy in step with the platform's
(`health-reusable-parity.yml`, `scripts/check-health-reusable-parity.js` and
its test). Every other repo's caller now calls it at a full `_agent-guidance`
commit (`7254006`).

- **The kit ships the source's reusable**, with edits instead of importing
  the platform's copy. The checkout that fetched the platform release now
  sparse-checks out `scripts/audit-scheduled-runs.js` from this repo's
  default branch (`.self`), and the step that ran it reads it from there.
  The platform-release resolution, the platform currency check and its
  inputs (`currency_scan`, `behind_days`) are cut: the kit has no platform
  repo.
- **One import is left:** `scripts/audit-scheduled-runs.js`, from the
  platform at `e0d772c` (`v0.1.170`, the release the source's pin file
  names). The reusable and `check-platform-currency.js` are no longer
  imported.
- **Excluded:** `.github/health-audit-platform-ref`, the parity workflow,
  script and test. The output stage removes the parity workflow's
  `actions.lock` entry, and the edits to `test/run-tests.sh` remove its call
  and function. The edits that put the caller and the `actions.lock` entry in
  place are dropped: the source has them.
- **Callers:** the `agentskills`, `repo-settings`, `skills-evals` and (new)
  `wsl-automation` manifests share one three-edit block. It replaces the
  source owner's `_agent-guidance` commit with the forty-zero placeholder
  (REGENERATE.md), and it rewords the two comments that name the platform.

### `kit_ci.py` is removed

The source's CI no longer runs the kit's tests, since it no longer has the
kit. This is the re-pin past the move that "Own repo (2026-10-30)" waited
for, so the patch is deleted.

### `_agent-guidance`: content and config

- **New guidance section "PR descriptions open with a TLDR"**
  (`blank_content.py` SECTIONS, id `pr-tldr`), tiered **core,
  provisionally**. The owner should confirm the tier. Its agent-checks check
  (`pr-tldr`) ships as the source has it, and `machinery_tests.py` adds it to
  the core check ids. The core-row check now accepts a `skipped` coverage row
  that gives a reason, as well as a `covered` row with a fixture.
  **Caution:** the PR bodies in `bootstrap/lib/pr.sh` and
  `bootstrap/lib/copy-starter.sh` have no `## TLDR` heading, so an adopter's
  starter pull requests opened after the check's cutoff (2026-11-03) would
  fail `pr-tldr`. They are not changed here.
- **The runner edits** in `blank_content.py` follow the source's new
  `"runner"` line (`"failed":["secret-file"],` is the anchor now).
- **C11, `kit_repos.py`:** cuts the new `cron_coverage.fleet` entry for the
  source owner's security-alerts snapshot repo, with its comment, and the
  sync's new exclusion of the kit's own repo (`exclude: [acsi-kit]` becomes
  `exclude: []`, with its comment). The kit is the adopter's setup tool, not
  a repo of the adopter's fleet.
- **Excluded:** `docs/routines/fleet-health-audit.md`. It is the owner's
  weekly audit of their own fleet: its first run seeds from the owner's hand
  audit, and it reads the task health snapshot that the kit's
  `wsl-automation` does not publish (below). Nothing links to it.
- **Shipped as the source has it:** the session-start usage record
  (`.claude/hooks/guidance-load-record.sh`, ADRs 0035 to 0037). It records
  to the private registry's `persistent/usage-events` branch, or to an S3
  bucket only when its environment variables name one. Also shipped: the
  eval-protection gate (`scripts/eval-protected.js`, ADRs 0033 and 0034), the CI
  scope step (`scripts/ci-scope.sh`) and ADRs 0030 to 0037.

### `agentskills`

- **New skills, not shipped:** `fan-out-triage` (untiered, so not shipped
  until the owner tiers it) and the red-CI skill named for the source owner's site (it diagnoses CI on the
  source owner's own platform site, like X4's platform skills). The new
  `tool-powershell` skill sits under the excluded `coding-local` skills.
- **The anything-anywhere plugin's new SessionStart hook** (ADR 0023)
  installs the fleet guidance from a bundled copy when its fetch is off or
  fails. Two new `copy_from_kit` steps regenerate that copy from the kit's
  `_agent-guidance` (`agents-md/base.md` and `.claude/hooks/fleet-memory.sh`).
  Without them the bundle would carry the source owner's full guidance. The
  README plugin-table edit and `blank_registry.py`'s plugin description
  follow the source's new wording.

### `repo-settings`

`kit_config.py`'s cut of the test row includes the source's new
`acsi-kit` entry (C11). The two counts the cut no longer changes follow the
source: the checked-repo count is 23 (was 22) and the all-repos rule count is
20 (was 19). Both are still replaced by the kit's 8 and 6.

### `skills-evals`

- **The schedule:** the source took some fixtures off the schedule into a
  new `evals/unscheduled.yml`. `empty_config.py` no longer keeps a fixed
  list (`KEEP_SCHEDULED`). It keeps a row of either file when that row's
  fixture folder ships (has a `fixture.yaml`), and it fails if no scheduled
  row is kept. `unscheduled.yml` is written as `fixtures: []` when nothing is
  kept. `library_fixtures.py` carries a library item's `unscheduled.yml`
  rows too (`unscheduled-rows.yml`, appended on install).
- **C6, the budget:** the source raised the weekly cap and the stop
  threshold for the week ending 2026-11-09, and planned 0.25 as its steady
  state. The edits are source-stage now and keep the kit's standing defaults
  (`weekly_cap: 0.30`, `stop_when_account_above: 0.80`). The dropped comments
  recorded the source owner's spending decisions. The kit does not adopt
  the 0.25 steady state, which is the source owner's plan, not yet a
  standing default. The owner may want to revisit that.
- **Retargets and renames follow the source:** `test_issue_70` reads
  `unscheduled.yml`, the scheduled-fixtures REVIEWED list follows the
  source's new list, `test_issue_dev_setup`'s import hunk is dropped (the
  source imports `sys` itself), and `removed_tests.txt` names the renamed
  schedule-count test.
- **New substitutions** rename two test methods and a constant that carried
  the owner's first name, which the leak scan caught.
- **`cold_start_registries.py`:** the site-entry pattern allows the
  source's new `private: false` line, and the comment anchor and eval.yml's
  checkout count ("All five checkouts") follow the source.
- **Smaller:** the browser-testing `ci.yml` edit uses `setup-node@v7.1.0`.
  The routine-eval-fire environment edit includes the job's new `outputs:`
  block. The dashboard placeholder-key edit follows the source's new keys
  and still appends `threads` and `loop_gaps`.

### The eval runner's prompt is the source's stub

The kit carried the eval runner routine's prompt as an input
(`inputs/skills-evals/docs/routine-prompt.md`), because the source kept the
prompt only in claude.ai. The source now commits it: a short stub
(`docs/routine/eval-runner-prompt.md`) that reads the routine's real
instructions (`docs/routine/eval-runner-instructions.md`) from `main` at the
start of each run. The kit's copy, as of 2026-10-29, also lacked the new
improve-cost lane (`claude/eval-cost-*`, `routine-eval-cost-pushed.yml`).
The input is removed. `docs/routines.md`, `docs/quick-start.md`,
`bootstrap/steps.json`, `bootstrap/set-secrets.sh`, REGENERATE.md and the
`routine-eval-fire.yml` header edit now name the stub.
`docs/evals-and-loop.md` gains the cost lane. `check-branch-prefixes.py`
reads the lanes the instructions push to, scans `docs/` recursively, and
expects six lanes.

### `wsl-automation`

The source added a session miner, a weekly memory curation and a daily task
health publish, each with a scheduled task. It also added local-time triggers
(`ConvertTo-WslLocalTimeTrigger`) and a stub `.git` guard in the keeper
(`Test-ClaudeStubGitDir`).

- **Session miner:** the source now ships its own wrapper and test. The
  kit's overlay copies, which generalize them for an adopter, replace them,
  and the task keeps the kit's 07:17 time and 30 minute limit.
  `tasks_installer.py` and `pester_tests.py` now edit the source's miner
  task, parameters and tests instead of adding their own, and `docs.py`
  replaces the source's README section with the kit's.
- **Memory curation ships** as the source has it. Its routine ships in the
  kit's `_agent-guidance`. The only edit replaces the owner's clone drive in
  its fallback clone root (`/mnt/d/repos` becomes `/mnt/c/repos`), as the
  repo's substitution for the owner's Windows clone drive does. Its test joins the manifest's suite
  command.
- **Task health is left out**, with its script and test, as part of X10:
  it reads the left-out restic repository and keeper log, and it feeds the
  source owner's fleet health audit (excluded above). The installer, the
  wrapper, the Pester tests, `ci.yml` and both docs lose it.
- **The stub `.git` guard is left out** (X10): its only caller is the
  keeper. `ci.yml`'s Linux Pester step loses its test, and AGENTS.md loses
  its section.
- **Local-time triggers ship.** They apply to every kept task.
- **The scheduled-run-health caller is new here.** It takes the shared C4
  edit block, and `bootstrap/regenerate.sh run-health-sha` now pins it too
  (`docs/generated-files.md`, `docs/quick-start.md` and `steps.json` say four
  pull requests).

### Not re-exported: `agentskills-private`

Its `copy_from_kit` files are now behind the re-pinned public starters.
These are the fleet guidance payload, the agent-checks runner with
`pr-tldr`, the dated-phrasing allowlist, and the `guidance-load-record.sh`
hook its siblings now carry. Its NOTICE and pin are unchanged until it is
re-exported. Every overlay `NOTICE` also still cites the export as
`docs/reference/adopt-the-whole-system/export/export.py in _agent-guidance`,
a path from before the move.

The same day, skills-evals moved again to 341f4bd (skills-evals#720: only `skill-coverage.yml` writes `coverage/latest.json` and `badges/coverage.json`; `propagation.yml`'s census writes `fixture-census/`, guarded by `test_issue_660_single_writer.py`). The manifest needed no other change.

### Round 2 (2026-11-03)

The daily re-sync failed the same day
([run 41722628098](https://github.com/Adam-S-Daniel/acsi-kit/actions/runs/41722628098)):
the `agentskills` README plugin-table edit no longer matched its source.
`export/resync.py` moved the public pins again; `repo-settings`,
`wsl-automation` and the platform `imports:` were unchanged, and
`agentskills-private` stays at `c5b1bc9` (not re-exported, as above).

| Repo | Old | New |
|---|---|---|
| `_agent-guidance` | `2e2045a0870db995547d0e79d8a5148f89e94b0b` | `7c5a3a9c6bee4c65ea873daa8aa4c4e76246b9e7` |
| `agentskills` (the public registry) | `151d20ca550905bfdad78709460b880b5150ae75` | `13075c83be711d134d7e39e3d00584dea736b933` |
| `skills-evals` | `341f4bd5717e171a21cfe362d510536dc6d37709` | `73d9c4c5ad5d81c1e612756af8fc0c489e208ccc` |

- **`agentskills`, the write-marker hook ships.** The anything-anywhere
  plugin gained a `PreToolUse` hook
  (`hooks/github-write-marker/github-write-marker.sh`) that blocks a GitHub
  write without the agent marker. It is a verbatim copy of
  `_agent-guidance`'s `.claude/hooks/github-write-marker.sh`, which the kit
  already ships, and it enforces the core section "Agent-made GitHub
  contributions carry a marker", so it is machinery, not new content: a new
  `copy_from_kit` step regenerates it from the kit's `_agent-guidance` (the
  two are byte-identical in the sources). The README plugin-table edit
  (`X9`) and `blank_registry.py`'s anything-anywhere description follow the
  source's new wording, which names the hook.
- **`agentskills`, the skill freshness lint ships, trimmed (C11).** New in the
  source: `scripts/check_skill_freshness.py`, its test, its config
  `scripts/skills_freshness.yml` and the scheduled `skill-freshness.yml`
  workflow, which files one issue when the lint fails. It is generic
  machinery and ships. New patch `kit_freshness.py` cuts the config's two
  platform and site registries (the kit's `skills_registries.yml` no longer
  declares them), every waiver (each is for a skill of one of those
  registries; the shipped test requires a waiver to name a declared
  registry) and the source owner's personal tool repo from `repos:`, then
  checks that every repo left is in `kit_repos`. Two output edits replace the
  workflow's clone of the platform repo and a site with a comment, as
  `ci.yml`'s census edit does, and drop the platform from its header.
- **`agentskills`, not shipped:** the `launch-top-level-claude-session` edit
  sits under the excluded `coding-local` skills.
- **`skills-evals`, `retirement_exempt.py`:** the source's `guidance_plan()`
  now lowers an `auto` removal to a proposal when the verdict allows only one
  (`proposal_only`), right after `kind = "retire"`. The patch's anchor
  follows that line; the core-item guard still comes first. The rest of the
  source's gate rewrite (the betting bound, parked cells, the new gate
  tests, the removed stratified-pooling simulator) is machinery and ships
  as the source has it.
- **`_agent-guidance`:** `sync.sh`, `bump-consumer-locks.sh`, the fleet-worker
  routine and `test/run-tests.sh` changed with no manifest change.
  `package-lock.json` is unchanged, so the Node install is the same.

### Round 3 (2026-11-03)

The re-sync's failure issue (#14) caught skills-evals' dashboard gaining a `ci_red_runs` placeholder key, which broke the cold-start edit on `dashboard/page/index.html`. The edit's old and new text now carry that key; its intent (hide the two cold-start placeholder rows like the others) is unchanged. _agent-guidance → ba30b6f and skills-evals → c6b38e1 needed nothing else.

### Round 4 (2026-11-04)

The daily re-sync failed in "Regenerate starter/"
([run 41847534882](https://github.com/Adam-S-Daniel/acsi-kit/actions/runs/41847534882),
issue [#18](https://github.com/Adam-S-Daniel/acsi-kit/issues/18)):
`_agent-guidance` commit 2133d52 added an `AGENTS.md` size check to
`templates/agent-checks/agent-checks`, and `blank_content.py`'s
`check_paths` anchor no longer matched. `export/resync.py` moved every
public pin to its source's `main`; the platform `imports:` are unchanged,
and `agentskills-private` stays at `c5b1bc9` (not re-exported, as above).

| Repo | Old | New |
|---|---|---|
| `_agent-guidance` | `ba30b6f61437e84bbe8696d11d2a5818d4b12bba` | `a406262b2a726ccb84e892e513b2b51c28d6a002` |
| `agentskills` (the public registry) | `13075c83be711d134d7e39e3d00584dea736b933` | `126e8e0f7cd48be1ff280dd6eaa0f64d9b28408d` |
| `repo-settings` | `4308b61cd0a482b38c9c683094f85ed96132958e` | `9db16b62932a351fb4d6a903ffe132f9cd594ba1` |
| `skills-evals` | `50daafcaf5535612491dd758b3f0c05012f31e4b` | `f3196c3fcfafb2f801e860bf1c700fe2bacc8cc3` |
| `wsl-automation` | `913a417181edc26fcd84f32e01e2105dcc2bc125` | `1ea339739dd60ac86e7a5f37e912a31d525c0609` |

Neither Node lockfile moved (`_agent-guidance`'s root, `skills-evals`'
`explorer/`), so the installs are the same.

- **`_agent-guidance`, the runner edits are anchored on code.** The
  rules-dir arm is removed by its own text (`RULES_DIR_ARM`, the same text
  the library item puts back), the kit's "a check of your own" note is
  added on its own lines just above `check_paths() {`, after the source's
  comment whatever it says, and the commented example check goes just
  before the per-path `check_lessons` call. None of the three anchors
  includes the source's comment or the checks beside the arm, so a new
  fleet check no longer breaks them. The new `agents-md-size` check ships
  as the source has it: it enforces the floor's "keep this file under
  32 KiB" rule, which the kit's `AGENTS.md` carries, so it is machinery
  like `pr-tldr`.
- **`_agent-guidance`, the new section "Turn lessons into checks, skills
  and guidance"** (`turn-lessons-into-checks`) ships as core, as the owner
  asked. The kit refuses a core section whose coverage row is neither
  covered by a fixture nor skipped with a reason; the row turned `covered`
  in `_agent-guidance` [#452](https://github.com/Adam-S-Daniel/_agent-guidance/pull/452),
  which is why the pin is `a406262` (past #452's merge, `2e53728`) rather
  than the `37c073e` this round first took. Its fixture,
  `evals/guidance/turn-lessons-into-checks/`, ships with it, and
  `bootstrap/content-catalog.json` lists it as a core guidance item, which
  also puts it in `retirement-exempt.yml`. The same pin brings
  `_agent-guidance` #453, which makes the runner's `problem()` print an
  `::error` annotation in CI; it ships as the source has it, and no kit
  edit is anchored on either changed line.
- **`_agent-guidance`, the prompt-audit sweep is fired by a workflow.**
  The new `prompt-audit-fire.yml` fires the sweep for each trigger issue
  the changelog watcher files, with the bearer in an Actions secret instead
  of the watcher's environment. It ships (the sweep and the watcher are
  kit routines). `docs/routines.md`, steps 28 and 29 and
  `bootstrap/README.md`'s by-hand list now put `PROMPT_AUDIT_SWEEP_FIRE_URL`
  (variable) and `PROMPT_AUDIT_SWEEP_FIRE_BEARER` (secret) on
  `_agent-guidance`, and the watcher's environment holds no variables.
- **`skills-evals`, no `SITE_REPO` fallback.** This round first kept
  `|| 'none'` in the site workflows; kit
  [#19](https://github.com/Adam-S-Daniel/acsi-kit/pull/19), merged first,
  follows the owner's no-fallback rule instead (`SITE_REPO` is set in
  `fleet.env`, `none` by default), so the merge takes #19's side and the
  workflows and their tests ship as the source has them.
- **`skills-evals`, smaller:** `removed_tests.txt` names the renamed
  schedule-count test (`..._twenty_three_guidance_fixtures`), and the
  REVIEWED list retarget carries the new turn-lessons fixture, as the
  source's list does. The new `evals/add-from-address/` (a trigger set for
  the source owner's personal mail skill) is excluded, like the PDF
  skills' folders. The new `scripts/agent_made.py` (counts the
  `Captures:` commit trailers) and its test ship as machinery.
- **`agentskills`, `repo-settings`, `wsl-automation`:** only the delivered
  hooks and runner changed; no manifest change.

## Evals fragment (2026-11-03)

Issue [#12](https://github.com/Adam-S-Daniel/acsi-kit/issues/12): the
starter `repo-settings/fleet.yml` no longer declares `skills-evals` (C13).

- **The patch.** `patches/repo-settings/evals_fragment.py` runs after
  `kit_config.py`, which edits that element's comments and actor id. It
  composes `fleet.yml` with PyYAML, finds the one `repos:` element whose
  `name` is `<owner>/skills-evals`, and takes its lines from its `- name:`
  line to the end of its last value (the deepest scalar's or flow list's end
  mark). Those lines go, byte for byte, under `repos:` in
  `repo-settings/fleet.evals.yml`, after a header that says what the file is
  and how it is merged. It then parses both files again: `fleet.yml` must
  hold its other elements and keys unchanged and the fragment exactly that
  element. No element, or two, fails the export; so does an element that
  does not start its line with `- `. `export/tests/test_evals_fragment.py`
  runs it on invented fleets, the missing and doubled element among them.
- **What stays in `fleet.yml`.** The comment block above the element (the
  required-check preconditions of several repos) stays where it was. Two
  later comments still point at it as "the cms-platform#437 comment above
  example-adopter/skills-evals"; it is still above where that element was.
- **Tests.** In `tests/test_repo_settings.py`, `setUpModule` also patches
  `rs.load_config`: loading the shipped `fleet.yml` appends the fragment's
  elements while the fragment exists, and refuses a repo declared in both.
  Every shipped test about `skills-evals` (its approval switch, label,
  roster ruleset, required checks, the counts) therefore runs unchanged,
  before and after the merge. `test_the_real_fleet_names_both_app_ids_by_variable`
  reads both files' text. New `EvalsFragmentTests`: `fleet.yml` alone
  declares no `skills-evals` and resolves with only `GUIDANCE_SYNC_APP_ID`
  set (what the `plan` job has on a base-only setup), the fragment holds only
  `skills-evals`, the merged fleet does not resolve without
  `ROSTER_WRITER_APP_ID` (the negative control), and a repo in both files is
  refused. The fragment-only tests skip once the fragment is merged.
- **The bootstrap.** `regenerate.sh evals-fleet` (evals track, step 40;
  `lib/common.sh`'s `regen_track` puts it there although it edits the base
  repo `repo-settings`) runs `lib/fleet_fragment.py merge` on a clone: it
  appends each fragment element `fleet.yml` does not declare to the end of
  its `repos:` list, re-indented to that list, checks the result parses to
  the old list plus those elements, deletes the fragment and proposes both
  files on `regenerate/evals-fleet`. `--check` (`verify.sh
  --only regen:evals-fleet`) passes once `fleet.yml` declares
  `<owner>/skills-evals` once and no fragment is left. `apply-settings.sh`
  no longer leaves a declared but absent `skills-evals` out: `fleet.yml`
  declares it only after step 40, so an absent one is reported like any
  missing repo, with the `create-repos.sh` hint. The filtered copy stays for
  `--track base` and `--track evals` once `fleet.yml` declares it.

## Unified explorer (2026-11-04)

`skills-evals` now builds both of its pages, the public Evals Explorer
(`tool/index.html`) and the private dashboard (`dashboard/page/index.html`),
with esbuild from one source tree, `explorer/` (`src/`, `build.js`,
`package.json`, `package-lock.json`, `template/`, `test/`, `schema.json`).
The manifest moves `skills-evals` from `c6b38e18c441888d8458979f75d020bce2253655`
to `22f9adafc05a6d3b18e0660a5d17d7b40e3fd628`, the head of the source's then open
pull request skills-evals#754 (the private build of the same app). That
commit contains the source's `main` at the time. Re-run the export once that
pull request merges, and pin the merge commit. The other manifests keep their
pins.

The tree is exported whole, so everything new since the old pin comes along
too: `explorer/`, `scripts/eval_facts.py`, `scripts/explorer_public.py`,
`scripts/site_freshness.py`, `evals/hook-policy.yml`,
`evals/public-export.yml`, `.github/workflows/site-freshness.yml`,
`docs/routines/site-freshness-fixer.md` and their tests. No file the kit
exported before went away in the source.

### The pages are rebuilt, not substituted

The two pages are build output now. A new `regenerate` step runs
`node build.js` in the staged `explorer/` after substitution, so each page is
a fresh build of the substituted source, and the exported tree's own
`npm run check` (the source's CI drift step) passes. The owner name reaches
the public page in one place, `DATA_REPO` in `explorer/src/config.js`,
which the ordinary C2 rule rewrites. No rule or edit names `tool/index.html`.
Before this, the substitution ran over the committed page like any other
file. `bootstrap/lib/substitute.py` keeps the pages in step too: it rewrites
the owner in the source and in the built pages the same way. Checked with an
invented login: `node build.js --check` still passes.

The step takes esbuild from the source checkout's `explorer/node_modules`.
`ci.yml` and `resync.yml` install it from the source's own lockfile at the
pinned commit, as they already did for `_agent-guidance`. By hand, run
`npm ci` in the source's `explorer/` first. Without it the step fails and
names the folder.

### Moved edits

- **Cold start:** the placeholder-key edit that hid the `threads` and
  `loop_gaps` placeholder rows targeted `dashboard/page/index.html`. It now
  edits `PLACEHOLDER_KEY` in `explorer/src/private/datasets.js`, and the
  rebuild carries it into the page. `test_builds_from_fully_empty_inputs`
  reads the source file, because esbuild rewrites the quotes in the bundle.
- **X9:** the `scripts/dev_setup.sh` edits keep the source's new
  `explorer` npm folder and drop only `evals/browser-testing/seed`.
- **Content tiers:** the guidance half of `retirement_exempt.py` follows the
  source's rename of `proposal_only` to `guidance_proposal_only`.

### What the new source needed

- **Cold start:** `loop-pr-refresh.yml` gained a `withdraw` job that
  computes the verdicts as `skill-coverage.yml` does, and a test compares the
  two steps. `cold_start_registries.py` drops its two example-site checkouts
  and `--registry` flags too.
- **Citation-shaped test data** (`protect_except`):
  `test_issue_fixture_pr_gate.py` (a pull request body's `owner/repo#N`),
  `test_issue_explorer_lessons.py`, `test_issue_dashboard_build.py` and
  `test_issue_public_data_contract.py` (expected URLs and keys that the code
  builds from the substituted owner). Both sides are substituted together.
- **Substitution side effects:** the explorer test's and the dashboard
  test's check that the page names no person look for the kit's invented
  person, "Example Adopter" (which `substitute.py` turns into the adopter's
  name), not "the owner", which the page says on purpose. A lesson record's
  subject follows the invented site name, which has no dot.
- **Retargets** (machinery tests on library fixtures): the in-situ refusal
  test reads `test/fixtures/evals/writing-adrs/bootstrap`, and the trigger-set
  gate's "the repository's own set passes" check reads the core skill
  `skills-doctor`'s committed set.
- **The empty-inputs build** writes a minimal explorer document first:
  `build.py` now refuses to build without `explorer/latest.json`, and a test
  in the source locks that.

### Adopter defaults

- **`evals/public-export.yml`** ships `include_spend: false`; the source
  owner publishes spend, and an adopter chooses to. The test that read the
  committed value as true reads it as false and still checks both values.
- **`SITE_REPO`:** `site-sync.yml` and `site-freshness.yml` fell back to the
  source owner's site when the variable was unset, and a site sync with no
  App on that site fails red. In the kit the fallback is `none`, the source's
  own clean skip: every step after the first is skipped. The two tests that
  pin the fallback follow. `site-freshness.yml` stays: with `none` it does
  nothing but skip.
- **Docs:** `docs/routines.md` ("Dashboard refresh"), step 32 and
  `/adopt-evals` describe the two claude.ai artifacts: the private build as
  the Dashboard artifact, with its datasets including `explorer`, and the
  public build as an artifact with the data beside it. Both start private.
  An artifact's content security policy allows only `'self'`, so the data
  travels with the artifact.

### Second pin (2026-11-04)

skills-evals#754, #755 and #757 merged, and the manifest moves on to the
source's `main`, `50daafcaf5535612491dd758b3f0c05012f31e4b`. Its #755 adds a
third build, `explorer/dist/artifact/index.html` (entry
`src/entries/artifact.js`; `build.js` swaps `adapters/web.js` for
`adapters/artifact.js`, which reads a `latest.json` beside the page). The
same `regenerate` step builds it, and the exported tree's `npm run check`
covers all three pages. The docs, step 32 and `/adopt-evals` now publish
that page as the public artifact, with the results branch's
`explorer/latest.json` beside it as a file named `latest.json`. Both start
private; a public link is the adopter's, from the artifact's Share menu.
Refreshing the page means republishing `latest.json`. No edit, patch or
retarget needed changing for this pin. The source's #757 adds a seventh push
lane, `claude/spend-*` (`spend-pushed.yml`), which the private dashboard's
refresh pushes rather than the eval runner routine, so
`bootstrap/tests/check-branch-prefixes.py` expects it without requiring the
routine's instructions to name it, and `docs/evals-and-loop.md` lists it.

Reverse: pin the old commit and drop the edits and the `regenerate` step
named above.

### Third pin: site variables have no fallback (2026-11-04)

The manifest moves on to the source's `main`,
`cdedb7e1e1523647a11cac30f560e17a6b733e0a`. Its #771 removes every
`vars.X || '<literal>'` fallback from `site-sync.yml`, `site-preview.yml` and
`site-freshness.yml`, and the `DEFAULT_*` constants from
`scripts/site_freshness.py`: `SITE_REPO`, `SITE_PAGE_URL`, `SITE_ASSET_URL`
and `SITE_FRESHNESS_ROUTINE_ID` are required repository variables, `none`
skips, and unset fails naming the variable. That is the owner's rule for
values that name an owner's resources (`_agent-guidance`
`docs/reference/settings-schema-design.md`, rule 4): no in-code fallback,
set in one place, fail descriptively, and an opt-out set explicitly.

- **The `SITE_REPO` edits are gone.** The seven edits above that turned the
  fallback into `none` (two workflows, their comments, three tests) no longer
  had a target, and the kit adds no fallback of its own, `none` included.
- **The one place is `fleet.env`.** `SITE_REPO` is a `fleet.env` key
  (`none` or `owner/name`, validated as `site-sync.yml` validates it), and
  `create-environments.sh` makes it a `skills-evals` repository variable
  (`REPO_VARIABLES`, verify group `variables`). `fleet.env.example` ships
  `SITE_REPO=none`, so a default setup says "no website" explicitly rather
  than by omission; an empty key is skipped with a message naming it, and
  `verify.sh` fails on it. The other three, and the fixer routine's bearer,
  are needed only with a site and stay on the README's by-hand list.

Reverse: pin `50daafc`, restore the seven edits, and drop the `SITE_REPO`
key, its `REPO_VARIABLES` row and the doc changes.

### Fourth pin, and the session miner's repository settings (2026-11-04)

The manifest moves on to the source's `main`,
`af2163e9302b2f0e7954c52cddef2c3352f54432` (the site freshness check's
iframe fix and a glossary entry). No edit, patch or retarget needed changing.

The kit's own session miner wrapper
(`overlay/wsl-automation/scripts/run-session-miner.sh`) fell back to
`~/repos/acsi-agentskills-private` for `LESSONS_CLONE` and to the adopter's
`skills-evals` URL for `SKILLS_EVALS_URL`. Both name the adopter's own
repositories, so under settings-schema-design rule 4 neither has a default
now: each comes from the environment or `session-miner.env`, and unset the
wrapper exits 2 naming the key and where to set it. A new
`config/session-miner.env.example` carries both keys, and the README's
"Session miner task" and `docs/machine.md` say to copy it.
`PRIVACY_DENYLIST_FILE` keeps its `~/.config` default: it names a path on
the machine, not a repository. `tests/run-session-miner.test.sh` covers both
missing keys.

Reverse: pin `cdedb7e1`, restore the two fallbacks, and drop the example and
its tests.

## Re-pin (2026-11-04): wsl-automation

Only `wsl-automation` moved; every other manifest keeps its Round 4 pin.
This section **supersedes Round 4's `wsl-automation` row** (above, which
moved it to `1ea3397`): the two were made in parallel, and the merge takes
`29344b2`, which contains `1ea3397`.

| Repo | Old | New |
|---|---|---|
| `wsl-automation` | `1ea339739dd60ac86e7a5f37e912a31d525c0609` (Round 4; `913a417` before it) | `29344b2e7d23ab3d82917a494b457d0ace844602` |

The overlay `NOTICE` names the new commit.

### Task settings have no fallback (wsl-automation#92)

The source's Bash task entries no longer fall back to the source owner's
repositories. `publish-usage-census.sh` (`SKILLS_EVALS_URL`),
`publish-waiting-feed.sh` (`WAITING_FEED_URL`), `run-memory-curation.sh`
(`AGENT_GUIDANCE_URL`) and `sync-codex-cloud-environments.sh`
(`CODEX_CLOUD_GUIDANCE_REPOSITORY`) source the new `scripts/task-settings.sh`,
which takes each key from the environment, then from
`~/.config/wsl-automation/settings.env` (read as data), and exits 2 naming
the key when it is missing. This is settings-schema-design rule 4, the rule
the third and fourth skills-evals pins above applied to the site variables
and the kit's own session miner. All of it ships as the source has it:
`task-settings.sh`, its test, `config/settings.env.example`, the `ci.yml`
changes (`config/*` as a salient path, the resolver's test step, ShellCheck)
and the README section.

- **`config/settings.env.example`**, three edits: the task health key goes
  (X10: its task is left out); the census comment no longer says the session
  miner reads the file; and its `example-owner` placeholders become the kit's
  `example-adopter`, as in `config/session-miner.env.example`, so
  `copy-starter.sh` fills in the adopter's login.
- **`docs.py`**: the README settings table loses the task health row and its
  census row no longer names the session miner, a bullet says the miner has
  its own file, and the kit's Install steps gain one for `settings.env`
  (the session miner becomes step 6). The leftover check also refuses
  `TASK_HEALTH` in README.md or AGENTS.md.
- **The waiting feed header edit** said "(default ... waiting-feed)"; with no
  default left it says the repository is `WAITING_FEED_URL`.
- **The kit's `tests/unix-schedule.test.sh`** (overlay) copies
  `task-settings.sh` beside the census entry in its "real entries" case; the
  census sources it now, and the case failed without it. The value comes from
  the environment there, so the case is otherwise unchanged.
- **The suite command** runs `tests/task-settings.test.sh`, as the source's
  `ci.yml` does.

**Two config files.** An adopter now keeps two settings files on the
machine: `settings.env` for the source's Bash tasks and `session-miner.env`
for the kit's own session miner wrapper (overlay; Fourth pin above), which
keeps its own reader and does not read `settings.env`. `SKILLS_EVALS_URL`
belongs in both. Merging them (the overlay sourcing `task-settings.sh` and
dropping `session-miner.env`) is a possible follow-up, not done here: the
overlay accepts keys `settings.env`'s example does not carry
(`LESSONS_CLONE`, `PRIVACY_DENYLIST_FILE`, `FILE_ISSUES` and more), and its
tests pin its own file. The bootstrap writes neither file (`install-machine.sh`
writes nothing of its own), so the docs say to copy both:
REGENERATE.md's wsl-automation section (the waiting feed's repository has no
default now), `docs/machine.md`, step 22 in `steps.json` (and the quick start
table rendered from it) and `/adopt`'s "Steps with a catch".

### Task health's nonzero count (wsl-automation#93)

`publish-task-health.sh` stops counting `0x41301` (running) and `0x41303`
(has not run yet). The script and its test stay excluded (X10). Its README
section is dropped whole by `docs.py`, so the reworded sentence never reaches
the kit, and the `ci.yml` edits that drop its ShellCheck entry and test step
still match.

### Sync-delivered files

The range from `913a417` has four `chore: deliver ...` commits from the
source owner's guidance sync; Round 4's `1ea3397` already includes three of
them, so only `32e257a` (the agent-checks runner) is new past it. Each
delivered file is treated as it already was at the old pin, the same way the
sibling manifests treat it:

- **`.claude/hooks/fleet-guidance.md` and `.githooks/agent-checks`** are
  `copy_from_kit` steps, rebuilt from the exported `_agent-guidance`, so the
  source's new bytes never reach the kit; this pin leaves them as Round 4
  regenerated them.
- **`.claude/hooks/guidance-load-record.sh`** ships as the source has it
  (substituted), as in every sibling tree ("Re-pin (2026-11-03)",
  `_agent-guidance`). At this pin and Round 4's, every starter that carries
  it has the same bytes.
- **`.claude/hooks/skills-bootstrap.sh`**: the "deliver" commit left it
  byte-identical to the old pin; nothing changed.

Reverse: pin `1ea3397` (Round 4), drop the three `config/settings.env.example` edits,
restore the waiting feed header's "(default ...)" wording, and revert the
`docs.py`, overlay test, suite command and doc changes.

## One machine config file (2026-11-04)

This closes the follow-up "Re-pin (2026-11-04): wsl-automation" named: an
adopter now keeps one settings file on the machine,
`~/.config/wsl-automation/settings.env` (`WSL_AUTOMATION_SETTINGS`), the
file the source's `scripts/task-settings.sh` reads. The kit's session miner
wrapper (`overlay/wsl-automation/scripts/run-session-miner.sh`) reads it
instead of its own `session-miner.env`.

- **The wrapper keeps its own reader**, not `wsl_automation_require_setting`.
  The resolver takes one key per call and only for required keys; the miner
  also takes seven optional keys, and its exit paths log through its own
  `finish`. Its reader is the smaller correct change. It still reads the file
  as data, takes only its allowlisted keys, expands a leading `~/`, and lets
  the environment win. Because the file now holds every task's keys, a key
  outside the allowlist is **ignored**, where it used to exit 2. A line that is
  not `KEY=value`, a comment or blank still exits 2 naming its line number,
  never the path. Its key pattern and CR stripping now match
  `task-settings.sh`. The required `LESSONS_CLONE` and `SKILLS_EVALS_URL` exit
  2 naming the key and pointing at `settings.env` and
  `config/settings.env.example`.
- **Removed:** `SESSION_MINER_CONFIG` and `config/session-miner.env.example`.
  Their keys and comments move into `config/settings.env.example` through a
  manifest edit: `LESSONS_CLONE` (required) after `SKILLS_EVALS_URL`, and the
  optional `PRIVACY_DENYLIST_FILE`, `WIN_HOME` and `FILE_ISSUES` commented out.
  The source's census comment, which names both the census and the session
  miner, ships unedited again. The README's settings table gains a
  `LESSONS_CLONE` row.
- **No back-compat read of `session-miner.env`.** The kit has no adopters on
  that file yet, so nothing reads it.
- **Tests:** `tests/run-session-miner.test.sh` (overlay) points
  `WSL_AUTOMATION_SETTINGS` at its files. It checks that another task's key
  (`WAITING_FEED_URL`) in the file is ignored while the miner's own keys still
  apply, and that a malformed line exits 2 named by number, with no path and
  no miner run. Each new assertion was shown to fail against the old behavior:
  rejecting unknown keys fails "another task's key ... is ignored", and
  skipping malformed lines fails "a malformed line exits 2".
- **Docs:** the README (`docs.py`: Install steps 5 and 6, the settings
  section, "Session miner task" step 4, the Linux and macOS note),
  `docs/machine.md`, REGENERATE.md, step 22 (and the quick start rendered
  from it) and `/adopt` name the one file.

Reverse: restore the overlay's `config/session-miner.env.example`,
`SESSION_MINER_CONFIG` and reject-unknown-keys reader, drop the
`LESSONS_CLONE` edit, and revert the test and doc changes.

## Re-pin round 5 (2026-11-09)

The daily re-sync failed from 2026-11-05 to 2026-11-09 in "Regenerate
starter/" ([run 42645286648](https://github.com/Adam-S-Daniel/acsi-kit/actions/runs/42645286648)).
`export/resync.py` moved every public pin to its source's `main`;
`agentskills-private` stays at `c5b1bc9`.

| Repo | Old | New |
|---|---|---|
| `_agent-guidance` | `a406262b2a726ccb84e892e513b2b51c28d6a002` | `4e3f70c7a88f3a5dfd1d22b961e153f789b62399` |
| `agentskills` (the public registry) | `126e8e0f7cd48be1ff280dd6eaa0f64d9b28408d` | `13029c6c4de08428515aeb47c1c8fa50faef1364` |
| `repo-settings` | `9db16b62932a351fb4d6a903ffe132f9cd594ba1` | `c3574f28da69f607e964929662cd96a08cc24ed5` |
| `skills-evals` | `f3196c3fcfafb2f801e860bf1c700fe2bacc8cc3` | `508181f9da3b28e38c8a912c9a5c0a48503f24fc` |
| `wsl-automation` | `29344b2e7d23ab3d82917a494b457d0ace844602` | `3f973eec89b52198e17dae7628adc7f3b6a7a31f` |

- **`agentskills`, the AGENTS.md test-command edit** follows the source's
  new wording ("the one CI runs, minus its flags", with CI's `-rfEs -n auto`
  explained); the kit's change is the same: no rename-pdfs test named, and
  `shopt -s nullglob` on the command.
- **`skills-evals`, the committed budget is set by key** (C6,
  `standing_budget.py`). The source rewrites `evals/budget.yml`'s weekly cap
  and account stop, and their comments, most weeks, and two exact-text edits
  broke on each rewrite. The patch replaces each key's comment paragraph and
  value (30 points, 80%) wherever it sits, and the committed-budget test now
  checks those two values against its own `LIMITS`, leaving the per-run
  values, which are measurements, to the source's tests.
- **`skills-evals`, a removed test can be named by pattern.** The schedule
  count test's name spells its counts and changes with them, so
  `removed_tests.txt` names it `test_the_schedule_names_*_skill_and_*_guidance_fixtures`;
  `machinery_tests.py` requires a pattern to match exactly one test.
- **`skills-evals`, smaller:** the `REVIEWED` list retarget in
  `test_issue_scheduled_fixtures.py` gains the five "harder fixtures, set A"
  rows; `empty_config.py` drops `evals/scope-auto.yml` rows (fixtures the
  source's eval scope pass paused) whose fixture the kit does not ship, as it
  does for the two schedule files, because the source's tests now read those
  rows as scheduled ones.
- **`wsl-automation`, the Docker WSL integration watchdog ships.** It is a
  new background task (`ensure-docker-wsl-integration.ps1`,
  `Invoke-DockerWslIntegrationWatchdog`) that restarts Docker Desktop when
  its WSL integration with the distro breaks, which is not the backup or the
  keeper (X10), so it is kept like the other tasks. `pester_tests.py`
  follows: the backup trigger test is dropped by its new name's prefix, 49
  argument lines (five new) lose `-BackupDir`/`-ResticRepoDir`, the
  principal test says the watchdog is the one interactive task, and the
  action-coverage test counts seven script actions; `docs.py`'s two README
  edits name the watchdog. Its alert's email channel defaults to a
  `fastmail-actions` workflow repository the kit does not ship; when that
  fails it logs one line and the toast still shows. That default is the
  source's to remove (a setting naming the owner's resources has no
  fallback in code).
- **`_agent-guidance`, two new scheduled workflows ship, set by hand.**
  `fleet-worker-fire.yml` now fires the fleet worker every 3 hours (the
  routine keeps only its API trigger), so `docs/routines.md`, step 27 and
  the quick start say so, and `bootstrap/README.md` lists
  `FLEET_WORKER_FIRE_URL` and `FLEET_WORKER_FIRE_BEARER`. `article-watch.yml`
  (an hourly Anthropic-articles feed watch that fires an article-lift
  routine) ships as the source has it, its tests being in the source's
  suite; the README lists its three values and says to disable it if
  unused, since each run fails naming a missing value. `skills-evals`'
  `site-preview.yml` reads a new `SITE_PREVIEW_URL`, listed the same way.
- **`bootstrap/tests/check-branch-prefixes.py`** reads the eval runner's
  per-mode instructions (`docs/routine/modes/*.md`) as well as
  `eval-runner-instructions.md`: the source split the instructions per
  mode, and each mode's file names its own branch.

Reverse: restore round 4's pins and the edits named above, and remove
`standing_budget.py` and the pattern support in `machinery_tests.py`.

## Re-pin round 6 (2026-11-09)

Two sources moved between round 5's pin and the first re-sync after it:

| Source | Round 5 | Round 6 |
|---|---|---|
| skills-evals | `508181f9da3b` | `48f470e58881` |
| wsl-automation | `3f973eec89b5` | `0d54e508ac91` |

- skills-evals' `AGENTS.md` now says the live operational state is
  `HANDOFF.md`'s "Current state" section and that the old status board issue
  is closed. `owner_links.py`'s edit follows the new text and keeps only its
  first sentence, since the kit has no such issue.
- Two new guidance fixtures (skills-ecosystem `lockless-repo`,
  watch-finished-is-not-ci-passed `grep-q-pipe-race`) ship with their
  `scheduled.yml` rows, because both sections ship.

Reverse: restore round 5's pins and the old `owner_links.py` edit.

## Re-pin round 7 (2026-11-09)

The daily re-sync failed at "Regenerate starter/"
([acsi-kit#34](https://github.com/Adam-S-Daniel/acsi-kit/issues/34)):
`_agent-guidance`'s `repos.yml` now lists `acsi-kit` in
`cron_coverage.fleet`, so the source fleet's health audit watches the kit's
own re-sync (`_agent-guidance#492`). An adopter's fleet holds no copy of the
kit, so `kit_repos.py` cuts that entry with its comment, as it already cuts the
sync's `exclude` entry for the kit (C11).

| Source | Round 6 | Round 7 |
|---|---|---|
| _agent-guidance | `4e3f70c7a88f` | `e81aa0a5abb2` |
| acsi-agentskills | `bf7aa5a022a6` | `24f7a7b63b47` |
| skills-evals | `c77f08cdedec` | `3482456d9f26` |

The skills-evals pin brings `judge_exclude_tiers` and
`stop_when_session_above` (skills-evals#920, #921), and the _agent-guidance pin
brings `FLEET_WORKER_EVERY_HOURS` (_agent-guidance#494), which
`bootstrap/lib/plan_sizing.py` and `create-environments.sh` set from
`CLAUDE_PLAN`.

- skills-evals' `skill-coverage.yml` gained a token exchange for the
  removal review (skills-evals#917) that names the source's own federation
  rule, organization, service account and workspace ids. `federation_vars.py`
  (C12) now gives it the same four repository variables and shape checks as
  `eval.yml`; the step is under `continue-on-error`, so an adopter without
  federation gets no review bearer and no auto removal, as before.

Reverse: restore round 6's pins and drop the `cron_coverage.fleet` cut and
the `skill-coverage.yml` part of `federation_vars.py`.

## Re-pin round 8 (2026-11-12)

The daily re-sync failed at "Regenerate starter/" from 2026-11-10
([acsi-kit#41](https://github.com/Adam-S-Daniel/acsi-kit/issues/41)). Three
source changes needed the kit to follow them:

- `_agent-guidance`'s `repos.yml` moved `verify-actions-lock` from
  `cron_coverage.out_of_scope` into `cron_coverage.fleet` once it had a
  weekly cron. The kit's workflows use the public action, and an adopter's
  fleet holds no copy of its repo, so `kit_repos.py` cuts that entry with its
  comment, as it cuts the kit's own (C11).
- `_agent-guidance`'s `test/run-tests.sh` now matches the dated-phrasing run
  log with `grep -qE` and lets lesson check ids sit between `skill-shell` and
  `dated-phrasing`. `machinery_tests.py` drops `rules-dir` from the new
  pattern, and the rules-dir library item's op puts it back, as before.
- skills-evals' `evals/budget.yml` ships `points_per_usd: 0.0015` (about
  $6.70 per point, measured 2026-11-10) in place of 0.0005. The plan table in
  `docs/before-you-start.md` quotes it, and `bootstrap/lib/plan_sizing.py`
  scales the Pro and Max 5x rates by the same plan multipliers (0.03 and
  0.006). The table's weekly shares were modeled at the old rate and are
  flagged for re-modeling
  ([acsi-kit#43](https://github.com/Adam-S-Daniel/acsi-kit/issues/43)).

| Source | Before (`4e6aaeb`) | Round 8 |
|---|---|---|
| _agent-guidance | `9f42f9e69b1b` | `6026fa78be2c` |
| acsi-agentskills | `e4a64b9f0bb9` | `60d805ca926c` |
| repo-settings | `c3574f28da69` | `2057c0b5ce77` |
| skills-evals | `5e50a24020ab` | `a50f114e26b9` |
| wsl-automation | `0a438429236f` | `460f6c77fe5e` |

`agentskills-private` keeps its pin; its starter and `library/` were
re-exported by hand (MAINTAINING.md, Re-pin). acsi-agentskills is pinned at
`60d805ca926c`, past `84aa6ef`, which removed
`scripts/test_dependabot_auto_merge.py`: at `42a971565b30` (the sync of the
shared Dependabot merge workflow) that test still read the old two-copy
allowlist and failed in the starter. Later
wsl-automation commits (two new scheduled tasks, the WSL memory log and the
Claude settings sync) break `tasks_installer.py`'s keeper check, so
wsl-automation stays at `460f6c77fe5e` here and follows in the next round.

Reverse: restore the previous pins, the two patch edits and the three plan
rates.

## Re-pin round 9 (2026-11-12): wsl-automation

Round 8 held `wsl-automation` at `460f6c77fe5e` because its newer commits
broke `tasks_installer.py`'s keeper check. This round follows them. Upstream
added two scheduled tasks and some supporting changes:

- **The WSL memory log ships.** `log-wsl-memory.ps1`,
  `Write-WslMemorySample`, its tests, its task in
  `Set-WslAutomationScheduledTasks` and `register-tasks.ps1`
  (`-MemoryLogTaskName`, `-MemoryLogIntervalMinutes`, `-MemoryLogDir`) and its
  README section are generic, so they stay. The patched help, task counts,
  the S4U lists and the Pester counts are reworded for the kit's eight tasks
  (seven S4U, plus the Interactive Docker watchdog), with no mention of the
  keeper, the backup, the launchers or task health.
- **The Claude settings sync is left out** (X9, with X10's treatment of the
  files). It runs the `sync-cc-settings-between-wsl-and-windows` skill from the
  owner's registry, which the kit already leaves out, so the task would have
  nothing to run. The manifest excludes `Invoke-ClaudeSettingsSync`, its
  private helper, `sync-claude-settings.ps1` and its tests, and two `edits`
  drop its exports from `WslAutomation.psd1` and `.psm1`. The three patches
  remove its task, its three parameters (`-ClaudeSettingsSyncTaskName`,
  `-ClaudeSettingsSyncIntervalMinutes`, `-ClaudeSettingsSyncLive`), its help,
  summary line, Pester tests and README section, and each now fails if
  `ClaudeSettingsSync` or `sync-claude-settings` reappears.
- **Catch-up settings ship.** The usage census and the session miner now set
  `StartWhenAvailable` with `RestartCount 3` and `RestartInterval 10 min`
  (the source's task health publish, which the kit leaves out, shared them).
  The kit's miner keeps its 30 minute limit on top of them. `docs.py` rewrites
  the source's new AGENTS.md section for the two tasks and says in the
  post-wake window section which tasks catch up.
- **`-EnableCodexTasks` ships for the Codex Cloud sync alone.** The source
  registers both Codex tasks disabled unless the switch is given, and
  `Set-WslScheduledTaskEnabled` is the new private seam. The launcher and the
  keeper's `-NoCodexRemoteControl` are left out with the keeper (X10), so the
  patched function disables or enables the Codex Cloud sync only, and the
  source's Pester Context for it is replaced by a Context written for that one
  task.
- **Two small source changes ship unchanged:** `run-memory-curation.sh` adds
  `~/.local/bin` to `PATH` (with its test), and `publish-task-health.sh`
  changed, which stays excluded.
- **The Docker watchdog task is registered again.** `tasks_installer.py`'s
  block removal for the task health publish ran on to the archive anchor and
  took the Docker watchdog's task block with it (its help and the wrapper's
  call too). Its summary line stayed and read the unassigned
  `$dockerWatchdogArguments`, so under the module's strict mode the installer
  most likely threw at the summary, after registering the other tasks. The
  removal now stops at the watchdog's block, and the help, summary and wrapper
  call keep it.
- **`Private/Get-LastWakeTime.ps1` ships.** X10 left it out with the backups,
  but the watchdog's wake guard calls it, so the shipped watchdog threw
  `CommandNotFoundException` and 34 of its Pester tests failed. One `edits`
  entry rewords its help, which named only the backup.
- Pester 5.7.1 on Windows (pwsh 7.6), run on the generated starter: 307
  tests, 300 passed, 7 skipped (the Linux-only trust cases, as in the source)
  once the wake guard shipped. Before that fix, the 34 watchdog failures above
  were the only ones.

| Source | Before | After |
|---|---|---|
| wsl-automation | `460f6c77fe5e` | `155123c1fbde` |

The Pester suite needs pwsh 7.6, which the cloud container lacks, so the
patched `Tasks.Tests.ps1` counts (seven S4U principals, eight script actions,
the shared settings) were derived by reading the patched installer, not run.

Reverse: restore the previous pin, drop the four exclusions and the three
export edits, exclude `Get-LastWakeTime.ps1` again, and revert the three
patches.

## Re-pin round 10 (2026-11-12)

`export/resync.py` moved all five public pins to their sources' current heads.
The export then failed, and the kit follows the source in each case:

- **`debug-github-workflows` leaves the library.** The owner retired the skill
  in the agentskills registry (PR #147, `3795a5e`), so `library_skills.py` could not
  find `plugins/acsi-coding-anywhere/skills/debug-github-workflows/SKILL.md`.
  skills-evals keeps the skill's fixtures under `evals/debug-github-workflows/`
  (the owner's policy keeps fixtures on removal), but the kit ships no fixture
  for a skill it does not ship (X9), as for `ci-job-performance`. So the item
  goes whole: its `OPTIONAL` row in `library_skills.py` and its `ITEMS` row in
  `library_fixtures.py`; its catalog entry in `bootstrap/content-catalog.json`
  (the recommended tier is now eight items: two skills, four safety sections
  and two habits sections, and `test-bootstrap.sh` expects eight and greps the
  dry run for `would install disarm-inherited-reach`); the manifest comments
  and `docs/skills.md`. The manifest now excludes `evals/debug-github-workflows/`
  and the four `test/issues/test_issue_76*.py` modules that only lock those
  fixtures. The retarget that skipped the `wrong-branch` fixture in the
  `.git/` scan test is gone with its reason (the note in Content tiers
  stays as history). The `REVIEWED` list in `retargets.txt` still names the
  four fixtures, because it is the source text that patch anchors on, and the
  kit replaces the whole list.
- **The source removes unused skills.** `retire_skill.py`'s `plan()` now
  calls `unused_plan()` when no skill has a `retire` verdict, which removes a
  skill that `removal_policy.unused_removal` calls unused, except those in
  `evals/usage-unknown.yml`. The retirement-exempt patch's anchor moved with
  the new `if skill is None:` branch (updated, same guard). The kit's rule is
  that the automatic retirement never removes a core item, so the patch also
  adds the core skills to the exempt set `unused_inputs()` returns, which
  covers `unused_plan()` and `unused_checker()` alike. A test in
  `test_issue_retirement_exempt.py` locks it. The unused removal itself
  ships as the source has it.
- skills-evals' new `test_issue_unused_removal.py` compares the removal's pull
  request URL with a literal `https://github.com/<owner>/<registry>/pull/999`.
  As one literal after `github.com/` it was protected as a citation (P2) and
  kept the source owner's name, so the test failed in the kit. A manifest
  edit splits the literal so the C1 renames reach it.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `6026fa78be2c` | `458b958ad310` |
| acsi-agentskills | `60d805ca926c` | `3795a5e5eef8` |
| repo-settings | `a890dbc58797` | `0ae5a7ed1d3b` |
| skills-evals | `a50f114e26b9` | `b345ff7506c3` |
| wsl-automation | `155123c1fbde` | `aa78623ef6e9` |

Reverse: restore the previous pins, the `debug-github-workflows` rows,
catalog entry, test expectations and docs wording, drop the two manifest
exclusions, put back the `.git/` scan exception, and revert the two
retirement-exempt edits, the new test and the URL edit.

## Re-pin round 11 (2026-11-12)

`export/resync.py` moved all five public pins to their sources' current heads.
The export then failed in two places, and the kit follows the source in both:

- **skills-evals removed the dashboard's Loop tab.** `dashboard/build.py` no
  longer has `loop()`, `loop_gaps` or the `loop_status.json` input (the loop's
  gap list, and the stages, grid and lanes built from it), so the two `build.py`
  cold-start edits that gave those a placeholder row or an optional input had
  nothing to anchor on, and the README row for `loop_status.json` is gone from
  the source. Those three edits are dropped with the feature. What stays: the thread
  placeholder row (`threads()` still returns an empty list for a project with no
  threads), so the `datasets.js` edit now adds only `threads: 'id'` and the
  empty-inputs regression test checks the thread row alone. The source also
  dropped `ci_red_runs`, the cleanup, gate and decisions datasets and the
  decisions column in the cost weeks, and added `refresh` and the
  "since reset" allowance figures; none of that touches a kit edit.
- **The usage census now dispatches the Evals Explorer data workflow.**
  wsl-automation's `publish-usage-census.sh` runs `gh workflow run
  explorer-data.yml` in its clone after a real publish, so the explorer
  rebuilds the same day. The kit ships that workflow (the Evals fragment), so
  the dispatch ships as the source has it. Its README paragraph and the script
  header said a failed dispatch "shows in Task Health", which the kit leaves
  out (X10), so the README patch and a manifest edit on the script say "the
  task's last result shows it" instead. The patch's guard against the words
  "Task Health" is unchanged and now passes.
- **Two test literals follow the renames.** skills-evals' explorer test builds
  live pull request URLs as one `https://github.com/<owner>/<registry>/pull/N`
  literal, which kept the source owner's name (P2) while the document's row was
  renamed, so the "once each" test saw two rows. A manifest edit splits each
  literal, as in round 10. The Summary page's "names no person" check in
  `tool/test/run.js` looked for "the owner", which C10 puts on the page on
  purpose; it now looks for the kit's invented person, as the dashboard build
  test already does.
- The other three sources changed without a break.
  `fleet-memory.sh` gains the hosted-session git hooks and
  `guidance-load-record.sh` grows (both ship unchanged, in every starter that
  carries them).

| Source | Before | After |
|---|---|---|
| _agent-guidance | `458b958ad310` | `5c6b3aebb001` |
| acsi-agentskills | `3795a5e5eef8` | `27994ee9c516` |
| repo-settings | `0ae5a7ed1d3b` | `970e1c54aa94` |
| skills-evals | `b345ff7506c3` | `194edfb4bf0f` |
| wsl-automation | `aa78623ef6e9` | `6987040ddf99` |

Reverse: restore the previous pins, put back the two loop cold-start edits in
`build.py` and the `loop_status.json` README edit, the `loop_gaps` key in the
`datasets.js` edit and the gap lines of the empty-inputs test, and drop the
census README patch step, the script header edit and the three test edits
above.

## Re-pin round 12 (2026-11-13)

`export/resync.py` moved all five public pins to their sources' current heads.
The export failed in one place, and the kit follows the source:

- **_agent-guidance added a `local-identity` check to the agent-checks
  runner.** It refuses a changed file that holds the committing machine's own
  account name in a home path, or its hostname; the names come from the
  machine at run time, so the runner carries none, and it never runs under
  GitHub Actions. The source's `test_core_check_ids` now lists the id, so the
  `machinery_tests.py` anchor on that assertion matched nothing. The anchor and
  its replacement carry the new id, and so does the inverse replacement the
  `rules-dir` library item makes (`library/git-hooks/rules-dir/agent-guidance/ops.json`).
  The check ships in the kit's runner as the source has it, beside
  `secret-file` and `skill-shell`: it names nobody and holds no opinion about
  how a repo is laid out, so it is treated as core, not as a library item.
  Its tests ship unchanged. Every starter's `.githooks/agent-checks` copy
  follows, the private registry's included (a `copy_from_kit` of the exported
  template, written by hand because the fix routine cannot read the private
  source).
- **skills-evals added a second fixture to the `subagent-delegation`
  guidance item** (`routing-four-tasks`) and its weekly row. The library item
  carries both; `library/` was rewritten from the five public sources (the
  private registry puts nothing in it).
- The other sources changed without a break. skills-evals also gains the
  `docs-only-required-check` fixture and explorer and dashboard changes;
  wsl-automation changes `tests/CcstatuslineConfig.Tests.ps1`.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `5c6b3aebb001` | `30ba3821c6e7` |
| acsi-agentskills | `27994ee9c516` | `e2069029fb3f` |
| repo-settings | `970e1c54aa94` | `b1423a5eee85` |
| skills-evals | `194edfb4bf0f` | `685ab6bcb979` |
| wsl-automation | `6987040ddf99` | `72c5a0c3165f` |

Reverse: restore the previous pins and drop `"local-identity"` from the
`test_core_check_ids` anchor, its replacement and the library item's inverse
replacement in `machinery_tests.py`. To ship the kit without the check
instead, move it to a library item as `rules-dir` is (`blank_content.py`).

## The guidance overlap judgment (2026-11-10)

`_agent-guidance#495` added a warn-only "Repo-specific guidance overlap"
section to the nightly drift report and gave the judgment on each entry
(make it a check, a skill or a `base.md` section, or delete the local copy)
to item 8 of the source owner's weekly Fleet health audit. The kit excludes
that audit (Re-pin 2026-11-03), so round 7 shipped the detector with a dead
README link and nothing in an adopter's setup that acted on its entries.

- Five `edits` in `_agent-guidance.yml` move item 8's rules into the
  README's "Repeated guidance across repos", worded for the adopter, and
  point the workflow comment, the script's header and report line, and the
  retirement note there.
- `docs/week-to-week.md` gives the weekly review a row.
- `export/tests/test_no_links_to_excluded.py` fails when an exported
  Markdown file links to a file its manifest excludes, so the next excluded
  target of a live link is caught at re-sync, not by an adopter.

Reverse: drop the five edits, the row and the test.

## The shipped-names ledger (2026-11-10)

adam-agentskills#133 added `scripts/shipped_names.json`, the append-only
record of every name that has shipped, and two checks read it as retired:
`check_one_way_doors.py` fails a pull request that adds a listed skill
basename, and skills-evals' `draft_new_skill.py` refuses a drafted skill with
a listed name. The kit shipped the source's ledger, which names about twenty
skills the adopter's registry never had, the five library skills among them.
Adding a library skill with `add-content.sh` once the repos existed would fail
the required `pytest` check, and the draft lane could not use those names.

- `export/patches/agentskills/shipped_ledger.py` keeps the skills on disk,
  the removals the exported `docs/skill-impact.md` records (the starter's own
  test requires them), the marketplace's plugins and its name.
- `export/tests/test_shipped_ledger.py` fails when the ledger lists a library
  skill, or misses a skill the registry ships.

Reverse: drop the patch, its manifest entry and the test.

## Prompt-audit sweep (2026-11-13, issue 37)

The 2026-11-10 prompt audit filed seven findings. One was confirmed and fixed:
`skills-doctor` named the flat `synced/manifest.json` in its description and
channel table while its own trap section and commands use
`synced/<bucket>/manifest.json`. Three manifest `edits` on `agentskills`
change those lines; the source registry carries the same wording, so fix it
there too and drop the edits when a re-pin brings it.

Not fixed, with the reason:

- Issue and pull request numbers in the `repo-settings` and `agent-skills`
  `AGENTS.md` (findings 1, 3, 4) are P2 citations: history kept on purpose, and
  the export already substitutes owners, not numbers.
- The "from 2026-11-02" date (finding 5) is not verifiable from the repo.
- "the backup the adoption kit leaves out" (finding 6) is true of the kit and
  reads correctly to an adopter (X10).
- The `debug-github-workflows` skill (finding 7) is not in this kit; the
  `jodidaniel.com#264` text is in the starter's `skill-impact.md`, an ADR-style
  record (P2), and the registry skill is not shipped.

Reverse: drop the three edits.

## Local username rule (2026-11-13, issue 47)

`leak_scan` gains two rules for a local username: one in a home-directory path
(a Linux, macOS, WSL-share or Windows-drive home folder followed by the user component) and one in a
Claude-encoded project directory (the encoded form of such a path). Neither spells a name:
each matches the SHAPE and passes only the invented placeholder users the
starters use (`example`, `user`, `runner`, `fixtureuser*`, `fictional-dev`,
and a few one-word fixtures). A bare-substring rule would also hit ordinary
identifiers that contain the name. A new invented user a fixture needs is added
to the list in both patterns; `test_scanner_flags_a_username_in_a_home_path_but_not_a_placeholder`
pins both sides. The private `PRIVACY_DENYLIST` stays the place for the exact
name.

Reverse: drop the two `leak_scan` entries and the test.

## Re-pin round 13 (2026-11-13): follow three source changes

All five public pins move to their heads; `agentskills-private` keeps its pin and its lockfile follows the new public registry. Three source changes needed a follow-up in the `_agent-guidance` patches, and each had held that source back since 2026-11-10:

- `_agent-guidance` rewrote the `acsi-kit` bullet in `repos.yml` (it no longer ends "as for verify-actions-lock") and added a bullet about `verify-actions-lock` before `exclude:`. `patches/_agent-guidance/kit_repos.py` matches the new text and still drops both bullets and the exclusion (the kit is not in an adopter fleet).
- A case in `test/fixtures/agent-checks-cases.jsonl` carries Unicode whitespace inside a JSON string, so `machinery_tests.py` splitting the file with `str.splitlines()` cut a line in two. It now splits on newline only.
- ADR 0043 gave every row of `agents-md/eval-coverage.yml` an `audience`. The rows `blank_content.py` writes for empty section files and gap rows say `contributor`, as the source does for its own section files.

The prompt-file count floor in `test_routine_prompts_name_only_kit_repos` drops from 8 to 7: the sources dropped another routine prompt.

After merging main (which brought the prompt-audit sweep), the pins moved again to the heads of 2026-11-13: all five public sources exported at their new heads with no further patch change, so none is held back. The three `skills-doctor` edits from the sweep still apply: the source has not yet fixed the wording.

Reverse: re-pin the old shas and revert the three patch edits.

## Re-pin round 14 (2026-11-13): follow the eval-rules changes

All five public pins move to their heads; `agentskills-private` keeps its pin. The 2026-11-13 re-sync held `skills-evals` back, and `_agent-guidance` broke too once it moved past its new section:

- `_agent-guidance` added the base.md section "Eval rules" (`_agent-guidance#558`), which points at `skills-evals`' generated `docs/rules.md`. `blank_content.py` lists it with tier `none`: only the evals track ships `skills-evals`, so a base-only adopter would get a pointer to a repo it does not have. The kit's `docs/evals-and-loop.md` links the starter copy of `docs/rules.md` instead (acsi-kit#64).
- `skills-evals` deleted the `debug-github-workflows` fixtures and the four `test_issue_76*` tests that locked them. The manifest drops their five excludes, and `retargets.txt` drops the four fixture paths from `test_issue_scheduled_fixtures.py`'s `REVIEWED` anchor.
- `_agent-guidance` rewrote the stub's first section (ADR 0043). `starter/agent-skills-private/AGENTS.md` takes the rebuilt managed block, written by hand from `bootstrap/lib/content.py`'s recipe because the private source is not exported here. It also gets `.github/fleet-contributor-rules.md`, which that block names and `sync.sh` delivers to every synced repo: a byte copy of the other starters' copy.
- `library/` was rewritten from the five public sources (the private registry puts nothing in it): two library items follow `skills-evals`' schedule changes.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `35c62e01891c` | `0ef732fdbd82` |
| agentskills | `c25ca77a9c8a` | `7bfa661065fe` |
| repo-settings | `e64fc208cdce` | `bcd342771667` |
| skills-evals | `8b578f31ce49` | `b93d1d9a79f6` |
| wsl-automation | `19c8232e6d67` | `4aa4768aadb6` |

Reverse: re-pin the old shas, put back the five excludes and the four `REVIEWED` lines, and drop the "Eval rules" row from `blank_content.py`.

## Re-pin round 15 (2026-11-16): follow two source changes

The daily re-sync held `_agent-guidance` and `agentskills` back. All five public pins move to their heads; `agentskills-private` keeps its pin.

- `_agent-guidance` rewrote the run-log tests in `test/test_agent_check_lane.py` to build the expected list with `expected_checks([...], declared_lessons())`, so lesson checks are spliced in after `skill-shell`. `patches/_agent-guidance/machinery_tests.py` follows: its `LANE_EDITS` and the `rules-dir` library item's replace ops match the new text, keeping what they do (the kit's list has no `rules-dir`, and the library item puts it back), and one more edit covers the new lesson-path test's `want = expected_checks(...)` line.
- `_agent-guidance`'s `docs/routines/article-lift.md` now names the owner's `rss-inator` repo, which the kit does not ship, so `test_routine_prompts_name_only_kit_repos` (C11) fired. A new `edits` entry rewords the sentence to say a clone of the feed's own repository shows how the feed is built, not its items.
- `agentskills` fixed the three `synced/manifest.json` wordings in `skills-doctor/SKILL.md` that the prompt-audit sweep edited, so the three edits are dropped.
- The `rules-dir` item's `ops.json` in `library/` was updated by hand (the sync does not rewrite `library/`), and `starter/agent-skills-private/.githooks/agent-checks` is a byte copy of the new runner template, as the bootstrap's self-test requires.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `0ef732fdbd82` | `98cba5996ecd` |
| agentskills | `bc0b75555d52` | `7bad3acd94d8` |
| repo-settings | `bcd342771667` | `dc90f3ade2dd` |
| skills-evals | `b93d1d9a79f6` | `0db7977156c0` |
| wsl-automation | `4aa4768aadb6` | `8f1a0642a2e4` |

- The `starter-suites` check (acsi-kit#72) found two more breaks at these pins, fixed in the manifests:
  - `_agent-guidance`'s runner template now carries its owner's first lesson check (`lesson-memory-485-1`, a `case` arm in `check_lessons`). `blank_content.py` blanks `lesson_checks` and the `check_lessons` body back to the empty slot, as the kit ships no lessons, and `agentskills`' own `test_agent_checks.py` splices its fixture into exactly that text. `test_runner_ships_no_lessons.py` locks it, and `starter/agent-skills-private`'s runner is again a byte copy. `machinery_tests.py` drops the four case lines tagged with that lesson from `test/fixtures/agent-checks-cases.jsonl`, which the lane test would otherwise run against the blank slot.
  - `docs/codex-cloud.md` (agent-guidance) and `scripts/cloud-env-setup.sh` (agent-skills) pin the sha256 of `fleet-memory.sh`, and their tests hold the pin to the tree's own hook. The kit's hook differs from the source's (C2 folds the first owner), so a `regenerate` step in each manifest rewrites the pin to the kit's copy. The pinned commit stays the source's; `REGENERATE.md` covers it like `repos.yml`'s `ref`.

Reverse: re-pin the old shas, restore the three `skills-doctor` edits and the old `LANE_EDITS` and library ops, and drop the `article-lift.md` edit.

## Starter suite repair (2026-11-16, acsi-kit#72)

The re-pin rounds since the kit's first commit never ran the exported tree's own
suite, and `starter/skills-evals` had drifted to 258 failures (the source at its pin
fails 9, all environmental). Each cause below is fixed in the manifest or its
patches, and the starter re-exported:

- **`evals/stakes.yml` named skills and sections the kit does not ship**
  (`github-actions-sha-pinning`, `consumer-repo-provisioning`, and four library
  items), and `scripts/stakes.py` refuses a row with no fixture directory, so the
  planner and every test that loads the file failed. `empty_config.py` keeps only
  the rows whose fixtures are in the tree; `library_fixtures.py` carries a library
  item's row (a skill's goes back before `sections:`, a section's at the end). A
  `regenerate` step rebuilds `docs/rules.md` and `docs/rules.json` from the
  policy files, and `bootstrap/lib/content.py`'s `regenerate()` does too after
  `add-content.sh`.
- **Tests that read a checkout's committed fixtures named library or left-out
  ones** (`writing-adrs/bootstrap`, `anything-you-name-gets-its-link/handoff`,
  `disarm-inherited-reach`, the source's six outage fixtures). As in C8,
  `retargets.txt` points them at the example checkout (`test/example_evals.py`)
  or at fixtures the kit ships. The example checkout's ROOT is set after the
  module's imports, so `plan_week` and its siblings are always this
  repository's; the tests that relied on the planner's own default checkout pin
  it (`_pin_planner_root`). The example `writing-adrs` gains an invented reviewed
  `trigger-eval-set.json` for the trigger-only fire check.
- **Library items' tests stayed in the tree**: the whole
  `test_issue_bash_ci_nightly_snapshot.py` and seven `test_issue_124` Harder*
  methods move into their items; four more lock the left-out `section-javascript`
  and `section-rust` fixtures and are removed (`removed_tests.txt`).
- **The invented example sites (C3) were still named** by `eval-scope.yml`'s
  checkouts and flags, `routine_eval.py`'s `PUBLIC_REGISTRIES` and `SIBLINGS`,
  and the routine's cloned-repo list; `cold_start_registries.py` drops them as it
  does elsewhere, and `cold_start_tests.py` and `retargets.txt` move the tests to
  the registries the kit lists. Six `AgentRouteTests` tests lock the agent route for
  a skill whose one copy is in an example-site registry, which the kit cannot
  reach, and are removed.
- **Citation-shaped URLs (P2) kept the source owner's name** where the code
  builds the same URL from the substituted owner:
  `test_issue_72_explorer_data.py` and `test_issue_fixture_queue.py` join
  `protect_except`, and one `test_issue_124` literal is split as in Round 10.
- **`scripts/checker_call_names.js` loads Acorn from
  `evals/browser-testing/seed`**, which the kit left out whole, so the real-work
  scaffold's interface check always failed closed (and `routine-scaffold-gate.yml`
  installed from a missing folder). The kit now ships that seed's `package.json`,
  lockfile and `.gitignore` only, and drops the three X9 edits that stopped
  `ci.yml` and `dev_setup.sh` installing it.
- **The overlay's invented `github-actions-repo-settings` fixtures** (C8) predate
  Content tiers, which ships the real ones as core; copied into the example
  checkout they replaced them. They are removed.
- Smaller: `test_issue_pair_fires.py` reads `ROUTINE_TRIGGER_ID` (C7, as
  `test_issue_68_model_input.py`); a test that needed a fixture listed in
  `evals/unscheduled.yml`, an isolation fixture, or the committed tree's own
  schedule reads one the kit ships; the source's `acsi-writing-style` scope
  decision test is removed (X2, X9).

What stays failing is environmental and fails the same way on the source at its
pin, on the machine where this was measured (WSL2): 8
`test_issue_adr0012_delivery` `EndToEndTests` (each arm stops with
`settings_too_large`, its sandbox `--settings` over the 64 KiB cap) and
`test_issue_594_late_writer::test_each_followup_call_ends_its_own_group`
(4 spawned children where it expects 2). Neither is listed in
`known-failures.txt`.

Reverse: revert this section's commits; the starter then re-exports with the
258 failures.

## Contributor rules in every starter (2026-11-17, acsi-kit#72)

`_agent-guidance`'s `sync.sh` delivers its `.github/fleet-contributor-rules.md` to every synced repo byte for byte, and the export rebuilds agent-guidance's copy from the kit's `base.md`. Before this change, the other five starters kept the source owner's longer copy. That copy holds sections the kit leaves out (Security, Dependency updates, the signal rule and others), so an adopter's repos started with rules their own guidance repo lacks, and the drift report flagged all five until the first sync. Round 14's hand-written copy in `agent-skills-private` also disappeared on every full export.

- Each of the five manifests gains a `copy_from_kit` step that copies agent-guidance's rebuilt file, so all six copies are identical and the private one is exported.
- `bootstrap/lib/content.py`'s `regenerate()` rebuilds the file with `scripts/build-contributor-rules.js`, using agent-guidance's two npm devDependencies installed from its lockfile into a temporary directory, and copies it to every starter. Before this change, adding a `contributor` section through `add-content.sh` (security, git-habits and three others) left agent-guidance's copy stale, and that tree's own test failed.

Reverse: drop the five `copy_from_kit` steps and the rebuild in `regenerate()`.

## Re-pin round 16 (2026-11-17): the held-back re-sync, on top of round 15

The daily re-sync (acsi-kit#69) moved `repo-settings`, `skills-evals` and `wsl-automation` to their heads and held `_agent-guidance` and `agentskills` back at their old pins. Round 15 (#74) has since moved those two to newer pins, so this branch keeps those and takes the three moves. No manifest or patch changed: the starters re-export cleanly at these pins, and `export/tests` and the bootstrap tests pass.

- `skills-evals` at `4eb724eb85f9` already includes skills-evals 9dc471490, so the `test_issue_594_late_writer.py` edit stays dropped (see the starter suite repair above). That pin also includes skills-evals#1080 (merged since round 15's pin), so the two `test_issue_routine_eval_script.py` edits that carried it are dropped too: kept, they applied the same change twice and 33 tests failed with `FileExistsError`. The `_agent-guidance`#593 edits stay, as their old text still occurs once.
- The `guidance-load-record.sh` hook is no longer in the `repo-settings` and `wsl-automation` starters: their sources dropped it.
- The starters' own suites run in CI (`starter-suites`), not in this change's local checks.

| Source | Before | After |
|---|---|---|
| repo-settings | `dc90f3ade2dd` | `5eb0115ff64a` |
| skills-evals | `0db7977156c0` | `4eb724eb85f9` |
| wsl-automation | `8f1a0642a2e4` | `9b8e990ceb24` |

Reverse: re-pin the three old shas.

## Re-pin round 17 (2026-11-18): the held-back re-sync, `_agent-guidance` and `repo-settings`

The daily re-sync (acsi-kit#70) held `_agent-guidance` and `repo-settings` back. The fix moves every source to its head.

- `_agent-guidance` merged its `_agent-guidance#593` test changes, so the three `test/test_guidance_load_record.py` edits (which carried them "verbatim, not merged") are dropped.
- `_agent-guidance` split the fleet worker into a Fleet worker and a Loop worker, each with its own prompt in `docs/routines/fleet-worker.md`. `export/doc_regions.py` takes a per-region anchor (`ANCHORS`) so the spec's two prompts each have a generated region; `docs/routines.md` and `docs/quick-start.md` name both tasks and the Loop worker's variables.
- `_agent-guidance` ADR 0043: consumer repos no longer carry `fleet-memory.sh`, `fleet-guidance.md` or `guidance-load-record.sh`. `docs/guidance.md` and `docs/machine.md` say so.
- `repo-settings` added `starter-suites` to the `acsi-kit` required checks in its test; the `kit_config.py` patch's old text follows it.
- `wsl-automation`'s Codex Cloud setup now downloads the fleet-memory installer at `fleet_pin_commit` and `fleet_pin_sha256`, the source owner's. A new `edits` entry replaces them with placeholders of ones (zeros would collide with the bootstrap pin's zeros in the script's test, whose fake `sha256sum` tells the two apart), which fail closed. No `regenerate.sh` task sets this pin yet: an adopter sets it by hand (`docs/generated-files.md`). Follow-up for a maintainer.
- Bootstrap checker (`bootstrap/tests/check-refs.py`): `fleet-worker-fire.yml` now reads its variables through `vars[matrix.url_var]` and `vars[matrix.every_var]`, which the checker's lexical token missed. It now resolves a `vars[matrix.KEY]` or `secrets[matrix.KEY]` index against the job's `strategy.matrix.include` entries (an unresolvable index fails), so the Fleet and Loop workers' names are checked like any other; nothing was loosened.
- The Loop worker's `LOOP_WORKER_FIRE_URL`, `LOOP_WORKER_FIRE_BEARER` and `LOOP_WORKER_EVERY_HOURS` are listed as set by hand in `bootstrap/README.md`. The kit sets no loop cadence: its spend must fit the adopter's weekly eval cap, the source gives it no default, and no plan mapping exists, so `create-environments.sh` keeps setting only `FLEET_WORKER_EVERY_HOURS`.
- `repo-settings` added an optional `fleet-apply-auto` environment (its ADR 0019) that holds the same `REPO_SETTINGS_APP_PRIVATE_KEY` as `fleet-apply`. The kit does not create it: without it the `apply-auto` job applies nothing and changes wait for the reviewed apply, which is the safe default. The checker maps its reads to `fleet-apply` (`OPTIONAL_COMPANIONS`), and `bootstrap/README.md` says how to create it by hand, with a check that it does.
- The 2026-11-19 `starter-suites` repair below was merged from main; the pins table follows the sources' heads on 2026-11-19.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `98cba5996ecd` | `e81aa0a5abb2` |
| agentskills | `72e900f2670b` | `7bfa661065fe` |
| repo-settings | `5eb0115ff64a` | `2057c0b5ce77` |
| skills-evals | `39d03754c6c1` | `48f470e58881` |
| wsl-automation | `e8f549498f52` | `0d54e508ac91` |

Reverse: re-pin the five old shas, restore the three `test_guidance_load_record.py` edits, the old `kit_config.py` anchor, the `ANCHORS` table and the pages' wording.

## Starter-suites repair for `agent-skills` (2026-11-19)

The `starter-suites` check on the re-sync branch failed two `agent-skills` tests at the agent-skills source `72e900f2670b`.

- `test_every_test_this_repo_cites_by_name_exists`: the starter still carried `.claude/hooks/fleet-memory.sh`, copied from `_agent-guidance`, whose comments cite `test_fleet_memory_git_hooks`. The source dropped that copy (`_agent-guidance` ADR 0043) and its exemption. The manifest no longer copies it, and the `fleet_pin_sha256` step (acsi-kit#74) hashes the plugin's bundled `fleet-memory.sh` instead, which is the same bytes and is still exempt. `skills-evals`' source never carried the file at its pin and `agentskills-private` was not readable here, so their copies are unchanged.
- `test_an_own_entry_not_in_gh_actions_locks_shape_gates`: the source's first case is a key naming the source owner's login in its own mixed case, which the gate must refuse because `gh actions-lock` writes lowercase. C2 folds both cases of the first owner into one login, so the case became the valid key and the gate accepted it. An `edits` entry makes it `EXAMPLE_ADOPTER/tool@v1.1.0`, a non-lowercase form `bootstrap/copy-starter.sh` knows how to rename (a mixed-case `Example-Adopter` failed its leftover-owner check).

Reverse: drop the `edits` entry, and restore the `copy_from_kit` line and the pin step's path.

## Starter-suites repair for `agent-guidance` (2026-11-19)

The `starter-suites` check on the re-sync branch failed one `agent-guidance` assertion in the `self_hosted` group: "self-hosted payload: .claude/hooks/fleet-guidance.md must not exist (ADR 0043 retired the mirror)". `_agent-guidance` now keeps no `.claude/hooks/fleet-guidance.md` of its own, and its test asserts the file is absent, but the manifest's `regenerate` step still copied `agents-md/base.md` there. The step is dropped and the starter's copy deleted.

The three `test_codex_cloud` entries in `starter/known-failures.txt` stay. CI reports them "listed as known but did not fail" because its runner is not root, which is only a notice; in a root cloud container they still fail (re-measured 2026-11-19), so removing them would fail the tree where maintainers run it.

Reverse: restore the `copy` entry and the file.

## Re-pin round 18 (2026-11-20): the held-back re-sync; `skills-evals` stays held

The re-sync held back `repo-settings` and `skills-evals`. `repo-settings` is followed here, at its newer head; `skills-evals` stays at its old pin and needs an owner decision (below).

- `repo-settings`' `test_other_repos_render_the_pre_migration_bypass` counts 24 fleet repos with an enabled ruleset (was 23), and `test_the_mapping_is_one_for_one` counts 21 `manage: all` repos (was 20), because the source's fleet gained `claude-plan-usage-estimator`. The kit's `kit_config.py` anchors now match 24 and 21; the replacements are unchanged (the kit's fleet is 8 and 6, C11).
- The same repo's required-checks table gained a `claude-plan-usage-estimator` line, which names a repo outside the kit's fleet (C11). A new `TEST_EDITS` entry drops it like its siblings.
- The source's write-risk classifier (its ADR 0019, amended 2026-11-20) now lets CodeQL default setup on, auto-merge either way, the merge commit text and a label's case-only rename apply without approval, and treats fleet-standard settings on a repo with no ruleset as safe. The starter follows it as exported; no page states the old classification, so none changed.
- Not followed: `skills-evals` `8e42f1ad060e` removes `points_per_usd` from `evals/budget.yml` and charges runs from token counts priced by `evals/usage-weights.lock` (`legacy_usd_per_point` only for calls without tokens). The kit's plan sizing (`bootstrap/lib/plan_sizing.py`, `bootstrap/tests/test-bootstrap.sh`), `export/plan_shares.py`, `export/tests/test_docs_budget.py` and the three pages that quote `points_per_usd` (`docs/before-you-start.md`, `docs/evals-and-loop.md`) all rest on that per-plan rate, and the new scheme has no per-plan knob, so Pro and Max 5x would be under-charged. Which knob replaces it is the owner's decision; nothing was guessed.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `e81aa0a5abb2` | `6ca87b50d1d2` |
| agentskills | `7bfa661065fe` | `dadc729ae91f` |
| repo-settings | `2057c0b5ce77` | `8fe923963a0f` |
| skills-evals | `48f470e58881` | `48f470e58881` (held at `8e42f1ad060e`) |
| wsl-automation | `0d54e508ac91` | `b3adb1e5a5d1` |

Reverse: re-pin the old shas and restore the two `kit_config.py` anchors (23 and 20) and drop the `claude-plan-usage-estimator` entry.

## Re-pin round 19 (2026-11-21): `skills-evals` follows its plan-scaled estimates

Round 18 held `skills-evals` at `48f470e58881` because `8e42f1ad060e` removed `points_per_usd` and the new scheme had no per-plan knob. skills-evals PR #1126 (merge commit `9b4c01f4eda8`) supplies it: `harness/budget.py` scales every estimate by the budget's required `claude_plan` (`ALLOWANCE_SCALE = {pro: 10, max5x: 2, ultra: 1}`, because Anthropic gives Ultra 10 times Pro's weekly allowance and Max 5x 5 times). So the kit sets no per-plan rate any more: it writes `claude_plan`, and a Pro or Max 5x adopter's budget is in points of their own week. Only `skills-evals` moves; the other four sources stay at round 18's pins.

- The export needed no edit: no substitution, `TEST_EDITS` entry or known failure had to change, and the new pin's three explorer pages build with the source's pinned esbuild as before. A full export (with `agentskills-private` at its pin, from a local clone) also regenerated the `library/` fixtures for the two guidance and skill rows the new pin adds (`test-that-can-signal-kills-every-session` two fixtures and their scheduled rows, `finding-unknowns` unscheduled rows). The `standing_budget.py` patch's docstring names `legacy_usd_per_point` where it named `points_per_usd`; its logic never touched the removed key.
- Bootstrap checker (`bootstrap/tests/check-branch-prefixes.py`): the new `docs/cache-ttl.md` links `.../build-with-claude/prompt-caching.md`, and the checker's `claude/<word>-` token read the end of that URL as a branch no lane listens on. The token now ignores a `claude/` that follows a word character, `-`, `.` or `/`; nothing was loosened for a real branch name.
- `bootstrap/lib/plan_sizing.py` drops `POINTS_PER_USD` and every `points_per_usd` edit. The exported budget always carries `claude_plan`, so sizing always replaces that one line with the adopter's plan (`max20x` means `ultra`) and refuses a budget whose `claude_plan` is missing or not one plain line (an older export without the key is no longer accepted). The Pro and Max 5x `stop_when_session_above: 0.90` and Pro's `judge_exclude_tiers` stay. `bootstrap/tests/test-bootstrap.sh` checks the written plan, that no `points_per_usd` is written, and the three refusals.
- `export/plan_shares.py` takes a plan's dollars per point as `legacy_usd_per_point` (dollars per Ultra point, $12.35) over `ALLOWANCE_SCALE[plan]`, read from the starter's `harness/budget.py` rather than repeated. The cautious week ratio is now 1/10 (Pro) and 1/2 (Max 5x), not 1/20 and 1/4. The dollars-per-point range moved with it: the cautious end is $12.35 (night 1 on Sonnet), the middle $14 (the lowest of three whole weeks' lower bounds) and the favorable $17 (night 1 on Opus). The old $10 middle and $6.67 cautious end came from the flat rate that charged evals 1.9 to 2.6 times their real use, and a middle below the new cautious end would invert the range. $14 is a judgment, not a measurement; a maintainer who has a better middle sets `USD_PER_POINT_MIDDLE`. `export/tests/test_plan_shares.py` holds the cautious week to `100 * legacy / scale` and the range to cautious <= middle <= favorable.
- `docs/before-you-start.md` and `docs/evals-and-loop.md` drop `points_per_usd`, regenerate the model's rows (Pro about $140, Max 5x about $700, Ultra about $1,400 a week), say a Pro or Max 5x budget is in points of the adopter's own week, and update the eval row to the 38 scheduled fixtures (about one, five and eleven passes a week). `export/tests/test_docs_budget.py` quotes `legacy_usd_per_point` instead of `points_per_usd`.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `6ca87b50d1d2` | `6ca87b50d1d2` |
| agentskills | `dadc729ae91f` | `dadc729ae91f` |
| repo-settings | `8fe923963a0f` | `8fe923963a0f` |
| skills-evals | `48f470e58881` | `9b4c01f4eda8` |
| wsl-automation | `b3adb1e5a5d1` | `b3adb1e5a5d1` |

Reverse: re-pin `skills-evals` to `48f470e58881` and restore `POINTS_PER_USD` (0.03, 0.006) in `plan_sizing.py`, the old `plan_shares.py` model and the pages' wording.

## Re-pin round 20 (2026-11-22): the held-back re-sync, every public source

The daily re-sync held back `_agent-guidance`, `agentskills`, `repo-settings` and `skills-evals` (issue #70). The fix routine stranded: the bootstrap suite reads `library/`, which only a full export with `agentskills-private` writes, and the routine cannot fetch that repo. This round was finished on a machine with a local clone of every source, so the export ran with `agentskills-private` at its unchanged pin and regenerated `library/` with the rest.

- `_agent-guidance` moved the drift report's language check out of the guidance overlap section into its own "Language fit" section (`scripts/language-fit.js`, README "Language fit"), which files a "Language fit findings" issue. The README `edits` entry that replaces the overlap paragraph's pointer to the excluded Fleet health audit now matches the shorter source sentence, and the kit's adopter-facing overlap rules drop the "section requested for a language the repo does not use" bullet, since the overlap section no longer lists those. The kit ships the new section, script and workflow step as the source has them.
- The sources' sync now delivers `.agents-sync.yml`, `.gitattributes` (linguist-vendored synced tooling, source ADR 0048) and `.githooks/agent-checks` to `agentskills`, `repo-settings`, `skills-evals` and `wsl-automation`, plus a managed `.github/dependabot.yml`. The kit ships them as exported. Because `starter/agent-skills/.agents-sync.yml` now exists, `export/tests/docs_paths_allow.txt` drops `docs/guidance.md: .agents-sync.yml`, which `test_docs_paths.py` reported stale.
- `repo-settings` turns on CodeQL's extended query suite fleet-wide (`codeql_query_suite: extended`, `docs/code-scanning.md`) and teaches the apply to skip merge flags the admin App cannot write. `skills-evals` adds the `one-change-per-commit` fixture to the schedule and a site freshness selector fix. `agentskills` follows the credit lane's 5-minute cache and the cloud setup's build step. No export edit was needed for these.

Tests: `python3 -m pytest export/tests -q -p no:cacheprovider`, `bash bootstrap/tests/test-bootstrap.sh` (643 assertions, 0 failed) and `export.py --check` with every source all exit 0.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `6ca87b50d1d2` | `6bef6d22f0e3` |
| agentskills | `dadc729ae91f` | `c1b56037ce43` |
| repo-settings | `8fe923963a0f` | `ed24457f3b80` |
| skills-evals | `9b4c01f4eda8` | `5688cfd1f1a7` |
| wsl-automation | `b3adb1e5a5d1` | `f91e27970528` |

Reverse: re-pin each source to its "Before" sha, restore the README `edits` entry's old text and the language bullet in `export/manifests/_agent-guidance.yml`, restore the `.agents-sync.yml` allowlist line, and re-run the full export.

## Re-pin round 21 (2026-11-22): the private source ships only what its manifest lists

No pin moves. The fix routine now fetches `agentskills-private` (round 20 stranded without it), so the export guards the private source more tightly:

- `export/export.py` gains a manifest key, `include`: when present, only the source files it names exactly are copied, after `exclude` runs. Every entry must exist at the pin, and patterns or folders are refused, so a file the private source adds later can never ship until a maintainer reads it and lists it. `export/manifests/agentskills-private.yml` lists the 24 files it already shipped, so `starter/agent-skills-private/` is unchanged. The source's head is 140 commits past the pin and adds files such as `docs/claude-account-preferences.md` and `infrastructure/usage-sink/`; with the old exclude-only manifest a re-pin would have shipped them. `export/tests/test_private_include.py` covers the key.
- `export/FIX-ROUTINE.md` step 8: the routine never quotes or summarizes a private file's contents in a commit message or committed file (the commit message becomes the public pull request text), and never changes the private manifest's `source_sha` or `include`. Its final session message, which only the owner sees, is the one place it may describe them.

Reverse: delete the `include` list and `_apply_include`, its test file, and the two FIX-ROUTINE.md paragraphs.

## Re-pin round 22 (2026-11-25): every public source, after two held-back days

The daily re-sync held back every public source again, and the fix routine's pull request #100 was green on 2026-11-23 but waited two days for a person to merge it (the re-sync App opens it, and the fleet worker's agent-change rule merges only pull requests authored by the owner). While such a pull request is open the routine does not fire again, so it fell behind as the sources kept moving. This round was finished by hand from the sources' 2026-11-25 heads, on a machine with a local clone of every source, with `agentskills-private` at its unchanged pin. It supersedes the unmerged PR #100, whose two patch fixes it carries.

- `_agent-guidance` added a section "Pasted config is a stub" to `agents-md/base.md` (coverage row `pasted-config-is-a-stub`, skipped, audience owner). The kit tiers it `recommended`, group `habits`: it is one working-habit rule, so it sits beside "Working habits" and "Git habits" as a library item, not core. `export/patches/_agent-guidance/blank_content.py` lists it in `SECTIONS` after "Working in these repos" (the source's order), the export writes `library/guidance/pasted-config-is-a-stub/`, and `bootstrap/content-catalog.json` records it. `docs/skills.md` now says three habit sections, not two.
- `_agent-guidance` added the `bump-branch-push` pre-push check (refuses a push to the consumer lock bumper's branch, `skills-lock-bump/update`). The kit ships no pre-push checks at all (the Content tiers decision: "The pre-push checks are not shipped"; `push-to-default` and `persistent-delete` are left out the same way), so it is left out with them, although the starter does ship the bumper (`skills-lock-bump.yml` and `bump-consumer-locks.sh`); it would be the first candidate if pre-push checks are ever offered as library git hooks. The kit removes it: the `blank_content.py` runner edit now matches the added `note_ran` line and the added block, and the `machinery_tests.py` edits match the two test lines the source changed (the logged check ids and `test_core_check_ids`) and cut the source's new `test_agent_checks_bump_branch_push` function and its group entry from `test/run-tests.sh`, which would otherwise fail against the kit's runner. The shipped runner is unchanged by the new check.
- `_agent-guidance` added `claude-plan-usage-estimator`, the source owner's small public library, to `cron_coverage.fleet` in `repos.yml`. An adopter has no copy of it, so `kit_repos.py` drops the line (inherited from PR #100).
- `skills-evals` changed a planner test so its control no longer names a skill, so the `rename-pdfs` to `workflow-path-audit` hunk in `export/patches/skills-evals/retargets.txt` no longer applies; it is dropped and the `why` comment says so (inherited from PR #100). Only the example-checkout retarget remains.
- `skills-evals` also stops charging the per-run overrun to a run priced from its own calls (it charges the measured routine session cost once per run instead), adds `arm_exclude_tiers` to `roster-policy.yml`, a pace-hold forecast, a `withheld` field in the weekly routine, and a `wsl-launch-login-path` fixture; `agentskills` makes the lock generator refuse an unfiltered tar extract, and `repo-settings` and `wsl-automation` moved without a break. The kit ships these as exported; no hand-written page quoted the changed numbers.

Tests: `python3 -B -m pytest export/tests -q -p no:cacheprovider`, `bash bootstrap/tests/test-bootstrap.sh`, `export.py --check` with every source, and `run-all-tests.sh` in a PID namespace; results are in the pull request.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `6bef6d22f0e3` | `ff0a37a67c03` |
| agentskills | `c1b56037ce43` | `b7c639206bb1` |
| repo-settings | `ed24457f3b80` | `4eeed17191dd` |
| skills-evals | `d4120ca9cb49` | `ea84ca96c028` |
| wsl-automation | `f91e27970528` | `d0eb45224f13` |
| agentskills-private | `c5b1bc9dfaae` | unchanged |

Reverse: re-pin each source to its "Before" sha, remove the `pasted-config-is-a-stub` entry from `SECTIONS` and the catalog and the `bump-branch-push` lines from `blank_content.py` and `machinery_tests.py`, restore the "three" to "two" in `docs/skills.md`, and re-run the full export. The `kit_repos.py` and `retargets.txt` fixes stay only if the sources still need them.

## Pro plan values and small fixes in the steps (2026-11-25)

A pass over the steps for an adopter on GitHub Free and Claude Pro, base track only. Most of it is kit docs and step text. These are the departures from a source.

- **`repos.yml`'s note on forks names no fork.** The source's header says which two of the owner's forks "are the current forks". `export/patches/_agent-guidance/kit_repos.py` rewords the sentence to the rule alone, and now holds every owner-qualified name in the file's text, comments included, to the kit's repos (`names_outside_kit`; the retired registry's invented name is allowed as history). `export/tests/test_repos_yml_names.py` checks the shipped file and the check itself.
- **The starter's `cron_coverage.fleet` leaves `skills-evals` out, and `evals-fleet` adds it.** "Base-only track runs green" (below) found this run red on a base-only setup and left it for a follow-up, which this is: `_agent-guidance`'s daily `dependabot-config-health.yml` runs `scripts/dependabot-config-health.js`, which reports every `cron_coverage.fleet` name that no owner listing returns as an error and exits 1, so a base-only setup failed every day for good. The multi-repo audit, the fleet worker and the prompt-audit sweep read the same list. `kit_repos.py` now replaces the line with a comment that says why and names the task. `bootstrap/regenerate.sh evals-fleet` (step 40, which already declares `skills-evals` in `fleet.yml`) also adds the name in a pull request on `_agent-guidance`, with `bootstrap/lib/coverage_fleet.py`: the list is found by parsing the file, the name replaces the comment that holds its place (so the file stops saying the repo is not listed, and the list is the source's again), a list without that comment gets the name after its last element, and nothing is written unless the parsed result is the old list plus that name in that place. `--check` reports the two lists separately, so step 40 is not done until both name the repo. `skills_bootstrap.out_of_scope` keeps its `skills-evals` entry: nothing fails on a classified name that does not exist, and the drift report asks for the classification once the repo does. One source test held the fleet list to six names, the kit's six repos; the `kit_repos.py` edit of `test/test-prompt-audit-sweep.js` now says five, the base repos after step 11. The guidance starter's suite passes in all three states: as shipped (eight names), after step 11 (five), and after `evals-fleet` (six). `export/tests/test_coverage_fleet.py` and the bootstrap suite cover the list without and with the name.
- **Step 17 (the Codex Cloud pin) is optional.** The docs said to skip it without Codex, but `status.sh` kept it as the next step, so a Claude-only adopter never reached done. It carries `"optional": true`, as steps 26 and 32 do. `status.sh` counted optional steps in a track's total and never in its done count unless taken, so a skipped step 17 would have left "base: N-1 of N done" and the evals track saying the base is unfinished. The counts now cover required steps only, on every track.
- **The table of what every session loads is computed.** `docs/machine.md` gives the bytes of the core guidance, of each optional set, and of the skills' names and descriptions. `export/doc_regions.py` gains a second kind of region, computed from the kit's files (`COMPUTED`, `always_loaded`), which reads `bootstrap/content-catalog.json` and the files it names. The re-sync already runs `doc_regions.py --write`, so the numbers follow a source change without a hand edit and without holding a source back.
- **`staged-index` and `push-to-default` are not offered as library git hooks.** Both are pre-push checks, and the kit ships none ("Content tiers": `staged-index`, `push-to-default` and `persistent-delete` are left out, and `bump-branch-push` with them, re-pin round 22). `blank_content.py` cuts all four from the runner in one edit, with the `default_branch` helper that `push-to-default` calls, and `machinery_tests.py` removes or rewrites the tests that named them. Offering two of them is not two manifest entries and two catalog rows. Each needs what `rules-dir` has: its block and its `note_ran` line written to `library/git-hooks/<id>/` as fragments with the operations that put them back on install, its cases and assertions moved to the item and restored the same way, and a catalog row; the one edit has to be split per check, and `push-to-default` needs the helper restored with it. That is the same work for each of the four and belongs in a pull request of its own. Until then GitHub refuses a push to a protected default branch after step 20, the case `push-to-default` catches earlier, and nothing in the kit covers `staged-index` (a refused commit followed by a push of the commit before it).

Reverse: remove the fork-note entry, the `skills-evals` entry, `names_outside_kit` and its call from `kit_repos.py`, set the test edit back to six, restore `task_evals_fleet` and `regen_repos` and delete `bootstrap/lib/coverage_fleet.py` and `export/tests/test_coverage_fleet.py`, drop step 17's `optional`, delete `export/tests/test_repos_yml_names.py`, `export/tests/test_routine_tables.py`, the `COMPUTED` region with its tests and the "What every session carries" section, restore the step and docs text, and re-run the export.

## Starter suites each get their own Python environment (2026-11-25)

`starter-suites` (and `starter/run-all-tests.sh`, and `export/run_suites.py` under it) start every tree's suite at once, and all of them shared one Python environment. `skills-evals`' setup (`scripts/dev_setup.sh`) pip-installs `markdown-it-py==4.2.0` while `agent-skills` and `repo-settings` pin `4.3.0`, so pip uninstalled and reinstalled the package while another suite's pytest workers imported it. That fails at random (`No module named markdown_it.rules_core.normalize`): [Actions run 45702656563](https://github.com/Adam-S-Daniel/acsi-kit/actions/runs/45702656563/job/139516488078), job 139516488078, on [PR #104](https://github.com/Adam-S-Daniel/acsi-kit/pull/104), and three local failures under load on 2026-11-25 that passed alone. Because `starter-suites` is a required check, it stranded re-sync pull requests.

The fix is isolation, not ordering. A manifest's `suite:` block may say `venv: true`; `run_suites.py` then runs `python3 -m venv` under that suite's temporary directory and puts it first on `PATH` (with `VIRTUAL_ENV`) for that suite's setup and command only. The venv is deleted with the copy. Only `skills-evals` sets it, because it is the only setup that installs Python packages; the others probe the interpreter and keep the plain environment. CI's "Install suite dependencies" step still installs `agent-skills`' and `repo-settings`' requirements into the shared interpreter, serially, before any suite starts, so it does not race; its pins agree with each other. The `test` job's `markdown-it-py==4.2.0` runs alone in its own job, so it is no part of this race and is unchanged. `export/tests/test_run_suites.py` proves the isolation with fake suites.

Reverse: remove `venv_env` and the `venv` branch in `run_one`, the `venv: true` line in `export/manifests/skills-evals.yml`, the new tests, and the README and comment lines that mention it.

## The workstation name in every case (2026-11-25)

The rule for the owner's workstation name was a case-sensitive, word-bounded regex, so it replaced the upper-case name in prose but let nine lowercase identifiers built on it through, in `skills-evals`' `scripts/automatic_spend.py` and `test/issues/test_issue_automatic_spend.py` (a function, a parameter and its uses, a test method and a test class). The owner's private scan caught them; the public `leak_scan` rule was case-sensitive too.

Both rules now spell the name one letter class at a time (`[Xx][Yy]...`), so the kit's own text no longer holds it in any letter case (the owner chose to remove it going forward and leave git history alone), and neither has a word boundary, so both match in every letter case and inside identifiers. The substitution is a `regex` rule with `forms: true`, a new `export.py` form: its one-word `to` takes the matched text's case style, as the literal `forms` catch-all already did. That is one deterministic function of the matched text, so a definition and every caller, and code and its tests, get the same name and still parse:

| Form in the source | Replacement |
|---|---|
| the name in capitals (prose, `NAME_X`, `X-NAME`) | `WORKSTATION` |
| lowercase (a word, a parameter, `scan_<name>_tasks`, `<name>Tasks`, `<name>-x`) | `workstation` |
| capitalized (`scan<Name>Tasks`, `<Name>Tasks`) and any other mixed case | `Workstation` |

**Departure:** a longer unrelated word that holds the name is replaced inside too. That is intended for a machine name: the private scan matches it anywhere in any case, so leaving it would publish the name, and the sources at their pins hold no such word (only the identifiers above). A new one would show in a re-pin's `--check` diff, where a maintainer can read it. Paths are substituted by the same rules (step 4 of `export.py`); no tracked path holds the name, so nothing else changes. `export/tests/test_name_case_forms.py` covers every case style, a path, a definition and its callers (parsed with `ast`), and the longer-word decision with an invented stand-in name; `test_no_leaks.py` checks the real substitution and `leak_scan` rules against every form, with samples built at run time from the rules' own letter classes, so the test never spells the name either; it fails when the rules are put back in the old word-bounded, case-sensitive form.

The older workstation name's two rules had the same word-bounded, case-sensitive form and spelled it too; they get the same letter-class, `forms` treatment, with the one-word replacement `OLDWORKSTATION` (`oldworkstation`, `Oldworkstation`) in place of `OLD-WORKSTATION`, because a hyphen inside a snake_case identifier would break the code. It appears in one source file, which the kit leaves out (X7), so no shipped byte changes.

The source still uses the name in those identifiers at the `skills-evals` pin; renaming them there is a separate `skills-evals` pull request, and until the kit's pin moves past it, this rule is what keeps the shipped copy clean.

Reverse: restore the word-bounded regex rule and the case-sensitive `leak_scan` entry, remove the `regex` + `forms` branch from `compile_rules`, delete the new test file and the two `test_no_leaks.py` tests, and re-run the export.

## Kit-only blocks in the source (2026-11-25, Adam-S-Daniel/_agent-guidance#644)

The source's fleet-worker spec (`docs/routines/fleet-worker.md`) gains a rule that lets the owner's fleet worker merge the kit's own re-sync pull requests (heads `resync/auto` and `resync-fix/*`), fenced by `<!-- kit-only:begin -->` and `<!-- kit-only:end -->` lines, and `repos.yml` gains a top-level `kit_resync` key (`repo`, `app_slug`) under a comment block. An adopter's fleet has no kit, so neither ships.

- `export/patches/_agent-guidance/kit_only.py` cuts every marker-fenced region from the Markdown files under `docs/routines/` (markers and one blank line after the end marker included, so the paragraphs around it stay one blank line apart) and the `kit_resync` key with the comment block directly above it from `repos.yml`. It runs first among the patches, on the substituted tree, while the marker text is intact.
- It landed before the source change, which is why it is a patch and not an `edits` entry (an edit's old text must match at the pin). With no markers and no key it changes nothing, so the starters are unchanged at the current pin. An unbalanced, nested or out-of-order marker stops the export, naming the file, instead of shipping half a block.
- `export/tests/test_kit_only.py` covers the patch and holds the shipped fleet-worker spec to no marker, no `resync/auto` and no `resync-fix/`, and the shipped `repos.yml` to no `kit_resync`.

Reverse: delete the patch, its manifest entry and its test file. The next re-pin then ships the owner's merge rule and key as exported.

### The rule's decision record and test do not ship either (2026-11-26)

The same source change (_agent-guidance#649) adds ADR 0051 (the owner's decision to let his fleet worker merge the kit's re-sync pull requests, told as the source fleet's story of the kit), its row in the ADR index, a "Widened by [0051]..." sentence in ADR 0041's status line, and a test in `test/test-prompt-audit-sweep.js` that asserts the block, the key, the ADR, the sentence and the row, with five `mutations` entries whose anchors sit inside the block; `test/run-tests.sh` expects one more test from that file. Exported with only the first part of this section, the shipped sweep test failed (`not ok 17 - fleet worker merges the kit's re-sync pull requests, named only in repos.yml (ADR 0051)`: the block it asserts was cut), so `starter-suites` would have held the first re-sync after #649 back.

- **Choice: cut the ADR, not ship it as history.** The kit ships other source ADRs as history, but those describe rules an adopter's copy still carries. ADR 0051 describes only the rule the kit cuts, links to a block that is not in the shipped spec, and is about the kit itself; an adopter reading "the fleet worker merges the kit's re-sync pull requests" would look for a rule they do not have. Cutting it needs no framing edit and cannot leave a link to a missing block.
- `kit_only.py` deletes the ADR, drops its index row and the 0041 sentence, then stops the export if any file in the shipped tree still names the ADR's file, so nothing dangles. It cuts the sweep test by its exact title (to its closing `});` line), drops the five `kit*` mutation lines (only an env var selects a mutation, and an anchor not in the shipped spec would fail if selected), stops the export if `kit-only:`, `kit_resync`, `ADR 0051` or a `kit*` key is left in that file, and lowers by one the count `test_prompt_audit_sweep()` in `test/run-tests.sh` states in its three places (stopping if it is not stated exactly once). It is a patch, not `edits` or an `exclude`: an exclude that matches nothing and an edit whose old text is absent both stop the export at today's pin.
- Proof: a local source commit of the pin plus #649 only (never pushed): before, the export passed every guard but shipped the failing test (23 of 24); after, the exported starters equal today's byte for byte. At the real pins nothing changes. `export/tests/test_kit_only.py` covers both states on invented trees and holds the shipped tree to no ADR 0051, no reference to it and no kit test or mutation.

Reverse: delete `cut_adr`, `cut_test` and `_count_down` and their calls, and the tests after "ADR 0051, its index row" in `test_kit_only.py`. The next re-pin then ships the ADR and a sweep test that fails in the kit.

## The rules-consistency list names only the adopter's own repos (2026-11-25)

`starter/skills-evals/evals/rules-consistency.yml` lists the public repos that skills-evals' daily `rules-consistency.yml` workflow shallow-clones with no token (three tries, then `::error::could not clone <repo>` and exit 1; the checker is never reached). The source's list holds `_agent-guidance`, `acsi-agentskills`, the kit's own repo and the owner's website. An adopter has no `acsi-kit` repo (it is not in `FLEET_REPOS`, `bootstrap/lib/common.sh`) and only an optional website, so the workflow failed every day.

- The export drops the `acsi-kit` and website rows, leaving `_agent-guidance` and `acsi-agentskills`, both in `FLEET_REPOS` and neither in `ALWAYS_PRIVATE`. A conditional website row (from `SITE_REPO`) was not built: it needs a new substitution path in `copy-starter.sh` for one optional line, and an adopter with a site adds one `- repo:` row by hand, which the list's header now says. The checker itself needs nothing changed: it reads whatever clones it is given, and a removed row only means that repo is not checked.
- The workflow cannot clone a private repo without a token, and the kit adds none. `_agent-guidance` is private when a paid-plan adopter sets `VISIBILITY_AGENT_GUIDANCE=private`; the list's header says to remove its row then. The clone failure message now says the repo must be public and exist, with the file to change, and `docs/workflows.md` says the same of the workflow's row.
- `export/tests/test_rules_consistency_list.py` parses the shipped list and holds it to `FLEET_REPOS` (read from `common.sh`), never `ALWAYS_PRIVATE`, never `acsi-kit` or a site. The source's own test (`test_the_fleet_workflow_is_scheduled_read_only_and_names_no_repo`) asserts only that the list is non-empty and duplicate-free, so it passes unchanged.

Reverse: delete the three manifest edits (and the `docs/workflows.md` one), the test file and this section, and re-run the export.

## `skills-evals` re-pinned past its own identifier rename (2026-11-25)

Only the `skills-evals` pin moves, from `ea84ca96c028` to `1492367482275c10c02c25d9ef1c9a16608a2def`, the merge of the source's own rename of the workstation-task identifiers (section "The workstation name in every case" above), so the source and the shipped copy now agree and the export's rule no longer has those identifiers to strip. The other sources stay at their pins (re-pin round 23 moves them).

The 15 source commits between the pins need no new `edits` or patches: the export, `doc_regions.py --write` (every region current) and the tests passed as they stand. Besides the rename they add four eval fixtures (three for launching a top-level session, one security fixture with a seed under `library/guidance/security/`), a `.githooks/privacy-denylist.py` hook, recheck dates in the scope review, a "never switched off" note in the dashboard refresh task, and move the source's `markdown-it-py` pin from 4.2.0 to 4.3.0 in its workflows and `scripts/dev_setup.sh`. The kit's own `markdown-it-py==4.2.0` pins in `ci.yml`'s `test` job and `resync.yml` stay: they install the kit's export tests' environment, which runs no `skills-evals` code, and the `skills-evals` starter suite installs its own pins in its own virtual environment (`venv: true`), so nothing needs the versions to match. `doc_review.py` listed six pages against the changed files; none quotes a changed statement (the version, the dates or the fixture list), so no page changes.

Reverse: set `source_sha` in `export/manifests/skills-evals.yml` back to `ea84ca96c028eff472397718785649f1ff81d032` and re-run the export.

## The adopter's own time zone (2026-11-25)

`_agent-guidance`'s `scripts/base-md-merge-window.yml` shipped the owner's `timezone: America/New_York` and a comment calling it the "Owner's rule", so every adopter silently inherited a Monday noon to 2 PM Eastern window. Both parsers (`base-md-merge-window.js`, and skills-evals' `guidance_merge_window.py`, which fetches the same file) already fail on a missing or invalid zone, so only the silent default was wrong.

- `fleet.env` gets a key, `TIME_ZONE`, with no default. `lib/common.sh` checks its shape (`^[A-Za-z]+(/[A-Za-z0-9_+-]+)+$` or `UTC`) and that python3's `zoneinfo` loads it, whenever it is set, and says where to set it and how to find one's zone. It is not required by `load_config`: `status.sh`, `verify.sh` and every other script load the same config, and a setup that copied the starter before the key existed must not see its finished steps turn red. `copy-starter.sh` calls `require_time_zone` instead, the one script that writes it.
- The export edits the shipped file to the neutral `timezone: UTC` (both parsers accept it), rewords the "Owner's rule" comment as the adopter's own setting, and drops the worked example naming the owner's zone. A placeholder was not used because `starter/agent-guidance`'s own suite runs against the tree as shipped. `bootstrap/lib/time_zone.py`, run by `copy-starter.sh` on the staged tree, replaces that one line from `TIME_ZONE` and fails unless it is there exactly once (a tree without the file, every other starter, is left alone).
- `test/test-base-md-merge-window.js` asserted the file's exact bounds and used it for its New York date arithmetic. The export edits it to use its own New York bounds for the arithmetic and to assert only the weekday, the hours and that a zone is present, so the adopter's suite passes with their zone. skills-evals' tests use fixtures, not the file.
- `export/tests/test_time_zone_shipped.py` fails when a file under `starter/` or `bootstrap/` names `America/New_York` outside an explicit allowlist of documentation, tests, error-message examples and the explorer's own zone constant (fixed in the source by another pull request; drop those entries when the kit re-pins past it).

Review additions: `preflight.sh` WARNs (not FAILs) about an empty or missing `TIME_ZONE` with the same help text, because only `copy-starter.sh` needs it and a setup that copied the starter before the key existed must not fail preflight. On a machine whose python3 has no tz database (a minimal container, Git Bash, some macOS Pythons) a shape-valid zone is accepted with a warning to `pip install tzdata` (or the OS package), never refused: the check cannot be made there, `copy-starter.sh` only writes the name, and the adopter's own runners have their own data. A name the database does not know is still refused when a database is present. Empty values skip validation in `load_config` before `_valid_value`, so an empty `TIME_ZONE` loads everywhere; tests cover empty, absent and valid for `status.sh`, `verify.sh`, `preflight.sh` and `copy-starter.sh`, and the no-database case through the `ACSI_TEST_NO_TZDB=1` seam.

An existing adopter sets `TIME_ZONE` in `fleet.env` and changes the one `timezone:` line of `scripts/base-md-merge-window.yml` in their `_agent-guidance` by pull request (`docs/before-you-start.md`).

Reverse: remove the key, `require_time_zone`, `time_zone.py`, the four manifest edits, the guard test and this section, and re-run the export.

## Re-pin round 23 (2026-11-25): the privacy denylist check, and every public source but skills-evals

The daily re-sync held back `_agent-guidance` and `agentskills` ([issue #114](https://github.com/Adam-S-Daniel/acsi-kit/issues/114)). Their new heads add a privacy denylist check to the agent-checks runner and to the write-marker hook. `repo-settings` and `wsl-automation` moved as well. `skills-evals` moves in a separate pull request, so its pin and `starter/skills-evals` stay as they were; the one exception is `starter/skills-evals/.githooks/agent-checks`, which is the kit's runner copied in by `copy_from_kit` and changes with `_agent-guidance`. Until that pin moves, the skills-evals tree has no `.githooks/privacy-denylist.py` (its source head has one), so with a denylist present the runner warns there once and checks only the machine's own names.

**The decision: ship the privacy check as core, beside `local-identity`.** The runner's new pre-push `privacy` check applies the machine's account name and hostname (the names `local-identity` already uses) to each pushed ref name and to the messages and author and committer identities of the commits a push adds. When a denylist is present (`PRIVACY_DENYLIST`, else `PRIVACY_DENYLIST_FILE`, else `~/.config/privacy-denylist.txt`), it also runs `privacy-denylist.py` against those patterns. It is core because it does for ref names and messages what `local-identity` does for file content, and it needs no setup:

- The code holds no patterns, and its tests use invented names (`zebrafinch`, `examplebox`, `exampleuser`). The test suites point `PRIVACY_DENYLIST_FILE` at a missing file.
- With no denylist, the runner returns before it calls the script and prints nothing; the script itself exits 3 ("none configured"), which the runner treats as a pass. Under `GITHUB_ACTIONS=true` the machine names are not checked, and the runner's `ci` event does not run the check, so CI never fails closed for a missing secret.
- `docs/guidance.md` lists `privacy` in the checks table and says, in one paragraph, how an adopter sets his own list (one regular expression per line in `~/.config/privacy-denylist.txt`, or `PRIVACY_DENYLIST_FILE`). The new check adds no requirement to the base track. Step 3 already stores `PRIVACY_DENYLIST`, which `acsi-agentskills`' own required `privacy` job needs (it fails closed without it, by the source's design) (retired since: "The skills registry's `privacy` job is retired"), and `docs/machine.md` already describes the local file. Only the new checks treat the denylist as optional.
- `bootstrap/content-catalog.json` records `privacy` as a core git hook.

What the kit changes to follow the sources:

- `_agent-guidance`'s runner added a `privacy_push_ref` call inside the pre-push block that `blank_content.py` replaces (the fleet's `staged-index`, `push-to-default`, `persistent-delete` and `bump-branch-push` checks are not shipped). The anchor now includes the new line, and the replacement keeps the call, so the shipped pre-push runs `privacy` before the content checks. `privacy-denylist.py` ships beside the runner in `templates/agent-checks/` and `.githooks/`, and `sync.sh` delivers it.
- `machinery_tests.py` follows the two test lines the source changed: the logged pre-push checks now include `privacy`, and the core check id set includes it. The rules-dir library op that rewrites the id set follows.
- The write-marker hook (shipped in `starter/agent-guidance` and, byte for byte, in the `acsi-anything-anywhere` plugin) now also blocks a GitHub write that holds the machine's names or a denylisted pattern. With no denylist, it at first lacked the runner's stock-hostname list, so a machine named like its image (`ubuntu`) blocked every pull request body that named the `ubuntu-latest` runner. The kit carried an `edits` pair adding the runner's list until the source took the same fix (_agent-guidance #656, `aca2f1a`). That edit is gone now. The regression test in `agentskills.yml`, `test_a_stock_hostname_is_not_treated_as_an_identity`, stays: it failed on the two stock names before the fix and passes against the source's own hook.
- `agentskills` moved the write-marker hook from `hooks/claude-code.json` to `hooks/hooks.json`, so Codex runs it too, and changed the plugin's description in its two plugin manifests but not in `marketplace.json`. `blank_registry.py` matches the new description in the manifests and the old one in the marketplace (`MARKET_OLD_DESC`), and ships the new description in all three.
- `repo-settings` added a `secrets` surface that fans the owner's `PRIVACY_DENYLIST` out to every repo: a `defaults.secrets` entry in `fleet.yml`, `permission-secrets: read` on the three read-only token steps, a top-level workflow `env:` block, a setter script and its ADR. In the kit, `set-secrets.sh` stores that secret directly in each repo whose workflows read it (the skills registry's required job (retired since: "The skills registry's `privacy` job is retired"), and each repo's agent-checks CI scan; round 24 adds skills-evals), so no fan-out is needed. `create-apps.sh` also grants the settings Apps no Secrets permission, so a token request for it would fail every plan. `kit_config.py` cuts the `fleet.yml` entry, the three permission lines and the workflow's fan-out wiring (the value in the two apply steps and the timestamp variable in the top-level `env:` block, which `bootstrap/tests/check-refs.py` would refuse because no bootstrap script sets them in repo-settings), puts the C12 App id variables in that `env:` block in place of the timestamp, drops its now-redundant `import os` edit, and makes the setter's `--repo` required (the source's default names its owner's repo). The engine's `secrets` surface ships, unused until an adopter declares one. Two tests follow: the workflow token test's required permissions and `test_the_kits_fleet_yml_declares_no_fan_out`. README edits say the Secrets permission is needed only for a declared fan-out and how to declare one.
- The source's new privacy tests in `test/run-tests.sh` use the invented account name `exampleuser`, which the kit's public leak rule ("local username in a home-directory path") does not allow in a home path. A literal substitution in `_agent-guidance.yml` renames it to `fixtureuser`, one of the rule's placeholders, in every test that uses it; the rule is unchanged.
- `_agent-guidance` also added `scripts/live-work.js`, which the fleet worker uses to skip an issue someone is working, and, from its later head, a fleet-worker section and ADR 0051 on merging the kit's re-sync pull requests (stripped by a separate kit pull request, not here) and test-only fixes for the load-sensitive `test_guidance_load_record` and Codex Cloud receipt cases. `agentskills`' later head guards `setup.sh` for bash older than 4.4. Every source now delivers `.githooks/privacy-denylist.py`. These ship as exported.
- `_agent-guidance` #652 adds a CI half to the `privacy` check and a `privacy-comment-alert` lane, and the kit ships both as delivered. The runner's `ci` event scans a change's added lines, commit messages and identities, branch name, and pull request title and body against the `PRIVACY_DENYLIST` secret, which `agent-checks.yml` now passes in. It enforces by default (`AGENT_CHECKS_PRIVACY_CI=warn` is the escape hatch). A missing secret, an empty one, or a missing checker only warns, in both modes. A stubbed run of the shipped runner in `ci` mode under `GITHUB_ACTIONS=true` gave exit 0 with one warning when the secret was unset, exit 1 naming only `notes.md:1: pattern #1` when a stand-in pattern matched, and exit 0 when it did not. The sync delivers the lane (`privacy-comment-scan.py` and `privacy-comment-alert.yml`) together with agent-checks, so an adopter cannot choose it separately. Its tier is the core `privacy` item's, and the catalog entry's text names it. It alerts only through a self-alert route the kit does not include (an App that dispatches a self-alert workflow you write). Without a denylist it scans nothing, and without a route it only warns, so it never fails. `bootstrap/README.md` lists its three route values as by-hand and optional. `bootstrap/lib/common.sh` (`OTHER_VALUES`) adds `_agent-guidance` to the privacy group (and, at the later pins, `repo-settings` and `wsl-automation`), because their `agent-checks.yml` reads the secret. `bootstrap/tests/check-refs.py` requires a script to set a secret wherever a workflow reads it. The other starters gain the same line when their sources' delivered workflows reach their pins. `docs/skills.md`, "The privacy check", is the one place that says what the secret is, where it is required (`acsi-agentskills`' own job (retired since: "The skills registry's `privacy` job is retired")) and where it is optional, and how to set it.
- From `43ab95b` to `aca2f1a`, `_agent-guidance` passed these commits:
  - `70d2679`, `bb667b6`, `eb613e4` (#654): the prompt-audit sweep's nested audit now names its model (`--model sonnet`), with an ADR 0017 addendum. They ship as exported. `docs/routines.md` already says the sweep runs on Sonnet, never the account default.
  - `a71b143` (#656): the write-marker hook skips stock hostnames (above), and `privacy-comment-alert.yml` warns about a missing route only when text was scanned. With no denylist, an adopter's alert runs are now silent.
  - #655 (the merge-window zone validation) is not in this head.
- `agentskills` (`afa3347`), `repo-settings` (`b63c70a`) and `wsl-automation` (`970c586`) moved only by the sync's delivery of the new runner, `privacy-denylist.py`, `privacy-comment-scan.py` and the `PRIVACY_DENYLIST` line in `agent-checks.yml`. `repo-settings`' and `wsl-automation`'s workflows now read the secret, so `OTHER_VALUES` puts them in the privacy group with `_agent-guidance`. `set-secrets.sh` stores the denylist in all four base repos that read it.
- `wsl-automation` #134 added a Pester guard, `Describe 'No owner-specific folder names in src'` in `tests/AgentWorkspaceTrust.Tests.ps1`. It bans the source owner's lowercase clone-folder names in `src/`, and it uses letter case to tell them from the owner's capitalized GitHub URLs. The kit's substitutions turn both into the same lowercase placeholder (and `copy-starter.sh` then turns that into the adopter's login), so the shipped guard flagged `src/`'s own `github.com` URLs. Every adopter's required Windows Pester job would have failed, which a by-hand Windows run found (318 passed, 1 failed). In a copy whose names are placeholders the guard protects nothing, so an exact `edits` entry in `wsl-automation.yml` cuts that one block. `export/tests/test_shipped_pester_guards.py` checks that the block is gone, and that no shipped `*.Tests.ps1` holds a string literal of a slash or backslash followed by a placeholder owner name; its docstring says what it does not cover. Reviewing the other owner names in the source tests found no other assertion that depends on letter case: each compares against text that the same substitution rewrites the same way. The kit's own CI runs no Windows Pester, so this class of break is caught only by a by-hand run (MAINTAINING.md, "Re-pin").
- `wsl-automation` made its scheduled scripts portable to BSD tools (#133): `update-task-checkout.sh` now sources `scripts/portable.sh`, and the waiting feed no longer calls GNU `date -d @`. The kit's overlay follows. `install-schedule.sh` drops its GNU date probe for the waiting feed (`job_needs_gnu_date`, its hint and its refusal), and `tool-path.sh` drops `unix_date_reads_epoch`. The macOS skip of the feed stays, because the source still refuses macOS without a credentials file. In `tests/unix-schedule.test.sh`, the date-probe cases become one case where a BSD-style `date` blocks nothing, which failed against the old installer. The all-missing case lists three items, and case 14 copies `portable.sh` with the real entries; without it, that case failed at the new pin.
- `wsl-automation` takes the workspace-trust owner roots from one setting, `WSL_AUTOMATION_AGENT_OWNER_ROOTS`, with no built-in default (#134): `config/settings.env.example` sets it, and on Windows it is a user environment variable. The kit does not write `settings.env`; the adopter copies the example in step 22. So step 22 (and the quick start rendered from it) and `docs/machine.md` now name the key. A new test, `test_the_machine_page_names_every_key_of_the_settings_example`, fails when the page leaves out a key the example sets. The notes-Q7 substitution (the owner's clone drive letter becomes `C:`) stays, because the Pester tests still use a concrete drive in an arbitrary path. Its comment no longer cites the default roots. This change touches shipped `.ps1` files and their Pester tests, which need a Windows run.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `ff0a37a67c03` | `aca2f1a2d5d7` |
| agentskills | `b7c639206bb1` | `afa3347671f2` |
| repo-settings | `4eeed17191dd` | `b63c70a5e0e9` |
| wsl-automation | `d0eb45224f13` | `970c586f525b` |
| skills-evals | `ea84ca96c028` | unchanged (separate pull request) |
| agentskills-private | `c5b1bc9dfaae` | unchanged |

Reverse: re-pin each source to its "Before" sha; restore the `blank_content.py` runner anchor without the `privacy_push_ref` lines; take `privacy` out of the `machinery_tests.py` lines, the catalog and the `docs/guidance.md` table and paragraph; drop `MARKET_OLD_DESC`, the fixture-user substitution and the round-23 edits in `_agent-guidance.yml`, `agentskills.yml` and `repo-settings.yml`, and the `FANOUT_CUT`, `SECRETS_READ`, `FANOUT_VALUE`, `FANOUT_TEST_EDITS` and `SETTER_EDITS` parts of `kit_config.py`; restore its `import os` edit and its own `env:` insertion before `jobs:`; restore the GNU date probe and its tests in the wsl-automation overlay; take the key out of step 22 and `docs/machine.md` with its test; then re-run the full export.

## Base-only track runs green (2026-11-25)

The source's `_agent-guidance` assumes `skills-evals` exists. Three of its scheduled workflows fail every run for a setup that has only the five base repos, and no setting turns the failure off:

- `fleet-worker-fire.yml` fires the Fleet worker and the Loop worker from one matrix. The Loop worker's leg requires `LOOP_WORKER_EVERY_HOURS`, and a scheduled fire then clones `skills-evals` to read the pace hold, failing when that repository does not exist. Step 27 (base track) told every adopter to create both tasks.
- `impact-report.yml` (daily) mints an App token for `skills-evals` and publishes `usage/weekly-ci.json` to its results branch. Without that repository the mint step fails every day.
- `article-watch.yml` (hourly, an optional feature) fails naming `ARTICLE_WATCH_FEED_URL` until it is configured, and the docs asked the adopter to disable the workflow.

Each red scheduled run also makes `scheduled-run-health.yml` file a `ci` + `agent-ready` issue, which the fleet worker then spends the adopter's Claude allowance on. The kit follows the settings rule it already uses for `SITE_REPO` (no silent default; a value is set in one place; an unset one fails naming it; an explicit `none` turns the thing off):

- **`EVALS_REPO`**, a new repository variable on `_agent-guidance`: `none` or `<owner>/skills-evals`. `fleet-worker-fire.yml`'s Loop worker leg, and only that leg, prints a notice and exits 0 when it is `none`, before the cadence and missing-value checks, and fails naming it when it is unset or malformed. The pace hold now clones the repository `EVALS_REPO` names, not a hard-coded one. `impact-report.yml` gets a first step, `gate`, that decides; every later step waits on its output. A job-level `if:` on `vars` would show the run as skipped; the gate keeps it successful, so `scheduled-run-health.yml` sees a green run.
- **`ARTICLE_WATCH_FEED_URL=none`** skips the run with a notice, before the missing-value check. Unset still fails, and its message now says `none` turns the watch off.
- **Who sets them.** `bootstrap/create-environments.sh` sets `EVALS_REPO` (`none` while `skills-evals` does not exist, `<owner>/skills-evals` once it does, so the evals track's second run at step 37 flips it) and sets `ARTICLE_WATCH_FEED_URL` to `none` only while the variable is not set at all (a feed URL the adopter set is never overwritten). Both are in `REPO_VARIABLES`; `verify.sh`'s `variables` group fails when `EVALS_REPO` is missing or disagrees with whether `skills-evals` exists, and when `ARTICLE_WATCH_FEED_URL` is unset.
- **The Loop worker moves to the evals track.** Step 27 (base) now creates the Fleet worker only. The Loop worker's task and its `LOOP_WORKER_FIRE_URL` and `LOOP_WORKER_FIRE_BEARER` are a step of their own on the evals track, step 41, placed before step 37 (the evals track's `create-environments.sh` run, which flips `EVALS_REPO` to `<owner>/skills-evals`). The order matters: once `EVALS_REPO` names a repo, a scheduled Loop worker fire passes the `none` gate and the cadence check (`LOOP_WORKER_EVERY_HOURS` is set from the start) and then fails while its URL or bearer is unset, and steps 38, 40 and 39 wait on pull request merges, long enough to cross a 00:20 UTC slot. The step needs only the prompt in `docs/routines.md` and the spec in `_agent-guidance` (base), nothing steps 37 to 40 create. Step 24 keeps the eval runner alone, beside step 25 that stores its bearer, so the bearer shown once is not held across the merges. The step count is 41 (27 base, 14 evals) after this fix; step 42 (below) makes it 42 (27 base, 15 evals). `bootstrap/tests/check-steps.py` fails when the step that sets the Loop worker's URL and bearer comes after the first evals step that runs `create-environments.sh`. (The first version of this round folded the Loop worker into step 24, after step 37; review found the red window above.)

The workflow edits are `edits` entries in `export/manifests/_agent-guidance.yml`, each with a `why` starting "kit departure: base-only track; source follow-up proposed". The starter's own `test-fleet-worker-fire.js` and `test-impact-report.js` follow them (two tests added to the first, and its pinned count in `test/run-tests.sh` moves 18 to 20). The same change is proposed to the source, so the edits can be dropped when it lands.

- **`LOOP_WORKER_EVERY_HOURS` is no longer by hand.** `create-environments.sh` now sets it on `_agent-guidance` from `CLAUDE_PLAN` (`loop_worker_hours()` in `bootstrap/lib/common.sh`: 168 on Pro, 24 on Max 5x and Ultra), on every track, with the same registry entry and `verify.sh` check as `FLEET_WORKER_EVERY_HOURS`. One loop fire a week is about 1% of a Pro week at the measured $1.85 a fire, daily is about 2% of a Max 5x week, 24 is the source owner's own setting on Ultra, and a scheduled loop fire is also skipped while the account is ahead of its weekly pace. This supersedes the bullet in the round that listed the loop's values as set by hand and said the kit sets no loop cadence (that round's text stays as written). The other by-hand values need the adopter (fire URLs and bearers come from a routine's API trigger, the `SITE_*` values from their website), and `bootstrap/README.md` now says so for each.

Reverse: delete the "Base-only track" block of `edits` in `export/manifests/_agent-guidance.yml`, the two `REPO_VARIABLES` entries and their `repo_variable_value` cases in `bootstrap/lib/common.sh`, the `create-environments.sh` and `verify.sh` branches for them and their tests, restore steps 27 and 24 and drop step 41 in `bootstrap/steps.json` (and re-run `bootstrap/render-quickstart.py`), restore the docs sentences that name `EVALS_REPO`, and re-run the export.

### Review fixes (2026-11-25)

An independent review, and a sweep of every workflow in the five base starters (parsed with PyYAML, `bootstrap/tests/check-evals-refs.py`), found more that was red for a base-only adopter on GitHub Free, or red until a later step:

- **`_agent-guidance` `ci.yml`, job `checks` (feeds the required `test`)** checked out `<owner>/skills-evals` with no condition, so every pull request and push failed without it; and its eval-protection gate fetched the explorer from skills-evals, so any pull request that touched a guidance section failed closed. A decision step reads `EVALS_REPO` (through `env:`): `none` skips the checkout, runs `check-guidance-coverage.js` without `--skills-evals` and `eval-protected.js` with `--no-evidence`, each with a notice naming what it did not check; unset fails naming it; otherwise both read the repository `EVALS_REPO` names.
- **`acsi-agentskills` `ci.yml`, job `pytest` (feeds `merge-gate`)** ran the same eval-protection gate on every pull request. The same decision step gates it, so `EVALS_REPO` is now also a repository variable on `acsi-agentskills` (`REPO_VARIABLES`; `create-environments.sh` sets it, `verify.sh` checks it).
- **`scheduled-run-health.yml` in `repo-settings`, `acsi-agentskills` and `wsl-automation`** called the reusable at the forty-zero placeholder, so the daily run failed at "Set up job" from the starter merge until step 16. A job `if:` cannot help (the reference is resolved before any job), so the starter ships the caller with no schedule and `regenerate.sh run-health-sha` adds `47 8 * * *` in the same pull request that sets the pin (its `--check` is not done while the schedule is missing). `skills-evals`' copy is unchanged (evals track).
- **`repo-settings.yml`, job `plan`** minted from the settings-read App with no gate, red from the starter merge (step 4) until `create-apps.sh` (step 6) and every Monday between. A first step reads `REPO_SETTINGS_READ_APP_CLIENT_ID`: unset on the weekly `schedule` prints a "not set up yet" notice and the mints, diffs and nudges are skipped, so the scheduled plan reports no drift and no apply runs. On a push or a dispatch it never skips: the mint fails without the App, as in the source, which keeps the plan ungated so that a settings change can never read as "nothing to apply" (a variable deleted after setup still turns every push red). The comment above the job says so.
- **A missing App installation is named where it bites.** Step 7 can now be the adopter's answer, so `drift-report.yml` (a warning: it degrades to public repos) and `dependabot-config-health.yml` (an error; the sweep fails on its own) name an owner with no installation token, https://github.com/settings/installations and `status.sh --unmark 7`. `skills-lock-bump.yml` already named the installation. No response body is printed.
- **`fleet-worker-fire.yml`, both legs, before their routines exist.** The Fleet worker leg failed on its slot from the `_agent-guidance` merge (step 10) until step 27 set its URL and bearer, and step 27 cannot move earlier (its routine needs the cloud environment of step 23); the Loop worker leg could fail the same way once `EVALS_REPO` flipped before step 41 (a hint or a skill text out of order was enough). `create-environments.sh` now writes `FLEET_WORKER_FIRE_URL=none` and `LOOP_WORKER_FIRE_URL=none` only while each is not set at all (the `ARTICLE_WATCH_FEED_URL` rule), and a fire URL of `none` skips that leg with a "not set up yet" notice naming the variable and the step that sets it. The source has no such value. An empty URL still fails naming it, so a variable deleted after setup stays red, and a missing bearer or a failed fire still fails. Steps 27 and 41 overwrite `none`. Step 27 is now a `verify` step: its group, `fleet-worker`, fails while the URL is unset or still `none` and while the bearer secret is missing (names only, the URL compared, never printed). With this, the docs' list of expected failures holds only the push `plan` on the step 4 merge before step 6 (see `repo-settings.yml` below) and the two runs left for a follow-up pull request (end of this section).
- **The `ci` label.** `drift-report.yml` and `repo-settings.yml` file their issues with `gh issue create --label ci`, which fails on a repo without the label; only the run-health audit creates it, later in the day. `create-repos.sh` now creates `ci` with `agent-ready` and `on-hold` (`LABELS`).
- **The session miner and the usage census** (machine jobs, not workflows) clone skills-evals for their own code, and `config/settings.env.example` named the adopter's `skills-evals`, so every daily run on a base machine failed. `SKILLS_EVALS_URL=none` turns both off with a logged notice and exit 0 (the miner in `export/overlay/wsl-automation/scripts/run-session-miner.sh`, the census by an `edits` entry); unset still fails, and the miner's message says `none` is the way to turn it off. The example ships `none`; step 22 says what a base machine schedules on each system (on Linux and macOS, nothing), and a new evals step, 42, sets the URL and runs the first dry run. No script writes `settings.env` (the adopter copies it), so there is no verify check for it.
- **Step 7 could never read done with an ordinary `gh auth login`.** `GET user/installations` answers HTTP 403 to gh's own OAuth token (it takes a GitHub App user token), and the kit keeps no App private key locally to ask as the App. Steps 7 and 34 carry `"by_hand": true`: `verify.sh` keeps the API route when the token can use it; on a 403 it names each App and the repos it needs, points at https://github.com/settings/installations, and passes once `status.sh --mark <id>` has recorded the answer for every such step on the selected track. The gh stub now answers 403 there unless `GH_STUB_APP_USER_TOKEN=1`.
- **`PLAN=paid` on a GitHub Free account** made `create-environments.sh` stop on a bare 403. For a private repo it now says environments there need a paid plan and to set `PLAN=free` in `bootstrap/fleet.env` and run it again (never the response body).
- **`verify.sh --track base` accepts `EVALS_REPO` as `none` or `<owner>/skills-evals`** (finding 2 of the review): the base track checked the exact value, so creating `skills-evals` turned step 8 back to not done until step 37. Unset or malformed still fails naming it; the evals track and `all` check the exact value, so step 37 now confirms the flip.

What each base starter workflow on `schedule`, `push` or `pull_request` does on a base-only setup (`EVALS_REPO=none`, `ARTICLE_WATCH_FEED_URL=none`, `PLAN=free`), once the base steps are done:

| Repo | Workflow | Triggers | With `EVALS_REPO=none` |
|---|---|---|---|
| `_agent-guidance` | `agent-checks.yml` | pull_request, push | reads nothing outside the repo: green |
| `_agent-guidance` | `ci.yml` | pull_request, push | `checks`: no skills-evals checkout; coverage without fixture paths and eval protection with `--no-evidence`, each with a notice; `test` green |
| `_agent-guidance` | `article-watch.yml` | schedule (hourly) | `ARTICLE_WATCH_FEED_URL=none`: notice, exit 0 |
| `_agent-guidance` | `dependabot-auto-merge.yml` | schedule | its own repo's Dependabot PRs only: green |
| `_agent-guidance` | `dependabot-config-health.yml` | schedule | **red daily from step 10 until step 11** drops the `example-site-*` names from `cron_coverage.fleet` (`scripts/dependabot-config-health.js` exits 1 on a name no owner listing returns); green from then on, because the starter's list no longer names `skills-evals` ("Pro plan values and small fixes in the steps") |
| `_agent-guidance` | `drift-report.yml` | schedule | guidance-sync App; files under `ci`, which now exists: green. On the evals track it opens "Unclassified for cron coverage" for `skills-evals` between step 35, which creates the repo, and step 40, which lists it; the next report closes the issue |
| `_agent-guidance` | `fleet-worker-fire.yml` | schedule | Loop worker leg: notice, exit 0; Fleet worker leg: "not set up yet" notice, exit 0, until step 27 sets its URL, then fires |
| `_agent-guidance` | `impact-report.yml` | schedule | gate: notice, publish=false, every later step skipped, run green |
| `_agent-guidance` | `scheduled-run-health.yml` | schedule | its own repo, local reusable: green |
| `_agent-guidance` | `skills-lock-bump.yml` | schedule | **red four times a day from step 10 until step 12, until a follow-up pull request**: `acsi-agentskills` is still the README-only repo `create-repos.sh` made, and `bump-consumer-locks.sh` exits 2 ("no lock generator"); from step 12 it bumps with the guidance-sync App |
| `_agent-guidance` | `sync.yml` | push | guidance-sync App: green |
| `_agent-guidance` | `vendor-discrepancy-alert.yml` | push | reads nothing outside the repo: green |
| `acsi-agentskills` | `agent-checks.yml` | pull_request, push | its privacy scan reads `PRIVACY_DENYLIST` (step 3); green |
| `acsi-agentskills` | `ci.yml` | pull_request, push, schedule | `pytest`: eval-protection gate skipped with a notice; green (the `privacy` job is retired: "The skills registry's `privacy` job is retired") |
| `acsi-agentskills` | `dependabot-auto-merge.yml` | schedule | green |
| `acsi-agentskills` | `scheduled-run-health.yml` | schedule from step 16 | no schedule before the pin; then the audit |
| `acsi-agentskills` | `skill-freshness.yml` | schedule | its own repo: green |
| `acsi-agentskills-private` | `agent-checks.yml` | pull_request, push | green |
| `repo-settings` | `agent-checks.yml` | pull_request, push | green |
| `repo-settings` | `dependabot-auto-merge.yml` | schedule | green |
| `repo-settings` | `repo-settings.yml` | pull_request, push, schedule | `plan`: on schedule, a "not set up yet" notice until step 6; on push or dispatch it plans with the read App (and fails without it); apply jobs skipped on Free (no `REPO_SETTINGS_APP_CLIENT_ID`) |
| `repo-settings` | `scheduled-run-health.yml` | schedule from step 16 | no schedule before the pin; then the audit |
| `repo-settings` | `tests.yml` | pull_request, push | green |
| `wsl-automation` | `agent-checks.yml` | pull_request, push | green |
| `wsl-automation` | `ci.yml` | pull_request, push | green |
| `wsl-automation` | `dependabot-auto-merge.yml` | schedule | green |
| `wsl-automation` | `scheduled-run-health.yml` | schedule from step 16 | no schedule before the pin; then the audit |
| machine | session miner, usage census | daily | `SKILLS_EVALS_URL=none`: logged notice, exit 0 |
| machine | waiting feed (Windows task, every minute) | every minute | `WAITING_FEED_URL=none`: logged notice, exit 0 (see "The waiting feed skips cleanly", below) |

`bootstrap/tests/check-evals-refs.py` fails when a base starter workflow checks out, mints a token for, calls a reusable in, or clones or fetches (a URL in a `run:` script) the eval repository outside a step or job gated on `EVALS_REPO`; its `ALLOW` list names the two steps that gate inside their own script, each tested by `check-workflow-gates.py`, which also runs the new decision, coverage, eval-protection and read-App steps.

Left for a follow-up pull request, and red until it lands: `skills-lock-bump.yml` fails four times a day between steps 10 and 12, on the README-only registry. The other run this section first left red is fixed in "Pro plan values and small fixes in the steps": `_agent-guidance`'s `repos.yml` listed `skills-evals` under `cron_coverage.fleet`, so on a base-only setup the daily `dependabot-config-health.yml` run failed (its script exits 1 on a name no owner listing returns) and the fleet worker attached a repository that does not exist; the starter's list now leaves the name out and `regenerate.sh evals-fleet` adds it. `skills_bootstrap.out_of_scope` still names `skills-evals`, which fails nothing. Left as they are (wrong, not red): `acsi-agentskills`' eval-protection gate checks out `_agent-guidance` at a commit of the source owner's repository (`ref:` in `ci.yml`), which an adopter's copy does not have, so once `EVALS_REPO` names a repository that step fails until `regenerate.sh run-health-sha` sets the ref to a commit of the adopter's repository ("Guidance pins", below).

Reverse: drop these `edits` entries (the "review fix" blocks in `export/manifests/_agent-guidance.yml`, `agentskills.yml`, `repo-settings.yml`, `wsl-automation.yml`), the overlay's `none` branch and its tests, the `acsi-agentskills|EVALS_REPO` and `ci` registry entries, `installs_by_hand` and `by_hand`, the `GH_403_HINT`, the `fleet-worker` verify group (step 27 back to an `ask` check), steps 41 and 42 (restore step 24's Loop worker half), `check-evals-refs.py`, and re-run the export.

## The waiting feed skips cleanly without a feed repository (2026-11-26)

On Windows, `register-tasks.ps1` always registers "Claude Waiting Feed Publish", which runs `scripts/publish-waiting-feed.sh` every minute. The script requires `WAITING_FEED_URL`, the private `waiting-feed` repository that only `create-repos.sh --with-optional` creates, so on a base setup the task failed every minute (the "left as they are" item of "Base-only track runs green"). The kit now applies the same rule as the session miner and the usage census:

- `config/settings.env.example` ships `WAITING_FEED_URL=none` (a manifest `edits` entry on the output), with the real URL as a comment.
- With `none`, the script logs one skip line (`waiting feed: skipped: WAITING_FEED_URL is none, so there is no feed repository to publish to`) and exits 0. The check sits right after the settings are resolved, before the macOS note, the dependency and lock checks, the credentials and curl or git: the skipped run reads no credential and makes no network call. (The shared checkout update that every task entry does first still runs; it is the task-wide mechanism, not the feed's.) `log_line` and the timestamp moved up with it, and the later copy of the block was removed, in three manifest `edits` on the source script, exact for the current pin.
- Unset still exits 2 with the key named in the message, which now ends "set it to none if you have no feed repository". A real URL behaves as before.
- Tests (through the manifest, on `tests/publish-waiting-feed.test.sh`): `none` skips with exit 0, one log line, no curl call and no clone; `none` from the settings file skips too; the unset message; a URL proceeds to the collection step; the example's value.

Every other task the base machine step registers was checked for the same trap (a required URL of a repository a base adopter may not have). None needs it: the task health publish and its `TASK_HEALTH_URL` are left out of the kit (X10, "Re-pin (2026-11-03)"); memory curation's `AGENT_GUIDANCE_URL` and the Codex Cloud sync's `CODEX_CLOUD_GUIDANCE_REPOSITORY` name `_agent-guidance`, a base repo (the Codex tasks are also registered disabled unless `-EnableCodexTasks`); the ccstatusline sync, the WSL memory log and the Docker watchdog read no repository. The Linux and macOS installer schedules only the census, the miner and the feed, and only on request, so the feed there is already opt-in. No `.ps1` changed.

Reverse: drop the "waiting feed" `edits` blocks in `export/manifests/wsl-automation.yml` and re-run the export.

## Step 0 asks for TIME_ZONE while a copy step is open (2026-11-26)

`TIME_ZONE` (PR 121) is not required by `load_config`, so older setups keep loading; only `copy-starter.sh` (`require_time_zone`) refused. `status.sh` therefore showed step 0 done with the key empty, and a first-time adopter first heard of it when step 4's copy refused. Now `status.sh` marks the `config` step not done while `TIME_ZONE` is empty AND any base-track step whose `run` contains `copy-starter.sh` (steps 4, 10, 12, 13) is not done. Its detail is `time_zone_required_message`, the one text `require_time_zone` also prints (the same help: how to find your zone, the tz list). When every such copy step is done the empty key reopens nothing. The evals copy (step 36) is not counted, so a finished base setup with an older `fleet.env` is not reopened; `copy-starter.sh` still refuses there with the same message. `load_config`, `verify.sh` and `preflight.sh` are unchanged, so an older `fleet.env` still loads. An absent key reads the same as an empty one. Tests: `bootstrap/tests/test-bootstrap.sh`, through the gh stub, with no repos and with every base copy step's files present, for an empty, an absent and a set key. Reverse: drop the block before "report" in `bootstrap/status.sh`.

## Re-pin round 24 (2026-11-26): skills-evals past its display config and privacy scan

`skills-evals` moved (`149236748227` → `3a3f6ceda87f`, through `33dc311` and #1178), and so did `_agent-guidance` (`aca2f1a` → `c8cdbd4`, its #655). The daily re-sync would have held it on `export/tests/test_time_zone_shipped.py`: the new `explorer/display.json` named the source owner's time zone, and the allowlisted `explorer/src/core/rules.js` no longer did. 

- **`explorer/display.json` (skills-evals #1176).** The pages read their time zone and issue repos from this file, and `DATA_REPO` is its first repo. `export/patches/skills-evals/display_config.py` ships it neutral:
  - `time_zone` is `UTC`.
  - `issue_repos` keeps, in the source's order, only the repos that name the kit's first owner and one of `kit_repos`. Here that is skills-evals (the data repo, which must come first), `_agent-guidance` and `acsi-agentskills`; the source's fourth repo is not in the kit.
  - The manifest's regenerate step builds the three pages and `dashboard/page/datasets.json` from that file. They now say "the same three repos", and none names the owner's zone, so the four allowlist entries in `test_time_zone_shipped.py` go. A new test there checks the shipped file.

  `bootstrap/lib/time_zone.py` now also writes `TIME_ZONE` into this file's one `"time_zone": "UTC"`, under the same exactly-once rule as the merge window. The pages embed the zone, and the starter's CI (`npm run check`, salient on `explorer/**`) fails when they differ from a build; a scratch copy showed it fail after the zone was written and pass after a rebuild. So `copy-starter.sh` then rebuilds them in the staged tree (`npm ci` and `node build.js`, then `node build.js --check`), removes `node_modules`, and skips the rebuild when `TIME_ZONE` is UTC. The kit had no regenerate task for a file that `copy-starter.sh` changes itself, so the rebuild belongs in the copy step. It needs node and npm only for the skills-evals copy, on the evals track. It runs in step 2c, after the zone write and before `repin.py` (step 2d, #124), which stays last; `repin.py` pins no file the rebuild writes. `export/owner_forms.py` stages the one- and two-owner forms the same way, so its `stage()` runs the same rebuild (`rebuild_explorer`) between `time_zone.py` and `repin.py`; `test_stage_rebuilds_the_explorer_pages_after_the_zone` checks it with stand-in `npm` and `node`. `test-bootstrap.sh` covers it with stand-in `node` and `npm` that record their calls.
- **The privacy scan in skills-evals' required `test` job (#1177).** It fails closed without `PRIVACY_DENYLIST`, as the registry's `privacy` job did until it was retired ("The skills registry's `privacy` job is retired"), so the kit stores the secret there rather than loosening the job. `OTHER_VALUES` gains a skills-evals entry, and the privacy group is track-aware:
  - `set-secrets.sh` skips an evals-track entry while skills-evals does not exist, with one line.
  - Step 35 (create skills-evals) runs `set-secrets.sh --only privacy` again and verifies `values:privacy`.
  - `verify.sh` already filters each entry by `repo_track`, so on the base track `values:privacy` checks the four base repos and never skills-evals, and adding evals cannot undo step 3. The evals track checks skills-evals; both tracks check five.
  - `test-bootstrap.sh` checks the skip, the five writes, and the counts on each track. `docs/skills.md` says skills-evals' job requires the secret like the registry's.
- **Two wording fixes from #125's merge comment.** The repo-settings README edit, `kit_config.py`'s comment and round 23's repo-settings bullet now say that `set-secrets.sh` stores the secret in each repo that reads it, not only in the skills registry. `ENGINE_EDITS` loses its pair with equal old and new text: the engine has imported `os` itself since repo-settings #232, and nothing needed the pair as an anchor.
- skills-evals #1178 pins the explorer and tool tests to a test display file (`explorer/test/display.test.json`) and moves the explorer tests into `explorer/test/suite.js`. Before it, about 22 tests passed only with the owner's zone committed in `display.json`, and that was fixed in the source rather than patched here. The kit's two round-11 edits that split the live pull request URLs, and the names-no-person substitution, now point at `explorer/test/suite.js`, where their text moved unchanged.
- `_agent-guidance` #655 makes the merge-window zone check accept a zone name that Intl renames. The kit's edits on `test/test-base-md-merge-window.js` still apply, and the change ships as exported.
- Step 35's text names `--denylist <the same file as step 3>`, because `set-secrets.sh` keeps no copy of the list. It sets only the missing skills-evals copy and leaves the base repos' copies alone (it is idempotent unless run with `--rotate`).
- The rest of 33dc311 ships as exported: the agent-checks delivery (the CI privacy scan, which only warns), the new privacy tests, and the explorer's zone module.

| Source | Before | After |
|---|---|---|
| skills-evals | `149236748227` | `3a3f6ceda87f` |
| _agent-guidance | `aca2f1a2d5d7` | `c8cdbd4fd31b` |
| agentskills, repo-settings, wsl-automation | as on main | unchanged |
| agentskills-private | `c5b1bc9dfaae` | unchanged |

Reverse: re-pin skills-evals to `149236748227` and `_agent-guidance` to `aca2f1a2d5d7`, point the round-11 edits and the substitution back at `explorer/test/run.js`, remove `display_config.py` and its manifest entry, restore the four allowlist entries, take the `display.json` target out of `time_zone.py` and the rebuild out of `copy-starter.sh`, remove the skills-evals `OTHER_VALUES` entry, the track skip in `set-secrets.sh` and step 35's addition, and re-run the full export.

## Guidance pins (2026-11-25)

After `copy-starter.sh`, three places in an adopter's repos still named a commit of the source owner's `_agent-guidance`, which the adopter's `_agent-guidance` does not have, and no bootstrap script set them:

- `acsi-agentskills` `scripts/cloud-env-setup.sh`, `fleet_pin_commit`: the commit a cloud session downloads the fleet-guidance installer (`.claude/hooks/fleet-memory.sh`) at. The download failed, so every cloud session printed `fleet-guidance: setup skipped` and ran without the guidance.
- `acsi-agentskills` `.github/workflows/ci.yml`, the `ref` of the step "Check out the eval-protection gate". The step runs only when `EVALS_REPO` names a repo, and there the checkout failed on every pull request.
- `wsl-automation` `scripts/sync-codex-cloud-environments.sh`, `fleet_pin_commit` and `fleet_pin_sha256`: placeholders of ones (re-pin round 17), which the docs said to set by hand.

A commit of the adopter's repo cannot be substituted at export or copy time, because it does not exist until the starter pull request is merged. So the two existing `regenerate.sh` tasks that already write such a commit set these too. No task, step or `verify.sh` group is new, and the step count stays 42.

- **`run-health-sha`** writes the `_agent-guidance` default-branch commit it already resolves into the first two places, in the same `acsi-agentskills` pull request that pins the scheduled-run-health reusable (three files). It never writes `fleet_pin_sha256`: `copy-starter.sh` sets that to the digest of the registry's own copy of the installer (`bootstrap/lib/repin.py`), and the registry's tests hold it there. Before it writes anything in any repo, it compares that digest with the installer at the new commit in `_agent-guidance`. If they differ, it stops, changes nothing, and names both files and the first 12 characters of both digests: the two repos came from different versions of the kit, and the fix is `copy-starter.sh` for the older one.
- **`--check`** reads `acsi-agentskills` as current only when the reusable pin and schedule are set, `fleet_pin_commit` is a commit of the adopter's `_agent-guidance` whose installer has the recorded digest, and the gate's ref is a commit of that repo. Each part that fails has its own `NOT DONE` line. Any commit of the adopter's repo passes, not only its newest, so a later bump does not turn step 16 back.
- **`codex-pin`** also sets the third place: `fleet_pin_commit` to the adopter's `_agent-guidance` HEAD and `fleet_pin_sha256` to the installer's digest there, then runs the script's own test as before. `--check` needs both off the placeholder, the commit in the adopter's repo, and the digest matching. The comment the manifest writes above the placeholders now names the task.
- **`bootstrap/lib/guidance_pins.py`** finds and rewrites the places. The gate step is found by parsing `ci.yml` with PyYAML: exactly one step of that name, checking out `<owner>/_agent-guidance`, with a plain 40-hex `ref`. The rewrite replaces the text at the position the parser gives for that one value, so the same commit in another step is left alone, then parses the result and refuses unless the step's ref is the new commit and nothing else in the document changed. The pin lines are matched by shape, exactly one of each. Zero or two of anything is an error that names the file, never a skip. Reading the gate step runs a trial rewrite, so a file the write would refuse is refused at read time, before any repo is touched: one that is not a single YAML document that constructs (an unknown tag, two documents), or whose gate step uses an anchor, an alias or a merge key (the parser's position for an aliased `with` is in another step), or writes a key twice. `gate-try` proves the rewrite to the real commit the same way before the task writes anything; a commit of forty digits is refused there, because YAML would read it as a number.

**Departures from a plain reading of the task.** The drift check runs only when the task is about to write `fleet_pin_commit`. Once that pin is a commit of the adopter's repo with a matching installer, a newer `_agent-guidance` installer does not stop a later run (step 38 runs the task again for `skills-evals`), because the pinned commit still serves the file the digest names. Each part is written only when it is not current, so a pin the adopter bumped by hand is not overwritten.

**Not covered.** `_agent-guidance`'s `docs/codex-cloud.md` shows the same two pin lines in a recipe that a Codex user pastes into an environment by hand. `repin.py` keeps its digest right; its `fleet_pin_commit` is still the source's, and the block's own comment says how to bump it. It is documentation in the repo the commit belongs to, and it stays as exported. (Superseded by "An adopter's own cloud allowlist, zone and Codex pin" below: the starter now ships that commit as forty zeros.)

`export/tests/test_guidance_pins.py` runs the locators over the kit's own `starter/agent-skills` and `starter/wsl-automation` trees, so a source change that moves or reshapes a pin fails at re-sync time, and holds the kit's two copies of the installer to one digest. `bootstrap/tests/test-bootstrap.sh` covers the tasks end to end on the copied starters.

Reverse: restore `task_run_health_sha`, `task_codex_pin` and the header comment in `bootstrap/regenerate.sh`, delete `bootstrap/lib/guidance_pins.py` and `export/tests/test_guidance_pins.py`, restore the comment text in the `wsl-automation` manifest's fleet-pin edit, re-run the export, and restore the docs (`docs/generated-files.md`, `docs/machine.md`, `export/REGENERATE.md`, steps 16 and 17).

## Re-pin of the private registry (2026-11-26)

The daily re-sync never moves `agentskills-private` (its source is private), so this re-pin is by hand: `export/manifests/agentskills-private.yml` moves from `c5b1bc9` (2026-10-29) to `f5bda10`, the source's main, 152 commits later. Every other pin is unchanged; the re-sync job owns those. The export ran with every source checked out at its pin, so `library/` was regenerated too and did not change (it takes nothing from this source).

Of the 24 files the `include` list named, 17 changed at the source and two were deleted. The list now drops `.claude/hooks/fleet-guidance.md` and `.claude/hooks/fleet-memory.sh`, which the source removed under `_agent-guidance` ADR 0043 (a consumer repo carries neither; the sync deletes them), with the two `regenerate` steps that copied the kit's versions in; `.claude/settings.json` follows the source and no longer registers `fleet-memory.sh`. Two `regenerate` steps add `.githooks/privacy-denylist.py` and `.githooks/privacy-comment-scan.py`, the sync-delivered scanners the agent-checks runner calls (without them it only warned), copied from the kit's own `_agent-guidance` templates so they stay identical to every other starter's.

The source's other additions are its owner's own workflows, hooks and infrastructure, outside the `include` list, so none ships; the owner's skills stay out (X2), and `docs/credential-runbook.md` stays excluded (X3). The files that do ship described some of those parts, so a new patch, `export/patches/agentskills-private/owner_only.py`, cuts them, checking each shape and failing the export when a block moves:

- `agent-checks.yml`: the eval-protection gate (ADR 0034 in the source) and the job's `pull-requests: read`. The gate checks out the owner's `_agent-guidance` and `skills-evals` at the owner's commits, which an adopter's repos do not have, and on the base track there is no `skills-evals` at all, so this required check would fail on every pull request. The kit's private registry ships no skills, so the gate has nothing to protect. The cut parses the whole workflow before and after and refuses unless the only difference is the gate's three steps, named exactly, and the permissions they needed, so a step or a job the source adds after the gate, or a new step that checks out another repo, stops the export instead of vanishing.
- `actions.lock`: the entries of workflows the `include` list leaves out, and the tags only they used. What is left is what `gh actions-lock` writes for the shipped workflow.
- `AGENTS.md`: the repo-specific sections after the starter's marker comment, which describe the left-out parts.
- `README.md`: the paragraphs about the bundle's hooks.

The rest of the source's `agent-checks.yml` change ships (`edited` in the triggers, `verify-actions-lock@v1.2.0`) but one line: an `edits` entry drops the `PRIVACY_DENYLIST` the source now passes to the runner, because no bootstrap script stores that secret in this repo and `bootstrap/tests/check-refs.py` fails on a secret nothing sets. Without it the runner skips the scan with a warning, as before this re-pin (`docs/skills.md` and `docs/guidance.md` name the exception); storing it here (`OTHER_VALUES` in `bootstrap/lib/common.sh`) is a later bootstrap change. The `marketplace.json` and `plugin.json` edits follow the source's new descriptions without its sentence about a hook the kit leaves out, and `plugin.json` loses its `hooks` key. Another edit rewrites `README.md`'s install section, which narrated the owner's history of `setup.sh` (what it used to link), as what the script does for a new setup.

`export/tests/test_private_owner_only.py` holds the shipped tree to all of this by parsing each file (no `infrastructure/`, no plugin hooks, no workflow but `agent-checks.yml`, a lockfile that names exactly the tree's workflows and their tags, no step that checks out another repo), and the patch's cuts to their shapes; against an export without the patch, four of its tests fail.

The other changed files ship as the source has them: `setup.sh` links no skills into the other agent tools' homes and only removes links an older version made (the kit's suite runs it with a scratch `HOME`), `lessons/README.md` documents the day's `DIGEST.md` and the cluster subjects of `new-skill`, `.gitattributes` marks synced tooling vendored, and `dated-phrasing.js` matches the public registry's copy. No other docs page needed a change (`export/doc_review.py` named `how-it-works.md`, `quick-start.md` and `skills.md`, and none describes what changed).

Reverse: set `source_sha` back to `c5b1bc9dfaaec3651ad9cb35f8d04192a126319b`, restore the `include` list, the `regenerate` steps and the description edits, drop the README, `plugin.json` and `agent-checks.yml` edits, remove the `patches` block, `export/patches/agentskills-private/` and `export/tests/test_private_owner_only.py`, restore the two docs sentences, and re-run the export.

## An adopter's own cloud allowlist, zone and Codex pin (2026-11-26)

A walk of the base track as an outside adopter (Claude Pro, GitHub Free) found four starter texts that described the source owner's setup as if it were the adopter's. Each is an `edits` entry or a `regenerate` step in the manifests, with a `why` that starts "kit departure".

- **The cloud environment allowlist** (`_agent-guidance` `docs/reference/network-allowlist-claude-environments.txt`). The source list carries the source owner's usage-sink S3 bucket (ADR 0037; the kit's `acsi-agentskills-private` has no `infrastructure/usage-sink/` stack) and the two owners' websites (`example-site-a`, `example-site-b` after substitution). None is a host an adopter's sessions reach, so the starter drops them. It adds `raw.githubusercontent.com`, which `acsi-agentskills`' `scripts/cloud-env-setup.sh` downloads the guidance installer from. Anthropic's default allowlist holds it ("Committed files from public repositories arrive through `raw.githubusercontent.com`, which the security proxy handles instead. That domain is on the default allowlist", https://code.claude.com/docs/en/cloud-environments, read 2026-11-26), and the list names it so the download keeps working with **Allow package managers** cleared, as the source lists `api.anthropic.com` for the same reason. The sidecar (`network-allowlist-claude-environments.CHANGELOG.md`) gets a kit entry saying so, since a line's reason lives only there. `docs/machine.md` now gives the dialog's current terms (**Limited**, **Allow package managers**) and no longer says the file has a header.
- **Memory curation's trigger time** (`_agent-guidance` `docs/routines/memory-curation.md`). The source names Monday 9:00 AM US Eastern with a `CRON_TZ=America/New_York` line. It is the source owner's explanation, not a file a script reads, so `time_zone.py` does not rewrite it; the starter says to schedule it in the adopter's own zone and keeps the source owner's time as an example.
- **The Codex Cloud recipe's commit** (`_agent-guidance` `docs/codex-cloud.md`). The recipe's `fleet_pin_commit` was the source's commit, which the adopter's repo does not have. The existing `regenerate` step that sets `fleet_pin_sha256` to the kit's hook digest now also writes forty zeros as the commit (exactly one match, or the export fails), which fails closed when pasted; an `edits` entry rewrites the comment above it to say so and how to fill it in. `test_codex_cloud_recipe` still passes: the pair is well formed, and the commit check skips a commit not in history.
- **GitHub's `pull_request_target` date** (`repo-settings` `repo-settings/fleet.yml` and `repo-settings/schema.md`, `acsi-agentskills` `AGENTS.md`). GitHub moved the default block from 2026-11-02 to 2026-12-02: "Starting December 2, 2026, GitHub Actions will block `pull_request_target` events by default in all public repositories" and "Enforcement was previously scheduled for November 2, 2026." (https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2). The present-tense claims follow the new date; `repo-settings`' ADR 0009 keeps the old one, because it quotes the announcement as it stood when the decision was made. The sources now carry the date themselves (`repo-settings` #239, which also fixes its `README.md`, and `agentskills` #203), so round 25 drops these three edits; the fleet's dated-phrasing allowlist entry for the registry's `AGENTS.md` line follows in `_agent-guidance` #659.

`export/owner_forms.py` now stages the two-owner form with `TIME_ZONE=Asia/Kolkata`, a name Node's Intl renames, which `_agent-guidance`'s `scripts/base-md-merge-window.js` accepts since c8cdbd4 (the kit's pin), so the staged copy's own suite exercises that fix.

Reverse: drop the "Third pass" `edits` entries in `export/manifests/_agent-guidance.yml` (round 25 already dropped those in `repo-settings.yml` and `agentskills.yml`), restore the `codex-cloud.md` `regenerate` step to set the digest alone, set `ZONES["two"]` back to `Australia/Adelaide`, re-run the export, and restore `docs/machine.md`'s "Cloud environments" and `docs/settings-and-apps.md`'s `pull_request_target` paragraph.

## The skills registry's `privacy` job is retired (2026-11-26)

`agentskills` #202 removes the registry's own `privacy` CI job, `scripts/check_privacy_denylist.py` and its test, because the required `agent-checks` job already runs the fleet's denylist scan on every change (`_agent-guidance` #652, round 23). `merge-gate` now needs `pytest` and `pytest-windows` only, and `repo-settings` 659105f drops `privacy` from the registry's required checks. The kit's own text follows (the starter follows with the re-pin):

- **Step 3 stays required.** It stores `PRIVACY_DENYLIST`, which the scan in each base repo's `agent-checks` reads, but the private registry's, whose workflow passes no secret. On the base track that scan is now the only check in CI that reads the list on every pull request (on the adopter's machine the pre-push `privacy` check and the write-marker hook read a local copy), and storing the list costs one command. A missing secret no longer blocks anything on the base track: the scan checks nothing and warns. `skills-evals`' required `test` job (evals track) is the one check left that fails closed without it.
- **What the scan does not do that the job did**, as the source's `AGENTS.md` now says: it reads a change's added lines, commit messages and identities, branch name, and pull request title and body, but nothing rescans the whole tree, so a pattern added later checks only later changes, and a run without the secret (a fork's pull request) warns instead of failing. `docs/skills.md` says both, and asks for the list before the first starter pull request, whose scan then reads every file of its starter.
- **Pages.** `docs/skills.md`, "The privacy check" (the heading and its anchor stay, so step 3's link and `set-secrets.sh`'s messages still resolve); `docs/settings-and-apps.md`, the paragraph under the required-checks table (the table row moves with the re-pin, see below); `docs/how-it-works.md`, principle 7. The local command is the source's `ci <base> <head>` with the base given as a commit id, `PRIVACY_DENYLIST_FILE=<path> bash .githooks/agent-checks ci "$(git rev-parse origin/main)" HEAD`: `privacy-denylist.py` takes a base for the added lines only when it is hex (`_SHA_RE` in `_diff_start`), and from a name such as `origin/main` it reads only the last commit's. In a throwaway repo whose first branch commit added an invented pattern and whose second did not, the name base exited 0 and the commit id exited 1. Locally it scans the range's added lines, commit messages and identities; the branch name and the pull request's title and body need `GITHUB_HEAD_REF` and `GITHUB_EVENT_PATH`, so only CI scans them, and the page says so.
- **Scripts and maps.** `set-secrets.sh`'s header and its message for a list with no patterns; `apply-settings.sh`'s list of the registry's checks, which also gains `merge-gate`, missing before; `bootstrap/README.md`'s and `verify.sh`'s note that the secret goes to the registry only (it has gone to every base repo that reads it since round 23); `export/doc-sources.yml`, where `docs/skills.md` now follows what its claims rest on instead of the deleted checker (`.githooks/privacy-denylist.py` for the format, the agent-checks runner's template for `run_privacy_ci`, the registry's `agent-checks.yml`, and `skills-evals`' `ci.yml` for the job that fails closed), and `docs/settings-and-apps.md` follows the runner too; and `test_no_leaks.py`'s note on the list's format. The round 23 and round 24 entries and the base-track table above get a pointer here.
- **Unchanged on purpose.** The agent-checks `privacy` check in `docs/guidance.md` (its table row and paragraph) is a different check with the same name and stays as it is.
- **An existing setup** keeps its registry's `privacy` job and its ruleset's requirement until it takes both changes. `update-kit.sh` changes only the kit's clone; the adopter's repos take a newer starter through `copy-starter.sh` (README.md, "Update your copy of the kit"). Taken in the wrong order, the registry's pull requests wait on a `privacy` check nothing reports, so README.md now says to drop `privacy` from the registry's `required_status_checks` in `fleet.yml` and apply it first: on `PLAN=paid` by approving the `fleet-apply` deployment its merge starts (the unreviewed apply leaves a removed check for the reviewed one), on `PLAN=free` with `bash bootstrap/apply-settings.sh` (step 20), since there no apply job runs. The source merged in that order.
- **A test that would have caught the stale row.** `export/tests/test_required_checks_table.py` resolves the shipped `fleet.yml`, with `skills-evals`' element merged in from `fleet.evals.yml` by `bootstrap/lib/fleet_fragment.py` as `regenerate.sh evals-fleet` does, through the shipped engine's own `load_config` and `resolve_targets`, and fails when a row of the page's `Repo | Required checks` table (parsed with markdown-it-py) differs, naming the repo and both lists. Order is ignored, since GitHub requires a set. It passed against main at 9c8a887, where both still listed `privacy`, and failed when a row was broken on purpose. After the round 25 re-pin it failed on the old row, naming `acsi-agentskills` and both lists, until the row followed. The re-sync runs `export/tests`, so the next source change of this kind holds that source back until the page follows (MAINTAINING.md).

Reverse: restore the `privacy` text in the files above and the `check_privacy_denylist.py` path in `export/doc-sources.yml`, and re-add `privacy` to the table row, which the new test then requires `fleet.yml` to list as well.

## Re-pin round 25 (2026-11-26): the registry's `privacy` job retired, and GitHub's date in the sources

By hand, once the sources had merged (MAINTAINING.md, "By hand": `npm ci` in the `_agent-guidance` checkout and in `skills-evals`' `explorer/`, then `python3 export/export.py`). Every change ships as exported; the only kit changes are the dropped date edits and the pages.

- `agentskills` (`afa3347` → `84d9f6c`): #202 retires the registry's `privacy` job ("The skills registry's `privacy` job is retired" above): `ci.yml` loses the job, and `merge-gate` needs two jobs instead of three; `scripts/check_privacy_denylist.py` and its test go; `AGENTS.md` ("Privacy: invented data only"), `README.md`, `docs/one-way-doors.md`, ADR 0013's status line and `scripts/test_ci_workflow.py` follow. #203 gives GitHub's moved `pull_request_target` date in `AGENTS.md`, so the kit's edit for that line goes.
- `repo-settings` (`b63c70a` → `83830a6`): #237 drops `privacy` from the registry's required checks in `fleet.yml` and in `tests/test_repo_settings.py`; #239 gives the date in `README.md`, the `fleet.yml` comment and `schema.md`. The kit's two edits for the last two go, and `README.md`, which the kit had not edited, now says 2026-12-02 too. ADR 0009 keeps the old date, as before.
- `_agent-guidance` (`c8cdbd4` → `cdee281`): #658 rewords `sync.sh`'s log line for a platform consumer (and its test in `test/run-tests.sh`); #659 moves the dated-phrasing allowlist entry for the registry's `AGENTS.md` line to "repos from 2026-12-02". The export rebuilds every starter's `.githooks/` from the exported template, so all seven copies of the allowlist say it, and none is held at the old date by a consumer repo's own copy.
- `skills-evals` (`3a3f6ce`), `wsl-automation` (`970c586`) and `agentskills-private` (`f5bda10`) stay. No shipped `.ps1` changed, so no Pester run was needed.
- No new skill or guidance section, so `bootstrap/content-catalog.json` is unchanged.
- **Pages to review** (`export/doc_review.py --base HEAD` on the regenerated tree): `docs/settings-and-apps.md` (the registry's row loses `privacy`, which `test_required_checks_table.py` required; the paragraph under it changed in the retirement commit; its date paragraph already said 2026-12-02); `docs/skills.md` ("The privacy check" follows the registry's new `AGENTS.md`, in the retirement commit); `docs/how-it-works.md` (principle 7, in the retirement commit). No change needed: `docs/before-you-start.md`, `docs/generated-files.md`, `docs/traps.md` and `docs/week-to-week.md` say nothing about the registry's checks or the date; `docs/quick-start.md` is generated from `bootstrap/steps.json`, whose step 3 still fits; `docs/guidance.md` describes neither the platform-consumer log line nor the allowlist entry.
- **Found, not fixed** (source text the kit ships as exported): the delivered `privacy-denylist.py`'s docstring (the `_agent-guidance` template and every `.githooks/` copy) and the write-marker hook's comment (both copies) still say the list's format is the one the registry's `scripts/check_privacy_denylist.py` defines, and so does `skills-evals`' `scripts/mine_sessions.py`. The format is unchanged, so they mislead only about where it is written down. The registry's ADR 0013 body and `skills-evals`' ADR 0015 cite the script as history.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `c8cdbd4fd31b` | `cdee2813e025` |
| agentskills | `afa3347671f2` | `84d9f6cc7855` |
| repo-settings | `b63c70a5e0e9` | `83830a6042aa` |
| skills-evals | `3a3f6ceda87f` | unchanged |
| wsl-automation | `970c586f525b` | unchanged |
| agentskills-private | `f5bda1091249` | unchanged |

Reverse: re-pin each source to its "Before" sha, restore the three "Third pass" date edits in `export/manifests/repo-settings.yml` (two) and `agentskills.yml` (one), re-run the export, and put `privacy` back in the registry's row of `docs/settings-and-apps.md`.

## Re-pin round 26 (2026-11-27): the label-only repos take the secrets fan-out

Held back by the daily re-sync (`repo-settings` broke the export and its starter tests); fixed by the re-sync fix routine, only `repo-settings` moved.

- `repo-settings` (`c2bbdaf` → `50b56e5`): the three example-site-platform repos in `fleet.yml` now say `manage: ["labels", "secrets"]` instead of `["labels"]`, and the engine accepts no other surface for them (ADR 0020 addendum, #241). The workflow's two label-leg token mints gain `permission-secrets: write`, and both label apply steps get `PRIVACY_DENYLIST`, so four apply steps hold the value, not two. Ships as exported.
- The kit's patch `export/patches/repo-settings/kit_config.py` follows: the test anchor for `by_value` and its replacement use `("labels", "secrets")`; the fan-out value cut now expects four steps (`FANOUT_VALUE_COUNT`), the same value the kit still passes to none; a new test edit has `test_the_cms_apply_step_gets_the_fanned_out_value` assert the kit's label-only step has no `PRIVACY_DENYLIST`.
- The manifest's `repo-settings.yml` test edits that selected the label-only rows by `manage == ["labels"]` select `["labels", "secrets"]`, and one new edit has `test_real_fleet_resolves_and_only_three_repos_are_label_only` expect the `labels` surface alone in `effective`, since the kit's `fleet.yml` declares no default secret.
- The other sources stay. No shipped `.ps1` changed, so no Pester run was needed. No new skill or guidance section.
- **Pages to review** (`doc_review.py --base HEAD`): `docs/traps.md` and `docs/week-to-week.md` name the changed `fleet.yml` and workflow only generally; no statement on them became wrong, so neither changed.

| Source | Before | After |
|---|---|---|
| repo-settings | `c2bbdaff3f0e` | `50b56e5790b7` |
| others | unchanged | unchanged |

Reverse: re-pin `repo-settings` to its "Before" sha, restore the `("labels",)` text in `kit_config.py`, `FANOUT_VALUE_COUNT = 2`, drop the two new test edits, put `[\"labels\"]` back in the manifest's test edits, and re-run the export.

## Walk 3: an outside adopter's own identity and the printed commands (2026-11-26)

A third walk as an outside adopter (Free plan, Claude Pro, base track) reached every base step (`verify.sh --track base`: 56 passed, 2 skipped, as expected on Free). Each finding below was confirmed on main first; none was dropped.

- **The kit's commits carried git's own identity.** `bootstrap/lib/pr.sh` committed the starter and regenerate pull requests with the machine's global `user.name` and `user.email`, so an adopter's real name and email went into public history, and once the denylist named them, every such commit was flagged ("identity: pattern #1"). `open_pr` now commits as `OWNER_NAME <id+login@users.noreply.github.com>` (`kit_git_identity` in `lib/common.sh`, the id and login from `gh api user`; `fleet.env` already has `OWNER_NAME`, so no key is added), as author and committer, and its dry run names that identity. `preflight.sh` warns when git's global identity is missing or not a noreply address, or matches the local denylist, and prints neither the identity nor a pattern. `docs/skills.md` ("The privacy check"), step 3 and README.md's update section tell the adopter to use the same identity for their own commits. `create-repos.sh`'s README and results-branch commits go through the API, where GitHub records its own data for the account (the profile name and the commit email) unless the request names an author and committer; they now name the same identity. Commits GitHub makes itself, such as a merge in the browser, still take the profile name and commit email, so "The privacy check" tells the adopter to keep the email private and make the profile name the handle or empty, and README's update section says to close and redo a kit pull request opened before this change and not yet merged. `open_pr` also refuses a branch holding a commit authored or committed under another email than the kit's (GitHub's own `noreply@github.com` committer allowed), naming the command that deletes it, so a branch an older kit pushed is never reused.
- **Two scripts the steps print without `bash` were not executable** (`regenerate.sh`, `apply-settings.sh`: 100644, "Permission denied", exit 126). Both are 100755 now, and `export/tests/test_printed_scripts_executable.py` reads every step's run text (markdown-it-py) and status.sh's own hints and checks each script's mode in the git index.
- **`set-secrets.sh`, a line that matches only `OWNER_NAME`:** no login form matched, so the list holds that name private, which means it is likely a real name. The refusal now also says to set `OWNER_NAME` to a public handle (it is written into public plugin manifests and notices) and keep the line.
- **The local denylist's path.** The pre-push check, the write-marker hook and the session miner read `~/.config/privacy-denylist.txt` (or `PRIVACY_DENYLIST_FILE`), so step 3's example and run text now use that path and say why, and `install-machine.sh` warns while it is missing. `export/tests/test_denylist_path.py` holds the page and step 3 to the default it reads from the shipped checker's AST. The local scan command in `docs/skills.md` drops its `PRIVACY_DENYLIST_FILE=<path>` prefix, since it reads that same file.
- **`set-secrets.sh --dry-run` checks the `--denylist` file** as the real run does, so the dry run `/adopt` shows first refuses what the real run refuses. It never prompts for a path.
- **Pull request URLs.** `run_write_stdin` kept `gh pr create`'s stdout from the user; it now keeps it in `RUN_OUT`, and `open_pr` prints the URL.
- **`--track` in hints.** status.sh's `--mark` hint and verify.sh's installation hint carry the track they ran on (`track_arg`), so a hint run as printed stays on that track, and the `/adopt` and `/adopt-evals` skills' `--mark` commands name it too.
- **Smaller ones.** status.sh's "Run:" line fills `<you>` with `OWNER`. `update-kit.sh --dry-run` counted the save of `starter/` it listed. `docs/routines.md` gave memory curation's project task as Monday 14:00 UTC, the source owner's time, while the spec the kit ships says Monday morning in `TIME_ZONE` (the export edit in "An adopter's own cloud allowlist, zone and Codex pin"); the page now says the same. The settings example's `WSL_AUTOMATION_AGENT_OWNER_ROOTS=~/src` is the source's value, while `install-machine.sh` clones into `~/repos` (as `LESSONS_CLONE` in the same file says), so a new `edits` entry in `export/manifests/wsl-automation.yml` makes it `~/repos`, and a second one makes the README's prose example agree. `docs/guidance.md` gave the guidance merge window as Monday 17:00 to 19:00 UTC, the source owner's; the shipped `scripts/base-md-merge-window.yml` takes the adopter's `TIME_ZONE` (noon to 2 PM), and the page now says so.

Reverse: drop the two `edits` entries, restore the two modes, and revert `bootstrap/lib/pr.sh`, `bootstrap/lib/common.sh` (`kit_git_identity`, `track_arg`, `RUN_OUT`), `create-repos.sh`, `preflight.sh`, `set-secrets.sh`, `install-machine.sh`, `status.sh`, `verify.sh`, `update-kit.sh`, the two skills, step 3's run text, and the pages, then remove the two tests and their bash assertions.

## Free walk follow-ups (2026-11-27, after acsi-kit PR #139)

The real walk on GitHub Free (PR #139) left four kit behaviors documented as expected. Each is fixed here so a later adopter does not hit it.

### Vendor notes ship empty

`_agent-guidance`'s `docs/reference/agent-claude-code.DISCREPANCIES.md` and `agent-codex.DISCREPANCIES.md` hold the source owner's findings on Claude Code and Codex, and `docs/reference/vendor-issue-drafts/` the owner's drafts of vendor issues. Merging the starter pull request (step 10) ran `vendor-discrepancy-alert.yml`, which opened one "Vendor discrepancy" or "Vendor issue draft ready" issue per entry in the adopter's repo (three on the walk): the owner's follow-ups, not the adopter's.

- `export/patches/_agent-guidance/vendor_notes.py` keeps each DISCREPANCIES.md through its `## Entries` heading (the title, "How to add an entry" and the fenced template, which the alert script never reads as an entry) and adds "None yet." It removes every draft and writes a `README.md` in the drafts folder, which the alert script skips by name, so the folder the process doc names still exists.
- A link elsewhere to an entry's anchor loses the anchor and gains a note that the entry is in the source repo's copy (`docs/evidence/codex-memory-129.md` linked the `/import` entry; its sentence stays as the owner's history). A link to a removed draft stops the export.
- `test/test-discrepancy-alert.js`'s two "regression — the real ..." tests asserted the owner's entries; they become one test that the shipped files keep their heading and template and parse to no entries. The patch finds them by their title prefix, so a new owner entry does not hold back a re-pin.
- `export/tests/test_vendor_notes.py` covers the patch and holds the committed starter to empty notes and a README-only drafts folder.

Reverse: delete the patch, its manifest entry and its test file, and re-run the export.

### First starter pull requests pass the diff gates

The gates that judge a pull request by comparing it with its base branch were red on the kit's own starter and regenerate pull requests, where the base holds only the README `create-repos.sh` wrote or settings not applied yet. Each now passes in that case, with a line saying why, and judges every later pull request as the source does. None of the three has a path filter added; the two in required checks (`checks`/`test` and `pytest`) still run and report success.

- **`_agent-guidance`'s touch gate** (`scripts/check-guidance-touch.js`, in `checks`): `export/patches/_agent-guidance/first_starter_pr.py` makes it exit 0 when neither the merge-base nor the base tip has `agents-md/eval-coverage.yml` and the merge-base has no `agents-md/base.md`. A base with either file goes through the source's logic, B1's pre-manifest fallback included. A case in `test/run-tests.sh` (GROUP_self_hosted) covers the first copy and an edit on top of it, which still fails.
- **The registry's skill gates** (`scripts/check_skill_gates.py`, in `pytest`): `export/patches/agentskills/first_starter_pr.py` makes `run()` return 0 when neither the merge-base nor the base tip has a SKILL.md or PURPOSE.md under `plugins/` or a `docs/skill-impact.md`. The tip check (like the touch gate's) keeps a branch cut from the README-only base before the starter merged, and opened after, under the gates. Four tests in `scripts/test_check_skill_gates.py`: the first copy passes, an edit after it fails, a base with only the impact file is judged, and so is that stale branch.
- **`repo-settings`' `drift` job** (advisory, not required): before step 20 applies `fleet.yml`, every repo differs from it, so every `repo-settings` pull request was red (sha pinning, vulnerability alerts, security fixes, the `agent-authored` label on the walk). An `edits` entry in `export/manifests/repo-settings.yml` makes the "Drift report" step also plan the base branch's `fleet.yml` (fetched by `BASE_SHA` from `env`) and run `scripts/drift_this_pr.py` (overlay), which fails only on drift the base's plan would not make; an advisory never fails, as in `diff`. A base with no `fleet.yml` passes with a notice. The base is planned with the base's own `scripts/repo_settings.py`, so drift that an engine change brings counts as the pull request's (a review found that planning both with the head's engine hid it). A base that cannot be fetched, has no engine, or cannot be planned fails on every drift, as before. A second edit fixes the summary step's comment, which said drift is always red there. The job's summary step still shows every change. `tests/test_drift_this_pr.py` (overlay) runs the script and the step's own script from the parsed workflow with `diff` stubbed and a real base commit.

Reverse: delete the two patches and their manifest entries, the `edits` entry and the two overlay files, and re-run the export.

### No retired plugin names in an adopter's settings

The registry's `setup.sh --owner-machine` writes `false` for each plugin of the registry the source owner retired (`RETIRED_PLUGINS`, the registry's ADR 0013), so a machine converged under the old names never loads each skill twice. An adopter never had that registry, and on the walk their `~/.claude/settings.json` got five entries for `@retired-agentskills` and `@retired-agentskills-private` plugins that never existed for them.

- `export/patches/agentskills/no_retired_plugins.py` reads the tuple from the convergence block's AST and ships it empty, with a comment saying why. Which names are retired is the source's own list, so a re-pin that adds a name empties it too, and a source without the list stops the export.
- The two tests that asserted the names are written become two that assert none is written and that an entry a machine already has is left alone (found by name in the test file's AST).
- The `@synced` and the Linux `acsi-non-coding-local` `false` entries stay: they switch off copies of the adopter's own plugins (the claude.ai account's synced copy, and the per-OS policy), not the source owner's history.
- `export/tests/test_no_retired_plugins.py` covers the patch and holds the committed `setup.sh` to an empty list.

Reverse: delete the patch, its manifest entry and its test file, and re-run the export.

### The sync waits for an unfilled repo

`create-repos.sh` makes each fleet repo with one README ending in a marker line, and `copy-starter.sh` replaces that README while it is unchanged but refuses to overwrite any other file that differs on the default branch. Step 10 merges `_agent-guidance` before steps 12 and 13 copy the registries and `wsl-automation`, so the sync's first runs reach repos that hold only that README. Once the `guidance-sync` App has `workflows: write` (PR #139) the sync could deliver there first (AGENTS.md, CLAUDE.md, the agent-checks workflow and more), and the copy step would then refuse those files. Not yet seen on a real account; the walk's sync failed for want of the permission before it could.

- `export/patches/_agent-guidance/unfilled_repos.py` makes `scripts/sync.sh` skip a repo, right after cloning it, while its `README.md` carries the marker line (`grep -qxF`, a whole-line match), counted as skipped with a line naming the copy step, and saying to delete the line from a repo set up by hand or with no starter (the optional `waiting-feed`, which is not a fleet repo the App is installed on), in a real run and a dry run alike. The marker is the kit's own, so the source owner's fleet is unaffected.
- `test/run-tests.sh` (GROUP_sync) gains `test_sync_skips_unfilled_kit_repo`: an unfilled and a filled repo side by side; the unfilled one's refs do not move, the filled one gets AGENTS.md, and the run reports "1 synced, 1 skipped, 0 failed". It failed 4 of its 8 assertions against the source's `sync.sh`.
- `export/tests/test_unfilled_repos.py` holds the marker equal to `bootstrap/lib/common.sh`'s `GENERATED_README_MARKER`.
- An `_agent-guidance` copied from an older kit has the old sync; `docs/settings-and-apps.md` keeps the `--force` advice for that case.

Reverse: delete the patch, its manifest entry and its test file, and re-run the export.

## Re-pin round 27 (2026-11-27): round 26 by hand, both held sources to their heads

The re-sync after #143 closed round 26's pull request (#140) as stale, because `repo-settings` had moved past its pin, and held back `_agent-guidance` too; the fix routine opened no new pull request (its branch name was #140's). This round, by hand, carries round 26's commit and moves both sources to their current heads.

- `repo-settings` (`50b56e5` → `82c810d`) and `_agent-guidance` (`e227092` → `cc29768`): each source's only change is Dependabot's bump of `actions/create-github-app-token` from `v3.3.0` to `v3.4.0`, in its workflows and `actions.lock`. Ships as exported.
- The kit's anchors follow: `_agent-guidance.yml`'s `actions.lock` edit (the left-out parity workflow's entry, P3) names `v3.4.0`, and `repo-settings.yml`'s four base-only-track edits of the plan job's mints name `v3.4.0`.
- `docs/generated-files.md`, "Example repos in fleet.yml", names the rows as `manage: ["labels", "secrets"]` (round 26's `fleet.yml`). The other pages `doc_review.py --base origin/main` listed name the changed workflows, `fleet.yml` and the engine only generally; no statement on them became wrong.
- The other sources stay. No shipped `.ps1` changed. No new skill or guidance section.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `e2270923ab44` | `cc2976802320` |
| repo-settings | `c2bbdaff3f0e` (main; round 26 moved it to `50b56e5`) | `82c810d5e674` |
| others | unchanged | unchanged |

Reverse: revert this round's commit and round 26's, and re-run the export.

## Re-pin round 28 (2026-11-29): `_agent-guidance` and `skills-evals` to their heads

The daily re-sync held back `_agent-guidance` and `skills-evals`. This round moves both to their current heads and re-exports.

- `skills-evals`: the source added `test/issues/test_issue_defbox_opaque.py`, which opens the Explorer's definition boxes in a real Chromium, so its `ci.yml` now pins `playwright==1.65.1` and installs Chromium, and `scripts/dev_setup.sh` does the same. The Explorer page, dashboard and tool pages and `explorer/template/base.css` also changed. Ships as exported; no edit or patch needed to follow.
- `_agent-guidance`: no shipped starter file changed at the new pin. Only the manifest pin moves.
- `doc_regions.py --write` reported every region current. `doc_review.py` listed `docs/routines.md` and `docs/skills.md`; they name the changed pages and workflow only generally, so no statement became wrong.
- No shipped `.ps1` changed. No new skill or guidance section.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `9f92a6d8c3d4` | `825fe6299adf` |
| skills-evals | `811d32a6c316` | `80eb53c71c23` |
| others | unchanged | unchanged |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 29 (2026-12-09): `wsl-automation`, with the loop status publisher left out

`wsl-automation` moves from `7e7707d` to the head of its pull requests that add an optional "Loop Status Publish" task (`scripts/publish-loop-status.sh`, registered by its own script `scripts/register-loop-status-task.ps1`, per user and without an elevated prompt). The task writes the status file the source owner's AI Usage dashboard collector reads, by running a script of the owner's skills-evals loop. An adopter has neither, so it is left out like the task health publish.

- **Excluded:** `scripts/publish-loop-status.sh`, `tests/publish-loop-status.test.sh`, `scripts/register-loop-status-task.ps1` and `tests/LoopStatusTask.Tests.ps1`.
- **No patch to the task installer or its tests:** `register-tasks.ps1`, `Set-WslAutomationScheduledTasks.ps1` and `tests/Tasks.Tests.ps1` do not know the task, so `patches/wsl-automation/tasks_installer.py` and `pester_tests.py` are unchanged.
- **`patches/wsl-automation/docs.py`:** the README's loop status section, its two table rows go (the install steps are replaced wholesale, so the line that points at the section goes with them).
- **Manifest edits:** the ShellCheck list and the Linux-job step block in `ci.yml` name the new files in their old text, and `config/settings.env.example` loses the task's optional keys block (their only reader is the excluded script).
- **Not changed for adopters:** the exported `register-tasks.ps1`, `Set-WslAutomationScheduledTasks.ps1` (apart from a comment the source reworded), `settings.env.example` and README equal what the starter already had. The source's other changes since the pin (#141, #142, #143: `AGENTS.md`, an evidence note, the dated-phrasing hook, `skills.lock` and that comment; #144: the census script's optional usage-events mirror, with its README text, settings keys and test) ship as exported.
- No new skill or guidance section.

Reverse: revert this round's commit and re-run the export.

## Re-pin round 30 (2026-12-09): `skills-evals` to its head, with the usage feed port's pinned copy left out

`skills-evals` moves from `f797736` to `2aa7f4c`: the usage feed publisher and its check (#1277), the account week and the guard's unlisted-reset handling (#1276), the Explorer's zone module (#1275), spend week rows that name their table (#1278), and the changes since the round 28 pin. Nothing else moves; `_agent-guidance` and the other sources stay at their pins.

- **Excluded:** `test/fixtures/ports/usage-feed/` and `test/issues/test_issue_usage_feed.py`. The folder is the pinned schema and fixtures of the owner's usage dashboard feed port, and every test in the module reads it. The substitution rules rewrite the fixtures' invented session id (it reads as a token), so the copy would no longer match the port, and an adopter has no dashboard reading the feed. The block's builder and checker (`harness/usage_feed.py`, `scripts/usage_feed_check.py`) ship whole, since `harness/run_eval.py` imports them. The exclude lands with this pin because an exclude that matches nothing fails the export. `test/fixtures/ports/meter-latest/` ships as exported.
- **Dropped:** the `removed_tests.txt` line for `test_test_canary_is_not_said_to_be_covered_by_the_propagation_arms`, which the source deleted (the line named a test that no longer exists, and a removal that matches nothing fails the export).
- **New substitution:** the name of the session miner's stored-record filter function in `scripts/mine_sessions.py` spelled the owner's first name; the rule gives it the owner wording (`_is_not_the_owner`), in that file only.
- **Leak scan allowances:** the harness, its cross-check notes and the arm-hardening tests name the CLI's plugin store file for the agents-md plugin, whose `@` reads as an email address. `export/tests/test_no_leaks.py` lists the five hits by file.
- **No change needed:** `standing_budget.py` still matches, because the substitution rule that renames the budget test to `test_the_committed_budget_is_the_standing_cap` runs before the patch. The dashboard build test's "Waiting on the owner" edit still matches.
- `library/` follows the new pin: the dependency-updates guidance item gains its `dependabot-own-actions` fixture and a changed scheduled-rows fragment, and the subagent-delegation and `disarm-inherited-reach` fixtures change. The export does not check `library/` in CI (its check leaves out the private source), so this round was written by exporting every public source and writing `library/`.
- `doc_regions.py --check`: every region current. `doc_review.py` listed pages for the workflow, README and budget comment changes; none states anything that became wrong (the budget change is a reworded comment, and the standing values stay 30 and 80).
- No shipped `.ps1` changed. No new skill or guidance section.

| Source | Before | After |
|---|---|---|
| skills-evals | `f797736bcb27` | `2aa7f4c9437c` |
| others | unchanged | unchanged |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 31 (2026-12-09): `skills-evals` and `wsl-automation` to their heads

`skills-evals` moves from `2aa7f4c` to `4cb3172`: locked spend weeks (#1280), the account checks and the Explorer's account section (#1281), and the pricing modes with the usage-weights table index (#1282). `wsl-automation` moves from `df1c1a2` to `48575e6`: the usage census publishes `checks/account.json` when `ACCOUNT_EXPORT_DIR` and `ACCOUNT_FEED_NAME` are both set (#146, #148).

- **Removed tests:** two tests of `test_issue_account_checks.py` (`SharingTests`) read the usage feed port's pinned fixtures, which round 30 left out, so `removed_tests.txt` lists them. The rest of the module and the new `test_issue_pricing_modes.py` ship as exported.
- **Ingest workflow:** `routine-eval-ingest.yml` gains #1280's fetch of the results branch and its `--results-ref` argument as exported; no substitution was needed (`persistent/eval-results` is a fleet-wide branch name the starter already uses), and it only acts on a spend branch.
- **Inert without settings:** the census's account checks run only with both `ACCOUNT_EXPORT_DIR` and `ACCOUNT_FEED_NAME` set (no default for either; the example file ships them commented out), so an adopter sees no change until they set both. The new account scripts and fixtures ship, but nothing runs them otherwise.
- **No change needed:** every manifest edit and patch still matches exactly once. `library/` is unchanged by this pin (written by exporting every public source). No shipped `.ps1` changed. No new skill or guidance section.

| Source | Before | After |
|---|---|---|
| skills-evals | `2aa7f4c9437c` | `4cb31725841d` |
| wsl-automation | `df1c1a21b7fd` | `48575e6e4b01` |
| others | unchanged | unchanged |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 32 (2026-12-09): all five public sources to their heads

`_agent-guidance` moves from `825fe62` to `58d363e`, `agentskills` from `c74a35d` to `30bd7f5`, `repo-settings` from `8f16012` to `e1e7e81`, `skills-evals` from `4cb3172` to `62f82e6` and `wsl-automation` from `48575e6` to `515a0bc`. `agentskills-private` stays at its pin (its `source_sha` and `include` are the owner's to change by hand). The daily re-sync was held back on these heads (https://github.com/Adam-S-Daniel/acsi-kit/issues/150), so this round follows them together, by the fix routine's steps (`export/FIX-ROUTINE.md`).

- **`_agent-guidance`, the base-only track now ships in the source:** the source added `EVALS_REPO` (the Loop worker's fire, the impact report, their tests) and `ARTICLE_WATCH_FEED_URL` (the article watch) itself, so the kit's edits for both are dropped. The kit keeps only its own "fire URL of `none` means not set up yet" edit on `fleet-worker-fire.yml`, with its first anchor moved to the source's reworded `EVALS_REPO` comment. The kit's `ci.yml` and `agentskills` edits for `EVALS_REPO` stay: the source does not carry them.
- **`_agent-guidance`, the `captures-cause` check is not shipped:** it refuses a commit whose `Captures:` trailer does not say who chose the target, and it serves the owner's evals dashboard, which counts those trailers. `patches/_agent-guidance/blank_content.py` removes the check whole from the runner (its comment block, function, and the pre-push and CI calls), and `machinery_tests.py` removes its test, its test-group entry and its name from the lane test's expected pre-push check list. `blank_content.py` also drops the descriptions of the checks the kit's runner does not record from `templates/agent-checks/descriptions.yml` (new in the source: one plain sentence per check, shown by the owner's explorer, with a gate that fails on a line naming no check), and the `rules-dir` library item puts its line back with the check.
- **`_agent-guidance`, the `action-release-age` check ships:** a CI check that refuses a pull request pinning a third-party GitHub Action to a release under 7 days old (and refuses when it cannot check). It is generic, so it ships as exported and `docs/guidance.md` gains its row in the checks table.
- **Excluded, an owner-only routine (owner decision, 2026-12-09):** `docs/routines/lockfile-weekly-check.md` names the owner's other repos, so it is left out the way `docs/routines/fleet-health-audit.md` is. Nothing links to it.
- **Excluded, the owner's own experiment (owner decision, 2026-12-09):** `experiments/trimmed-guidance/` holds the owner's temporary test of a trimmed guidance file on his own sessions, with a schedule (`make_schedule.py`, `schedule.json`) that fixes his time zone, `America/New_York`. Adopters live in any zone, and `export/tests/test_time_zone_shipped.py` bars the zone as a setting, so the folder is not shipped.
- **`agentskills`, the experiment's reader is stripped (owner decision, 2026-12-09):** the plugin's `hooks/fleet-guidance/on-session-start.sh` and `scripts/cloud-env-setup.sh` carry the code that reads that schedule (the day in `America/New_York`, the per-session arm draw, an arm log, and a per-session arm hook the setup script writes and registers in `settings.json`). It is the owner's trimmed-guidance experiment and ends on its own, so neither the zone nor a `TIME_ZONE` setting is wanted: `patches/agentskills/strip_trimmed_experiment.py` removes the code whole, by exact text that must match once, and the tests that drove it (`test_fleet_guidance_hook.py`, `test_generate_skills_lock.py`). What stays is the fetch of base.md at the head of main, its bundled fallback, and the resume and fork rule (`--keep-installed`), which are not part of the experiment. `bootstrap/lib/time_zone.py` gets no new target. The ADR in `docs/decisions/0023-...` keeps describing the experiment as source history.
- **`agentskills`, two new skills not shipped (as `fan-out-triage` was):** `scheduled-task-setup` (the owner's rules for his claude.ai scheduled tasks and cloud environments) and `audit-by-tracing` are excluded until the owner tiers them. Their eval fixtures in `skills-evals` ship like `fan-out-triage`'s.
- **`agentskills`, cloud-safety hooks:** the plugin gains two `PreToolUse` hooks (`hooks/cloud-safety/`) that refuse an agent switching off a scheduled task and putting a secret in a cloud environment's variables. They are generic and ship as exported. `patches/agentskills/blank_registry.py` follows the plugin description the source reworded to name them, in the kit's neutral wording.
- **`skills-evals`, anchors moved:** `owner_links.py` (the retirement script's motivation line now ends its issue link at `): ` with the cell count on the next line) and `retirement_exempt.py` (the source now takes the verdict inside a `try` for a dead-check refusal, so the exempt-skill return follows `mode = mode_of(gates)`). Each edit does what it did.
- **`skills-evals`, `dashboard/build.py` reads the standing-yes log in UTC (owner decision, 2026-12-09):** `STANDING_YES_ZONE` was `America/New_York`, the owner's zone, for the dates he types into his log. The feature is generic, so the zone is `UTC`, the kit's neutral zone, through `edits` in `skills-evals.yml` that also follow the docstring, the dashboard README and the test that pinned the Eastern day boundary (it now pins the UTC one).
- **No time zone allowlist entry was added:** the two `agentskills` test fixtures that named the zone are removed with the experiment's tests, and no test of the kit uses the zone as an example in a new place.
- **`repo-settings`, `wsl-automation`:** only the vendored fleet files (runner, `action-release-age.js`, dated-phrasing, `AGENTS.md`, contributor rules, locks) follow the rebuilt `_agent-guidance`; nothing else needed a change. No shipped `.ps1` changed.
- `doc_regions.py --write` rewrote one region (the sized item table in `docs/machine.md`). `docs/guidance.md` gains the `action-release-age` row. `doc_review.py` listed more pages for the workflow, README and lock changes; none states anything that became wrong.
- No new guidance section. The new `skills-evals` fixtures and `agentskills` skills are listed above.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `825fe6299adf` | `58d363ec25cd` |
| agentskills | `c74a35d70582` | `30bd7f530b50` |
| repo-settings | `8f16012288bf` | `e1e7e811517b` |
| skills-evals | `4cb31725841d` | `62f82e691fc6` |
| wsl-automation | `48575e6e4b01` | `515a0bc8a79b` |
| agentskills-private | unchanged | unchanged |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 33 (2026-12-10): `_agent-guidance`, `agentskills` and `skills-evals` to their heads

`_agent-guidance` moves from `58d363e` to `ac2556b`, `agentskills` from `30bd7f5` to `767eae0` and `skills-evals` from `62f82e6` to `28f10b6`. `repo-settings` and `wsl-automation` are unchanged. `agentskills-private` stays at its pin. The daily re-sync held `skills-evals` back (https://github.com/Adam-S-Daniel/acsi-kit/issues/182), so this round follows it by the fix routine's steps (`export/FIX-ROUTINE.md`).

- **`skills-evals`, the reviewed schedule list grew:** `test_issue_scheduled_fixtures.py` gained six guidance fixtures in its `REVIEWED` list (never scheduled, now reviewed). The kit replaces that whole list with the example checkout's schedule, so the old text of that retarget in `patches/skills-evals/retargets.txt` lists the six new entries and the replacement is unchanged. Nothing of the six ships.
- **`_agent-guidance`:** the fleet worker routine page, the eval-coverage list, the agents-create-delete-and-attach ADR (0053) and the vendored fleet files follow the source as exported; no edit or patch needed a change.
- **`agentskills`:** its `AGENTS.md` follows the source as exported.
- `doc_regions.py --write` rewrote no region. `doc_review.py` listed pages for these changes; none states anything that became wrong.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `58d363ec25cd` | `ac2556bb6f96` |
| agentskills | `30bd7f530b50` | `767eae0979ad` |
| skills-evals | `62f82e691fc6` | `28f10b68fd7c` |
| repo-settings | unchanged | unchanged |
| wsl-automation | unchanged | unchanged |
| agentskills-private | unchanged | unchanged |

Reverse: revert this round's commit and re-run the export.

## `kit_repos.py`: the out_of_scope cut survives the retired scratch repo (2026-12-12)

The owner retired `scratch-claude-001` in December 2026, and `_agent-guidance` drops its entry from `skills_bootstrap.out_of_scope` in `repos.yml`, along with the entry for `4A`, which was archived the same day. The C11 cut that removes the source's scratch, dormant and feed entries started at the `scratch-claude-001` line, so the first re-pin past that change would have held `_agent-guidance` back. The cut's start is a pair: that line, or the dormant block's comment that follows it, whichever the source has first. Both starts remove the same lines, so `starter/` comes out the same at the pin before the change and at the pin after it. `test_the_out_of_scope_cut_starts_with_or_without_the_retired_entry` cuts both shapes and holds them to the same result.

Reverse: once every pin is past the change, give the cut its single start back (the dormant comment); or revert this commit.

## Starter `AGENTS.md` asides that named source-repo items or a left-out workflow (2026-12-12)

The prompt-audit sweep of 2026-12-12 found three things in the starters. Edits in the three manifests fix each at the source, so a regenerate keeps them:

- `_agent-guidance`: its `AGENTS.md` workflow table drops the row for `health-reusable-parity.yml`, a workflow C4 leaves out.
- `repo-settings` and `agentskills`: their `AGENTS.md` drop the source repo's issue and PR numbers (`#86`, `#116`, `#90`, `#13`, `#78`, `#113`, `skills-evals#661`, `#137`). A bare number autolinks to an unrelated item in an adopter's repo, and the rule beside each already says what the aside explained. The `#113` aside keeps its reason without the number.
- The kit's own `adopt` and `adopt-evals` skills point to the model list in `docs/before-you-start.md` instead of restating it.

Reverse: revert this commit and re-run the export.

## Re-pin round 35 (2026-12-16), partial

The sources moved their schedules out of each workflow's `on: schedule` and into a workflow scheduler the kit does not have (`.github/scheduler.yml` in each source, and the workflows keep only `workflow_dispatch`). The kit's clones have no scheduler to dispatch them (MAINTAINING.md: the kit's crons stay on GitHub), so this round is **not finished**: a starter exported as-is would carry workflows that never run. What follows is the part that is mechanical.

- `_agent-guidance`: the source split `test/run-tests.sh` into `test/groups/*.sh`. The edits and patches that anchored on a test function now anchor on the group file that holds it (`self_hosted.sh`, `codex.sh`, `agent_checks.sh`, `agent_checks_tools.sh`, `sync.sh`, `memory_home.sh`); the calls stay in `run-tests.sh`. The `agent-checks` pre-push anchor, the `kit_repos.py` cuts (the fleet list no longer keeps two of the entries adjacent, and gained two more) and the fleet-worker-fire count (38 in the source, 39 in the kit) follow the new text.
- `agentskills`: the CI run lines gain `--durations=25`; the edits that name them follow. The scheduled-run-health caller keeps its marker, now placed in a bare `on:` block.
- `repo-settings`: the scheduled-run-health caller as above; the engine's test counts (27 and 22); `PYTHONUNBUFFERED` joins the workflow's env block. The source's drift report now compares against the base branch's `fleet.yml` itself, but it still fails when the base drifts too, so the kit keeps its own report step (a first starter pull request has drift the base shares).
- `skills-evals`: the status-board sentence of `docs/how-it-works.md` and the scheduled-fixtures test import follow the source.

Not done: the rest of `skills-evals`'s cold-start test adaptation (`test_issue_routine_eval_script.py` changed its fixtures), and the question of how the starters get their crons back (restore `on: schedule` from each source's scheduler file, with the dispatch-input defaults and the scheduler-bot checks the source's workflows now rely on). That second one needs the owner's decision.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `ac2556bb6f96` | `b5f61b01b79a` |
| agentskills | `3c6133c4c054` | `444314809337` |
| repo-settings | `e1e7e811517b` | `13035dd53638` |
| skills-evals | `c36bf3dfd39d` | `e3c407380caa` |
| wsl-automation | `93488152b0e7` | `7d4355fdcb74` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 36 (2026-12-17): finishing round 35 and following two newer heads

This round builds on the partial round 35. The scheduler question that round left open is **still open**: the starters carry the sources' dispatch-only workflows, so their crons do not run in a clone until the owner decides how to restore `on: schedule`.

- `skills-evals`: the cold-start test adaptation follows the source's rewritten `test_issue_routine_eval_script.py`. The source now clones the public siblings it only reads from a fixed list, so the kit's list is the two siblings it ships (`wsl-automation`, `repo-settings`), and the fixtures' context repositories are those two instead of the owner's sites. The diagnose triggers count their week and start date in UTC, not the owner's zone, and their test follows.
- `_agent-guidance`: the health-escalation workflow reads its email route from the `SELF_ALERT_REPO` variable like the privacy comment alert, so no repository of the owner's is named. The worker spec's attached-repos list is the kit's own fleet. Two checks (`claude-md-pointer`, `workflow-rules`) joined the checks table in `docs/guidance.md`, and one test line that reads as an address is allowed in the leak scan.
- `wsl-automation`: the source gained a memory map refresh task and made the memory curation task daily. The ShellCheck list and the test step of its CI follow; the source dropped the two Linux Pester steps the kit edited, so those edits are dropped. The settings example's memory observer paths use the `<you>` placeholder, and `MEMORY_MAP_URL` is named on `docs/machine.md`.

- `repo-settings`: the test that lists the fleet's required checks names the source's platform repository, which the kit's `fleet.yml` leaves out, so that entry is dropped.
- The bootstrap checks follow the sources' new workflow shapes: the fleet worker fire is a decision step and a send step, the registry's new pull-request-target cleanup workflow is named on the settings page, and the `skills-evals` run-health caller keeps its schedule marker like the others.

Not done: the `repo-settings` drift-step tests the source added (`DriftStepScriptTests`) describe the source's drift report, which is red when the base branch drifts too; the kit's departure ("First starter pull requests pass the diff gates") replaces that step, so two of those tests (`test_drift_that_main_has_too_is_red`, `test_drift_the_prs_own_change_explains_is_a_green_notice`) fail against the kit's step. They need adapting to the kit's step, by hand. The starter suites of `_agent-guidance`, `agentskills` and `skills-evals` could not be run in the fixing session (no package downloads, no mikefarah `yq`), and Pester was not run.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `b5f61b01b79a` | `f94cce72150e` |
| agentskills | `444314809337` | `444314809337` |
| repo-settings | `13035dd53638` | `13035dd53638` |
| skills-evals | `e3c407380caa` | `1b93949fa7f2` |
| wsl-automation | `7d4355fdcb74` | `7d4355fdcb74` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 37 (2026-12-18): following newer heads of all five sources

This round builds on the partial round 36 and carries its open items over unchanged: the scheduler question (the starters still carry dispatch-only workflows, so their crons do not run in a clone) and the two `repo-settings` `DriftStepScriptTests` that describe the source's drift step, which the kit replaces.

- `_agent-guidance`: the `workflow-rules` check gained a sixth rule, which refuses a workflow that adds a cron to `on: schedule` because the fleet's crons run on a workflow scheduler. The check exempts the kit by name, since a clone has no scheduler, and the starters ship the new check as is. `docs/guidance.md` now says six rules and names the cron one. The source's `scheduler.yml`, the actions-minutes workflow and its test, and the checks test group moved with it, and the agent changelog references refreshed.
- `agentskills`, `repo-settings`: the new `workflow-rules` copy is the only change in what the kit ships from them. The edits the daily run reported as no longer matching are already followed by the round 36 manifests, and the export now matches them all.
- `skills-evals`: the lockfile-pins test import the daily run reported is already adapted by round 36 and matches at the new head.
- `wsl-automation`: the repo mutex gained a retry path and its Pester test grew; both ship unchanged. Pester was not run.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `f94cce72150e` | `721ed7b2add2` |
| agentskills | `444314809337` | `2faf8ccd13ee` |
| repo-settings | `13035dd53638` | `c68b62fad678` |
| skills-evals | `1b93949fa7f2` | `074189dad5c0` |
| wsl-automation | `7d4355fdcb74` | `43b276503f1b` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 38 (2026-12-19): following newer heads of all five sources

This round builds on the partial round 37 and carries its open item over: the scheduler question (the starters still carry dispatch-only workflows, so their crons do not run in a clone). The `repo-settings` drift-step tests, the other open item, are done below.

- `skills-evals`: the `disarm-inherited-reach` eval fixture became three (`scratch-copy-reaper`, `neutered-dry-run`, `worktree-force-release`) in place of the single unnamed one. The retargets patch's old text for `test_issue_559_empty_fires.py`, `test_issue_fire_deadlines.py`, `test_issue_pair_fires.py` and `test_issue_scheduled_fixtures.py` now names `scratch-copy-reaper`; each edit still points those tests at the example checkout's fixtures. The library's `disarm-inherited-reach` fragment follows the three fixtures.
- `_agent-guidance`, `agentskills`, `repo-settings`, `wsl-automation`: the export matches at the new heads with no manifest change beyond the pins; what they changed ships unchanged. Pester was not run.
- `repo-settings`: the three `DriftStepScriptTests` that described the source's two-plan drift step, which the kit replaces with a comparison against the base branch's own plan, are replaced by tests of the kit's step (no drift, drift the base brings too, drift the pull request brings, a base with no `fleet.yml` or engine, an unfetchable base, a plan that could not ask). This closes the first open item carried from round 36.
- `docs/evals-and-loop.md`: the page's `spend/` path now resolves, because a shipped skills-evals fixture seeds a `spend/weekly.json`, so its allowlist entry in `export/tests/docs_paths_allow.txt` went stale and is removed; the `spend/weekly.json` entry stays.
- `agentskills`: `docs/skill-impact.md` gained three entries, which ship as written.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `721ed7b2add2` | `70087c294732` |
| agentskills | `2faf8ccd13ee` | `a3a3e069d3de` |
| repo-settings | `c68b62fad678` | `16d2b115a505` |
| skills-evals | `074189dad5c0` | `39edcccd8d0e` |
| wsl-automation | `43b276503f1b` | `ef4fab701c59` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 39 (2026-12-22): following newer heads of all five sources

This round builds on the partial round 38 and carries its open item over: the scheduler question (the starters still carry dispatch-only workflows, so their crons do not run in a clone).

- `_agent-guidance`: a new daily `dependabot-sweep-fire.yml` starts the Dependabot sweep only where a Dependabot pull request is open, the sweep also runs weekly, and a private repo's `dependabot.yml` checks actions weekly. The kit ships all of it. The new workflow uses the sync's existing App, so an adopter sets up nothing more, but its daily start is a workflow scheduler entry, so the open item above covers it too. `docs/before-you-start.md` now gives its private-repo minutes figure as an upper bound.
- `_agent-guidance`: its `repos.yml` comments for the two source-owner-only repos now say `dependabot-auto-merge.yml` runs weekly (cron) in place of daily. The `kit_repos.py` patch's old text follows; the patch still removes both entries.
- `_agent-guidance`: its routine specs name Sonnet 5.6 and its two worker prompts name the "Three tasks" heading. `export/doc_regions.py --write` rewrote the quoted regions in `docs/routines.md`, and the article-lift model row there follows by hand.
- `wsl-automation`: its CI now lints `scripts/install-lint-tools.sh` and its test. The two ShellCheck edits on `ci.yml` follow and keep both files. Its `README.md` now says the task health snapshot lists a memory map refresh failure; a new edit drops that clause, because the kit leaves the task health publish out.
- `agentskills`, `repo-settings`, `skills-evals`: the export matches at the new heads with no manifest change beyond the pins; what they changed ships unchanged.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `70087c294732` | `f56ae53afd2a` |
| agentskills | `a3a3e069d3de` | `a72c86f7e037` |
| repo-settings | `16d2b115a505` | `29ef6dd4e2b8` |
| skills-evals | `39edcccd8d0e` | `b19cafb60dbd` |
| wsl-automation | `ef4fab701c59` | `208a679cbc08` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 40 (2026-12-23): following newer heads of `_agent-guidance` and `skills-evals`

This round builds on the partial round 38 and re-applies round 39, which is not on `main`. It carries the same open item over: the scheduler question (the starters still carry dispatch-only workflows, so their crons do not run in a clone).

- `_agent-guidance`: the Actions minutes check now emails through the self-alert App when the month is over the cap, from a new `scripts/actions-minutes-report.js`. The kit ships it. Two new edits on `actions-minutes.yml` read the route from the `SELF_ALERT_REPO` variable, as the health escalation does, so no repository of the source owner's is named. Without the three self-alert values the issue is the only alert.
- `skills-evals`: it renamed tests the kit removes (one in `TestIssue74`, one in `TestIssue80`, and the `TestIssue83` report checks, now nine checks). `removed_tests.txt` follows.
- `skills-evals`: the fixture supply workflow's two context-repo loops now read the same, so `cold_start_registries.py` rewrites both with one replacement.
- `skills-evals`: a new test uses invented identities on a test domain that the leak scan reads as email addresses. A new edit moves them to `example.com`.
- `skills-evals`: `evals/budget.yml` now carries two temporary spending exceptions of its owner's, one for the pace line and one for the weekly cap. An adopter must not inherit them, so `standing_budget.py` drops both keys and their comments. The code that reads them ships unchanged, and both stay optional.
- `skills-evals`: new test modules lock fixtures the starter leaves out. `removed_tests.txt` takes out those classes and one method. The classes for the library's `review-bash-ci-reliability` and `writing-adrs` skills are copied into the library first (`library_fixtures.py`), and pass when both skills are added back.
- `skills-evals`: one of those modules imports a module the kit leaves out, for one class it also drops. A retarget removes the import, so the rest of the module still runs.
- `_agent-guidance`: one `test-actions-minutes.js` case expects two tied repos in the source's name order, which the kit's renamed owners reverse. A new edit sorts the expectation by the script's own comparison.
- `agentskills`, `repo-settings`, `wsl-automation`: no change since round 39.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `f56ae53afd2a` | `7917d516dac4` |
| agentskills | `a72c86f7e037` | `a72c86f7e037` |
| repo-settings | `29ef6dd4e2b8` | `29ef6dd4e2b8` |
| skills-evals | `b19cafb60dbd` | `d885b575720f` |
| wsl-automation | `208a679cbc08` | `208a679cbc08` |

Reverse: revert this round's commit and re-run the export.

## Round 41 (2026-12-24): the starters' schedules, and green starter suites

This round keeps round 40's pins and settles the item rounds 35 to 40 left open. It replaces the pull requests of rounds 34 and 40.

- **The crons are back in the starters.** `export/schedules.py` runs on every tree, after the patches. It writes each entry of the source's `.github/scheduler.yml` and `scheduler.d/` into its workflow as `on: schedule`, keeps `workflow_dispatch` with its inputs, makes each condition that named the scheduler's bot test for a `schedule` event, and leaves the scheduler files out. Every source entry is a plain UTC cron, so none had to be converted or dropped for its form. `health-reusable-parity.yml`'s entry is dropped with its workflow. The health callers' crons still wait for the pin (`bootstrap/regenerate.sh run-health-sha`).
- What a `schedule` event cannot carry (an `at:` one-off, a time zone, an input that is not empty) stops the export with the entry's name, so a new one is a decision and not a silent loss.
- `_agent-guidance`: `github_cron.py` takes out the `workflow-rules` check that refused a cron, and the sync's delivery of a scheduler file. The five other rules stay, and `check-cron-coverage.js` still reads a scheduler file if an adopter has one. The other starters copy both delivered files from this tree.
- `skills-evals`: `retire_skill.py` accepts only a `schedule` event as a scheduled pass, and the test helper `scheduler_schedules.py` reads each workflow's own cron.
- **The starter suites pass in the three owner forms.** The private starter gains `workflow-rules.js`, which the runner it copies calls. `ci-scope.sh` loses the row of a spec the kit leaves out. Two test floors follow the kit's shorter lists. `trace_triggers.py`'s tests count in UTC, as round 36 set. The module `test_issue_fixtures_credit_correct_work.py` moves to the library, one copy per skill it tests, because the runner refuses a module with no test. Two edits come from round 34's pull request (the merge-window test and the `none` fire URL test).
- `one_owner_tests.py`: three `_agent-guidance` tests needed two distinct owners. They now hold for one owner too.
- `fleet-worker.md` lists the repos its tasks attach, and a test holds that list to `cron_coverage.fleet`. So step 11 names it, `regenerate.sh evals-fleet` adds `skills-evals` to it, and `owner_forms.py` drops the example repos from it.
- The docs follow the sources: memory curation is daily, and step 30 also creates the Memory promotion task.
- The two workflows that send a self-alert email check `SELF_ALERT_REPO` in a shell step and take the owner and name from it, because a GitHub expression has no function that splits a string. `export/tests/test_workflow_expressions.py` refuses a function GitHub does not have in any shipped workflow.
- Two private repos of the source owner get neutral names (`private-infra-repo`, `private-platform-repo`) in `_common.yml`. The leak scan allows their real names nowhere, manifests and citations included.

Reverse: revert this round's commits and re-run the export.

## Re-pin round 42 (2026-12-26): following newer heads of four sources

The daily re-sync held `_agent-guidance`, `agentskills` and `skills-evals` back. This round replaces the closed, unmerged pull requests https://github.com/Adam-S-Daniel/acsi-kit/pull/217 and https://github.com/Adam-S-Daniel/acsi-kit/pull/219 and keeps their edits.

- `_agent-guidance`: the source's comments and README now say its workflow scheduler starts each run. `github_cron.py` rewrites them, in `fleet-worker-fire.yml`, `article-watch.yml`, `scheduled-run-health.yml` and `README.md`, to say the workflow's own cron. Run names that test for the scheduler's bot are turned into `schedule` tests by `schedules.py`, unchanged.
- `agentskills`: the health caller's header changed, so its C4 edit follows, and a second edit drops the scheduler from the scan it describes. A new edit on `ci.yml` drops a comment about the scheduler's dispatch. The plugin table now names the two cloud-safety hooks, which the kit's plugin ships, so the X9 row names them too.
- `agentskills`: a new `setup.sh` test links to the skills folder of `acsi-coding-local`, which the kit does not ship. It links to that plugin's `hooks` folder instead. Its neighbor named two skills the kit ships only in the library, so it names two that the plugins ship.
- `skills-evals`: the health caller's header changed, so its C4 edit follows, and a second edit drops the scheduler from the list of events it scans.
- `skills-evals`: `docs/workflows.md` now marks each scheduled row `scheduler cron` and says no workflow has `on: schedule`. The new `github_schedule.py` patch rewrites the rows and that paragraph, and three comments in workflows.
- `skills-evals`: the bump check in `explorer_data.py` now also counts a dispatch by the scheduler's bot, which `retire_skill.py` no longer names in the kit. New edits count `schedule` and `repository_dispatch` only, as before, and the test of the bot's dispatch now checks that a `schedule` run counts and a manual one does not.
- `skills-evals`: `HANDOFF.md` was cut to a short page, so `how-it-works.md` no longer names the closed status board and its edit is dropped. The kit still ships its own blank `HANDOFF.md`.
- `skills-evals`: a local-eval test now reads the fixture names from the skill's folder, so the retarget that listed them is dropped.
- `skills-evals`: new test modules play fixtures the starter leaves out. `removed_tests.txt` takes out the two `writing-adrs` classes of the reset-window module, which `library_fixtures.py` copies into the library first, and the one class that scores the Go and TypeScript guidance fixtures.
- `docs/machine.md`: `setup.sh --owner-machine` now installs the agent-checks git hooks itself, and step 2 of the installer says so.
- `agentskills`: the new `test_fleet_guidance_context.py` expects the bundled guidance to split into three parts, and the kit's shorter copy splits into two. An edit counts the parts actually printed; the join with the whole body, the size cap and the part numbering are still asserted.
- The newer heads since those pull requests otherwise needed no further edit or patch. `skills-evals` no longer has `scripts/harvest_judge_rationales.py` or its test, so the starter drops both.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `7917d516dac4` | `3be6b50944fc` |
| agentskills | `a72c86f7e037` | `29481967acb8` |
| repo-settings | `fcc235330094` | unchanged |
| skills-evals | `d885b575720f` | `337e38423cc6` |
| wsl-automation | `57ed49aad8e6` | `a20120669769` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 43 (2026-12-29): following newer heads of all five sources

The daily re-sync held `_agent-guidance`, `agentskills` and `repo-settings` back.

- `_agent-guidance` and `repo-settings`: `actions/create-github-app-token` moved to v3.5.0, so the edits that name the tag (the left-out parity workflow's `actions.lock` entry, and the base-only gate on the plan job's token steps) name the new one. `bootstrap/templates/kit-update.yml` and `docs/kit-updates.md` move with it, because a test requires every tag the template uses to be one the starter's `actions.lock` locks.
- `_agent-guidance`: the `workflow-rules` cron refusal now spells out the scheduler entry to write. The kit still removes that rule (`github_cron.py`), so the patch's old text follows the new message.
- `_agent-guidance`: a new test reads that entry out of the refusal. The kit has no such refusal, so the patch drops the test with the case that provoked it.
- `agentskills`: the source removed the ended trimmed-guidance experiment from the fleet-guidance hook, the cloud setup script and their tests, so `patches/agentskills/strip_trimmed_experiment.py` (round 32) has nothing left to strip and is deleted.
- `agentskills`: the marketplace description of the coding-anywhere-or-not plugin now matches its plugin manifests, so `blank_registry.py` no longer carries the earlier wording for the marketplace.
- `agentskills`: the new `scripts/test_check_ocr.py` drives the script of the pdf-ocr-audit skill, which the kit does not ship, so the manifest leaves the test out too.
- `skills-evals`: three new test modules hold classes that play fixtures the starter leaves out. `library_fixtures.py` copies the five that test a library item's fixtures into that item, `removed_tests.txt` takes all of them out of the starter, and the two that need a fixture the kit does not ship are only removed.
- `skills-evals`: `evals/credit-policy.yml` now ships `enabled: true`, following the source (it shipped `false` since the source turned the lane off). `docs/evals-and-loop.md` says the lane can spend an adopter's API credit and how to switch it off.
- `_agent-guidance`: memory curation's runs now all read only recently changed notes, and the changelog watcher files an audit trigger issue for fewer releases. `docs/routines.md` and `docs/before-you-start.md` say so.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `3be6b50944fc` | `79fde7159524` |
| agentskills | `29481967acb8` | `9cdc218db04c` |
| repo-settings | `fcc235330094` | `0ea62d49efcc` |
| skills-evals | `337e38423cc6` | `428297e5ef27` |
| wsl-automation | `a20120669769` | `8b2894f8df2f` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 44 (2026-12-29): the suites pass in a cloud container, and shorter AGENTS.md files

The daily re-sync held `agentskills`, `skills-evals` and `wsl-automation` back, because the sources cut their `AGENTS.md` files down and moved the background elsewhere.

- `_agent-guidance`, `agentskills`, `skills-evals`: tests that failed only in a root cloud container now pass there. `starter/known-failures.txt` loses its 67 `skills-evals` entries and is empty. `_agent-guidance`'s runner now stops at once on a `yq` that is not mikefarah's, and `starter/README.md` says so.
- `agentskills`: the two edits that took issue numbers out of `AGENTS.md` are dropped, because the source removed the numbers. The X9 edit there now only adds the `nullglob`. The paragraph about the one test file that runs directly moved to `docs/evidence/agents-md-history-narratives.md`, so the edit that takes out the name of a test the kit does not ship moves there too.
- `skills-evals`: `AGENTS.md` now calls `HANDOFF.md` an index with no live state. The kit ships that file as a blank template that holds the current state, so `owner_links.py` rewords the bullet. The closed status board is gone from the source, so its edit is dropped.
- `wsl-automation`: the background moved to `docs/agents-notes/`. `ci.md` ships as it is, and `scheduled-tasks.md` with the edits `AGENTS.md` had. `wsl-backup.md` and `keeper.md` are left out (X10). The `AGENTS.md` sections that linked them for the lifecycle and post-wake facts carry a short version instead. `docs.py` checks both shipped notes for the names of left-out tasks.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `79fde7159524` | `e85b8e8b0cd6` |
| agentskills | `9cdc218db04c` | `d7a39390394f` |
| repo-settings | `0ea62d49efcc` | unchanged |
| skills-evals | `428297e5ef27` | `5e906c3a14d6` |
| wsl-automation | `8b2894f8df2f` | `876b32c538b7` |

Reverse: revert this round's commit and re-run the export.

## One command adds evals (2026-12-29)

`bootstrap/add-evals.sh` runs the evals track's scripts in order, and the evals track of `steps.json` has 8 steps instead of 15. It waits for each merge and never merges. Decisions here that a plain reading of the earlier entries would not give:

- **`skills-evals`' first pull request carries its pin.** `copy-starter.sh` makes the `regenerate.sh run-health-sha` edit (`lib/run_health.sh`, shared) in the staged tree, for `skills-evals` only, so no second pull request is needed. Without a readable `_agent-guidance` the placeholder stays.
- **The `eval.yml` fixture default is no longer a step.** It runs as it ships, and `docs/generated-files.md` keeps the option to change it.
- **`create-apps.sh` catches the manifest redirect** with a one-shot listener on `127.0.0.1` (`lib/catch_code.py`), which accepts only that run's state. Pasting still works.
- **`check-steps.py` lets one step satisfy its own prerequisite**, because `add-evals.sh` sets up the environment and variables that step 35 then checks.

Reverse: revert this change. No export output depends on it.

## Re-pin round 45 (2026-12-29): evals only when needed

`skills-evals`' ADR 0020 stops evals from running by themselves. An eval runs for a skill or section listed in `evals/requests.yml`, or in one capped batch after a new Opus or Sonnet, inside 5 points of the week (15 in a new model's week). The owner asked for two things: when an adopter turns evals on, they get this limited version, and the kit leaves out what is switched off in the owner's own setup. This round does both.

**Left out** (the manifest's `exclude`, with `patches/skills-evals/limited_evals.py` taking out what named them, and `removed_tests.txt` their tests):

- the diagnose issues: `scripts/diagnose_triggers.py`, `evals/diagnose.yml` and the `diagnose-triggers` job. `scripts/trace_triggers.py` borrowed five names from that script, so it now defines them. The Loop worker's instructions lose the matching section. The round 36 zone edits for these files are gone with them.
- the catch-up forecast: `scripts/forecast_catch_up.py`, `evals/forecast.yml` and `docs/forecasts/`. `scripts/loop_status.py` always reports that there is none.
- the weekly eval scope review: `docs/routines/eval-scope-review.md`.

**Kept, though on-demand mode uses less of it:**

- the credit lane, on by default (the owner, 2026-12-29).
- `evals/batch-policy.yml`: the planner still loads it.
- `eval-scope.yml` and its policy: in on-demand mode it still takes the fixtures of removed skills off the schedule.
- `mode: continuous`: the planner, the guard and most tests handle both modes in the same functions, so removing it would mean maintaining a fork. The header of `evals/on-demand.yml` says what it costs.
- the scaffold lane: `routine-eval-fire.yml` and the fixture supply share its script, and it can still be started by hand.

**Changed for an adopter:**

- A model in the first version of `evals/roster.yml` is not new. The source dates a new model by its first commit, so an adopter's first merge would have started a 15-point batch on both models.
- `new_model.setup_fixture` is a core fixture. The source's belongs to `writing-adrs`, an optional item that may not be installed.
- `_agent-guidance`'s `AGENTS.md` loses its paragraph on the workflow scheduler: the starter's workflows keep their own crons (issue 231).
- `export/plan_shares.py` models the two eval limits instead of the whole weekly cap.

`agentskills` stays at its pin: its newer head adds a skill (`pinning-github-actions`) that has no tier yet and a hook that prints the owner's reply rules, and neither belongs in this change. For the same reason the fixtures of that skill are left out of `skills-evals`.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `e85b8e8b0cd6` | `1723463d5251` |
| agentskills | `d7a39390394f` | unchanged |
| repo-settings | `0ea62d49efcc` | unchanged |
| skills-evals | `5e906c3a14d6` | `1078a170616e` |
| wsl-automation | `876b32c538b7` | unchanged |

Reverse: revert this round's commit and re-run the export.

## One App writes for evals (2026-12-30)

The source has two Apps with the same permissions: `skills-evals-improve` writes to the registry and `_agent-guidance`, and `skills-evals-roster` writes to `skills-evals`. The kit makes one, `eval-improve`, installed on all three (the owner, 2026-12-30, to cut the setup by two browser actions).

- **No workflow changes.** `create-apps.sh` stores the one App's client id, key and id under both sets of names. Each workflow still mints a token for one repo.
- **What it gives up.** The key in `skills-evals` can now reach three repos instead of being split two and one, and the App that opens registry pull requests is also the one that may push `roster/proposal`. Both keys already sat side by side in `skills-evals`.
- **The loop's login is now the adopter's.** The starters looked for pull requests by `skills-evals-improve[bot]` and `<owner>-skills-evals-roster[bot]`, which no adopter's App is called, so `acsi-agentskills`' required check refused every pull request the loop opened. `copy-starter.sh` now writes `<APP_NAME_PREFIX>-eval-improve[bot]` for both (`substitute.py --loop-bot`), and `create-apps.sh` warns when GitHub gave the App another name. A setup copied before this makes the same replacement by hand in `acsi-agentskills` and `skills-evals`.
- **A setup that already has the `roster` App keeps it.** Its id stays in `ROSTER_WRITER_APP_ID`, and nothing overwrites it.

Reverse: revert this change. No export output depends on it.

## Re-pin round 46 (2026-12-30): `agentskills` to its head, without the untiered skill and reply-rules hook

https://github.com/Adam-S-Daniel/acsi-kit/issues/236. Only `agentskills` moves; the other sources keep their pins.

The source gained two things nobody has tiered, so the kit leaves both out:

- **The `pinning-github-actions` skill.** The guidance section of that name still ships. When that section moves into the skill (https://github.com/Adam-S-Daniel/_agent-guidance/issues/713), the skill has to ship as core instead.
- **The reply-rules hook**: `emit-reply-rules.sh`, `reply-rules.md` and `test_fleet_reply_rules.py`. The rules repeat an opinionated library item and name the writing-style skill, which the kit does not ship, and as a hook they would load in every adopter's session.

Edits take out what named them: the fourth SessionStart group, the counts in `test_fleet_guidance_hook.py`, the line in `AGENTS.md`, the paragraph in `docs/multi-repo-delivery.md` and ADR 0023's update section. ADR 0003 no longer says the skill superseded it, and `AGENTS.md`'s action-pin paragraph states the skill's history check and 7-day rule instead of naming it. The source's `docs/skill-impact.md` entry for the skill ships, as the entries for other left-out skills do.

The pin is the source's head, not the `d173da30d573` the daily re-sync proposed (https://github.com/Adam-S-Daniel/acsi-kit/pull/223): the skill arrived after that commit, and an exclude that matches nothing stops the export.

| Source | Before | After |
|---|---|---|
| agentskills | `d7a39390394f` | `6dfa31fb0e33` |

Reverse: revert this round's commit and re-run the export.

## One command sets up the base (2026-12-30)

`bootstrap/setup-base.sh` runs the base track's scripts in order, and the base track of `steps.json` has 15 steps instead of 27 (the owner, 2026-12-30, because the setup took too many actions by hand). It waits for each merge and never merges. It shares its stage helpers with `add-evals.sh` (`lib/stages.sh`). Decisions here that a plain reading of the earlier entries would not give:

- **The five starter pull requests carry their pins.** `copy-starter.sh --no-pr` pushes the branches, `regenerate.sh --starters` adds the pins to them, and `copy-starter.sh --pr-only` opens the pull requests, so what the owner reviews is whole. The pins name commits of branches that are not merged yet, which hold only after a merge commit.
- **So repos are created with squash and rebase merging off,** which `fleet.yml` sets later anyway. A repo that already exists keeps its settings.
- **`regenerate.sh --check` asks whether a pinned commit is in the default branch's history,** not only whether it exists. After a squash the old branch still holds the commit, so the weaker check passed on a pin that breaks once the branch is deleted. Where a check fails, `setup-base.sh` opens that task's own pull request, as before.
- **The cloud guidance pin keeps its own pull request.** `fleet_pin_commit` in `acsi-agentskills`' `scripts/cloud-env-setup.sh` needs the owner's approval in `plugin-runtime-review`. That gate runs the base branch's workflow, so a repo's first pull request cannot run it, and a pin carried there would never be approved. The registry's `actions.lock` stays out of the first pull request for the same reason. `apply-settings.sh` runs before the pin's pull request, so the gate is a required check by then.
- **`regenerate.sh example-repos` removes the invented example repos** no owner has, from `fleet.yml`, `repos.yml` and the Fleet worker's list. It is a task and not part of the copy, so it also repairs a setup begun with the older steps. The code moved from `owner_forms.py` to `lib/example_repos.py`.
- **The recommended optional content is the default.** `--items none` or a list chooses otherwise.
- **`settings.env` is written once,** from the example and `fleet.env`, never over an existing file. The script schedules nothing.
- **Removed step ids are not reused.** A mark an older kit stored for one is ignored.

It has run only against the test suite's stand-in for GitHub, not against real accounts.

Reverse: revert this change. No export output depends on it.

## Re-pin round 47 (2026-12-31): `skills-evals` to the loop-use estimate, without the owner's history

https://github.com/Adam-S-Daniel/acsi-kit/issues/241. Only `skills-evals` moves; the other sources keep their pins.

The source's explorer gained an Evolution tab. Its hand-written half, `explorer/evolution.yml`, tells the source owner's own history and links their pull requests, so the kit leaves it out. Without the file the tab shows the adopter's own weekly counts and decision records, and the code test for the committed words skips itself. `explorer/glosses.yml` and `scripts/evolution.py` ship, because the data build needs both.

Two edits reword the sentences in `README.md` and `docs/decisions/README.md` that linked the file.

The pin is the commit that added `loop_jobs_estimate` to the budget reader and the allowance guard, which setup now writes (see "Evals run without the dashboard" below). It also carries the removal of the late-week exception to the weekly cap (`skills-evals` ADR 0021). The kit's pages never described that exception.

| Source | Before | After |
|---|---|---|
| skills-evals | `1078a170616e` | `9ad17b2729b2` |

Pages to review: `docs/evals-and-loop.md`, `docs/how-it-works.md`, `docs/quick-start.md` and `docs/week-to-week.md` need no change for the re-pin: they name the explorer's builds, data files and setup, none of which moved. `docs/routines.md` now calls the private page's first tab "Today".

Reverse: revert this round's commit and re-run the export.

## Usage costs measured again (2026-12-31)

`export/plan_shares.py` and the pages that quote it now use December's figures. Only the kit's own pages and model change; no export output depends on them.

- **Dollars per fire** are means over the owner's recorded runs from 2026-12-16 to 2026-12-31, all on Sonnet 5.5 or 5.6 except the dashboard refresh. They replace one fire of each task from 2026-11-13, when the changelog watcher still ran on a dearer model and curation on Opus.
- **The base now counts memory promotion and both daily memory curation tasks.** The old model had one curation run a week and no promotion, so a Pro week read about 8% and is about 18%.
- **Dollars per point:** middle $19.70 (was $14), from 1,489 eval runs priced at weight table 2026-12-27; high end $22 (was $17). The low end stays the exported `legacy_usd_per_point`.
- **Evals have a range of runs.** The low count is what fits at the legacy rate, which the guard charges when its table does not price the model.
- **The Loop worker and the dashboard refresh have a row.** The guard needs the refresh before it lets an eval fire, which the pages did not say, and on Pro the loop's tasks use the whole cap (https://github.com/Adam-S-Daniel/acsi-kit/issues/246). The model's figure for those tasks on Ultra, 6.1 points a week, is close to the 5.8 the owner's own record gives.

Reverse: revert this change.

## Evals run without the dashboard, and need Max 5x or Ultra (2026-12-31)

The owner chose this for https://github.com/Adam-S-Daniel/acsi-kit/issues/246: "Estimate at setup; no evals on Pro".

- **The estimate.** `bootstrap/lib/plan_sizing.py` adds `loop_jobs_estimate` to `evals/budget.yml`: 0.067 on Max 5x and 0.034 on Ultra, from `export/plan_shares.py` (`loop_tasks_points`), rounded up. `skills-evals`' allowance guard reserves it only while no measured figure was ever written. A stale or broken measured figure still refuses. The dashboard refresh is left out of the estimate, because whoever runs it has the measured figure. The owner's own budget sets no estimate.
- **Pro.** `add-evals.sh` and `plan_sizing.py` refuse `CLAUDE_PLAN=pro`, and `status.sh` lists only the base there. Without the refresh the loop's tasks would take about 20 of a Pro week's 30 points, so a few evals would fit, but 5 to 8 runs a week settle too little.
- **Removed as unused:** Pro's sizing (the 5-hour stop and `judge_exclude_tiers`). `export/owner_forms.py` now sizes the suites' trees for Max 5x. `LOOP_WORKER_EVERY_HOURS` stays 168 on Pro, where nothing fires it.

Reverse: revert this change.

## Re-pin round 48 (2027-01-01): follow all five public sources to their heads

The daily re-sync held `skills-evals` back. The other four public sources move in the same round.

- **`skills-evals` live pull request test (`explorer/test/suite.js`).** The source dropped the test that compared one live pull request with the document's, so its `edits` entry is gone. The remaining live pull request keeps its split URL.
- **`skills-evals` "names no person" test (`tool/test/run.js`).** The source rewrote the check to ignore the data file's address. The `edits` entry is re-anchored on the new line and still points it at the invented person.
- **`skills-evals` front-page stories (`explorer/tour.yml`), new.** Left out. The stories follow the source owner's own mistakes, quoting them and linking their commits, and two name fixtures the kit does not ship, so the committed tests failed. Without the file the front page names what it is. Edits reword two passages of `README.md` and skip the tests of the committed words, which run again once an adopter writes the file.
- **`skills-evals` words-only CI shortcut (`test/scope.py`), new.** Its test listed `explorer/tour.yml` and `explorer/evolution.yml`, neither shipped. An edit skips a words file that is absent; `test/scope.py` already runs the whole suite for one.
- **`skills-evals` private dashboard.** It now has three tabs and repeats none of the Explorer, and `config/site.json` needs `explorer_url`. `docs/routines.md`, `docs/quick-start.md` and its row in `bootstrap/steps.json` say so and put the Explorer first.
- **`_agent-guidance` pull request template.** The sync now adds `.github/pull_request_template.md` to a repo with none. The starters carry it, and `docs/guidance.md` names it.
- **Everything else** (the fleet worker's one reviewer per pull request, the guidance-experiment hold, `skills.lock` bumps and renamed Explorer labels) ships with no new edit.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `1723463d5251` | `0fb574eae769` |
| agentskills | `6dfa31fb0e33` | `c7ac52ecb5c5` |
| repo-settings | `0ea62d49efcc` | `bbeb31b44fe6` |
| skills-evals | `9ad17b2729b2` | `54f336a48d9f` |
| wsl-automation | `876b32c538b7` | `2a9ddbb76eba` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 49 (2027-01-01): `skills-evals`, for the dashboard's Setup tab

The owner asked for a view, for adopters and the owner alike, of every component with its pieces and whether each is in place (https://github.com/Adam-S-Daniel/skills-evals/pull/1628).

- **Ships with no edit.** `dashboard/setup.yml` lists the components; the ordinary name substitution makes it the adopter's.
- **`export/tests/test_setup_tab.py`, new.** Every file, workflow, step, name and guide link in that list must exist in the kit, or the tab would call a complete setup incomplete. Renaming one here means changing `dashboard/setup.yml` in the source first.
- **`docs/routines.md`** names the fourth tab and the one check to run on your own computer.

| Source | Before | After |
|---|---|---|
| skills-evals | `54f336a48d9f` | `b15cb5ec72e1` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 50 (2027-01-01): `skills-evals`, for the wording pass

The owner asked for a pass over wording, accuracy and terms on the whole dashboard and explorer (https://github.com/Adam-S-Daniel/skills-evals/pull/1629).

- **Ships with no edit.** A component in `dashboard/setup.yml` may now give one description per eval mode, so an adopter who sets `mode: continuous` in `evals/on-demand.yml` reads that evals run by themselves and everyone else reads that they wait for a request.
- **An adopter's `routines.json`** may set `only_in_mode` on a scheduled task that has nothing to do in the other mode.

| Source | Before | After |
|---|---|---|
| skills-evals | `b15cb5ec72e1` | `606791024667` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 51 (2027-01-01): the article watch is gone, and one cost question is new

The owner chose "No monthly reading, one cost question" (https://github.com/Adam-S-Daniel/_agent-guidance/pull/908, https://github.com/Adam-S-Daniel/skills-evals/pull/1631). The hourly watch had never picked an article in about 516 runs.

- **The watch leaves the kit.** `article-watch.yml`, its script and its tests are gone from the source. With them go `ARTICLE_WATCH_FEED_URL` in `bootstrap/lib/common.sh`, its tests, its cron row, its `github_cron.py` edit, the by-hand `ARTICLE_WATCH_FIRE_*` rows, and the `edits` entry for the sentence that named the feed's repo.
- **The setup tests of a value the adopter set** now use `LOOP_WORKER_FIRE_URL`, which follows the same rule (`unset:none`).
- **`docs/routines.md`, "Article lift",** now says that nothing looks for articles and links the five rules. Their limits in points were set for the owner's Ultra plan, and the page says so.
- **The cost question ships with no edit.** `docs/evals-and-loop.md` describes it. It needs the optional dashboard refresh, which writes the figures it reads.
- **The marker hook's test** used `s/c/d/` as an edit that leaves the marker alone, which is false for a login with a `c`; the one-owner suites failed on it. Fixed in the source (https://github.com/Adam-S-Daniel/_agent-guidance/pull/909), so it ships with no edit.
- **An adopter who already has the watch** keeps it until they take the update. Then the variables and the secret it read are unused and can be deleted.

| Source | Before | After |
|---|---|---|
| _agent-guidance | `0fb574eae769` | `667174bb5734` |
| skills-evals | `606791024667` | `1bf8de541389` |

Reverse: revert this round's commit and re-run the export.

## Re-pin round 52 (2027-01-02): the evals setup finishes for one account

The first real evals setup, on one GitHub Free account, opened a `skills-evals` pull request whose required check failed 8 tests. Nobody with one account could merge it. The kit's CI ran `skills-evals` only under the invented owner names, with none of the optional content.

- **Six tests that need two accounts** are fixed in the source (https://github.com/Adam-S-Daniel/skills-evals/pull/1635). The miner's tests now use invented logins of their own, so the `owner_constants.py` patch and that file's `protect_except` entry are gone.
- **A paused fixture had no row.** `add-content.sh` copied an item's rows from `evals/scheduled.yml` and `evals/unscheduled.yml`, but a guidance fixture that the source paused is only in `evals/scope-auto.yml`. `library_fixtures.py` now carries that row too (`paused-rows.yml`). `export/tests/test_content_evals.py` fails for a library fixture with no row.
- **The list of guidance sections was the source's.** `tool/test/guidance-ids.json` must equal the manifest in the adopter's `_agent-guidance`. The new `bootstrap/lib/guidance_ids.py` writes it from the kit's manifest at export, again when `add-content.sh` changes the choices, and from the adopter's own repo when `copy-starter.sh` copies `skills-evals`. A section the adopter wrote gets a sentence made from its heading in `explorer/glosses.yml`.
- **CI runs `skills-evals` in all three owner forms.** Form `one` also installs the recommended content, in every tree. Both adopter forms put `_agent-guidance` and the registry beside `skills-evals`, as its own CI does, because some tests compare the repos only then. The legs run side by side, so the wait is about the same.
- **Two optional sections had no description.** `working-habits` and `git-habits` are the kit's own split of a source section, so `_agent-guidance`'s check of `agents-md/descriptions.yml` failed for an adopter who chose them. The kit now adds both sentences.
- **The delivery canary named an optional section.** `evals/guidance/_delivery` used `security`, which an adopter may not have chosen. It now names `pr-tldr`, which the kit always ships.
- **Tests that assumed the source's Ultra plan** now set it themselves (https://github.com/Adam-S-Daniel/skills-evals/pull/1636), so they pass in a copy sized for Max 5x.
- **The allowance guard's weekly refresh of the loop's estimated use** (https://github.com/Adam-S-Daniel/skills-evals/pull/1634) ships with no edit.

| Source | Before | After |
|---|---|---|
| skills-evals | `1bf8de541389` | `ad05da3e96fe` |

Reverse: revert this round's commit and re-run the export.

## Max 5x runs the changelog watcher weekly (2027-01-01)

The owner said yes to lighter defaults on Max 5x. Daily, the watcher used about 1 to 1.7 points of a Max 5x week, so the new cost question (round 51) would have asked every Max 5x adopter about it, with an answer we already know.

- **Step 29, `docs/routines.md` and the plan table** now say weekly (`3 1 * * 1`) on Pro and Max 5x, daily on Ultra. It is a schedule the adopter types on claude.ai, so nothing changes for one who already has the task.
- **`export/plan_shares.py`** counts one watcher run a week on Max 5x. The base routines there go from about $66 to $58 a week.
- **`loop_jobs_estimate`** for Max 5x goes from 0.067 to 0.053, by the same rule as before (the model, rounded up). An adopter who keeps the watcher daily on a new setup should set it to 0.067.

Reverse: revert this change.

## Max 5x refreshes the dashboard weekly (2027-01-02)

The owner said yes to a weekly refresh on Max 5x, and then chose "Weekly, with a safe fallback" for the guard. A refresh costs about $4.85, so a daily one takes 3 to 5 points of a Max 5x week and a weekly one under 1.

- **The guard** refused every eval once the measured figure was over 3 days old, which a weekly refresh passes each week. With `loop_jobs_estimate` in the budget, which setup writes, it now takes the larger of the old figure and the estimate (https://github.com/Adam-S-Daniel/skills-evals/pull/1634).
- **`bootstrap/lib/plan_sizing.py`** writes the plan's interval into five `skills-evals` files on Max 5x (`refresh_edits`). Left at 24 hours, the page would call every figure late after two days, each run would report a missed one, and the daily check of the spend record would open an issue every week. Each text must be there as often as expected, or nothing is written.
- **The docs and the plan table** say weekly on Max 5x and daily on Ultra. `export/plan_shares.py` prices each plan at its own interval.
- **An adopter who added evals before this** keeps the daily interval until they take the newer starter, which `copy-starter.sh` sizes again. The README's update notes say to do that before changing the schedule.

Reverse: revert this change.

## Clearer messages from the setup commands (2027-01-02)

The same walk on a Free test account found places where a command's words sent the reader the wrong way, and one scheduled job that failed by design.

- **A refused push** now prints what git said before it names gh's sign-in. A repo's own hook may be what refused it.
- **After `CLAUDE_PLAN` changes,** `status.sh` names one command after "Next" and its failed lines name another. It now says that the first runs the second.
- **`update-kit.sh`** names the `copy-starter.sh` command in its "Do this now" block.
- **`copy-starter.sh`** counted files that an earlier run's `starter/` branch already holds as new. It now says how many, and how many the commit has.
- **`add-evals.sh --dry-run`** no longer points at install links it did not print.
- **The routine steps** no longer name Pro's model to someone on another plan, and step 34 no longer asks a `PLAN=free` setup for the `settings-admin` App, which it does not have.
- **`credit-lane.yml` waits for the federation.** It is an optional step, and without it each dispatch failed. Now the run ends with a notice and dispatches nothing.

Reverse: revert this change.

## An older copy of the kit can be updated (2027-01-02)

The owner chose "Build all of it". Until now `--missing-only` was the only way to update a repo in use. It adds new files and leaves the old files they depend on, and 4 of 5 repos of a real older setup failed after it.

- **`copy-starter.sh --update`** compares what the kit gave the repo, what the repo holds and what the kit ships now (`bootstrap/lib/three_way.py`; the table is in `docs/kit-updates.md`). A copy nobody changed ends up equal to a new one. Measured with the kit of 2026-11-26 in all six repos: no file needed a person.
- **The first version comes from the repo's own history,** where the setup pull request's commit holds the kit's files with the adopter's names. Each update adds a commit with the kit's whole starter as a second parent, because its own result also holds the adopter's changes.
- **A file with one clash is left alone as a whole** and listed. No conflict marks are written, so a workflow or script never breaks on one.
- **What the kit's own setup wrote is kept** (2027-01-02, found by the dry run on a real account). `regenerate.sh` writes commits of the adopter's own repos, their checksums and the daily schedule into files the kit also changes, so every adopter would have had the same clashes. `three_way.py` puts those values into the other two versions before it merges. A commit and its checksum stay together: keeping only one would switch the guidance hook off. The jobs that move these values later are the same as before.
- **The setup's own list edits are made again, not merged** (2027-01-02, found by the trial pull requests on a real account). `regenerate.sh example-repos` and `evals-fleet` change `fleet.yml`, `repos.yml` and the fleet worker's repo list. The kit changes the same places, so `fleet.yml` clashed for everyone, and the worker's list came back with the example repos. `three_way.py` now makes the same edits on the other two versions first, with the setup's own code.
- **The update rebuilds what its own checks read** (`bootstrap/lib/update_pins.sh`, same trial: one of five pull requests was green). `actions.lock` missed the new workflows, `repos.yml` and `cloud-env-setup.sh` held the digest of a file the update had replaced, and the registry's own push hook refused its stale `skills.lock`. A pin to another repo's file moves only to a commit that holds the new file. Where neither repo is updated yet, the old pin stays and is listed, because a wrong one would stop cloud sessions from getting the guidance.
- **A clash is settled when one side holds all of the other's changes** (found by the second trial, where three of five pull requests were green). Dependabot raises the same lines the kit raises, so every adopter would have had these. Of two releases the higher stays, never below what the setup gave. A moved line, a commit sha, or a change only one side has still needs a person.
- **Two kit defects the same trial found.** `register-tasks.ps1` declared three memory map settings and never passed them on, so its lint failed in every new copy; the export now refuses a declared setting that is not used. The drift check ran the base branch's older engine with an option it did not have; it now asks first. The second trial found a third: the export cut the memory map task out of `Set-WslAutomationScheduledTasks.ps1` and left its summary line, so registering the tasks failed in every copy. The kit's CI now runs the exported Pester suite on Linux.
- **Optional content is never taken out.** The update refuses when the kit's copy lacks content the repo holds. `kit-update.sh` puts it into a scratch copy of the kit first.
- **No draft pull requests.** GitHub Free has none for private repos, so the title says how many files need the owner.
- **`--missing-only` stays** for a repo whose history was squashed, when no `--from` is given.

Reverse: remove `--update` and `three_way.py`, and have `kit-update.sh` and `update-kit.sh` use `--missing-only` again.

## Private context repos, and three messages (2027-01-02)

The same walk got further: the evals setup merged, and the first explorer build failed with a 404. The kit makes `repo-settings` private, and `explorer-data.yml` checked it out with `skills-evals`' own job token, which reads no other private repo.

- **The workflows skip a context repo that is not public.** `explorer-data.yml`, `routine-fixture-supply.yml` and `eval.yml` had the same checkout of `repo-settings` and `wsl-automation` (new patch `private_context.py`). Each asks GitHub first, without credentials. What needs a skipped repo reads as unknown, or is skipped with a reason.
- **No wider App.** Giving the `registry-read` App access to `repo-settings` would also work. But the explorer page is public and takes every context repo as public, so it must not get a private one.
- **The red `drift` check is now explained.** The pull request that adds `skills-evals` to `fleet.yml` brings settings that are not applied yet, and the check lists them. The docs, the pull request's own text and `add-evals.sh` say to merge it anyway. The check stays strict, because its list is what the reviewer reads.
- **`verify.sh` says what it leaves out.** Without `--only` it does not check whether the settings are applied, and it ended with "0 failed". It now names `status.sh`, which does.

Reverse: remove `private_context.py` and its manifest entry, revert the text changes, and re-run the export.

## The first explorer data (2027-01-02)

With the private repo skipped (above), the first explorer build still had no data. These stood in the way, one after the other.

- **Six evals without their skills are left out:** `audit-by-tracing`, `fan-out-triage`, `launch-top-level-claude-session`, the red-CI one for an example site, `scheduled-task-setup` and `tool-powershell`. The kit does not ship those skills. The skill count refuses an eval whose skill is in no registry, so it never published a count, and the explorer build stops without one. Their tests and one helper script go too. `export/tests/test_starter_census.py` runs the real count over what the kit ships.
- **The count failed after it was published.** It looked up the source's tracking issue by number. An adopter has no such issue, or has another one with that number. It now proposes draft evals only when the variable `SKILL_GAP_PARENT_ISSUE` names an issue.
- **Step 32 says how to make the first results file.** `skill-coverage.yml` run by hand is a dry run unless told otherwise, and nothing said that `explorer-data.yml` needs it first.

Reverse: revert this change and re-run the export.

## The first dashboard refresh (2027-01-02)

Next in the same walk. The refresh was written for a dashboard that already has a history, so a new one stopped or crashed on each missing piece. Its page then showed the example's rows and the source owner's own goals as the user's.

- **`dashboard/refresh/new_folder.py` makes the private folder** (new, in the overlay). The README said to copy `config.example/`, whose invented rows showed up as things waiting on the user. The helper writes the same four files from the user's names, with one real scheduled workflow, because the page reads an empty list as a failed load. `config.example/` stays: it shows each file's shape, and many tests use it.
- **A missing piece is a first run, not an error.** `refresh.sh` makes its own folders and run log, and names the README step when the thread list is missing. A private registry with no `explorer/private.json` is skipped, since nothing in the kit writes one. It still stops when that repo can't be read, as before.
- **The thread list can start from nothing.** `threads_from_transcripts.py` takes a missing list as "no thread read yet". An empty one still stops.
- **Two goals are out of the cost-benefit table.** The source owner set them for Dec 15, 2026, and the page showed them as missed.
- **The README gives the command for the `persistent/usage-events` branch.** The refresh reads the cost of each scheduled run from it, and nothing made it.

Reverse: revert this change and re-run the export.

## A first day, run end to end (2027-01-02)

Each fix above uncovered the next stop, because every test started from a system that already had history. The next one: the job that publishes the skill count refused the empty private registry that every new user has.

- **`export/tests/test_day_one.py` runs the whole first day** in the kit's CI: the count, its publishing, the explorer build, its publishing and alert jobs, then the first dashboard refresh. It runs the shipped workflows' own steps on what setup leaves behind, with a stand-in for GitHub. `skill-coverage.yml`'s `retirement` job and the other scheduled workflows are not in it.
- **A count of zero is published only where `may_be_empty: true` is declared,** which is the private registry. A public one with no skill is still refused as a wrong path, and a private one that can't be read still fails at its checkout.
- **Two false alarms are gone.** The first build would have opened an issue about a front page story the kit does not ship, and one about three skills "older than shown". The cross-check now waits for `explorer/tour.yml` to exist, and `evals/agent-made-origins.yml` starts empty: its rows were the source owner's own history.

Reverse: revert this change and re-run the export.

## A new user's explorer shows only their own history (2027-01-02)

The first real explorer page built and rendered, and told the source owner's story as the new user's.

- **A removal counts only where the registry once had the skill.** "Latest changes" listed four skills the source owner removed, with "its eval runs showed no benefit". They came from `docs/skill-impact.md`, which the registry ships with its history. `explorer_data.py` now leaves out an entry for a skill that registry's own git history never held. The log itself stays as it is: the registry's check refuses any pull request that drops an entry, so shortening it would fail the update of every older copy.
- **"0 help, of 4 evaluated" is "None evaluated yet."** The figure counted every skill that has an eval. It now counts those with a run or a verdict.
- **A dashboard without a claude.ai project.** `new_folder.py --no-project` records it, and the refresh then lists no threads instead of stopping for them. One of `--project` and `--no-project` is required. Without a project there is no scheduled refresh, and the README says to run it by hand.
- **"Adopting it" names what `refresh.sh` needs:** `DASHBOARD_HOME`, `ROUTINE_FIRES_LEDGER` and `WORKFLOWS_ROOT`.
- **"Adopting it" can be followed to a real dashboard.** It builds the data first, says which artifact type to start from and which documents to write, and leaves out `explorer_private`, a file most people never have. `dataset_docs.py --without explorer_private` keeps a later refresh from updating that missing document, which failed every other update with it.
- **No standing-yes log reads "Nothing logged yet",** with no count. A log that is named and can't be read still reads "Log not found".

`export/tests/test_day_one.py` checks the first three on a new account's state.

Reverse: revert this change and re-run the export.

## Two leftovers on a new user's pages (2027-01-02)

Seen when the source owner opened the test account's pages.

- **The front page's chart says "Nothing has been evaluated yet."** With no result it kept its heading and a note on how to read columns that were not there.
- **A scheduled workflow is not "Late" before its first run.** A row with no cron was late the moment it was added. It now reads "Not run yet" until twice its interval has passed since its `added` date. A row with no date is still late.

Reverse: revert this change and re-run the export.
