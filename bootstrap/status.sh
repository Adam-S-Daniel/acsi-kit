#!/usr/bin/env bash
# status.sh [--config fleet.env] [--track base|evals|all] [--mark <id>] [--unmark <id>]
#
# Where you are in the quick start. Read-only toward GitHub: it makes no write
# call. For each step in steps.json it decides done or not done from the real
# state where it can:
#
#   config  fleet.env exists, parses, and sets OWNER, PLAN and CLAUDE_PLAN (step 0);
#   verify  verify.sh --track <the step's track> --only <groups> reports no
#           FAIL and at least one PASS (so a base step never looks at
#           skills-evals, and adding evals never undoes a base step);
#   files   each named starter file is on the repo's default branch (a
#           contents read), so the starter's pull request has been merged;
#   ask     what nothing here can see (an App installation, a routine saved
#           at claude.ai, a pasted setup script, another machine): done once
#           you say so with --mark <id>, undone with --unmark <id>. The
#           content step is also done once add-content.sh has recorded your
#           choices (<state file without .json>.content-choices.json).
#
# Answers to ask steps live in one JSON file per owner, outside every repo:
# ${ADOPT_STATE_FILE:-${XDG_STATE_HOME:-$HOME/.local/state}/adopt-the-whole-system/<owner>.json}.
# A path inside this kit or any git work tree is refused. It never prompts.
#
# Prints one line per step (done, next, todo, optional, or "asked: done"),
# then "N of M done", how many required steps of each track are done, and
# the next step: title, time estimate, kind, what to run and the docs section
# that explains it. Every bootstrap command it prints carries your --config
# when it is not ./fleet.env, and every status.sh hint your --track when it is
# not all, so it runs as printed; <you> in a step's command is your OWNER. Steps are sequential: the first step not done is next, except
# that an optional step never blocks the next one. The counts are of required
# steps: an optional step is listed, done or not, and never counted, so a
# track reads "M of M done" whether or not its optional steps were taken.
#
# Each step has a track (steps.json): base, the guidance, skills, settings,
# hooks and machines /adopt sets up, or evals, what /adopt-evals adds for the
# eval loop (none of it on CLAUDE_PLAN=pro, which lists the base alone). --track base or --track evals lists only that track's steps and
# picks the next step among them; the default, all, lists every step. A step done earlier can turn not done when something changes under it
# (a merged pull request that breaks a pin); rerun it.
# Exit 0 whatever the progress; 1 only on its own errors. Never prints a
# secret or variable value (verify.sh reads names only). Needs: gh, jq.

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"

STEPS_FILE=$HERE/steps.json
MARKS=() UNMARKS=() TRACK=all
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --mark) [ $# -ge 2 ] || die "--mark needs a step id"; MARKS+=("$2"); shift ;;
    --unmark) [ $# -ge 2 ] || die "--unmark needs a step id"; UNMARKS+=("$2"); shift ;;
    --track) [ $# -ge 2 ] || die "--track needs base, evals or all"; TRACK=$2; shift ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done
check_track "$TRACK"
require_tools jq

# ------------------------------------------------------------------ steps
[ -f "$STEPS_FILE" ] || die "steps file not found: $STEPS_FILE"
jq -e '.steps | type == "array" and length > 0' "$STEPS_FILE" >/dev/null 2>&1 || die "$STEPS_FILE: no steps list"
IDS=()
declare -A TITLE KIND RUN LINK MIN CTYPE CARG OPT CTAG TRK
while IFS=$'\t' read -r id title kind run link minutes ctype opt ctag trk carg; do
  [ -z "${TITLE[$id]+set}" ] || die "$STEPS_FILE: step id $id appears twice"
  case $ctype in config|verify|files|ask) ;; *) die "$STEPS_FILE: step $id has an unknown check type: $ctype" ;; esac
  case $trk in base|evals) ;; *) die "$STEPS_FILE: step $id has an unknown track: $trk (want base or evals)" ;; esac
  IDS+=("$id") TITLE[$id]=$title KIND[$id]=$kind RUN[$id]=$run LINK[$id]=$link MIN[$id]=$minutes CTYPE[$id]=$ctype CARG[$id]=$carg OPT[$id]=$opt CTAG[$id]=$ctag TRK[$id]=$trk
done < <(jq -r '.steps[] | [.id, .title, .kind, (.run | gsub("`"; "")), .link, (.minutes | tostring), .check.type, (if .optional then "yes" else "no" end), (.check.record // "-"),
  (if (.track | type) == "string" and .track != "" then .track else "-" end),
  (if .check.type == "verify" then (.check.groups | join(","))
   elif .check.type == "files" then ([.check.files[] | .repo + ":" + .path] | join(" "))
   else "" end)] | @tsv' "$STEPS_FILE")

for id in "${MARKS[@]}" "${UNMARKS[@]}"; do
  [ -n "${TITLE[$id]+set}" ] || die "no step $id in steps.json"
  [ "${CTYPE[$id]}" = ask ] || [ "$(jq -r --arg id "$id" '.steps[] | select(.id == $id) | .check.by_hand // false' "$STEPS_FILE")" = true ] \
    || die "step $id is checked against the real state, so status.sh decides it; only ask steps (and the App installation steps, which gh's sign-in cannot read) take --mark or --unmark"
done

# ------------------------------------------------------------------ config
CONFIG_OK=0 CONFIG_ERR=""
if [ ! -f "$CONFIG" ]; then
  CONFIG_ERR="no $CONFIG yet"
elif CONFIG_ERR=$( (load_config "$CONFIG") 2>&1 >/dev/null ); then
  load_config "$CONFIG"; CONFIG_OK=1
fi
if [ "$CONFIG_OK" = 0 ] && [ $((${#MARKS[@]} + ${#UNMARKS[@]})) -gt 0 ]; then
  die "--mark and --unmark need a valid fleet.env (its OWNER names the state file): $CONFIG_ERR"
fi

# Evals need Max 5x or Ultra, so on Pro only the base's steps are listed.
NO_EVALS=0
if [ "$CONFIG_OK" = 1 ] && ! evals_fit_plan; then
  NO_EVALS=1
  if [ "$TRACK" = evals ]; then log "$EVALS_NEED_MAX"; exit 0; fi
  TRACK=base
fi

# ------------------------------------------------------------------ state file
declare -A ASKED
if [ "$CONFIG_OK" = 1 ]; then
  choices_file
  if [ -f "$STATE" ]; then
    jq -e '.done | type == "array" and all(.[]; type == "string")' "$STATE" >/dev/null 2>&1 \
      || die "$STATE is not a status state file (want {\"done\": [<step id>, ...]})"
    while IFS= read -r id; do ASKED[$id]=1; done < <(jq -r '.done[]' "$STATE")
  fi
  if [ $((${#MARKS[@]} + ${#UNMARKS[@]})) -gt 0 ]; then
    for id in "${MARKS[@]}"; do ASKED[$id]=1; did "marked step $id done (your answer)"; done
    for id in "${UNMARKS[@]}"; do unset "ASKED[$id]"; did "marked step $id not done"; done
    if [ "$DRY_RUN" = 0 ]; then
      mkdir -p "$(dirname "$STATE")"; chmod 700 "$(dirname "$STATE")"
      tmp=$(mktemp "$(dirname "$STATE")/.status.XXXXXX")
      { for id in "${IDS[@]}"; do [ -z "${ASKED[$id]:-}" ] || printf '%s\n' "$id"; done; } \
        | jq -R . | jq -s '{done: .}' > "$tmp"
      mv "$tmp" "$STATE"
    fi
  fi
fi

# ------------------------------------------------------------------ checks
declare -A STEP_DONE DETAIL VERIFY_RC VERIFY_OUT
# This script never writes to GitHub, so its verify.sh children share which
# repos are not renamed, and those repos' bodies (lib/common.sh's
# _repo_renamed), instead of each asking again.
mkdir "$BOOT_WORK/rename-share"; export KIT_RENAME_SHARE="$BOOT_WORK/rename-share"
[ "$CONFIG_OK" = 0 ] || require_tools "$GH"
check_verify() { # id groups track
  local g=$3:$2 out="$BOOT_WORK/verify.out" rc=0 summary
  if [ -z "${VERIFY_RC[$g]+set}" ]; then
    bash "$HERE/verify.sh" --config "$CONFIG" --track "$3" --only "$2" >"$out" 2>&1 || rc=$?
    summary=$(grep -E '^[0-9]+ passed, [0-9]+ failed, [0-9]+ skipped$' "$out" | tail -n 1 || true)
    if [ "$rc" = 0 ] && [[ $summary =~ ^([0-9]+)\ passed ]] && [ "${BASH_REMATCH[1]}" -gt 0 ]; then
      VERIFY_RC[$g]=0
    else
      VERIFY_RC[$g]=1
    fi
    # A FAIL line and the indented reasons under it (regenerate.sh's and
    # apply-settings.sh's NOT DONE and MISSING lines), and any ERROR.
    VERIFY_OUT[$g]=$(awk '/^(FAIL|ERROR): /{keep=1; print; next} /^    / && keep {print; next} {keep=0}' "$out")
  fi
  if [ "${VERIFY_RC[$g]}" = 0 ]; then STEP_DONE[$1]=1; else DETAIL[$1]=${VERIFY_OUT[$g]}; fi
}
check_files() { # id "repo:path ..."
  local f missing=""
  for f in $2; do
    gh_read "repos/$CFG_OWNER/${f%%:*}/contents/${f#*:}" \
      || missing+="missing on $CFG_OWNER/${f%%:*}'s default branch: ${f#*:} (HTTP $GH_HTTP); merge the starter pull request"$'\n'
  done
  if [ -z "$missing" ]; then STEP_DONE[$1]=1; else DETAIL[$1]=${missing%$'\n'}; fi
}
for id in "${IDS[@]}"; do
  [ "$NO_EVALS" = 0 ] || [ "${TRK[$id]}" = base ] || continue
  case ${CTYPE[$id]} in
    config) if [ "$CONFIG_OK" = 1 ]; then STEP_DONE[$id]=1; else DETAIL[$id]=$CONFIG_ERR; fi ;;
    verify) [ "$CONFIG_OK" = 0 ] || check_verify "$id" "${CARG[$id]}" "${TRK[$id]}" ;;
    files)  [ "$CONFIG_OK" = 0 ] || check_files "$id" "${CARG[$id]}" ;;
    ask)    if [ -n "${ASKED[$id]:-}" ]; then STEP_DONE[$id]=1
            elif [ "${CTAG[$id]}" = content ] && [ "$CONFIG_OK" = 1 ] && [ -f "$CHOICES" ]; then STEP_DONE[$id]=1; fi ;;
  esac
done

# TIME_ZONE is not required by load_config (a setup that copied the starter
# before the key existed keeps loading), but copy-starter.sh refuses without it.
# So the config step is not done while TIME_ZONE is empty and a base step that
# runs copy-starter.sh is still not done; once every such step is done the empty
# key reopens nothing. Reads the steps' own `run` text, so a renamed or added
# copy step needs no change here.
if [ "$CONFIG_OK" = 1 ] && [ -z "$CFG_TIME_ZONE" ]; then
  COPY_PENDING=""
  for id in "${IDS[@]}"; do
    case ${CTYPE[$id]} in config) ;; *) continue ;; esac
    [ -n "${STEP_DONE[$id]:-}" ] || continue
    for cid in "${IDS[@]}"; do
      [ "${TRK[$cid]}" = "${TRK[$id]}" ] && [[ ${RUN[$cid]} == *copy-starter.sh* ]] && [ -z "${STEP_DONE[$cid]:-}" ] \
        && COPY_PENDING+=" $cid"
    done
    if [ -n "$COPY_PENDING" ]; then
      unset "STEP_DONE[$id]"
      DETAIL[$id]="$(time_zone_required_message) (the starter copies of step${COPY_PENDING} run copy-starter.sh, which refuses without it)"
    fi
  done
fi

# ------------------------------------------------------------------ report
NEXT="" N=0 M=0
declare -A TRACK_DONE=([base]=0 [evals]=0) TRACK_ALL=([base]=0 [evals]=0)
for id in "${IDS[@]}"; do
  # Only required steps are counted: a skipped optional step must not leave
  # its track short of done (the evals track reads the base's count below).
  req=1; [ "${OPT[$id]}" != yes ] || req=0
  TRACK_ALL[${TRK[$id]}]=$((TRACK_ALL[${TRK[$id]}] + req))
  [ -z "${STEP_DONE[$id]:-}" ] || TRACK_DONE[${TRK[$id]}]=$((TRACK_DONE[${TRK[$id]}] + req))
  [ "$TRACK" = all ] || [ "${TRK[$id]}" = "$TRACK" ] || continue
  M=$((M + req))
  if [ -n "${STEP_DONE[$id]:-}" ]; then
    N=$((N + req))
    if [ "${CTYPE[$id]}" = ask ] && [ -n "${ASKED[$id]:-}" ]; then label="asked: done"; else label="done"; fi
  elif [ "${OPT[$id]}" = yes ]; then
    label=optional
  elif [ -z "$NEXT" ]; then
    NEXT=$id label=next
  else
    label=todo
  fi
  printf '%-11s  %-3s  %s\n' "$label" "$id" "${TITLE[$id]}"
done
printf '%d of %d done\n' "$N" "$M"
if [ "$NO_EVALS" = 1 ]; then
  printf 'base: %d of %d done; evals: not on Pro (they need Max 5x or Ultra)\n' "${TRACK_DONE[base]}" "${TRACK_ALL[base]}"
else
  printf 'base: %d of %d done; evals: %d of %d done\n' "${TRACK_DONE[base]}" "${TRACK_ALL[base]}" "${TRACK_DONE[evals]}" "${TRACK_ALL[evals]}"
fi
if [ "$TRACK" = evals ] && [ "${TRACK_DONE[base]}" -lt "${TRACK_ALL[base]}" ]; then
  log "The base track is not done yet: /adopt-evals runs it first (bootstrap/status.sh$(config_arg) --track base lists it)."
fi
if [ -z "$NEXT" ]; then
  case $TRACK in
    all) log "Next: nothing; every required step is done. bootstrap/verify.sh$(config_arg) checks the whole setup." ;;
    base) if [ "$NO_EVALS" = 1 ]; then log "Next: nothing; every required base step is done. $EVALS_NEED_MAX"
      else log "Next: nothing; every required base step is done. The evals track (bootstrap/status.sh$(config_arg) --track evals, or /adopt-evals) adds the eval loop."; fi ;;
    evals) log "Next: nothing; every required evals step is done. bootstrap/verify.sh$(config_arg) checks the whole setup." ;;
  esac
  exit 0
fi
log "Next: $NEXT ${TITLE[$NEXT]} (about ${MIN[$NEXT]} minutes, ${KIND[$NEXT]})"
run_text=${RUN[$NEXT]}
[ "$CONFIG_OK" = 0 ] || run_text=${run_text//<you>/$CFG_OWNER}
log "  Run: $(with_config_arg "$run_text")"
log "  Read: ${LINK[$NEXT]}"
case $NEXT in 0|1) log "  Before step 1: bash bootstrap/preflight.sh$(config_arg) checks the tools and the gh sign-in these scripts need." ;; esac
if [ -n "${DETAIL[$NEXT]:-}" ]; then
  log "  Not done yet:"
  printf '%s\n' "${DETAIL[$NEXT]}" | sed 's/^/    /'
  # verify.sh names the one script that sets a value, while the step's command
  # is the one that runs them all in order.
  case $run_text in *setup-base.sh*|*add-evals.sh*)
    [[ ${DETAIL[$NEXT]} != *create-environments.sh* ]] \
      || log "  The command after \"Run:\" runs create-environments.sh too, so either one fixes the lines that name it." ;;
  esac
fi
if [ "${CTYPE[$NEXT]}" = ask ]; then
  log "  status.sh cannot see this one. Once it is done: bootstrap/status.sh$(config_arg)$(track_arg) --mark $NEXT"
fi
exit 0
