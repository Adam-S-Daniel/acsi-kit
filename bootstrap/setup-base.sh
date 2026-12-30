#!/usr/bin/env bash
# setup-base.sh [--config fleet.env] [--dry-run] [--items LIST] [--denylist PATH] [--with-codex] [--no-machine]
#
# Sets up the base (guidance, skills, settings, hooks, this machine; no evals)
# by running the other bootstrap scripts in order. Every stage skips what is
# already done, so after a failure or Ctrl-C, run it again and it resumes; it
# also picks up a setup begun by hand. It never merges a pull request: it
# prints the links and waits for you to merge.
#
#   1. preflight.sh, fleet.env's TIME_ZONE, and the denylist file (--denylist,
#      default ~/.config/privacy-denylist.txt)
#   2. add-content.sh, once: --items, default recommended
#   3. create-repos.sh (the five base repos)
#   4. set-secrets.sh --only privacy
#   5. create-environments.sh
#   6. create-apps.sh for the base Apps (in the browser), then again
#      create-environments.sh, for their ids
#   7. prints the Apps' install links (in the browser)
#   8. the gh actions-lock extension, if missing; copy-starter.sh for the five
#      repos; regenerate.sh --starters, which drops the example repos you do
#      not have and pins the repos to each other on those same branches; then
#      one pull request per repo
#   9. waits for the five to be merged, with merge commits, then runs
#      regenerate.sh --check for every base task. Only where one fails (a
#      squash merge, a setup begun by hand) it opens that task's own pull
#      request and waits for it
#  10. apply-settings.sh
#  11. one more pull request, in acsi-agentskills: the _agent-guidance commit
#      cloud sessions install the guidance from. It stays apart because it
#      needs your approval in the plugin-runtime-review environment, and a
#      repo's first pull request cannot run that gate
#  12. this machine (not with --no-machine): install-machine.sh (with
#      --with-codex if given), and wsl-automation's settings.env, filled from
#      fleet.env, never over an existing file. It schedules nothing
#  13. the Fleet worker and prompt-audit routines: asks for each one's fire
#      URL and bearer while _agent-guidance lacks them (Enter: later)
#  14. what is left for you
#
# --dry-run runs each script's own dry run where it can (or says in one line
# what it would do), asks nothing, waits for nothing and leaves this machine
# alone. While it waits it reads GitHub every SETUP_BASE_POLL_SECONDS (default
# 10) seconds. Bearers are read from a hidden prompt and reach gh on stdin
# only. Needs what preflight.sh checks.

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"

ITEMS="" DENYLIST="" MACHINE=1 CODEX=()
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --items) [ $# -ge 2 ] || die "--items needs a list (ids, recommended or none)"; ITEMS=$2; shift 2 ;;
    --items=*) ITEMS=${1#--items=}; shift ;;
    --denylist) [ $# -ge 2 ] || die "--denylist needs a path"; DENYLIST=$2; shift 2 ;;
    --with-codex) CODEX=(--with-codex); shift ;;
    --no-machine) MACHINE=0; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
load_config "$CONFIG"
O=$CFG_OWNER
POLL=${SETUP_BASE_POLL_SECONDS:-10}
[[ $POLL =~ ^[0-9]{1,4}$ ]] || die "SETUP_BASE_POLL_SECONDS wants a number of seconds"
# shellcheck disable=SC2034  # lib/stages.sh reads both
SELF=setup-base.sh STAGE_TRACK=base
# shellcheck source=lib/stages.sh
. "$HERE/lib/stages.sh"
mapfile -t REPOS < <(track_repos base)
BASE_APPS=(guidance-sync settings-admin settings-read)

# ------------------------------------------------------------------ 1
log "Owner $O, plan $CFG_PLAN$([ "$DRY_RUN" = 1 ] && echo ', DRY RUN'): setting up the base"
stage 1 "Check this machine and fleet.env"
child preflight.sh
require_time_zone
DENYLIST=${DENYLIST:-$HOME/.config/privacy-denylist.txt}
if [ ! -f "$DENYLIST" ]; then
  msg="no privacy denylist at $DENYLIST: write one regular expression per line there (docs/skills.md#the-privacy-check has a sample), or pass --denylist PATH"
  [ "$DRY_RUN" = 1 ] || stage_die ": $msg. $RESUME"
  warn "$msg"
fi

# ------------------------------------------------------------------ 2, 3, 4, 5
stage 2 "Add the optional content"
choices_file
if [ -z "$ITEMS" ] && [ -f "$CHOICES" ]; then skip "your content choices are recorded (--items adds more)"
else child add-content.sh --items "${ITEMS:-recommended}"; fi

stage 3 "Create the five base repos"
child create-repos.sh

stage 4 "Store the privacy denylist"
if [ -f "$DENYLIST" ]; then child set-secrets.sh --only privacy --denylist "$DENYLIST"
else later "set-secrets.sh --only privacy --denylist $DENYLIST"; fi

# In a dry run on a new account the repos do not exist, and the scripts that
# read them cannot run.
HAVE_REPOS=1
if [ "$DRY_RUN" = 1 ]; then
  for r in "${REPOS[@]}"; do
    gh_read "repos/$O/$r" && continue
    [ "$GH_HTTP" = 404 ] || stage_die ": could not read $O/$r (HTTP $GH_HTTP). $RESUME"
    HAVE_REPOS=0
  done
fi

stage 5 "Create the environments and variables"
if [ "$HAVE_REPOS" = 1 ]; then child create-environments.sh; else later "create-environments.sh"; fi

# ------------------------------------------------------------------ 6, 7
stage 6 "Create the base GitHub Apps"
if [ "$HAVE_REPOS" = 1 ]; then
  child create-apps.sh "${BASE_APPS[@]}"
  # It recorded the ids in fleet.env; this copies the one fleet.yml names.
  child create-environments.sh
else
  later "create-apps.sh ${BASE_APPS[*]} (in the browser), then create-environments.sh again"
fi

stage 7 "Install the Apps"
log "Open each link, choose Only select repositories, and pick the repos it names. This does not wait: do it now or while you review."
for app in "${BASE_APPS[@]}"; do
  if [ "$app" = settings-admin ] && [ "$CFG_PLAN" = free ]; then continue; fi
  log "  https://github.com/apps/$CFG_APP_NAME_PREFIX-$app/installations/new"
done
log "  Repos, the same for each: $(install_repos fleet base)"
if [ "$(owners | wc -l)" -gt 1 ]; then log "  Then, signed in as $CFG_OWNER_TWO, install each there too, on the repos of $CFG_OWNER_TWO's you want in the fleet."; fi

# ------------------------------------------------------------------ 8
stage 8 "Open one pull request per repo"
if ! "$GH" actions-lock --help >/dev/null 2>&1; then
  run_write "$GH" extension install github/gh-actions-lock
  did "installed the gh actions-lock extension"
fi
branch_of() { printf 'starter/%s' "$(kit_tree "$1")"; }
UNMERGED=() TO_OPEN=()
for r in "${REPOS[@]}"; do
  if [ "$HAVE_REPOS" = 0 ]; then later "copy-starter.sh starter/$(kit_tree "$r") $O/$r"; UNMERGED+=("$r"); continue; fi
  if starter_merged "$r"; then skip "$O/$r has its starter"; continue; fi
  pr_state "$r" "$(branch_of "$r")"
  # Merged since the line above looked: look again, or it would be copied again.
  if [ "$PR_STATE" = merged ] && starter_merged "$r"; then skip "$O/$r has its starter"; continue; fi
  UNMERGED+=("$r")
  [ "$PR_STATE" = open ] || TO_OPEN+=("$r")
  # A pushed branch is whole (one push): keep it, and any pins on it.
  if [ "$PR_STATE" = open ] || GIT_TERMINAL_PROMPT=0 git ls-remote --exit-code --heads "$GIT_BASE/$O/$r.git" "refs/heads/$(branch_of "$r")" >/dev/null 2>&1; then
    skip "$O/$r has its starter branch"
  else
    child copy-starter.sh --no-pr "$KIT/starter/$(kit_tree "$r")" "$O/$r"
  fi
done
if [ ${#UNMERGED[@]} -gt 0 ]; then
  if [ "$DRY_RUN" = 1 ]; then
    later "drop the example repos you do not have and pin the repos to each other on those branches (regenerate.sh --starters), then open the pull requests"
  else
    # In this order: each task pins a commit the ones before it have pushed.
    for task in example-repos run-health-sha skills-locks hook-pin; do child regenerate.sh --track base --starters "$task"; done
    # Optional (step 17), so its failure stops nothing.
    "$BASH" "$HERE/regenerate.sh" --config "$CONFIG" --track base --starters codex-pin \
      || warn "the Codex Cloud pin was not made (see above); if you use Codex Cloud, run bootstrap/regenerate.sh$(config_arg) codex-pin after the merges"
    child regenerate.sh --track base --starters actions-lock
    for r in "${TO_OPEN[@]}"; do child copy-starter.sh --pr-only "$KIT/starter/$(kit_tree "$r")" "$O/$r"; done
  fi
fi

# ------------------------------------------------------------------ 9
stage 9 "Wait for you to merge, then check the pins"
CES=scripts/cloud-env-setup.sh
# only_cloud_pin: whether all that check run-health-sha just reported is the
# pin stage 11 proposes.
only_cloud_pin() { ! grep '^NOT DONE: ' "$BOOT_WORK/check.out" | grep -qvF " $CES: " && grep -q '^NOT DONE: ' "$BOOT_WORK/check.out"; }
# remind_identity: once, before the first merge links. GitHub makes the merge
# commit in the browser, under the profile's name and the account's email.
REMINDED=0
remind_identity() {
  [ "$REMINDED" = 0 ] || return 0
  REMINDED=1
  log "Before you merge: turn on \"Keep my email addresses private\" at https://github.com/settings/emails, and make your profile's Name your OWNER_NAME handle or empty; the merge commits carry both for good."
}
# propose_and_wait <task>...: run each task and wait for what it opened.
propose_and_wait() {
  local t r waits=()
  for t in "$@"; do
    child regenerate.sh --track base "$t"
    while IFS= read -r r; do
      on_track base "$(regen_track "$t" "$r")" || continue
      pr_state "$r" "regenerate/$t"
      [ "$PR_STATE" != open ] || waits+=("$r|regenerate/$t|pr")
    done < <(regen_repos "$t")
  done
  [ ${#waits[@]} -gt 0 ] || stage_die ": $* is not done and opened no pull request: run bootstrap/regenerate.sh$(config_arg) --track base --check $1. $RESUME"
  remind_identity
  wait_for "${waits[@]}"
}
if [ "$DRY_RUN" = 1 ]; then
  later "wait for the merges, run regenerate.sh --check for every base task, and open a pull request only for one that fails"
else
  waits=()
  for r in "${UNMERGED[@]}"; do waits+=("$r|$(branch_of "$r")|starter"); done
  # shellcheck disable=SC2034  # lib/stages.sh prints it
  WAIT_NOTE="with a merge commit (not squash or rebase), after reading them, above all .github/workflows/"
  if [ ${#waits[@]} -gt 0 ]; then remind_identity; wait_for "${waits[@]}"; fi
  # skills-locks takes two rounds: the registry's lock, then its copies.
  for round in 1 2 3 4; do
    failing=()
    for task in example-repos skills-locks hook-pin run-health-sha actions-lock; do
      if check "$task"; then continue; fi
      grep -q '^NOT DONE: ' "$BOOT_WORK/check.out" || { cat "$BOOT_WORK/check.out" >&2; stage_die ": regenerate.sh --check $task failed, see above. $RESUME"; }
      if [ "$task" = run-health-sha ] && only_cloud_pin; then continue; fi
      sed -n 's/^NOT DONE: /  not done: /p' "$BOOT_WORK/check.out"
      failing+=("$task")
    done
    [ ${#failing[@]} -gt 0 ] || break
    [ "$round" -lt 4 ] || stage_die ": ${failing[*]} still not done after three rounds of pull requests. $RESUME"
    log "These need a pull request of their own (a starter was squashed or rebased, or merged before its pins were made)."
    propose_and_wait "${failing[@]}"
  done
  log "Every generated file is current on the default branches."
fi

# ------------------------------------------------------------------ 10, 11
stage 10 "Apply fleet.yml: protect every repo"
if [ "$HAVE_REPOS" = 1 ] && [ ${#UNMERGED[@]} = 0 ] || [ "$DRY_RUN" = 0 ]; then child apply-settings.sh --track base
else later "apply-settings.sh --track base"; fi
log "If a repo-settings run waits for approval in its fleet-apply environment, this did the same apply: you can reject that run."

stage 11 "Pin the guidance cloud sessions install"
if [ "$DRY_RUN" = 1 ]; then
  later "regenerate.sh run-health-sha, if that pin is not made (one pull request in $O/acsi-agentskills, with your approval), then wait for it"
elif check run-health-sha; then
  skip "$O/acsi-agentskills names a commit of your _agent-guidance"
else
  # shellcheck disable=SC2034  # lib/stages.sh prints it
  WAIT_NOTE="(the acsi-agentskills one first needs your approval: on its Checks tab open the waiting plugin-runtime-approval job, read the change and approve plugin-runtime-review)"
  propose_and_wait run-health-sha
  check run-health-sha || { cat "$BOOT_WORK/check.out" >&2; stage_die ": the pin is not on the default branch, see above. $RESUME"; }
fi

# ------------------------------------------------------------------ 12
SETTINGS=${WSL_AUTOMATION_SETTINGS:-$HOME/.config/wsl-automation/settings.env}
write_settings() {
  local example="$CFG_REPOS_DIR/wsl-automation/config/settings.env.example"
  if [ -e "$SETTINGS" ] || [ -L "$SETTINGS" ]; then skip "$SETTINGS exists; left as it is"; return 0; fi
  [ -f "$example" ] || { warn "no $example, so $SETTINGS was not written; fix the clone (see above) and run $SELF again"; return 0; }
  # The clone already has your owner's name; the two folders are fleet.env's.
  python3 -I - "$example" "$SETTINGS" "$CFG_REPOS_DIR" <<'PY' || stage_die ": could not write $SETTINGS. $RESUME"
import os, sys
src, dst, repos = sys.argv[1:4]
want = {"LESSONS_CLONE": repos + "/acsi-agentskills-private", "WSL_AUTOMATION_AGENT_OWNER_ROOTS": repos}
lines, seen = open(src, encoding="utf-8").read().split("\n"), set()
for i, l in enumerate(lines):
    key = l.split("=", 1)[0]
    if key in want and "=" in l:
        lines[i] = f"{key}={want[key]}"
        seen.add(key)
if seen != set(want):
    sys.exit("ERROR: settings.env.example has no " + ", ".join(sorted(set(want) - seen)) + " line")
os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
PY
  log "wrote $SETTINGS from the example, with your folders. It has SKILLS_EVALS_URL=none and WAITING_FEED_URL=none: those jobs do nothing yet"
}
stage 12 "Set up this machine"
MACHINE_DONE=0
if [ "$MACHINE" = 0 ]; then log "skipped (--no-machine)"
elif [ "$DRY_RUN" = 1 ]; then later "install-machine.sh ${CODEX[*]:-}, then write $SETTINGS unless it exists"
else
  child install-machine.sh "${CODEX[@]}" </dev/null
  write_settings
  MACHINE_DONE=1
fi

# ------------------------------------------------------------------ 13
stage 13 "Connect the Fleet worker and prompt-audit routines"
ROUTINES_LEFT=()
if [ "$DRY_RUN" = 1 ]; then
  later "ask for each routine's fire URL and bearer if _agent-guidance lacks them, and store both"
else
  log "Prompts, model and connectors for each are in docs/routines.md."
  ask_fire "Fleet worker" FLEET_WORKER_FIRE_URL FLEET_WORKER_FIRE_BEARER docs/routines.md#fleet-worker skippable \
    || ROUTINES_LEFT+=("The Fleet worker routine (docs/routines.md#fleet-worker), then run $SELF again to store its URL and bearer (step 27)")
  ask_fire "prompt-audit sweep" PROMPT_AUDIT_SWEEP_FIRE_URL PROMPT_AUDIT_SWEEP_FIRE_BEARER docs/routines.md#prompt-audit-sweep skippable \
    || ROUTINES_LEFT+=("The prompt-audit sweep routine (docs/routines.md#prompt-audit-sweep), then the same (step 28)")
fi

# ------------------------------------------------------------------ 14
stage 14 "What is left"
detect_os
log "Only you can do these:"
log "  - The Apps' installations, if you have not yet (stage 7's links; step 7)"
if [ "$DRY_RUN" = 0 ] && ! check codex-pin; then
  log "  - Only if you use Codex Cloud: bootstrap/regenerate.sh$(config_arg) codex-pin, then merge its pull request (step 17)"
fi
for l in "${ROUTINES_LEFT[@]}"; do log "  - $l"; done
log "  - https://claude.ai/code: each cloud environment's setup script and allowed domains (docs/machine.md#cloud-environments; step 23)"
log "  - https://claude.ai/code/routines: the agent changelog watcher (docs/routines.md#agent-changelog-watcher; step 29)"
log "  - https://claude.ai/code/routines: memory curation and memory promotion (docs/routines.md#memory-curation; step 30)"
if [ "$MACHINE_DONE" = 0 ]; then log "  - bootstrap/install-machine.sh$(config_arg) on each durable machine (step 21), then its settings.env (step 22)"
elif [ "$IS_WSL" = 1 ]; then log "  - Windows' scheduled jobs: the git clone and register-tasks.ps1 lines printed in stage 12 (docs/machine.md#scheduled-jobs-wsl-automation; step 22)"; fi
[ "$MACHINE_DONE" = 0 ] || log "  - Any other durable machine: bootstrap/install-machine.sh$(config_arg) there (step 21)"
if [ "$(owners | wc -l)" -gt 1 ]; then log "  - $CFG_OWNER_TWO's repos, once fleet.yml names any: gh auth switch to that account, then bootstrap/apply-settings.sh$(config_arg) --owner $CFG_OWNER_TWO"; fi
log "Then record them, with one --mark for each you did, and see what remains:"
log "  bootstrap/status.sh$(config_arg) --track base --mark 7 --mark 21 --mark 22 --mark 23 --mark 29 --mark 30"
