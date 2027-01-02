#!/usr/bin/env bash
# test-add-evals.sh: tests of add-evals.sh, of create-apps.sh's redirect
# listener (lib/catch_code.py), and of copy-starter.sh's skills-evals pin.
#
# No network beyond 127.0.0.1: gh is the stub in tests/stubs, the git remotes
# are local bare repos, and add-evals.sh runs in a temp copy of bootstrap/
# whose child scripts are stand-ins that log their arguments. The poll
# interval is 0; the only sleeps are short waits for a background process.
#
# Run: bash tests/test-add-evals.sh
# Exit 0 and "N assertions passed, 0 failed" mean it worked.

set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
B=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
K=$(cd "$B/.." && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/add-evals-test.XXXXXX")
BG=""
cleanup() {
  if [[ $BG =~ ^[0-9]+$ ]] && [ "$BG" -gt 1 ]; then kill "$BG" 2>/dev/null; fi
  rm -rf "$T"
}
trap cleanup EXIT
PASSES=0 FAILS=0
ok()  { PASSES=$((PASSES + 1)); }
bad() { FAILS=$((FAILS + 1)); printf 'FAIL: %s\n' "$*"; }
assert()     { local d=$1; shift; if "$@" >/dev/null 2>&1; then ok; else bad "$d"; fi; }
assert_not() { local d=$1; shift; if "$@" >/dev/null 2>&1; then bad "$d"; else ok; fi; }
assert_eq()  { if [ "$2" = "$3" ]; then ok; else bad "$1: expected [$3], got [$2]"; fi; }
has() { grep -qF -- "$2" "$1"; }

export PATH="$T/bin:$B/tests/stubs:$PATH"
export TMPDIR="$T/tmp" HOME="$T/home"; mkdir -p "$TMPDIR" "$HOME" "$T/bin"
export GH_LOG="$T/gh.log" GH_STUB_STATE="$T/gh-state.json"
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$T/gitconfig"
export BOOTSTRAP_GIT_BASE="file://$T/remotes" ADD_EVALS_POLL_SECONDS=0
export PREFLIGHT_OS=debian PREFLIGHT_WSL=0
unset GH_TOKEN GITHUB_TOKEN WSL_AUTOMATION_SETTINGS CREATE_APPS_WAIT_FOR_BROWSER GH_STUB_NO_ACTIONS_LOCK
git config --global init.defaultBranch main
git config --global protocol.file.allow always
O=acme-example
OUT="$T/out" ERR="$T/err" CALLS="$T/calls" CFG="$T/fleet.env"
export CALLS T O

new_config() {
  printf '%s\n' "OWNER=$O" "OWNER_TWO=$O" PLAN=free CLAUDE_PLAN=max20x TIME_ZONE=UTC "OWNER_NAME=Acme Example" "REPOS_DIR=$T/repos" > "$CFG"
}
jqs()   { jq -r "$1" "$GH_STUB_STATE"; }
jqset() { jq "$1" "$GH_STUB_STATE" > "$T/s" && mv "$T/s" "$GH_STUB_STATE"; }

# ------------------------------------------------ the kit copy with stand-ins
KIT="$T/kit"; mkdir -p "$KIT"; cp -R "$B" "$KIT/bootstrap"
for s in create-repos set-secrets copy-starter create-apps create-environments regenerate apply-settings; do
  cat > "$KIT/bootstrap/$s.sh" <<'EOF'
#!/usr/bin/env bash
name=$(basename "$0" .sh)
args=() skip=0
for a in "$@"; do
  if [ "$skip" = 1 ]; then skip=0; continue; fi
  case $a in --config) skip=1 ;; "$T"/kit/*) args+=("${a#"$T"/kit/}") ;; *) args+=("$a") ;; esac
done
printf '%s %s\n' "$name" "${args[*]}" >> "$CALLS"
[ ! -f "$T/hooks/$name" ] || . "$T/hooks/$name"
exit 0
EOF
done
jqsh() { jq "$1" "$GH_STUB_STATE" > "$T/s" && mv "$T/s" "$GH_STUB_STATE"; }
mkdir -p "$T/hooks"
cat > "$T/hooks/create-repos" <<'EOF'
case " $* " in *" --dry-run "*) ;; *) gh api "repos/$O/skills-evals" >/dev/null 2>&1 || gh repo create "$O/skills-evals" --public >/dev/null ;; esac
EOF
# add_pr <repo> <branch> <then> <adds JSON>: an open pull request that becomes
# <then> after one read.
cat > "$T/hooks/lib" <<'EOF'
add_pr() {
  jq --arg r "$O/$1" --arg b "$2" --arg then "$3" --argjson adds "$4" \
    '.prs[$r] += [{head: $b, state: "open", url: ("https://github.com/" + $r + "/pull/" + ((.prs[$r] // [] | length) + 1 | tostring)), after: 1, then: $then, adds: $adds}]' \
    "$GH_STUB_STATE" > "$T/s" && mv "$T/s" "$GH_STUB_STATE"
}
EOF
cat > "$T/hooks/copy-starter" <<'EOF'
case " $* " in *" --dry-run "*) ;; *) . "$T/hooks/lib"; add_pr skills-evals starter/skills-evals "${STARTER_THEN:-merged}" '["scripts/plan_week.py"]' ;; esac
EOF
cat > "$T/hooks/create-apps" <<'EOF'
[ -z "${APPS_FAIL:-}" ] || exit "$APPS_FAIL"
EOF
cat > "$T/hooks/create-environments" <<'EOF'
jq -r --arg r "$O/_agent-guidance" '[(.values[$r + "||secret"] // {} | has("LOOP_WORKER_FIRE_BEARER")), .values[$r + "||variable"].LOOP_WORKER_FIRE_URL] | @tsv' "$GH_STUB_STATE" > "$T/at-environments"
case " $* " in *" --dry-run "*) ;; *) echo '{}' | gh api -X PUT "repos/$O/skills-evals/environments/routine-fire" --input - >/dev/null ;; esac
EOF
cat > "$T/hooks/set-secrets" <<'EOF'
case " $* " in
  *" --dry-run "*) ;;
  *routine-fire*)
    printf x | gh secret set EVAL_ROUTINE_FIRE_BEARER --env routine-fire --repo "$O/skills-evals"
    printf trig_x | gh variable set ROUTINE_TRIGGER_ID --env routine-fire --repo "$O/skills-evals" ;;
esac
EOF
# regenerate.sh stand-in: a task is done when $T/done.<task> exists, or its
# pull requests are all merged.
cat > "$T/hooks/regenerate" <<'EOF'
task=${*: -1}
case " $* " in
  *" --check "*)
    [ -f "$T/done.$task" ] && exit 0
    jq -e --arg b "regenerate/$task" '[.prs[][] | select(.head == $b)] | length > 0 and all(.state == "merged")' "$GH_STUB_STATE" >/dev/null && exit 0
    exit 1 ;;
  *" --dry-run "*) ;;
  *)
    . "$T/hooks/lib"
    if [ "$task" = evals-fleet ]; then
      add_pr repo-settings regenerate/evals-fleet "${FLEET_THEN:-merged}" '[]'
      add_pr _agent-guidance regenerate/evals-fleet merged '[]'
    else add_pr skills-evals "regenerate/$task" merged '[]'; fi ;;
esac
EOF
# The wsl-automation clone's two scripts, and systemctl and crontab.
WA="$T/repos/wsl-automation"; mkdir -p "$WA/scripts/unix"
printf 'echo "miner $*" >> "%s"\nexit "${MINER_RC:-0}"\n' "$CALLS" > "$WA/scripts/run-session-miner.sh"
printf 'echo "schedule $*" >> "%s"\n' "$CALLS" > "$WA/scripts/unix/install-schedule.sh"
printf '#!/bin/sh\nexit "${SYSTEMCTL_RC:-0}"\n' > "$T/bin/systemctl"
printf '#!/bin/sh\nprintf "%%s\\n" "${CRONTAB_TEXT:-}"\n' > "$T/bin/crontab"
chmod +x "$T/bin/systemctl" "$T/bin/crontab"
SET="$HOME/.config/wsl-automation/settings.env"

fresh() {
  rm -f "$GH_STUB_STATE" "$GH_LOG" "$CALLS" "$T/at-environments" "$T"/done.*
  : > "$GH_LOG"; : > "$CALLS"
  new_config
  gh repo create "$O/repo-settings" --private >/dev/null
  gh repo create "$O/_agent-guidance" --public >/dev/null
  touch "$T/done.account-week" "$T/done.run-health-sha" "$T/done.actions-lock"
  mkdir -p "$(dirname "$SET")"
  printf '# c\nSKILLS_EVALS_URL=none\nWAITING_FEED_URL=none\n' > "$SET"; chmod 640 "$SET"
}
URL="https://api.anthropic.com/v1/claude_code/routines/trig_abc123/fire"
BEARER="bearer-$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')"
# run <stdin text> [add-evals args]: add-evals.sh in the kit copy.
run() { local in=$1; shift; printf '%b' "$in" | bash "$KIT/bootstrap/add-evals.sh" --config "$CFG" "$@" >"$OUT" 2>"$ERR"; }
calls() { sed -e 's/ *$//' "$CALLS"; }
show() { sed 's/^/    out: /' "$OUT" | tail -n 15; sed 's/^/    err: /' "$ERR" | tail -n 15; }

# ================================================ a fresh run
fresh
sed -i 's/^CLAUDE_PLAN=.*/CLAUDE_PLAN=pro/' "$CFG"
run ""; rc=$?
assert_eq "add-evals.sh stops on CLAUDE_PLAN=pro" "$rc" 1
assert "and says which plans evals need" has "$ERR" "Evals need Claude Max 5x or Ultra"
assert_eq "and ran no script" "$(cat "$CALLS" 2>/dev/null)" ""
new_config
run "$URL\n$BEARER\n\n"; rc=$?
assert_eq "a fresh run exits 0" "$rc" 0
[ "$rc" = 0 ] || show
want="create-repos skills-evals
set-secrets --only privacy --denylist $HOME/.config/privacy-denylist.txt
copy-starter starter/skills-evals $O/skills-evals
create-apps eval-improve registry-read
create-environments
set-secrets --only routine-fire
regenerate --track evals --check account-week
regenerate --track evals --check run-health-sha
regenerate --track evals --check actions-lock
regenerate --track evals --check evals-fleet
regenerate --track evals evals-fleet
regenerate --track evals --check evals-fleet
apply-settings
miner --dry-run
schedule systemd --jobs usage-census,session-miner"
assert_eq "the stages run in order" "$(calls)" "$want"
assert_eq "the Loop worker's values are stored before create-environments runs" "$(cat "$T/at-environments")" "true	$URL"
assert_eq "the secret is stored before the URL" \
  "$(grep -oE 'LOOP_WORKER_FIRE_(BEARER|URL)' "$GH_LOG" | paste -sd' ' -)" "LOOP_WORKER_FIRE_BEARER LOOP_WORKER_FIRE_URL"
assert_not "the bearer is in no argument list, state file or output" grep -rqF "$BEARER" "$GH_LOG" "$CALLS" "$OUT" "$ERR" "$GH_STUB_STATE"
assert "it prints the pull request to merge" has "$OUT" "https://github.com/$O/skills-evals/pull/1"
assert_eq "it says how waiting works once per wait" "$(grep -c '^Review and merge these' "$OUT")" 2
assert "it says the federation ids were skipped" has "$OUT" "Skipped. credit-lane.yml ships on"
assert_not "a skip writes no id" grep -q '^ANTHROPIC' "$CFG"
assert_eq "settings.env names your skills-evals" "$(grep '^SKILLS_EVALS_URL=' "$SET")" "SKILLS_EVALS_URL=https://github.com/$O/skills-evals.git"
assert_eq "its other lines are kept" "$(grep -c -e '^# c$' -e '^WAITING_FEED_URL=none$' "$SET")" 2
assert_eq "and its mode" "$(stat -c %a "$SET" 2>/dev/null || stat -f %Lp "$SET")" 640
assert "it ends with what is left" has "$OUT" "--track evals --mark 34"
assert "and the check to run" has "$OUT" "bootstrap/verify.sh --config $CFG"

# ================================================ a rerun skips what is done
: > "$CALLS"; : > "$GH_LOG"
run ""; rc=$?
assert_eq "a rerun with no input exits 0" "$rc" 0
[ "$rc" = 0 ] || show
assert_not "it does not copy the starter again" grep -q '^copy-starter' "$CALLS"
assert_not "it does not run evals-fleet again" grep -qx 'regenerate --track evals evals-fleet' "$CALLS"
assert_not "it does not ask for the Loop worker again" has "$ERR" "Its fire URL"
assert_not "it stores no Loop worker value again" grep -q 'LOOP_WORKER_FIRE' "$GH_LOG"
assert "it still applies the settings" grep -qx 'apply-settings' <(calls)

# ================================================ pins that need a pull request
fresh; rm "$T/done.run-health-sha"
run "$URL\n$BEARER\n\n" --no-machine; rc=$?
assert_eq "a run whose pin check fails exits 0" "$rc" 0
[ "$rc" = 0 ] || show
assert "it runs that task for real" grep -qx 'regenerate --track evals run-health-sha' "$CALLS"
assert_not "and only that one" grep -qx 'regenerate --track evals actions-lock' "$CALLS"
assert_eq "its pull request is merged before the settings apply" "$(jqs "[.prs[\"$O/skills-evals\"][] | .state] | join(\" \")")" "merged merged"
assert_not "--no-machine runs no miner" grep -q '^miner' "$CALLS"
assert_eq "--no-machine leaves settings.env alone" "$(grep -c '^SKILLS_EVALS_URL=none$' "$SET")" 1
fresh; rm "$T/done.actions-lock"
GH_STUB_NO_ACTIONS_LOCK=1 run "$URL\n$BEARER\n\n" --no-machine; rc=$?
assert_eq "without gh actions-lock it goes on" "$rc" 0
assert "and warns" has "$ERR" "gh actions-lock is not installed"

# ================================================ the weekly reset
fresh; rm "$T/done.account-week"
run "$URL\n$BEARER\n\n Tue 09:00 \n" --no-machine; rc=$?
assert_eq "a run that asks for the weekly reset exits 0" "$rc" 0
[ "$rc" = 0 ] || show
assert "it asks for the day and time" has "$ERR" "Weekly reset (such as Mon 13:00)"
assert_eq "and writes it to fleet.env" "$(grep '^WEEKLY_RESET=' "$CFG")" "WEEKLY_RESET=Tue 09:00"
assert "then proposes the account week" grep -qx 'regenerate --track evals account-week' "$CALLS"
assert_eq "and waits for the merge" "$(jqs "[.prs[\"$O/skills-evals\"][] | .state] | join(\" \")")" "merged merged"
fresh; rm "$T/done.account-week"
run "$URL\n$BEARER\n\n\n" --no-machine; rc=$?
assert_eq "Enter at the weekly reset goes on" "$rc" 0
assert "saying step 35 stays open" has "$OUT" "Step 35 stays not done until the allowance week is yours"
assert_not "and proposes nothing" grep -qx 'regenerate --track evals account-week' "$CALLS"
fresh; rm "$T/done.account-week"
run "$URL\n$BEARER\n\nnoonish\n" --no-machine; rc=$?
assert_eq "an answer that is no day and time stops the run" "$rc" 1
assert_not "and is not written" grep -q '^WEEKLY_RESET=' "$CFG"

# ================================================ refusals and failures
fresh; jqset "del(.repos[\"$O/repo-settings\"])"
run ""; rc=$?
assert_eq "without the base it stops" "$rc" 1
assert "and says to finish /adopt" has "$ERR" "finish /adopt first"
assert_eq "before running anything" "$(calls)" ""
fresh
run "https://claude.ai/code/routines/trig_abc\n" --no-machine; rc=$?
assert_eq "a routine page address is refused as a fire URL" "$rc" 1
assert_not "and nothing is stored" grep -q 'LOOP_WORKER_FIRE' "$GH_LOG"
fresh
STARTER_THEN=closed run "$URL\n$BEARER\n\n"; rc=$?
assert_eq "a pull request closed unmerged stops the run" "$rc" 1
assert "it names the pull request" has "$ERR" "https://github.com/$O/skills-evals/pull/1 was closed without merging"
assert_not "nothing after the merge ran" grep -q '^create-environments' "$CALLS"
fresh
FLEET_THEN=closed run "$URL\n$BEARER\n\n"; rc=$?
assert_eq "a closed evals-fleet pull request stops the run" "$rc" 1
assert "it names that one" has "$ERR" "https://github.com/$O/repo-settings/pull/1 was closed without merging"
assert_not "the settings are not applied" grep -q '^apply-settings' "$CALLS"
fresh
APPS_FAIL=7 run ""; rc=$?
assert_eq "a child's failure stops the run" "$rc" 1
assert "it names the stage" has "$ERR" "stage 4 (Create the two eval GitHub Apps) failed: create-apps.sh"
assert "it says a rerun resumes" has "$ERR" "a rerun resumes"
assert_eq "nothing ran after it" "$(tail -n 1 "$CALLS" | cut -d' ' -f1)" create-apps

# ================================================ dry run
fresh
cp "$GH_STUB_STATE" "$T/state.before"; cp "$CFG" "$T/cfg.before"; cp "$SET" "$T/set.before"; : > "$GH_LOG"
run "$URL\n$BEARER\n" --dry-run; rc=$?
assert_eq "a dry run before skills-evals exists exits 0" "$rc" 0
[ "$rc" = 0 ] || show
assert "it changes nothing on GitHub" cmp -s <(jq -S . "$T/state.before") <(jq -S . "$GH_STUB_STATE")
assert "it leaves fleet.env alone" cmp -s "$T/cfg.before" "$CFG"
assert "it leaves this machine alone" cmp -s "$T/set.before" "$SET"
assert_not "it runs no miner and schedules nothing" grep -qE '^(miner|schedule)' "$CALLS"
assert_not "it asks nothing" grep -qE 'fire URL|ANTHROPIC_[A-Z_]+: ' "$ERR"
assert_eq "every script it runs is told to dry run" "$(grep -vc -- '--dry-run' "$CALLS")" 0
assert_not "it runs no script that needs the repo" grep -qE '^(copy-starter|create-apps)' "$CALLS"
assert "it describes those instead" has "$OUT" "DRY-RUN: create-apps.sh eval-improve registry-read"
fresh
gh repo create "$O/skills-evals" --public >/dev/null; : > "$CALLS"
run "" --dry-run; rc=$?
assert_eq "a dry run with the repo there exits 0" "$rc" 0
assert "it dry runs copy-starter" grep -q '^copy-starter --dry-run' "$CALLS"
assert "it dry runs create-apps" grep -q '^create-apps --dry-run' "$CALLS"

# ================================================ federation
fresh
printf 'ANTHROPIC_FEDERATION_RULE_ID=fdrl_EXAMPLE0001\nANTHROPIC_ORGANIZATION_ID=00000000-0000-0000-0000-000000000000\n' >> "$CFG"
run "$URL\n$BEARER\nsvac_EXAMPLE0001\nwrkspc_EXAMPLE0001\n" --no-machine; rc=$?
assert_eq "partial federation ids: exits 0" "$rc" 0
assert_not "it asks only for the empty ones" has "$ERR" "ANTHROPIC_FEDERATION_RULE_ID: "
assert_eq "and writes them" "$(grep -c -e '^ANTHROPIC_SERVICE_ACCOUNT_ID=svac_EXAMPLE0001$' -e '^ANTHROPIC_WORKSPACE_ID=wrkspc_EXAMPLE0001$' "$CFG")" 2
fresh
run "$URL\n$BEARER\nnot-an-id\n" --no-machine; rc=$?
assert_eq "a malformed federation id is refused" "$rc" 1
assert "it names the key" has "$ERR" "not a valid ANTHROPIC_FEDERATION_RULE_ID"

# ================================================ this machine
fresh; printf 'SKILLS_EVALS_URL=https://example.com/other.git\n' > "$SET"
run "$URL\n$BEARER\n\n"
assert_eq "a value other than none is left alone" "$(cat "$SET")" "SKILLS_EVALS_URL=https://example.com/other.git"
fresh
MINER_RC=3 run "$URL\n$BEARER\n\n"; rc=$?
assert_eq "a failed dry run of the miner is a warning" "$rc" 0
assert "it says nothing was scheduled" has "$ERR" "nothing was scheduled"
assert_not "and schedules nothing" grep -q '^schedule' "$CALLS"
fresh
SYSTEMCTL_RC=1 CRONTAB_TEXT="* * * * * /bin/bash '/x/run-task.sh' waiting-feed >/dev/null 2>&1" run "$URL\n$BEARER\n\n"
assert "without a user bus it uses cron, keeping a scheduled waiting feed" grep -qx 'schedule cron --jobs usage-census,session-miner,waiting-feed' "$CALLS"
fresh
PREFLIGHT_OS=macos run "$URL\n$BEARER\n\n"
assert "macOS uses launchd" grep -qx 'schedule launchd --jobs usage-census,session-miner' "$CALLS"
fresh
PREFLIGHT_WSL=1 run "$URL\n$BEARER\n\n"
assert_not "WSL schedules nothing" grep -q '^schedule' "$CALLS"
assert "but runs the miner once" grep -qx 'miner --dry-run' "$CALLS"
fresh; rm "$SET"
run "$URL\n$BEARER\n\n"; rc=$?
assert_eq "a machine with no settings.env exits 0" "$rc" 0
assert "and is told the commands" has "$OUT" "bash scripts/run-session-miner.sh --dry-run"

# ================================================ create-apps.sh's listener
fresh
# http <method> <url>: print the status (000 when nothing answers).
http() { python3 -I -c '
import sys, urllib.request, urllib.error
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    r = opener.open(urllib.request.Request(sys.argv[2], method=sys.argv[1]), timeout=5)
    print(r.status, r.read().decode().replace("\n", " "))
except urllib.error.HTTPError as e:
    print(e.code)
except OSError:
    print("000")
' "$1" "$2"; }
M="$T/manifests"
CREATE_APPS_WAIT_FOR_BROWSER=1 bash "$B/create-apps.sh" --config "$CFG" --out "$M" guidance-sync </dev/null >"$OUT" 2>"$ERR" &
BG=$!
for _ in $(seq 200); do [ -s "$M/guidance-sync.html" ] && break; sleep 0.05; done
base=$(jq -r .redirect_url "$M/guidance-sync.manifest.json")
state=$(sed -n 's/.*?state=\([0-9a-f]*\)".*/\1/p' "$M/guidance-sync.html")
assert "the manifest redirects to a port on 127.0.0.1" grep -qE '^http://127\.0\.0\.1:[0-9]+/$' <<<"$base"
assert "the form carries this run's state" grep -qE '^[0-9a-f]{16}$' <<<"$state"
assert_eq "a wrong state is refused" "$(http GET "$base?code=abc&state=0000000000000000")" 404
assert_eq "no state is refused" "$(http GET "$base?code=abc")" 404
assert_eq "a code of the wrong shape is refused" "$(http GET "$base?code=a.b&state=$state")" 404
assert_eq "another path is refused" "$(http GET "${base}x?code=abc&state=$state")" 404
assert_not "another method is refused" grep -q '^200' <<<"$(http POST "$base?code=abc&state=$state")"
assert "it keeps listening, and the right state is accepted" grep -q '^200 .*Done, go back to the terminal' <<<"$(http GET "$base?code=goodcode&state=$state")"
wait "$BG"; rc=$?; BG=""
assert_eq "create-apps goes on with that code" "$rc" 0
assert "the code is exchanged" has "$GH_LOG" "app-manifests/goodcode/conversions"
assert "the App id is recorded" grep -qE '^GUIDANCE_SYNC_APP_ID=[0-9]+$' "$CFG"
assert_eq "the listener is gone" "$(http GET "$base")" 000
assert_not "no request is logged" grep -q 'GET /' "$OUT" "$ERR"

# The code file is readable by this user only.
printf 's1\n' | python3 -I "$B/lib/catch_code.py" "$T/code" "$T/port" >"$OUT" 2>"$ERR" &
BG=$!
for _ in $(seq 200); do [ -s "$T/port" ] && break; sleep 0.05; done
http GET "http://127.0.0.1:$(cat "$T/port")/?code=c-1_x&state=s1" >/dev/null
wait "$BG"; rc=$?; BG=""
assert_eq "the listener exits after one good request" "$rc" 0
assert_eq "it writes the code" "$(cat "$T/code")" c-1_x
assert_eq "to a 0600 file" "$(stat -c %a "$T/code" 2>/dev/null || stat -f %Lp "$T/code")" 600
assert_eq "and prints nothing" "$(cat "$OUT" "$ERR")" ""

# Pasting still works, and the listener goes with the script.
paste_case() { # bootstrap dir, stdin, out dir
  new_config
  printf '%b' "$2" | bash "$1/create-apps.sh" --config "$CFG" --out "$3" guidance-sync >"$OUT" 2>"$ERR"
}
paste_case "$B" 'pasted1\n' "$T/m2"; rc=$?
assert_eq "a pasted code works with the listener running" "$rc" 0
assert "it is the one exchanged" has "$GH_LOG" "app-manifests/pasted1/conversions"
assert_eq "the listener is gone after a paste" "$(http GET "$(jq -r .redirect_url "$T/m2/guidance-sync.manifest.json")")" 000
paste_case "$B" '' "$T/m3"; rc=$?
assert_eq "closed stdin with no terminal stops" "$rc" 1
assert "saying no code was given" has "$ERR" "no code given"
assert_eq "and leaves no listener" "$(http GET "$(jq -r .redirect_url "$T/m3/guidance-sync.manifest.json")")" 000
mkdir -p "$T/nolisten"; cp -R "$B" "$T/nolisten/bootstrap"; printf 'raise SystemExit(1)\n' > "$T/nolisten/bootstrap/lib/catch_code.py"
paste_case "$T/nolisten/bootstrap" 'pasted2\n' "$T/m4"; rc=$?
assert_eq "without a listener a pasted code works" "$rc" 0
assert_eq "and the manifest keeps the old redirect" "$(jq -r .redirect_url "$T/m4/guidance-sync.manifest.json")" "http://127.0.0.1/"

# ================================================ copy-starter's pin
fresh
gh repo create "$O/skills-evals" --public >/dev/null
# remote <repo> <path> <text>...: a bare remote whose main holds those files.
remote() {
  rm -rf "$T/remotes/$O/$1.git" "$T/seed"
  local name=$1; shift
  while [ $# -gt 1 ]; do
    mkdir -p "$T/seed/$(dirname "$1")"; printf '%s\n' "$2" > "$T/seed/$1"; shift 2
  done
  git -C "$T/seed" init -q && git -C "$T/seed" add -A \
    && git -C "$T/seed" -c user.name=t -c user.email=t@example.com commit -qm seed \
    && git clone -q --bare "$T/seed" "$T/remotes/$O/$name.git"
}
README=$(bash -c '. "$1"; generated_readme skills-evals' _ "$B/lib/common.sh")
RH=.github/workflows/scheduled-run-health.yml
# A small tree of the real starter's files (the whole one takes minutes).
MINI="$T/mini/skills-evals"
for f in "$RH" evals/budget.yml evals/roster-policy.yml explorer/display.json explorer/glosses.yml tool/test/guidance-ids.json; do
  mkdir -p "$MINI/$(dirname "$f")"; cp "$K/starter/skills-evals/$f" "$MINI/$f"
done
pinned_file() { git --git-dir="$T/remotes/$O/skills-evals.git" show "starter/skills-evals:$RH"; }
remote skills-evals README.md "$README"
remote _agent-guidance .github/workflows/scheduled-run-health-reusable.yml 'on: {workflow_call: {}}' \
  agents-md/eval-coverage.yml $'- id: git-practices\n  heading: Git practices\n- id: our-own-rule\n  heading: Our own rule'
sha=$(git --git-dir="$T/remotes/$O/_agent-guidance.git" rev-parse main)
bash "$B/copy-starter.sh" --config "$CFG" "$MINI" "$O/skills-evals" >"$OUT" 2>"$ERR"; rc=$?
assert_eq "copy-starter skills-evals exits 0" "$rc" 0
[ "$rc" = 0 ] || show
assert "its first pull request pins your _agent-guidance" grep -qF "scheduled-run-health-reusable.yml@$sha" <<<"$(pinned_file)"
assert "with the daily schedule" grep -qF -- "- cron: '47 8 * * *'" <<<"$(pinned_file | grep -v '#')"
assert_eq "and lists the guidance sections your repo has" \
  "$(git --git-dir="$T/remotes/$O/skills-evals.git" show starter/skills-evals:tool/test/guidance-ids.json | tr -d ' \n')" '["git-practices","our-own-rule"]'
assert "with a sentence for the one you wrote" grep -qxF 'our-own-rule: "Your own section: Our own rule."' \
  <<<"$(git --git-dir="$T/remotes/$O/skills-evals.git" show starter/skills-evals:explorer/glosses.yml)"
assert_not "and no placeholder" grep -qE '@0{40}|schedule-starts-with-the-pin' <<<"$(pinned_file)"
remote skills-evals README.md "$README"
remote _agent-guidance README.md 'no reusable workflow'
bash "$B/copy-starter.sh" --config "$CFG" "$MINI" "$O/skills-evals" >"$OUT" 2>"$ERR"; rc=$?
assert_eq "without the reusable workflow copy-starter still exits 0" "$rc" 0
assert "it warns" has "$ERR" "keeps its placeholder"
assert "and leaves the placeholder" grep -qE 'reusable\.yml@0{40}' <<<"$(pinned_file)"

# A push the remote refuses: git's own reason comes first, then the sign-in help.
remote skills-evals README.md "$README"
printf '#!/bin/sh\necho "the hook says no" >&2\nexit 1\n' > "$T/remotes/$O/skills-evals.git/hooks/pre-receive"
chmod +x "$T/remotes/$O/skills-evals.git/hooks/pre-receive"
bash "$B/copy-starter.sh" --config "$CFG" "$MINI" "$O/skills-evals" >"$OUT" 2>"$ERR"; rc=$?
assert_eq "a refused push stops copy-starter" "$rc" 1
assert "it prints git's own reason" has "$ERR" "the hook says no"
assert "and keeps the sign-in help" has "$ERR" "gh auth setup-git"

printf '%d assertions passed, %d failed\n' "$PASSES" "$FAILS"
[ "$FAILS" = 0 ]
