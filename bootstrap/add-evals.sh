#!/usr/bin/env bash
# add-evals.sh [--config fleet.env] [--dry-run] [--denylist PATH] [--no-machine]
#
# Adds evals (skills-evals and its loop) to a finished base setup, by running
# the other bootstrap scripts in order. Every stage skips what is already
# done, so after a failure or Ctrl-C, run it again and it resumes. It never
# merges a pull request: it prints the links and waits for you to merge.
# It stops at once on CLAUDE_PLAN=pro: evals need Max 5x or Ultra.
#
#   1. create-repos.sh skills-evals
#   2. set-secrets.sh --only privacy (--denylist, default
#      ~/.config/privacy-denylist.txt)
#   3. copy-starter.sh starter/skills-evals: the skills-evals pull request,
#      skipped once it is merged
#   4. create-apps.sh eval-improve registry-read (in the browser)
#   5. names the base Apps to add skills-evals to (in the browser)
#   6. the Loop worker routine: asks for its fire URL and bearer while they
#      are not set on _agent-guidance. This is before stage 8, which flips
#      EVALS_REPO
#   7. asks for the four federation ids while they are empty in fleet.env
#      (optional: Enter on the first skips them)
#   8. waits for the skills-evals pull request to be merged, then
#      create-environments.sh
#   9. set-secrets.sh --only routine-fire (the eval runner routine)
#  10. asks for your weekly reset day and time while WEEKLY_RESET is empty in
#      fleet.env (Enter skips), then regenerate.sh account-week, run-health-sha
#      and actions-lock, each only if its check fails
#  11. regenerate.sh evals-fleet (two pull requests), waits for every open
#      pull request to be merged, then apply-settings.sh
#  12. this machine (not with --no-machine): in wsl-automation's settings.env,
#      SKILLS_EVALS_URL=none becomes your skills-evals; one session miner dry
#      run; then the two jobs are scheduled (WSL: Windows runs them already)
#  13. what is left for you
#
# --dry-run runs each script's own dry run (or says in one line what it would
# do, before skills-evals exists), asks nothing, waits for nothing and leaves
# this machine alone. While it waits it reads GitHub every
# ADD_EVALS_POLL_SECONDS (default 10) seconds. Bearers are read from a hidden
# prompt and reach gh on stdin only. Needs: git, gh, jq, python3.

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"

DENYLIST="" MACHINE=1
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --denylist) [ $# -ge 2 ] || die "--denylist needs a path"; DENYLIST=$2; shift 2 ;;
    --no-machine) MACHINE=0; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
require_tools git jq python3 "$GH"
load_config "$CONFIG"
evals_fit_plan || die "$EVALS_NEED_MAX"
O=$CFG_OWNER
POLL=${ADD_EVALS_POLL_SECONDS:-10}
[[ $POLL =~ ^[0-9]{1,4}$ ]] || die "ADD_EVALS_POLL_SECONDS wants a number of seconds"
STARTER_BRANCH=starter/skills-evals

# shellcheck disable=SC2034  # lib/stages.sh reads both
SELF=add-evals.sh STAGE_TRACK=evals
# shellcheck source=lib/stages.sh
. "$HERE/lib/stages.sh"

# ------------------------------------------------------------------ 0
for r in repo-settings _agent-guidance; do
  if ! gh_read "repos/$O/$r"; then
    [ "$GH_HTTP" = 404 ] || die "could not read $O/$r (HTTP $GH_HTTP)"
    die "$O/$r does not exist: finish /adopt first (bootstrap/status.sh$(config_arg) --track base)"
  fi
done
log "Owner $O$([ "$DRY_RUN" = 1 ] && echo ', DRY RUN'): adding evals"
HAVE_REPO=1
evals_repo_exists || HAVE_REPO=0

# ------------------------------------------------------------------ 1, 2
stage 1 "Create skills-evals"
child create-repos.sh "$EVALS_REPO"

stage 2 "Store the privacy denylist"
args=(--only privacy)
if [ -n "$DENYLIST" ]; then args+=(--denylist "$DENYLIST")
elif [ "$DRY_RUN" = 0 ] || [ -f "$HOME/.config/privacy-denylist.txt" ]; then args+=(--denylist "$HOME/.config/privacy-denylist.txt"); fi
child set-secrets.sh "${args[@]}"

# ------------------------------------------------------------------ 3
stage 3 "Open the skills-evals pull request"
STARTED=0
if [ "$HAVE_REPO" = 1 ] || [ "$DRY_RUN" = 0 ]; then
  if starter_merged "$EVALS_REPO"; then STARTED=1; skip "the skills-evals starter is merged"
  else child copy-starter.sh "$KIT/starter/skills-evals" "$O/$EVALS_REPO"; fi
else
  later "copy-starter.sh starter/skills-evals $O/$EVALS_REPO (opens its pull request)"
fi

# ------------------------------------------------------------------ 4, 5
stage 4 "Create the two eval GitHub Apps"
if [ "$HAVE_REPO" = 1 ] || [ "$DRY_RUN" = 0 ]; then
  child create-apps.sh eval-improve registry-read
else
  later "create-apps.sh eval-improve registry-read (in the browser)"
fi

stage 5 "Add skills-evals to the base Apps"
if [ "$CFG_OWNER_TYPE" = org ]; then page="https://github.com/organizations/$O/settings/installations"
else page=https://github.com/settings/installations; fi
log "At $page, add $EVALS_REPO to the repositories of:"
log "  $CFG_APP_NAME_PREFIX-guidance-sync"
[ "$CFG_PLAN" = free ] || log "  $CFG_APP_NAME_PREFIX-settings-admin"
log "  $CFG_APP_NAME_PREFIX-settings-read"
log "Also install the two Apps of stage 4, if you have not yet: create-apps.sh prints each one's install link when it creates it. status.sh step 34 confirms this."

# ------------------------------------------------------------------ 6
stage 6 "Connect the Loop worker routine"
if [ "$DRY_RUN" = 1 ]; then
  later "ask for the Loop worker's fire URL and bearer if _agent-guidance lacks them, and store both"
else
  ask_fire "Loop worker" LOOP_WORKER_FIRE_URL LOOP_WORKER_FIRE_BEARER docs/routines.md#fleet-worker required
fi

# ------------------------------------------------------------------ 7
stage 7 "Federation ids (optional)"
FED=(ANTHROPIC_FEDERATION_RULE_ID ANTHROPIC_ORGANIZATION_ID ANTHROPIC_SERVICE_ACCOUNT_ID ANTHROPIC_WORKSPACE_ID)
empty=()
for k in "${FED[@]}"; do v=CFG_$k; [ -n "${!v}" ] || empty+=("$k"); done
if [ ${#empty[@]} = 0 ]; then
  skip "fleet.env has the four federation ids"
elif [ "$DRY_RUN" = 1 ]; then
  later "ask for ${empty[*]} and write them to fleet.env"
else
  log "eval.yml's runs on GitHub need these (docs/evals-and-loop.md#workload-identity-federation). Enter skips."
  for k in "${empty[@]}"; do
    printf '%s: ' "$k" >&2
    v=""
    IFS= read -r v || true
    v=${v//[[:space:]]/}
    if [ -z "$v" ]; then
      # Enter on the first of the four skips them all.
      [ ${#empty[@]} != 4 ] || [ "$k" != "${FED[0]}" ] || break
      continue
    fi
    _valid_value "$k" "$v" || die "stage 7: that is not a valid $k. $RESUME"
    set_config_value "$k" "$v"
  done
  for k in "${FED[@]}"; do
    v=CFG_$k
    if [ -z "${!v}" ]; then
      log "Skipped. credit-lane.yml ships on, and each run ends with a notice until the four ids are set (docs/evals-and-loop.md#workload-identity-federation)."
      break
    fi
  done
fi

# ------------------------------------------------------------------ 8
stage 8 "Create the environment and variables"
if [ "$DRY_RUN" = 1 ]; then
  [ "$STARTED" = 1 ] || later "wait for the skills-evals pull request to be merged"
elif [ "$STARTED" = 0 ]; then
  wait_for "$EVALS_REPO|$STARTER_BRANCH|starter"
fi
child create-environments.sh

# ------------------------------------------------------------------ 9
stage 9 "Store the eval runner's bearer and trigger id"
if [ "$DRY_RUN" = 0 ]; then
  have=0
  if value_names secret "$O/$EVALS_REPO" routine-fire && grep -qxF EVAL_ROUTINE_FIRE_BEARER <<<"$NAMES_OUT" \
    && value_names variable "$O/$EVALS_REPO" routine-fire && grep -qxF ROUTINE_TRIGGER_ID <<<"$NAMES_OUT"; then have=1; fi
  [ "$have" = 1 ] || log "Create the eval runner routine at https://claude.ai/code/routines (docs/routines.md#the-eval-runner): an API trigger, the prompt in skills-evals' docs/routine/eval-runner-prompt.md."
fi
child set-secrets.sh --only routine-fire

# ------------------------------------------------------------------ 10
stage 10 "Pin skills-evals' generated files"
WAITS=()
if [ "$DRY_RUN" = 1 ] && [ "$STARTED" = 0 ]; then
  later "regenerate.sh account-week, run-health-sha and actions-lock, if their checks fail"
else
  # skills-evals ships with the source owner's allowance week.
  if check account-week; then skip "regenerate.sh account-week is done"
  else
    if [ -z "$CFG_WEEKLY_RESET" ] && [ "$DRY_RUN" = 0 ]; then
      log "skills-evals still has the allowance week the kit ships, not yours. Give the day and time your weekly"
      log "  allowance resets, as claude.ai's Settings, Usage shows it, in your TIME_ZONE. Enter skips."
      printf 'Weekly reset (such as Mon 13:00): ' >&2
      v=""
      IFS= read -r v || true
      v=$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<<"$v")
      if [ -n "$v" ]; then
        _valid_value WEEKLY_RESET "$v" || die "stage 10: that is not a day and a 24-hour time, such as Mon 13:00. $RESUME"
        set_config_value WEEKLY_RESET "$v"
        CFG_WEEKLY_RESET=$v
      fi
    fi
    if [ -n "$CFG_WEEKLY_RESET" ]; then
      child regenerate.sh --track evals account-week
      WAITS+=("$EVALS_REPO|regenerate/account-week|account-week")
    elif [ "$DRY_RUN" = 1 ]; then
      later "ask for your weekly reset day and time, and regenerate.sh account-week"
    else
      log "Skipped. Step 35 stays not done until the allowance week is yours: set WEEKLY_RESET in fleet.env and run add-evals.sh again."
    fi
  fi
  for task in run-health-sha actions-lock; do
    if [ "$task" = actions-lock ] && ! "$GH" actions-lock --help >/dev/null 2>&1; then
      warn "gh actions-lock is not installed (gh extension install github/gh-actions-lock), so actions.lock was not checked; verify.sh --only regen:actions-lock does later"
      continue
    fi
    if check "$task"; then skip "regenerate.sh $task is done"; continue; fi
    child regenerate.sh --track evals "$task"
    WAITS+=("$EVALS_REPO|regenerate/$task|$task")
  done
fi

# ------------------------------------------------------------------ 11
stage 11 "Declare skills-evals in fleet.yml and apply the settings"
if [ "$DRY_RUN" = 1 ] && [ "$HAVE_REPO" = 0 ]; then
  later "regenerate.sh evals-fleet (two pull requests), then wait for them"
elif [ "$DRY_RUN" = 1 ]; then
  child regenerate.sh --track evals evals-fleet
elif check evals-fleet; then
  skip "regenerate.sh evals-fleet is done"
else
  child regenerate.sh --track evals evals-fleet
  log "The drift check on the repo-settings pull request is red by design: it lists the settings this stage applies after the merge. Merge it anyway."
  WAITS+=("repo-settings|regenerate/evals-fleet|pr:evals-fleet" "_agent-guidance|regenerate/evals-fleet|pr:evals-fleet")
fi
if [ ${#WAITS[@]} -gt 0 ] && [ "$DRY_RUN" = 0 ]; then
  wait_for "${WAITS[@]}"
  check evals-fleet || { cat "$BOOT_WORK/check.out"; die "stage 11: skills-evals is not declared on the default branches yet. $RESUME"; }
fi
child apply-settings.sh

# ------------------------------------------------------------------ 12
# rewrite_url <settings.env> <url>: a line that is exactly
# SKILLS_EVALS_URL=none becomes the URL; atomic, keeps the mode.
rewrite_url() {
  python3 -I - "$1" "$2" <<'PY'
import os, sys, tempfile
path, url = os.path.realpath(sys.argv[1]), sys.argv[2]
lines = open(path, "rb").read().split(b"\n")
if b"SKILLS_EVALS_URL=none" not in lines:
    sys.exit(0)
new = b"SKILLS_EVALS_URL=" + url.encode()
lines = [new if l == b"SKILLS_EVALS_URL=none" else l for l in lines]
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".settings.env.")
with os.fdopen(fd, "wb") as f:
    f.write(b"\n".join(lines))
os.chmod(tmp, os.stat(path).st_mode & 0o7777)
os.replace(tmp, path)
print("changed")
PY
}
machine() {
  local settings=${WSL_AUTOMATION_SETTINGS:-$HOME/.config/wsl-automation/settings.env}
  local wa="$CFG_REPOS_DIR/wsl-automation" url="https://github.com/$O/$EVALS_REPO.git" kind jobs=usage-census,session-miner changed
  if [ ! -f "$settings" ] || [ ! -d "$wa" ]; then
    [ -f "$settings" ] || log "No $settings on this machine."
    [ -d "$wa" ] || log "No wsl-automation clone at $wa."
    log "To run the session miner and usage census on a machine: set SKILLS_EVALS_URL=$url in its ~/.config/wsl-automation/settings.env,"
    log "  then in its wsl-automation clone: bash scripts/run-session-miner.sh --dry-run"
    log "  and, on Linux or macOS: bash scripts/unix/install-schedule.sh <systemd|launchd|cron> --jobs $jobs"
    return 0
  fi
  if ! changed=$(rewrite_url "$settings" "$url"); then
    warn "could not rewrite $settings; set SKILLS_EVALS_URL=$url there and run add-evals.sh again"; return 0
  fi
  [ -z "$changed" ] || log "set SKILLS_EVALS_URL=$url in $settings"
  if ! (cd "$wa" && "$BASH" scripts/run-session-miner.sh --dry-run </dev/null); then
    warn "the session miner's dry run failed in $wa, so nothing was scheduled; fix it (see above) and run add-evals.sh again"; return 0
  fi
  detect_os
  if [ "$IS_WSL" = 1 ]; then log "WSL: the Windows scheduled tasks are registered already; nothing to schedule."; return 0; fi
  if [ "$OS_KIND" = macos ]; then kind=launchd
  elif systemctl --user show-environment >/dev/null 2>&1; then kind=systemd
  else
    kind=cron
    # cron's installer replaces its whole block: keep a waiting feed already there.
    if grep -q "run-task.sh' waiting-feed" <<<"$(crontab -l 2>/dev/null)"; then jobs+=,waiting-feed; fi
  fi
  (cd "$wa" && "$BASH" scripts/unix/install-schedule.sh "$kind" --jobs "$jobs" </dev/null) \
    || warn "scheduling failed: in $wa run bash scripts/unix/install-schedule.sh $kind --jobs $jobs"
}
stage 12 "Set up this machine"
if [ "$MACHINE" = 0 ]; then log "skipped (--no-machine)"
elif [ "$DRY_RUN" = 1 ]; then later "set SKILLS_EVALS_URL in wsl-automation's settings.env, run one session miner dry run, schedule the two jobs"
else machine; fi

# ------------------------------------------------------------------ 13
stage 13 "What is left"
log "  Confirm each thing you did in the browser:"
log "    bootstrap/status.sh$(config_arg) --track evals --mark 34   (the Apps are installed, skills-evals added)"
log "    bootstrap/status.sh$(config_arg) --track evals --mark 41   (the Loop worker routine)"
log "    bootstrap/status.sh$(config_arg) --track evals --mark 24   (the eval runner routine)"
log "  Optional: your explorer and the dashboard (docs/routines.md#dashboard-refresh)."
log "  Then check everything: bootstrap/verify.sh$(config_arg)"
