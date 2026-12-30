#!/usr/bin/env bash
# create-apps.sh [--config fleet.env] [--dry-run] [--out DIR] [<app>...]
#
# Creates the five GitHub Apps the exported workflows mint tokens from (APPS
# in lib/common.sh), with the permissions the owner's own Apps have, through
# GitHub's App manifest flow (an App cannot be created by API alone):
#
#   guidance-sync   contents, pull requests, issues, workflows: write;
#                   actions, checks, metadata: read. _agent-guidance's sync
#                   (it delivers workflow files, which GitHub refuses from an
#                   App without workflows), Dependabot sweep and fleet reads. Variable APP_CLIENT_ID, secret
#                   APP_PRIVATE_KEY, in _agent-guidance. Installed fleet-wide.
#   settings-admin  administration, actions, issues: write; metadata: read.
#                   repo-settings' apply. Variable REPO_SETTINGS_APP_CLIENT_ID
#                   (repository), secret REPO_SETTINGS_APP_PRIVATE_KEY in the
#                   fleet-apply environment. Installed fleet-wide.
#   settings-read   administration, actions, issues, metadata: read. The drift
#                   check. Variable REPO_SETTINGS_READ_APP_CLIENT_ID, secret
#                   REPO_SETTINGS_READ_APP_PRIVATE_KEY. Installed fleet-wide.
#   eval-improve    contents, pull requests: write, on acsi-agentskills,
#                   _agent-guidance and skills-evals. Its credentials are
#                   stored twice in skills-evals, under the names the two
#                   groups of workflows read: secrets
#                   EVAL_IMPROVE_APP_CLIENT_ID and EVAL_IMPROVE_APP_PEM (both
#                   secrets: the gates check that both exist before minting),
#                   and variable ROSTER_APP_CLIENT_ID with secret
#                   ROSTER_APP_PRIVATE_KEY. Its App id is also
#                   ROSTER_WRITER_APP_ID, a ruleset bypass actor.
#   registry-read   contents: read, on acsi-agentskills-private. Variable
#                   REGISTRY_READ_APP_CLIENT_ID, secret REGISTRY_READ_APP_PEM.
#
# Default: all five; name some to create only those. eval-improve and
# registry-read are the evals track's (their credentials live in
# skills-evals): while skills-evals does not exist (a base-only setup), the
# default skips them, and naming one is refused until the evals track has
# created it (create-repos.sh skills-evals).
#
# For each App it writes DIR/<app>.manifest.json and DIR/<app>.html (default
# DIR: ./app-manifests). Open the HTML file in a browser signed in as the
# owner; it posts the manifest to GitHub's "new App" page. Click Create, and
# GitHub redirects to http://127.0.0.1:<port>/?code=...&state=..., where a
# one-shot listener on this machine (lib/catch_code.py, 127.0.0.1 only) takes
# the code, so there is nothing to paste. It accepts only this run's state.
# The redirect goes to this machine, never to a third-party site, because the
# one-time code can be converted into the App's private key. When the browser
# runs on another machine, or the listener cannot start, the page fails to
# load: copy the URL from the address bar and paste it (or just the code) at
# the prompt. With stdin closed and no terminal the script stops ("no code
# given"); CREATE_APPS_WAIT_FOR_BROWSER=1 makes it wait for the browser. The
# script exchanges the code (gh api -X POST app-manifests/<code>/conversions),
# records the numeric App id in fleet.env first (so a rerun never makes a
# second App), stores the client id and the private key where the workflows
# read them (both on stdin to gh), and prints the install link and which repos
# to pick. Installing is a browser step; verify.sh apps:<app> checks it.
#
# The private key and client secret are never printed, logged or written to
# disk: they live in shell variables and reach gh on a pipe.
#
# With OWNER_TWO set, the three fleet-wide Apps are made public, because
# GitHub lets an account install another account's App only when it is
# public; anyone can then see its name, not use it (it acts only where it is
# installed, and only its owner installs it on that owner's repos).
#
# Idempotent: an App whose id is already in fleet.env is not created again;
# its credentials are checked by name and a missing one is reported with the
# command that fixes it. PLAN=free skips settings-admin (its key would be in
# the fleet-apply environment of the private repo-settings): apply fleet.yml
# from your machine with apply-settings.sh. Run create-environments.sh first.
# Needs: gh, jq, python3.

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"

OUT=./app-manifests WANT=()
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --out) [ $# -ge 2 ] || die "--out needs a directory"; OUT=$2; shift 2 ;;
    -*) die "unknown option: $1" ;;
    *) WANT+=("$1"); shift ;;
  esac
done
require_tools jq python3 "$GH"
load_config "$CONFIG"
O=$CFG_OWNER
TWO_OWNERS=0
[ "$(owners | wc -l)" -lt 2 ] || TWO_OWNERS=1

wanted() { # app
  [ ${#WANT[@]} = 0 ] && return 0
  local w; for w in "${WANT[@]}"; do [ "$w" = "$1" ] && return 0; done; return 1
}
for w in "${WANT[@]}"; do
  found=0; for e in "${APPS[@]}"; do [ "${e%%|*}" = "$w" ] && found=1; done
  [ "$found" = 1 ] || die "unknown App: $w"
done

if [ "$CFG_OWNER_TYPE" = org ]; then
  NEW_APP_URL="https://github.com/organizations/$O/settings/apps/new"
else
  NEW_APP_URL="https://github.com/settings/apps/new"
fi

# The listener: one per App, killed by its own pid, also on exit.
LISTEN_PID="" CODE_FILE="" REDIRECT_URL=""
stop_listener() {
  if [[ $LISTEN_PID =~ ^[0-9]+$ ]] && [ "$LISTEN_PID" -gt 1 ]; then
    kill "$LISTEN_PID" 2>/dev/null || true
    wait "$LISTEN_PID" 2>/dev/null || true
  fi
  LISTEN_PID=""
}
cleanup_apps() { stop_listener; cleanup_work; }
trap cleanup_apps EXIT
# start_listener <state>: sets REDIRECT_URL, and LISTEN_PID while one runs. The
# state goes on stdin, so it is in no argument list.
start_listener() {
  local port="" port_file="$BOOT_WORK/port" i
  CODE_FILE="$BOOT_WORK/code" REDIRECT_URL=http://127.0.0.1/
  rm -f "$CODE_FILE" "$port_file"
  python3 -I "$HERE/lib/catch_code.py" "$CODE_FILE" "$port_file" <<<"$1" >/dev/null 2>&1 &
  LISTEN_PID=$!
  for ((i = 0; i < 100; i++)); do
    [ ! -s "$port_file" ] || break
    kill -0 "$LISTEN_PID" 2>/dev/null || break
    sleep 0.05
  done
  [ ! -s "$port_file" ] || port=$(cat "$port_file")
  if [[ $port =~ ^[1-9][0-9]{0,4}$ ]]; then
    REDIRECT_URL="http://127.0.0.1:$port/"
  else
    stop_listener
  fi
}

write_manifest() { # app perms name state public
  local app=$1 perms=$2 name=$3 state=$4 public=$5
  mkdir -p "$OUT"
  jq -n --arg name "$name" --arg owner "$O" --argjson perms "$perms" --argjson pub "$public" --arg redirect "$REDIRECT_URL" '{
      name: $name,
      url: ("https://github.com/" + $owner),
      hook_attributes: {url: "https://example.com/", active: false},
      redirect_url: $redirect,
      public: $pub,
      default_permissions: $perms,
      default_events: []
    }' > "$OUT/$app.manifest.json"
  python3 -I - "$OUT/$app.manifest.json" "$OUT/$app.html" "$NEW_APP_URL" "$state" "$name" <<'PY'
import html, json, sys
src, dst, action, state, name = sys.argv[1:6]
manifest = json.dumps(json.load(open(src, encoding="utf-8")), separators=(",", ":"))
page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Create {html.escape(name)}</title></head>
<body>
<p>Sending the manifest for <code>{html.escape(name)}</code> to GitHub. If nothing happens, press the button.</p>
<form id="f" method="post" action="{html.escape(action + '?state=' + state, quote=True)}">
<input type="hidden" name="manifest" value="{html.escape(manifest, quote=True)}">
<button type="submit">Create the App on GitHub</button>
</form>
<script>document.getElementById("f").submit();</script>
</body></html>
"""
open(dst, "w", encoding="utf-8").write(page)
PY
}

# read_code <state>: set CODE from whichever comes first, the listener (the
# browser's redirect) or a pasted redirect URL or bare code on stdin.
read_code() {
  local state=$1 answer="" part got_state="" rc
  if [ -n "$LISTEN_PID" ]; then
    printf 'Waiting for GitHub to send the browser back here. If that page fails to load (the browser is on another machine), paste its address-bar URL, or the code: ' >&2
    while :; do
      if [ -s "$CODE_FILE" ]; then take_browser_code; return 0; fi
      part="" rc=0
      IFS= read -r -t 0.2 part || rc=$?
      answer+=$part
      [ "$rc" != 0 ] || break
      [ "$rc" -le 128 ] || continue   # timed out: look at the listener again
      # stdin is closed.
      if [ -t 0 ] || [ "${CREATE_APPS_WAIT_FOR_BROWSER:-0}" = 1 ]; then
        while [ ! -s "$CODE_FILE" ] && kill -0 "$LISTEN_PID" 2>/dev/null; do sleep 0.2; done
        [ -s "$CODE_FILE" ] || die "no code given"
        take_browser_code; return 0
      fi
      die "no code given"
    done
  else
    printf 'Paste the address-bar URL GitHub redirected to (http://127.0.0.1/?code=..., the page itself fails to load), or the code: ' >&2
    IFS= read -r answer || die "no code given"
  fi
  [ -t 0 ] || printf '\n' >&2
  answer=${answer//[[:space:]]/}
  if [[ $answer =~ [?\&]code=([A-Za-z0-9_-]+) ]]; then
    CODE=${BASH_REMATCH[1]}
    [[ $answer =~ [?\&]state=([A-Za-z0-9]+) ]] && got_state=${BASH_REMATCH[1]}
    [ -z "$got_state" ] || [ "$got_state" = "$state" ] \
      || die "the state in that URL does not match this run's manifest; open the HTML file this run wrote"
  else
    CODE=$answer
  fi
  [[ $CODE =~ ^[A-Za-z0-9_-]{1,100}$ ]] || die "that does not look like a manifest code"
}
# take_browser_code: CODE from the listener's file; drop anything typed
# meanwhile, so it is not read as the next App's answer.
take_browser_code() {
  CODE=$(cat "$CODE_FILE")
  rm -f "$CODE_FILE"
  printf '\n' >&2
  if [ -t 0 ]; then while IFS= read -r -t 0.1 _; do :; done; fi
  [[ $CODE =~ ^[A-Za-z0-9_-]{1,100}$ ]] || die "that does not look like a manifest code"
}

# where <env|->: " in environment E" or " (repository level)".
where() { if [ "$1" = - ]; then printf ' (repository level)'; else printf ' in environment %s' "$1"; fi; }
env_flag() { [ "$1" = - ] || printf -- '--env %s ' "$1"; }

install_hint() { # slug installed
  log "Install it: https://github.com/apps/$1/installations/new"
  # The same list verify.sh names at step 7 (lib/common.sh install_repos):
  # the kit's repos on this setup's tracks, never fleet.yml's, which still
  # names the example repos at this step.
  log "  Pick: Only select repositories: $(install_repos "$2" "$([ "$EVALS_HERE" = 1 ] && echo all || echo base)")"
  if [ "$2" = fleet ]; then
    log "  Add a repo of your own here when you add it to fleet.yml or repos.yml later."
    [ "$TWO_OWNERS" = 0 ] || log "  Then sign in as $CFG_OWNER_TWO and install it there too, on the repos of $CFG_OWNER_TWO's you want in the fleet: the kit creates none there, so they are your choice (not the example repos fleet.yml lists until step 9)."
  fi
}

check_existing() { # app repo id-kind:id-name... key-env key-secret...
  local r=$2 env=$4 spec idk idn sec
  for spec in $3; do
    idk=${spec%%:*} idn=${spec#*:}
    value_names "$idk" "$O/$r" - || continue
    grep -qxF -- "$idn" <<<"$NAMES_OUT" || warn "$idk $idn is missing from $O/$r: copy the Client ID from the App's settings page and run: $GH $idk set $idn --repo $O/$r"
  done
  value_names secret "$O/$r" "$env" || return 0
  for sec in $5; do
    grep -qxF -- "$sec" <<<"$NAMES_OUT" || warn "$sec is missing from $O/$r$(where "$env"): generate a private key on the App's settings page and run: $GH secret set $sec $(env_flag "$env")--repo $O/$r < <downloaded .pem>, then delete the download"
  done
}

# record_ids <id> <cfg-key>...: write the App id under each key still empty.
record_ids() {
  local id=$1 k v; shift
  for k in "$@"; do
    v=CFG_$k
    [ -z "${!v}" ] || continue
    if [ "$DRY_RUN" = 1 ]; then printf 'DRY-RUN: record %s=%s in %s\n' "$k" "$id" "$CONFIG_PATH"; continue; fi
    set_config_value "$k" "$id"
    log "recorded $k in $CONFIG_PATH"
  done
}

create_one() { # app perms installed repo id-kind:id-name... key-env key-secret... cfg-key...
  local app=$1 perms=$2 installed=$3 r=$4 idspec=$5 env=$6 secs=$7 spec sec
  local -a keys; read -r -a keys <<<"$8"
  local name state id slug client_id pem cfgval public=false
  cfgval=CFG_${keys[0]}
  if [ -n "${!cfgval}" ]; then
    skip "$app already created (App id ${!cfgval} in fleet.env)"
    record_ids "${!cfgval}" "${keys[@]}"
    check_existing "$app" "$r" "$idspec" "$env" "$secs"
    return 0
  fi
  if [ "$env" != - ] && ! env_available "$r"; then
    log "skip: $app: its key would be in environment $env of the private repo $r, and PLAN=free has none there."
    log "      Apply fleet.yml from your machine with apply-settings.sh instead; this App is not needed."
    return 0
  fi
  if [ "$env" != - ] && ! gh_read "repos/$O/$r/environments/$env"; then
    if [ "$DRY_RUN" = 1 ]; then log "note: environment $env in $O/$r does not exist yet (run create-environments.sh)"
    else die "environment $env in $O/$r does not exist (HTTP $GH_HTTP): run create-environments.sh first"; fi
  fi
  name="$CFG_APP_NAME_PREFIX-$app"
  [ ${#name} -le 34 ] || die "App name $name is longer than GitHub's 34 characters; set a shorter APP_NAME_PREFIX"
  [ "$installed" != fleet ] || [ "$TWO_OWNERS" = 0 ] || public=true
  log "== $app ($name$([ "$public" = true ] && echo ', public so both owners can install it'))"
  if [ "$DRY_RUN" = 1 ]; then
    # A dry run writes nothing, the manifest files included.
    printf 'DRY-RUN: write %s/%s.manifest.json and %s/%s.html, to open in a browser signed in as %s\n' "$OUT" "$app" "$OUT" "$app" "$O"
    printf 'DRY-RUN: %s api -X POST app-manifests/<code>/conversions\n' "$GH"
    record_ids '<App id>' "${keys[@]}"
    WRITES=$((WRITES + 3))
    for spec in $idspec; do
      WRITES=$((WRITES + 1))
      printf 'DRY-RUN: %s %s set %s --repo %s   (client id on stdin)\n' "$GH" "${spec%%:*}" "${spec#*:}" "$O/$r"
    done
    for sec in $secs; do
      printf 'DRY-RUN: %s secret set %s %s--repo %s   (private key on stdin, never shown)\n' "$GH" "$sec" "$(env_flag "$env")" "$O/$r"
    done
    return 0
  fi
  state=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')
  start_listener "$state"
  write_manifest "$app" "$perms" "$name" "$state" "$public"
  log "Open this file in a browser signed in to GitHub as $O, and click Create:"
  log "  file://$(cd "$OUT" && pwd)/$app.html"
  read_code "$state"
  stop_listener
  gh_write_api POST "app-manifests/$CODE/conversions"
  id=$(printf '%s' "$GH_OUT" | jq -r '.id // empty')
  slug=$(printf '%s' "$GH_OUT" | jq -r '.slug // empty')
  client_id=$(printf '%s' "$GH_OUT" | jq -r '.client_id // empty')
  pem=$(printf '%s' "$GH_OUT" | jq -r '.pem // empty')
  GH_OUT=""   # drop the response: it holds the client secret and the key
  [[ $id =~ ^[1-9][0-9]{0,11}$ ]] || die "the conversion response has no App id"
  [[ $slug =~ ^[a-z0-9][a-z0-9-]{0,60}$ ]] || die "the conversion response has no valid slug"
  [[ $client_id =~ ^[A-Za-z0-9.]{1,64}$ ]] || die "the conversion response has no valid client id"
  [[ $pem == -----BEGIN* ]] || die "the conversion response has no private key"
  # Record the id first: if a later step fails, a rerun will not make a second App.
  log "created App $slug (id $id)"
  record_ids "$id" "${keys[@]}"
  for spec in $idspec; do
    set_value "${spec%%:*}" "$O/$r" - "${spec#*:}" < <(printf '%s' "$client_id")
    log "stored ${spec#*:} (${spec%%:*}) in $O/$r"
  done
  for sec in $secs; do
    set_value secret "$O/$r" "$env" "$sec" < <(printf '%s' "$pem")
    log "stored $sec (secret) in $O/$r$(where "$env")"
  done
  pem=""
  # copy-starter.sh wrote this App's login into the starters before it existed.
  [ "$app" != "$LOOP_APP" ] || [ "$slug" = "$name" ] \
    || warn "GitHub named this App $slug, not $name. The loop's checks look for pull requests by ${name}[bot]: replace that with ${slug}[bot] everywhere in $O/acsi-agentskills and $O/$EVALS_REPO, or they refuse its pull requests"
  install_hint "$slug" "$installed"
}

log "Owner $O, plan $CFG_PLAN$([ "$DRY_RUN" = 1 ] && echo ', DRY RUN')"
EVALS_HERE=1
evals_repo_exists || EVALS_HERE=0
for entry in "${APPS[@]}"; do
  IFS='|' read -r app perms installed r idspec env sec key _optional <<<"$entry"
  wanted "$app" || continue
  if [ "$r" = "$EVALS_REPO" ] && [ "$EVALS_HERE" = 0 ]; then
    [ ${#WANT[@]} = 0 ] || die "$app keeps its credentials in $O/$r, which does not exist yet: the evals track creates it first (create-repos.sh $r)"
    log "skip: $app: the evals track's App (its credentials live in $O/$r, which does not exist yet; /adopt-evals creates both)"
    continue
  fi
  create_one "$app" "$perms" "$installed" "$r" "$idspec" "$env" "$sec" "$key"
done
log "Then run create-environments.sh again when the quick start says so (step 8 on the base; on the evals track add-evals.sh runs it: step 35, after step 41 has set the Loop worker's fire URL, since that run flips EVALS_REPO): it copies GUIDANCE_SYNC_APP_ID (and, once eval-improve exists, ROSTER_WRITER_APP_ID) into repo-settings' variables."
finish
