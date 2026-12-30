# lib/stages.sh: what the two run-everything scripts, setup-base.sh and
# add-evals.sh, share. Sourced after lib/common.sh, never run. The caller sets
# SELF (its own name, for messages), STAGE_TRACK (base or evals), POLL (seconds
# between reads while it waits), O (the owner) and HERE.
#
#   stage <n> <name>        start a numbered stage
#   child <script> [args]   run a sibling script; a failure stops with the stage
#   later <line>            in a dry run, what a script that cannot run yet would do
#   check <task>            regenerate.sh --check, on STAGE_TRACK (read-only)
#   starter_merged <repo>   whether that repo's starter is on its default branch
#   pr_state <repo> <branch>   PR_STATE and PR_URL of that branch's pull request
#   wait_for <item>...      wait until the owner has merged; never merges
#   ask_fire <routine> <url variable> <bearer secret> <doc> <how>
#                           ask for a routine's fire URL and bearer, store both

STAGE=0 STAGE_NAME=""
stage() { STAGE=$1 STAGE_NAME=$2; log ""; log "== $1. $2"; }
RESUME="Fix it and run $SELF again: a rerun resumes."
stage_die() { die "stage $STAGE ($STAGE_NAME)$1"; }
later() { printf 'DRY-RUN: %s\n' "$*"; }

# child <script> [args]: run a sibling with this --config and --dry-run; it
# inherits stdin, so it can ask.
child() {
  local script=$1 a=(--config "$CONFIG"); shift
  [ "$DRY_RUN" = 0 ] || a+=(--dry-run)
  "$BASH" "$HERE/$script" "${a[@]}" "$@" || stage_die " failed: $script, see above. $RESUME"
}
check() { "$BASH" "$HERE/regenerate.sh" --config "$CONFIG" --track "$STAGE_TRACK" --check "$1" >"$BOOT_WORK/check.out" 2>&1; }

starter_merged() {
  gh_read "repos/$O/$1/contents/$(starter_file "$1")" && return 0
  [ "$GH_HTTP" = 404 ] || stage_die ": could not read $O/$1 (HTTP $GH_HTTP). $RESUME"
  return 1
}
# pr_state <repo> <branch>: PR_STATE is open, merged, closed or none, from the
# pull requests of that branch (an open one first, else the newest); PR_URL.
pr_state() {
  local line
  gh_read "repos/$O/$1/pulls?head=$O:$2&state=all&per_page=30" \
    || stage_die ": could not read the pull requests of $O/$1 (HTTP $GH_HTTP). $RESUME"
  line=$(printf '%s' "$GH_OUT" | jq -r '
    ([.[] | select(.state == "open")][0] // .[0]) as $p
    | if $p == null then "none -"
      else (if $p.state == "open" then "open" elif $p.merged_at != null then "merged" else "closed" end) + " " + $p.html_url end')
  PR_STATE=${line%% *} PR_URL=${line#* }
}

# wait_for <item>...: an item is <repo>|<branch>|<what says it is done>:
# starter (the repo's starter is on its default branch), a regenerate.sh task
# whose --check must pass, "pr" (the pull request is merged), or "pr:<task>"
# (merged, or closed while that task's --check passes). Prints the open links
# once, then polls.
wait_for() {
  local item repo branch how pending idle=0 printed=0 open
  local -A done_item=()
  while :; do
    pending=() open=()
    for item in "$@"; do
      [ -z "${done_item[$item]:-}" ] || continue
      IFS='|' read -r repo branch how <<<"$item"
      pr_state "$repo" "$branch"
      if [ "$PR_STATE" = open ]; then pending+=("$item"); open+=("$PR_URL"); continue; fi
      case $how in
        starter) if starter_merged "$repo"; then done_item[$item]=1; continue; fi ;;
        pr) if [ "$PR_STATE" != closed ]; then done_item[$item]=1; continue; fi ;;
        pr:*) if [ "$PR_STATE" != closed ] || check "${how#pr:}"; then done_item[$item]=1; continue; fi ;;
        *) if check "$how"; then done_item[$item]=1; continue; fi ;;
      esac
      [ "$PR_STATE" != closed ] \
        || stage_die ": $PR_URL was closed without merging. Reopen and merge it, or run $SELF again to open a new one."
      pending+=("$item")
    done
    [ ${#pending[@]} -gt 0 ] || return 0
    if [ ${#open[@]} -gt 0 ]; then
      idle=0
      if [ "$printed" = 0 ]; then
        log "Review and merge these${WAIT_NOTE:+ $WAIT_NOTE}; this continues by itself (Ctrl-C is safe: a rerun resumes):"
        printf '  %s\n' "${open[@]}"
        printed=1
      fi
    else
      # Nothing to merge and still not done: GitHub may lag a moment.
      idle=$((idle + 1))
      [ "$idle" -lt 30 ] || stage_die ": no pull request is open and the work is not on the default branch. $RESUME"
    fi
    sleep "$POLL"
  done
}

# ask_fire <routine> <url variable> <bearer secret> <doc> <required|skippable>:
# unless _agent-guidance has both, ask for them and store them there. The
# bearer is read hidden and reaches gh on stdin only. skippable: Enter (or no
# terminal) at either prompt stores nothing and returns 1.
ask_fire() {
  local routine=$1 url_var=$2 bearer_name=$3 doc=$4 how=$5 url bearer=""
  repo_variables "$O/_agent-guidance" || stage_die ": could not list the variables of $O/_agent-guidance (HTTP $GH_HTTP). $RESUME"
  url=$(awk -F'\t' -v n="$url_var" '$1 == n {print $2}' <<<"$REPO_VARS_OUT")
  value_names secret "$O/_agent-guidance" - || stage_die ": could not list the secrets of $O/_agent-guidance (HTTP $GH_HTTP). $RESUME"
  if [ -n "$url" ] && [ "$url" != none ] && grep -qxF -- "$bearer_name" <<<"$NAMES_OUT"; then
    skip "$O/_agent-guidance has the $routine's fire URL and bearer"; return 0
  fi
  log "Create the $routine task at https://claude.ai/code/routines ($doc): an API trigger, no schedule."
  printf 'Its fire URL (https://api.anthropic.com/v1/claude_code/routines/trig_.../fire)%s: ' "$([ "$how" = required ] || echo ', or Enter to do this later')" >&2
  url=""
  IFS= read -r url || [ "$how" = skippable ] || stage_die ": no value given. $RESUME"
  url=${url//[[:space:]]/}
  if [ -z "$url" ] && [ "$how" = skippable ]; then printf '\n' >&2; return 1; fi
  [[ $url =~ ^https://api\.anthropic\.com/v1/claude_code/routines/trig_[A-Za-z0-9]{1,64}/fire$ ]] \
    || stage_die ": that is not a routine fire URL. $RESUME"
  printf 'Its bearer token (shown once; input hidden): ' >&2
  IFS= read -rs bearer || [ "$how" = skippable ] || stage_die ": no value given. $RESUME"
  printf '\n' >&2
  if [ -z "$bearer" ] && [ "$how" = skippable ]; then return 1; fi
  [[ $bearer =~ ^[[:graph:]]{16,4096}$ ]] || stage_die ": that does not look like a bearer token (16+ printable characters, no spaces). $RESUME"
  # The secret first: a URL without its bearer is what makes a fire fail.
  set_value secret "$O/_agent-guidance" - "$bearer_name" < <(printf '%s' "$bearer")
  bearer=""
  set_value variable "$O/_agent-guidance" - "$url_var" < <(printf '%s' "$url")
  log "stored $bearer_name and $url_var in $O/_agent-guidance"
}
