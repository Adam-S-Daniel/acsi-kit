#!/usr/bin/env bash
# verify.sh [--config fleet.env] [--track base|evals|all] [--only <group>[,<group>...]]
#
# Read-only. Reports PASS, FAIL or SKIP for each thing the other scripts set
# up, grouped so status.sh can tell the quick start's steps apart:
#
#   repos           the repos exist, with the visibility the kit wants
#   labels          agent-ready and on-hold (LABELS in lib/common.sh)
#   branches        skills-evals has its persistent/eval-results branch
#                   (EVAL_RESULTS_BRANCH in lib/common.sh), which the eval
#                   loop's workflows fetch and nothing but create-repos.sh creates
#   environments    fleet-apply, plugin-runtime-review, routine-fire exist,
#                   with their reviewer and branch policy (ENVIRONMENTS)
#   variables       repo-settings' GUIDANCE_SYNC_APP_ID and (evals)
#                   ROSTER_WRITER_APP_ID and SITE_REPO match fleet.env, and
#                   _agent-guidance's EVALS_REPO is none while skills-evals
#                   does not exist and <owner>/skills-evals once it does
#                   (on --track base either value passes, so adding evals
#                   never undoes a base step; the evals track and all want
#                   the exact one); its two routines' fire URLs are set
#                   (REPO_VARIABLES)
#   federation      skills-evals' four ANTHROPIC_* federation ids match
#                   fleet.env (REPO_VARIABLES; optional, so only when named)
#   apps:<app>      one App (APPS): its id is in fleet.env, and its client id
#                   and private key are stored where the workflows read them
#                   (by NAME only)
#   installs:<app>  that App is installed on OWNER's repos it needs (read
#                   from your installations: GET user/installations). gh's
#                   own sign-in gets HTTP 403 there (the endpoint takes a
#                   GitHub App user token), so then it is your answer
#                   instead: this says what to check at
#                   https://github.com/settings/installations, and passes
#                   once status.sh --mark records the step (steps.json's
#                   "by_hand" verify checks)
#   values:<group>  privacy (PRIVACY_DENYLIST in each repo of the track that reads it) or routine-fire
#                   (the eval routine's bearer and trigger id), by name only
#   fleet-worker    _agent-guidance's FLEET_WORKER_FIRE_URL is a routine fire
#                   URL, https://api.anthropic.com/v1/claude_code/routines/
#                   trig_<id>/fire (not none, create-environments.sh's "not
#                   set up yet" value, and not the routine's claude.ai page),
#                   and its FLEET_WORKER_FIRE_BEARER secret is set (by name)
#   prompt-audit    the same for the prompt-audit sweep (step 28):
#                   PROMPT_AUDIT_SWEEP_FIRE_URL and PROMPT_AUDIT_SWEEP_FIRE_BEARER
#   repos-yml       every name in _agent-guidance's repos.yml cron_coverage.fleet
#                   and skills_bootstrap.repos is a repo one of the owners has
#                   (step 20: the starter lists the example repos, and an
#                   _agent-guidance from an older kit may list skills-evals on a
#                   setup that has none; a name neither owner has fails
#                   dependabot-config-health.yml every day). Parsed with PyYAML
#   settings        repo-settings' engine reports no drift from fleet.yml
#                   (apply-settings.sh --check, which clones repo-settings)
#   regen:<task>    a regenerate.sh task is done on your default branches
#                   (regenerate.sh --check <task>, which clones the repos)
#   content         add-content.sh recorded your choices, and each optional
#                   item you installed is on its repo's default branch
#                   (lib/content.py probes: a file it adds, or a line it
#                   adds to one)
#
# --track scopes every group to one track of steps.json (lib/common.sh's
# repo_track, app_track, variable_track): base checks the five base repos and
# what lives in them, never skills-evals or the Apps, environment, variables
# and branch that serve only it; evals checks only those (and the base Apps'
# installations on skills-evals), and fails while skills-evals does not
# exist. The default, all, checks both, except that while skills-evals does
# not exist (a base-only setup) it checks the base and says so. status.sh
# passes each step's own track.
#
# Without --only: repos, labels, branches, environments, variables, every App, its
# installation, every values group, fleet-worker, prompt-audit and repos-yml (the fast ones; settings and regen:* clone repos, so
# name them, and federation is optional, so name it too), and content once
# add-content.sh has recorded your choices. Secret and variable values are never read or printed; the
# variables group compares a value to fleet.env's without printing either.
# Exit 0 when nothing failed, 1 otherwise. Makes no write call. Needs: gh, jq;
# git and python3 for settings and regen:*; python3 for content.

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"

ONLY="" TRACK=all
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --track) [ $# -ge 2 ] || die "--track needs base, evals or all"; TRACK=$2; shift ;;
    --track=*) TRACK=${1#--track=} ;;
    --only) [ $# -ge 2 ] || die "--only needs a group list"; ONLY=$2; shift ;;
    --only=*) ONLY=${1#--only=} ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done
check_track "$TRACK"
app_known() { local e; for e in "${APPS[@]}"; do [ "${e%%|*}" = "$1" ] && return 0; done; return 1; }
group_known() { local e n; for e in "${OTHER_VALUES[@]}"; do IFS='|' read -r _ _ _ n _ <<<"$e"; [ "$(value_group "$n")" = "$1" ] && return 0; done; return 1; }
task_known() { local t; for t in "${REGEN_TASKS[@]}"; do [ "$t" = "$1" ] && return 0; done; return 1; }
declare -A SEL
if [ -n "$ONLY" ]; then
  case ",$ONLY," in *,,*) die "--only has an empty group: $ONLY" ;; esac
  IFS=',' read -r -a only_list <<<"$ONLY"
  for g in "${only_list[@]}"; do
    case $g in
      repos|labels|branches|environments|variables|federation|settings|content|fleet-worker|prompt-audit|repos-yml) ;;
      apps:*) app_known "${g#apps:}" || die "unknown App in --only: ${g#apps:}" ;;
      installs:*) app_known "${g#installs:}" || die "unknown App in --only: ${g#installs:}" ;;
      values:*) group_known "${g#values:}" || die "unknown values group in --only: ${g#values:}" ;;
      regen:*) task_known "${g#regen:}" || die "unknown regenerate task in --only: ${g#regen:}" ;;
      *) die "unknown group in --only: $g (repos, labels, branches, environments, variables, federation, apps:<app>, installs:<app>, values:<group>, settings, fleet-worker, prompt-audit, repos-yml, regen:<task>, content)" ;;
    esac
    SEL[$g]=1
  done
fi
sel() { # group [default-on]
  if [ -n "$ONLY" ]; then [ -n "${SEL[$1]:-}" ]; else [ "${2:-on}" = on ]; fi
}
[ "$DRY_RUN" = 0 ] || log "verify.sh is read-only; --dry-run changes nothing"
require_tools jq "$GH"
load_config "$CONFIG"
O=$CFG_OWNER
[ -z "$ONLY" ] || log "checking only: $ONLY"
[ "$TRACK" = all ] || log "checking only the $TRACK track"
PASS=0 FAIL=0 SKIPPED=0
pass() { PASS=$((PASS + 1)); printf 'PASS: %s\n' "$*"; }
fail() { FAIL=$((FAIL + 1)); printf 'FAIL: %s\n' "$*"; }
skp()  { SKIPPED=$((SKIPPED + 1)); printf 'SKIP: %s\n' "$*"; }
check() { # description jq-expression (against GH_OUT)
  if printf '%s' "$GH_OUT" | jq -e "$2" >/dev/null 2>&1; then pass "$1"; else fail "$1"; fi
}
where() { if [ "$1" = - ]; then printf ''; else printf ' environment %s' "$1"; fi; }

# The content choices, beside status.sh's state file (none when that path is refused).
CHOICES=""
if (choices_file) >/dev/null 2>&1; then choices_file; fi
# --only content needs no repo: the content step comes before they exist.
ONLY_CONTENT=0
[ "$ONLY" != content ] || ONLY_CONTENT=1

# A base-only setup has no skills-evals: the whole setup is then the base.
# ASKED_TRACK keeps what was asked for: EVALS_REPO's check is exact on all.
ASKED_TRACK=$TRACK
if [ "$TRACK" = all ] && [ "$ONLY_CONTENT" = 0 ] && ! evals_repo_exists; then
  TRACK=base
  skp "$O/$EVALS_REPO and the evals track's checks ($EVALS_REPO is not created yet; the evals track creates it: /adopt-evals)"
fi
tracked() { on_track "$TRACK" "$1"; }

declare -A EXISTS DEFAULT_BRANCH
for r in "${FLEET_REPOS[@]}"; do
  [ "$ONLY_CONTENT" = 0 ] || break
  if ! tracked "$(repo_track "$r")"; then
    # Not this track's to check, but an evals check may read a base repo
    # (ROSTER_WRITER_APP_ID is a repo-settings variable).
    EXISTS[$r]=0; [ "$r" = "$EVALS_REPO" ] || ! gh_read "repos/$O/$r" || EXISTS[$r]=1
    continue
  fi
  if ! gh_read "repos/$O/$r"; then
    EXISTS[$r]=0
    if [ "$r" = "$EVALS_REPO" ]; then fail "$O/$r exists (HTTP $GH_HTTP; the evals track creates it: create-repos.sh $r)"
    else fail "$O/$r exists (HTTP $GH_HTTP)"; fi
    continue
  fi
  EXISTS[$r]=1
  DEFAULT_BRANCH[$r]=$(printf '%s' "$GH_OUT" | jq -r '.default_branch // "main"')
  if sel repos; then
    want=$(repo_visibility "$r")
    pass "$O/$r exists"
    check "$O/$r is $want" "(if .visibility then .visibility elif .private then \"private\" else \"public\" end) == \"$want\""
  fi
  if sel labels; then
    if gh_read "repos/$O/$r/labels?per_page=100"; then
      for entry in "${LABELS[@]}"; do l=${entry%%|*}; check "$O/$r has label $l" "any(.[]; .name == \"$l\")"; done
    else fail "$O/$r labels readable (HTTP $GH_HTTP)"; fi
  fi
  if sel branches && [ "$r" = "$EVAL_RESULTS_REPO" ]; then
    if gh_read "repos/$O/$r/git/ref/heads/$EVAL_RESULTS_BRANCH"; then
      pass "$O/$r has the $EVAL_RESULTS_BRANCH branch"
    else
      fail "$O/$r has the $EVAL_RESULTS_BRANCH branch (HTTP $GH_HTTP; run create-repos.sh)"
    fi
  fi
done

for entry in "${ENVIRONMENTS[@]}"; do
  sel environments || break
  IFS='|' read -r r e rev br <<<"$entry"
  tracked "$(repo_track "$r")" || continue
  if ! env_available "$r"; then skp "$O/$r environment $e (private repo on PLAN=free)"; continue; fi
  [ "${EXISTS[$r]:-0}" = 1 ] || { fail "$O/$r environment $e (repo missing)"; continue; }
  if ! gh_read "repos/$O/$r/environments/$e"; then fail "$O/$r environment $e exists (HTTP $GH_HTTP)"; continue; fi
  pass "$O/$r environment $e exists"
  if [ "$br" = default ]; then
    check "$O/$r environment $e uses custom branch policies" '.deployment_branch_policy.custom_branch_policies == true and .deployment_branch_policy.protected_branches == false'
  else
    check "$O/$r environment $e has no branch policy (it runs on pull_request_target)" '.deployment_branch_policy == null'
  fi
  if [ "$rev" = owner ]; then
    env_json=$GH_OUT
    if gh_read "users/$CFG_REVIEWER"; then
      rid=$(printf '%s' "$GH_OUT" | jq -r .id); GH_OUT=$env_json
      check "$O/$r environment $e requires $CFG_REVIEWER's approval" "any(.protection_rules[]?; .type == \"required_reviewers\" and any(.reviewers[]?; .reviewer.id == $rid))"
    else fail "reviewer $CFG_REVIEWER readable (HTTP $GH_HTTP)"; fi
  fi
  [ "$br" = default ] || continue
  d=${DEFAULT_BRANCH[$r]}
  if gh_read "repos/$O/$r/environments/$e/deployment-branch-policies"; then
    check "$O/$r environment $e deploys only from $d" "[.branch_policies[]? | \"\(.type // \"branch\")/\(.name)\"] == [\"branch/$d\"]"
  else fail "$O/$r environment $e branch policies readable (HTTP $GH_HTTP)"; fi
done

declare -A REPO_VARS
for entry in "${REPO_VARIABLES[@]}"; do
  IFS='|' read -r r name src group <<<"$entry"
  if [ "$group" = federation ]; then sel federation off || continue; else sel "$group" || continue; fi
  # EVALS_REPO lives in a base repo but says whether evals are on, so every
  # track checks it: the evals track confirms its flip (step 35).
  [ "$src" = evals:state ] || tracked "$(variable_track "$r" "$src")" || continue
  if [[ $src == evals:state && -z "${EVALS_HERE:-}" ]]; then EVALS_HERE=1; evals_repo_exists || EVALS_HERE=0; fi
  want=$(repo_variable_value "$src")
  if [ -z "$want" ]; then
    if [ "$group" = federation ] || [ "$name" = SITE_REPO ]; then fail "$O/$r variable $name: ${src#cfg:} is empty in fleet.env ($(variable_empty_hint "$name" "$group"))"
    else fail "$O/$r variable $name: ${src#cfg:} is empty in fleet.env (run create-apps.sh)"; fi
    continue
  fi
  [ "${EXISTS[$r]:-0}" = 1 ] || continue
  if [ -z "${REPO_VARS[$r]+set}" ]; then
    if ! repo_variables "$O/$r"; then fail "$O/$r variables readable (HTTP $GH_HTTP)"; continue; fi
    REPO_VARS[$r]=$REPO_VARS_OUT
  fi
  if [[ $src == evals:state && $ASKED_TRACK == base ]]; then
    # The base track accepts either well-formed value, so creating
    # skills-evals (step 35) never turns a base step back to not done before
    # create-environments.sh flips EVALS_REPO (step 35).
    if ! grep -qxF -- "$name" <<<"$(cut -f1 <<<"${REPO_VARS[$r]}")"; then
      fail "$O/$r variable $name is not set (run create-environments.sh)"
    else
      v=$(awk -F'\t' -v n="$name" '$1 == n { print substr($0, length(n) + 2); exit }' <<<"${REPO_VARS[$r]}")
      if [ "$v" = none ] || [ "$v" = "$O/$EVALS_REPO" ]; then pass "$O/$r variable $name is $v"
      else fail "$O/$r variable $name is not none or $O/$EVALS_REPO (run create-environments.sh)"; fi
    fi
  elif [[ $src == unset:* ]]; then
    # Only that it is set: a value the adopter chose (a fire URL) is theirs.
    # While it is still the starting value, say so, never just "is set".
    if grep -qxF -- "$name"$'\t'"$want" <<<"${REPO_VARS[$r]}"; then pass "$O/$r variable $name is $want, its starting value (off until you set it)"
    elif grep -qxF -- "$name" <<<"$(cut -f1 <<<"${REPO_VARS[$r]}")"; then pass "$O/$r variable $name is set"
    else fail "$O/$r variable $name is not set (create-environments.sh sets it to $want)"; fi
  elif grep -qxF -- "$name"$'\t'"$want" <<<"${REPO_VARS[$r]}"; then
    pass "$O/$r variable $name matches fleet.env"
  elif [ "$src" = evals:state ]; then
    fail "$O/$r variable $name should be $want ($([ "$EVALS_HERE" = 1 ] && echo "$EVALS_REPO exists" || echo "$EVALS_REPO does not exist")); it is missing or differs (run create-environments.sh)"
  else
    fail "$O/$r variable $name is missing or differs from fleet.env (run create-environments.sh)"
  fi
done

has_name() { # kind repo env name
  if ! value_names "$1" "$O/$2" "$3"; then fail "$O/$2$(where "$3") ${1}s readable (HTTP $GH_HTTP)"; return; fi
  if grep -qxF -- "$4" <<<"$NAMES_OUT"; then pass "$O/$2$(where "$3") has $1 $4"; else fail "$O/$2$(where "$3") has $1 $4"; fi
}
# installs_by_hand <app> <installed>: GET user/installations answers 403 to
# gh's own sign-in (it takes a GitHub App user token), so the installation is
# then the user's answer: status.sh --mark on the steps that check it (a
# verify check with "by_hand": true in steps.json, on the selected track).
installs_by_hand() {
  local app=$1 installed=$2 ids id missing="" repos
  ids=$(jq -r --arg g "installs:$app" '.steps[] | select(.check.by_hand == true and (.check.groups | index($g))) | "\(.id) \(.track)"' "$HERE/steps.json" \
    | while read -r id t; do if on_track "$TRACK" "$t"; then printf '%s\n' "$id"; fi; done)
  local done_ids=""
  if [ -f "${STATE:-}" ]; then done_ids=$(jq -r '.done[]?' "$STATE" 2>/dev/null || true); fi
  for id in $ids; do grep -qxF -- "$id" <<<"$done_ids" || missing+="$id "; done
  repos=$(install_repos "$installed" "$TRACK")
  if [ -n "$ids" ] && [ -z "$missing" ]; then
    pass "$app App's installation on $repos: confirmed by you (status.sh --mark $(paste -sd' ' - <<<"$ids")); gh's sign-in cannot read installations (HTTP 403)"
  else
    fail "$app App's installation: gh's sign-in cannot read it (HTTP 403: GET user/installations takes a GitHub App user token). Check it by hand at https://github.com/settings/installations: ${CFG_APP_NAME_PREFIX}-$app must have access to $repos. Then: bash bootstrap/status.sh$(config_arg)$(track_arg "$ASKED_TRACK") --mark ${missing% }"
  fi
}
INSTALLS=""
installs() { # sets INSTALLS to "app_id<TAB>installation id" lines, once
  [ -z "$INSTALLS" ] || return 0
  gh_read "user/installations?per_page=100" || return 1
  INSTALLS=$(printf '%s' "$GH_OUT" | jq -r '.installations[]? | "\(.app_id)\t\(.id)\t\(.account.login)"')
  INSTALLS=${INSTALLS:-none}
}
for entry in "${APPS[@]}"; do
  IFS='|' read -r app _perms installed r idspec env sec key _optional <<<"$entry"
  sel "apps:$app" || sel "installs:$app" || continue
  # An evals App is checked on the evals track only. A fleet-wide base App's
  # installation is checked on the selected track's repos, so the evals
  # track checks it on skills-evals alone.
  app_here=1; tracked "$(app_track "$app")" || app_here=0
  if [ "$app_here" = 0 ]; then { [ "$installed" = fleet ] && sel "installs:$app"; } || continue; fi
  if [ "$env" != - ] && ! env_available "$r"; then skp "$app App (its key would be in a private repo's environment on PLAN=free)"; continue; fi
  key=${key%% *} cfg=CFG_${key%% *}
  if [ -z "${!cfg}" ]; then fail "$app App: $key is in fleet.env (run create-apps.sh $app)"; continue; fi
  if sel "apps:$app" && [ "$app_here" = 1 ]; then
    pass "$app App: $key is in fleet.env"
    if [ "${EXISTS[$r]:-0}" = 1 ]; then
      for s in $idspec; do has_name "${s%%:*}" "$r" - "${s#*:}"; done
      for s in $sec; do has_name secret "$r" "$env" "$s"; done
    fi
  fi
  sel "installs:$app" || continue
  if ! installs; then
    if [ "$GH_HTTP" = 403 ]; then installs_by_hand "$app" "$installed"
    elif [ "$GH_HTTP" = 401 ]; then fail "$app App: your installations readable (HTTP 401: gh's sign-in has expired or was revoked; run gh auth login, then this again)"
    else fail "$app App: your installations readable (HTTP $GH_HTTP: GitHub did not answer; check the network and run this again)"; fi
    continue
  fi
  iid=$(awk -F'\t' -v a="${!cfg}" -v o="${O,,}" '$1 == a && tolower($3) == o {print $2; exit}' <<<"$INSTALLS")
  if [ -z "$iid" ]; then fail "$app App is installed on $O (create-apps.sh printed the link)"; continue; fi
  if ! gh_read "user/installations/$iid/repositories?per_page=100"; then fail "$app App: its repositories readable (HTTP $GH_HTTP)"; continue; fi
  if [ "$installed" = fleet ]; then mapfile -t need < <(track_repos "$TRACK"); else read -r -a need <<<"$installed"; fi
  for n in "${need[@]}"; do
    check "$app App is installed on $O/$n" "any(.repositories[]?; (.full_name | ascii_downcase) == (\"$O/$n\" | ascii_downcase))"
  done
done

for entry in "${OTHER_VALUES[@]}"; do
  IFS='|' read -r r e kind name _src <<<"$entry"
  sel "values:$(value_group "$name")" || continue
  tracked "$(repo_track "$r")" || continue
  if [ "$e" != - ] && ! env_available "$r"; then skp "$O/$r$(where "$e") $kind $name (private repo on PLAN=free)"; continue; fi
  [ "${EXISTS[$r]:-0}" = 1 ] || continue
  has_name "$kind" "$r" "$e" "$name"
done

# A routine's fire URL and bearer on _agent-guidance, set by hand from its API
# trigger (steps 27 and 28). The URL is a variable, compared with the shape
# fleet-worker-fire.yml and prompt-audit-fire.yml post to and never printed;
# the bearer is a secret, checked by name. Until step 27,
# create-environments.sh leaves FLEET_WORKER_FIRE_URL `none` and
# fleet-worker-fire.yml skips the fire with a notice, so this is where the
# step shows as not done. A routine's claude.ai page URL is the usual wrong
# paste: it has the same trig_ id, and a fire posted to it fails.
FIRE_URL_RE='^https://api\.anthropic\.com/v1/claude_code/routines/trig_[A-Za-z0-9]{1,64}/fire$'
PAGE_URL_RE='^https://claude\.ai/code/routines/trig_'
fire_values() { # url-variable bearer-secret step routine
  local url at="$O/_agent-guidance variable $1"
  url=$(awk -F'\t' -v n="$1" '$1 == n { print substr($0, length(n) + 2); exit }' <<<"$REPO_VARS_OUT")
  if [ -z "$url" ]; then fail "$at is not set (step $3 sets it to the $4 routine's fire URL)"
  elif [ "$url" = none ]; then fail "$at is still none: step $3 creates the $4 routine and sets its fire URL"
  elif [[ $url =~ $FIRE_URL_RE ]]; then pass "$at is a routine fire URL"
  else
    fail "$at is not a routine fire URL$([[ ! $url =~ $PAGE_URL_RE ]] || echo " (it is the routine's page on claude.ai)"): copy the URL the $4 routine's API trigger shows, https://api.anthropic.com/v1/claude_code/routines/trig_<id>/fire, and set it again (bootstrap/README.md, \"Variables and secrets set by hand\")"
  fi
  has_name secret _agent-guidance - "$2"
}
if { sel fleet-worker || sel prompt-audit; } && tracked base && [ "${EXISTS[_agent-guidance]:-0}" = 1 ]; then
  if repo_variables "$O/_agent-guidance"; then
    ! sel fleet-worker || fire_values FLEET_WORKER_FIRE_URL FLEET_WORKER_FIRE_BEARER 27 "Fleet worker"
    ! sel prompt-audit || fire_values PROMPT_AUDIT_SWEEP_FIRE_URL PROMPT_AUDIT_SWEEP_FIRE_BEARER 28 "prompt-audit sweep"
  else fail "$O/_agent-guidance variables readable (HTTP $GH_HTTP)"; fi
fi

# _agent-guidance's repos.yml (step 20): the repos the audits expect and the
# hook goes to must exist under one of the owners.
if sel repos-yml && tracked base && [ "${EXISTS[_agent-guidance]:-0}" = 1 ]; then
  if ! gh_read "repos/$O/_agent-guidance/contents/repos.yml"; then
    fail "$O/_agent-guidance repos.yml readable on the default branch (HTTP $GH_HTTP; merge its starter pull request)"
  elif ! printf '%s' "$GH_OUT" | jq -r '.content // "" | gsub("\n"; "") | @base64d' > "$BOOT_WORK/repos.yml" \
      || ! python3 -I - "$BOOT_WORK/repos.yml" > "$BOOT_WORK/repos-yml.names" 2>"$BOOT_WORK/repos-yml.err" <<'PY'
import re, sys, yaml
try:
    doc = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
except yaml.YAMLError as e:
    sys.exit(f"is not valid YAML ({type(e).__name__})")
for key, sub in (("cron_coverage", "fleet"), ("skills_bootstrap", "repos")):
    section = doc.get(key) if isinstance(doc, dict) else None
    names = section.get(sub, []) if isinstance(section, dict) else None
    names = [] if names is None else names        # `repos:` with every name removed
    if not isinstance(names, list) or not all(isinstance(n, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", n)
                                              and n not in (".", "..") for n in names):
        sys.exit(f"{key}.{sub} is not a list of repo names")
    for n in names:
        print(f"{key}.{sub}\t{n}")
PY
  then
    fail "$O/_agent-guidance repos.yml: $(tail -n 1 "$BOOT_WORK/repos-yml.err" 2>/dev/null || true)$([ -s "$BOOT_WORK/repos-yml.err" ] || echo "could not be read as text")"
  else
    missing=0
    # HAS_REPO[name]: 1 when an owner has it, 404 when every owner answered
    # 404, else the first other status (a 403, a rate limit, a 5xx), which
    # is "could not check", never "neither owner has".
    declare -A HAS_REPO
    while IFS=$'\t' read -r list n; do
      if [ -z "${HAS_REPO[$n]+set}" ]; then
        HAS_REPO[$n]=404
        while IFS= read -r o; do
          if gh_read "repos/$o/$n"; then HAS_REPO[$n]=1; break; fi
          [ "$GH_HTTP" = 404 ] || [ "${HAS_REPO[$n]}" != 404 ] || HAS_REPO[$n]=$GH_HTTP
        done < <(owners)
      fi
      [ "${HAS_REPO[$n]}" != 1 ] || continue
      missing=1
      if [ "${HAS_REPO[$n]}" != 404 ]; then
        fail "$O/_agent-guidance repos.yml $list names $n, which could not be checked (HTTP ${HAS_REPO[$n]}); run this again"
      elif [ "$n" = "$EVALS_REPO" ]; then
        fail "$O/_agent-guidance repos.yml $list names $n, which neither owner has, or gh cannot see (HTTP 404): remove that line in a pull request (the evals track's regenerate.sh evals-fleet adds it back once $n exists)"
      else
        fail "$O/_agent-guidance repos.yml $list names $n, which neither owner has, or gh cannot see (HTTP 404): setup-base.sh removes it (regenerate.sh example-repos), or remove it in a pull request"
      fi
    done < "$BOOT_WORK/repos-yml.names"
    [ "$missing" = 1 ] || pass "$O/_agent-guidance repos.yml names only repos you have (cron_coverage.fleet, skills_bootstrap.repos)"
  fi
fi

sub_check() { # description cmd...
  local out="$BOOT_WORK/sub.out" d=$1; shift
  if "$@" >"$out" 2>&1; then pass "$d"
  else fail "$d:"; sed -nE 's/^(NOT DONE|ERROR|MISSING|WARNING): /    &/p' "$out" | head -n 20; fi
}
if sel settings off; then
  while IFS= read -r o; do
    if [ "${o,,}" = "${O,,}" ]; then
      sub_check "$o's repos match fleet.yml (repo-settings engine diff$([ "$TRACK" = all ] || echo ", $TRACK track"))" bash "$HERE/apply-settings.sh" --config "$CONFIG" --check --track "$TRACK"
    else
      skp "$o's repos (sign gh in as $o, then: apply-settings.sh --check --owner $o)"
    fi
  done < <(owners)
fi
for t in "${REGEN_TASKS[@]}"; do
  sel "regen:$t" off || continue
  sub_check "regenerate.sh $t is done$([ "$TRACK" = all ] || echo " on the $TRACK track")" bash "$HERE/regenerate.sh" --config "$CONFIG" --check --track "$TRACK" "$t"
done

if sel content off || { [ -z "$ONLY" ] && [ -n "$CHOICES" ] && [ -f "$CHOICES" ]; }; then
  if [ -z "$CHOICES" ] || [ ! -f "$CHOICES" ]; then
    fail "content choices are recorded (run add-content.sh: docs/skills.md#choosing-optional-content)"
  elif ! python3 -I -B "$HERE/lib/content.py" probes --kit "$KIT" --record "$CHOICES" >"$BOOT_WORK/probes" 2>"$BOOT_WORK/probes.err"; then
    fail "content choices readable: $(head -n 1 "$BOOT_WORK/probes.err")"
  else
    pass "content choices are recorded ($(wc -l < "$BOOT_WORK/probes" | tr -d ' ') optional item(s))"
    while IFS=$'\t' read -r id tree path needle; do
      repo=""
      for r in "${FLEET_REPOS[@]}"; do [ "$(kit_tree "$r")" != "$tree" ] || repo=$r; done
      tracked "$(repo_track "$repo")" || continue
      if ! gh_read "repos/$O/$repo"; then skp "$id: $O/$repo is not created yet"; continue; fi
      if ! gh_read "repos/$O/$repo/contents/$path"; then
        fail "$id is on $O/$repo's default branch ($path: HTTP $GH_HTTP; merge its starter pull request)"; continue
      fi
      if [ -n "$needle" ] && ! grep -qxF -- "$needle" <<<"$(printf '%s' "$GH_OUT" | jq -r '.content // "" | gsub("\n"; "") | @base64d')"; then
        fail "$id is on $O/$repo's default branch ($path lacks it; merge its pull request)"; continue
      fi
      pass "$id is on $O/$repo's default branch"
    done < "$BOOT_WORK/probes"
  fi
fi

# Without --only the slow groups are not checked, so "0 failed" is not "done".
[ -n "$ONLY" ] || log "Not checked here: whether your settings are applied and the generated files are current. bash bootstrap/status.sh$(config_arg)$(track_arg "$TRACK") checks those too."
printf '%d passed, %d failed, %d skipped\n' "$PASS" "$FAIL" "$SKIPPED"
[ "$FAIL" = 0 ]
