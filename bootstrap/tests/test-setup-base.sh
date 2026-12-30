#!/usr/bin/env bash
# test-setup-base.sh: tests of setup-base.sh, of regenerate.sh's --starters and
# example-repos, and of copy-starter.sh's --no-pr and --pr-only.
#
# No network: gh is the stub in tests/stubs, whose GH_STUB_MERGE plays an owner
# who merges what is opened, and the git remotes are local bare repos. The
# scripts are the real ones, in a temp copy of the kit, but for four stand-ins
# that log their arguments: preflight.sh and install-machine.sh (they look at
# and change the machine), add-content.sh and apply-settings.sh (test-bootstrap.sh
# runs the real ones). The poll interval is 0. The scenarios are independent
# and run side by side, each in its own folder.
#
# Run: bash tests/test-setup-base.sh [scenario ...]
# Exit 0 and "N assertions passed, 0 failed" mean it worked.

set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
B=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
K=$(cd "$B/.." && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/setup-base-test.XXXXXX")
trap 'rm -rf "$T"' EXIT
PASSES=0 FAILS=0
ok()  { PASSES=$((PASSES + 1)); }
bad() { FAILS=$((FAILS + 1)); printf 'FAIL: %s: %s\n' "${SC:-}" "$*"; }
assert()     { local d=$1; shift; if "$@" >/dev/null 2>&1; then ok; else bad "$d"; fi; }
assert_not() { local d=$1; shift; if "$@" >/dev/null 2>&1; then bad "$d"; else ok; fi; }
assert_eq()  { if [ "$2" = "$3" ]; then ok; else bad "$1: expected [$3], got [$2]"; fi; }
has() { grep -qF -- "$2" "$1"; }

export PATH="$B/tests/stubs:$PATH"
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$T/gitconfig" SETUP_BASE_POLL_SECONDS=0
export PREFLIGHT_OS=debian PREFLIGHT_WSL=0
export GH_STUB_FAKE_PEM=$'-----BEGIN FAKE KEY-----\nstub\n-----END FAKE KEY-----\n' GH_STUB_CLIENT_SECRET=fake-client-secret
unset GH_TOKEN GITHUB_TOKEN WSL_AUTOMATION_SETTINGS CREATE_APPS_WAIT_FOR_BROWSER ADOPT_STATE_FILE XDG_STATE_HOME \
  GH_STUB_NO_ACTIONS_LOCK GH_STUB_MERGE GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL PRIVACY_DENYLIST PRIVACY_DENYLIST_FILE
git config --global init.defaultBranch main
git config --global protocol.file.allow always
git config --global user.name "Test User"
git config --global user.email "test-user@example.com"
O=acme-example
BASE=(_agent-guidance repo-settings acsi-agentskills acsi-agentskills-private wsl-automation)
FIRE=https://api.anthropic.com/v1/claude_code/routines/trig_01Example/fire
BEARER=stub-bearer-0123456789abcdef

KIT="$T/kit"; mkdir "$KIT"; cp -R "$B" "$KIT/bootstrap"; cp -R "$K/starter" "$KIT/starter"
for s in preflight install-machine add-content apply-settings; do
  cat > "$KIT/bootstrap/$s.sh" <<'EOS'
#!/usr/bin/env bash
name=$(basename "$0" .sh) args=() skip=0 cfg=""
for a in "$@"; do
  if [ "$skip" = 1 ]; then cfg=$a; skip=0; continue; fi
  case $a in --config) skip=1 ;; *) args+=("$a") ;; esac
done
printf '%s %s\n' "$name" "${args[*]}" >> "$CALLS"
case " $* " in *" --dry-run "*) exit 0 ;; esac
case $name in
  install-machine)
    repos=$(sed -n 's/^REPOS_DIR=//p' "$cfg"); mkdir -p "$repos"
    [ -d "$repos/wsl-automation" ] || git clone -q "$BOOTSTRAP_GIT_BASE/acme-example/wsl-automation.git" "$repos/wsl-automation" ;;
  add-content)
    mkdir -p "$HOME/.local/state/adopt-the-whole-system"
    echo '{"installed": []}' > "$HOME/.local/state/adopt-the-whole-system/acme-example.content-choices.json" ;;
  apply-settings) git --git-dir="$GH_STUB_GIT_REMOTES/acme-example/repo-settings.git" show main:repo-settings/fleet.yml > "$W/applied.yml" ;;
esac
exit 0
EOS
done

# ------------------------------------------------------------------ helpers
jqs() { jq -r "$1" "$GH_STUB_STATE"; }
bare() { git --git-dir="$W/remotes/$O/$1.git" "${@:2}"; }
main_of() { bare "$1" show "main:$2"; }
prs() { jqs "[.prs[]?[]? | .head] | sort | join(\" \")"; }   # every pull request ever opened, by branch
calls() { grep -c "^$1 " "$CALLS" 2>/dev/null || true; }
begin() { # scenario [plan] [two owners: 1]
  SC=$1; W="$T/$1"; mkdir -p "$W/tmp" "$W/home/.config" "$W/remotes/$O"
  export GH_STUB_PLAN=${2:-paid} W TMPDIR="$W/tmp" HOME="$W/home" GH_LOG="$W/gh.log" GH_STUB_STATE="$W/gh.json" CALLS="$W/calls"
  export BOOTSTRAP_GIT_BASE="file://$W/remotes" GH_STUB_GIT_REMOTES="$W/remotes"
  touch "$GH_LOG" "$CALLS"; OUT="$W/out" ERR="$W/err" CFG="$W/fleet.env"
  printf '%s\n' "OWNER=$O" "OWNER_TWO=${3:-$O}" "PLAN=${2:-paid}" CLAUDE_PLAN=max20x TIME_ZONE=UTC \
    "OWNER_NAME=Acme Example" "REPOS_DIR=$W/repos" > "$CFG"
  cd "$W" || exit 1   # create-apps.sh writes app-manifests/ here
  echo 'jane q\. private' > "$HOME/.config/privacy-denylist.txt"
}
setup() { bash "$KIT/bootstrap/setup-base.sh" --config "$CFG" "$@" >"$OUT" 2>"$ERR"; }
regen() { bash "$KIT/bootstrap/regenerate.sh" --config "$CFG" --track base "$@" >"$OUT" 2>"$ERR"; }
STARTERS="starter/agent-guidance starter/agent-skills starter/agent-skills-private starter/repo-settings starter/wsl-automation"
finish_line() { grep -qx '== 14. What is left' "$OUT"; }
all_done() { local t; for t in example-repos skills-locks hook-pin run-health-sha codex-pin actions-lock; do regen --check "$t" || { echo "$t"; return; }; done; echo yes; }
# apps in this order, then the two routines
answers() { printf 'code-one\ncode-two\ncode-three\n%s\n%s\n%s\n%s\n' "$FIRE" "$BEARER" "$FIRE" "$BEARER"; }

# ------------------------------------------------------------------ scenarios
sc_fresh() { # a new account, start to finish, merging with merge commits
  local s n before
  begin fresh
  answers | GH_STUB_MERGE=merge GH_STUB_NO_ACTIONS_LOCK=1 setup; rc=$?
  assert_eq "a fresh setup exits 0" "$rc" 0
  assert "it reaches the last stage" finish_line
  assert_eq "it opens the five starters and the cloud pin, no more" "$(prs)" "regenerate/run-health-sha $STARTERS"
  assert_eq "the cloud pin is acsi-agentskills'" "$(jqs ".prs[\"$O/acsi-agentskills\"] | map(.head) | join(\" \")")" "starter/agent-skills regenerate/run-health-sha"
  assert_eq "every base repo allows merge commits only" \
    "$(jqs '[.repos[] | [.allow_merge_commit, .allow_squash_merge, .allow_rebase_merge] | @csv] | unique | join(";")')" "true,false,false"
  assert_eq "the starters carry the pins: the cloud pin PR changes one file" \
    "$(bare acsi-agentskills diff --name-only main^1 main)" scripts/cloud-env-setup.sh
  assert "the starter pull request left the cloud pin as exported" bash -c \
    '[ "$(git --git-dir="$1" show main^1:scripts/cloud-env-setup.sh | grep ^fleet_pin_commit=)" = "$(grep ^fleet_pin_commit= "$2")" ]' _ \
    "$W/remotes/$O/acsi-agentskills.git" "$KIT/starter/agent-skills/scripts/cloud-env-setup.sh"
  assert_not "no example repo is left in fleet.yml" grep -qE '^ *- name: .*example-site' <(main_of repo-settings repo-settings/fleet.yml)
  assert_not "nor in repos.yml" grep -qE '^ *- example-site' <(main_of _agent-guidance repos.yml)
  assert_not "nor in the worker's attached repos" grep -qE '^  \S+/example-site' <(main_of _agent-guidance docs/routines/fleet-worker.md)
  assert "fleet.yml was applied after that" grep -q 'name: acme-example/repo-settings' "$W/applied.yml"
  assert_not "and named no example repo then" grep -qE '^ *- name: .*example-site' "$W/applied.yml"
  assert "it installed gh actions-lock" grep -qF '"extension", "install", "github/gh-actions-lock"' "$GH_LOG"
  assert_eq "it stored the Fleet worker's URL" "$(jqs ".values[\"$O/_agent-guidance||variable\"].FLEET_WORKER_FIRE_URL")" "$FIRE"
  assert_eq "and the prompt-audit bearer" "$(jqs ".values[\"$O/_agent-guidance||secret\"].PROMPT_AUDIT_SWEEP_FIRE_BEARER")" "$(printf %s "$BEARER" | sha256sum | cut -d' ' -f1)"
  assert_not "no bearer is printed, logged or in an argument" grep -qrF -- "$BEARER" "$OUT" "$ERR" "$GH_LOG" "$CALLS"
  s="$HOME/.config/wsl-automation/settings.env"
  assert "settings.env has the lessons clone" grep -qxF "LESSONS_CLONE=$W/repos/acsi-agentskills-private" "$s"
  assert "and the clones' folder" grep -qxF "WSL_AUTOMATION_AGENT_OWNER_ROOTS=$W/repos" "$s"
  assert_eq "only its owner can read it" "$(stat -c %a "$s" 2>/dev/null || stat -f %Lp "$s")" 600
  assert "it names acsi-agentskills by your owner" grep -qF "github.com/$O/_agent-guidance.git" "$s"
  assert "the pull requests ask for a merge commit" has "$OUT" "with a merge commit (not squash or rebase)"
  assert_eq "it says once, right above the first merge links, to keep the email private" \
    "$(grep -A1 'https://github.com/settings/emails' "$OUT" | cut -c1-23)" $'Before you merge: turn \nReview and merge these '
  assert "the cloud pin's line asks for the approval" has "$OUT" "approve plugin-runtime-review"
  assert_not "skills-evals is never created" jq -e '.repos | has("acme-example/skills-evals")' "$GH_STUB_STATE"
  assert_not "it never merges" grep -qE '"pr", "merge"|/merge"' "$GH_LOG"
  assert_eq "every generated file, the Codex pin included, is current" "$(all_done)" yes
  # Again: everything is skipped.
  echo mine > "$s"; n=$(wc -l < "$GH_LOG"); before=$(prs)
  GH_STUB_MERGE=merge setup </dev/null; rc=$?
  assert_eq "a second run exits 0" "$rc" 0
  assert_eq "it opens nothing" "$(prs)" "$before"
  assert_not "with nothing to merge there is no reminder" has "$OUT" "https://github.com/settings/emails"
  assert_eq "it keeps the settings.env that is there" "$(cat "$s")" mine
  assert_eq "it chooses content once" "$(calls add-content)" 1
  assert_not "it creates no App or repo" grep -qE 'app-manifests|"repo", "create"' <(tail -n +"$((n + 1))" "$GH_LOG")
}

sc_squash() { # the owner squashes every pull request
  begin squash
  answers | GH_STUB_MERGE=squash setup; rc=$?
  assert_eq "a setup whose starters are squashed exits 0" "$rc" 0
  [ "$rc" = 0 ] || tail -n 30 "$OUT" "$ERR"
  assert "it says why it opens more" has "$OUT" "a starter was squashed or rebased"
  assert "it re-pins the locks" grep -qF regenerate/skills-locks <<<"$(prs)"
  assert "and the hook" grep -qF regenerate/hook-pin <<<"$(prs)"
  assert_not "the example repos need no second pull request" grep -qF regenerate/example-repos <<<"$(prs)"
  # Its own pins (Codex's is optional) end on the default branches.
  for t in example-repos skills-locks hook-pin run-health-sha actions-lock; do assert "$t is done" regen --check "$t"; done
}

sc_resume() { # it stops at each kind of point and goes on
  begin resume
  printf 'code-one\n' | setup; rc=$?
  assert_eq "no code for the second App stops it" "$rc" 1
  assert "it names the stage and the rerun" has "$ERR" "stage 6 (Create the base GitHub Apps) failed: create-apps.sh"
  id=$(grep '^GUIDANCE_SYNC_APP_ID=' "$CFG")
  # Stop after the branches are pushed, before the pins.
  mv "$KIT/bootstrap/lib/example_repos.py" "$W/x.py" 2>/dev/null
  cp -R "$KIT" "$W/kit2"; mv "$W/x.py" "$KIT/bootstrap/lib/example_repos.py"
  printf 'code-two\ncode-three\n' | bash "$W/kit2/bootstrap/setup-base.sh" --config "$CFG" >"$OUT" 2>"$ERR"; rc=$?
  assert_eq "a failed pin stops it" "$rc" 1
  assert_eq "with no pull request open" "$(prs)" ""
  assert "the branches are pushed" bare wsl-automation rev-parse -q --verify refs/heads/starter/wsl-automation
  assert_eq "the first App was not made again" "$(grep '^GUIDANCE_SYNC_APP_ID=' "$CFG")" "$id"
  first=$(bare repo-settings rev-parse starter/repo-settings)
  # Stop while waiting: nobody merges.
  # exec: the signal must reach setup-base.sh itself, not a wrapping subshell.
  # Whatever it had running when it was killed (a gh call that still writes the
  # stub's state) holds the fifo open: the fifo's end is when all of it is gone.
  mkfifo "$W/alive"; cat "$W/alive" >/dev/null & alive=$!
  ( exec bash "$KIT/bootstrap/setup-base.sh" --config "$CFG" ) </dev/null >"$OUT" 2>"$ERR" 9>"$W/alive" & pid=$!
  for _ in $(seq 600); do grep -q '^  https://.*/wsl-automation/pull/1$' "$OUT" 2>/dev/null && [ "$(jqs '[.prs[]?[]?] | length')" = 5 ] && break; kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done
  assert "it waits with the links printed" has "$OUT" "https://github.com/$O/wsl-automation/pull/1"
  if [[ $pid =~ ^[0-9]+$ ]] && [ "$pid" -gt 1 ]; then kill "$pid"; wait "$pid" 2>/dev/null; fi
  wait "$alive"
  assert "the pushed branch was kept, with the pins added" bare repo-settings merge-base --is-ancestor "$first" starter/repo-settings
  tips=$(for r in "${BASE[@]}"; do bare "$r" for-each-ref --format='%(refname) %(objectname)' refs/heads/starter; done)
  # The owner merges, acsi-agentskills' between the rerun's look at the default
  # branch and its look at the pull request; the rerun takes it from there.
  jq '.prs |= with_entries(.key as $r | .value |= map(. + {after: (if $r | endswith("/acsi-agentskills") then 0 else 1 end), then: "merged", how: "merge"}))' "$GH_STUB_STATE" > "$W/s" && mv "$W/s" "$GH_STUB_STATE"
  GH_STUB_MERGE=merge setup </dev/null; rc=$?
  assert_eq "the rerun finishes" "$rc" 0
  [ "$rc" = 0 ] || tail -n 12 "$OUT" "$ERR"
  for r in "${BASE[@]}"; do
    tip=$(sed -n "s|^refs/heads/starter/$(bash -c '. "$1/lib/common.sh"; kit_tree "$2"' _ "$B" "$r") ||p" <<<"$tips")
    assert "$r's branch got no further commit on the rerun" bash -c '[ "$(git --git-dir="$1" rev-parse "main^2" 2>/dev/null)" = "$2" ] || git --git-dir="$1" merge-base --is-ancestor "$2" main' _ "$W/remotes/$O/$r.git" "$tip"
  done
  assert_eq "still one pull request per repo, and the cloud pin" "$(prs)" "regenerate/run-health-sha $STARTERS"
  assert "skipped routines are listed" has "$OUT" "The Fleet worker routine (docs/routines.md#fleet-worker), then run setup-base.sh again"
  assert_not "and nothing of theirs is stored" jq -e ".values[\"$O/_agent-guidance||secret\"] | has(\"FLEET_WORKER_FIRE_BEARER\")" "$GH_STUB_STATE"
  assert_eq "every generated file is current" "$(all_done)" yes
}

sc_byhand() { # a setup begun with the older steps: starters merged as exported
  begin byhand
  export GH_STUB_MERGE=merge
  bash "$KIT/bootstrap/create-repos.sh" --config "$CFG" >/dev/null 2>&1
  for r in "${BASE[@]}"; do
    t=$(bash -c '. "$1/lib/common.sh"; kit_tree "$2"' _ "$B" "$r")
    bash "$KIT/bootstrap/copy-starter.sh" --config "$CFG" "$KIT/starter/$t" "$O/$r" >"$OUT" 2>&1 || bad "copy-starter $t"
    for _ in 1 2 3; do gh api "repos/$O/$r/pulls?head=$O:starter/$t&state=all" >/dev/null; done
  done
  assert_not "example-repos is not done before" regen --check example-repos
  assert "it names them" has "$OUT" "NOT DONE: $O/repo-settings repo-settings/fleet.yml lists example repos neither owner has: $O/example-site-platform"
  answers | setup; rc=$?
  assert_eq "setup-base picks up a setup begun by hand" "$rc" 0
  assert "with no starter to merge, the reminder comes with the first pull request" has "$OUT" "https://github.com/settings/emails"
  assert "it drops the example repos in a pull request" grep -qF regenerate/example-repos <<<"$(prs)"
  assert_eq "it copies no starter again" "$(jqs '[.prs[][] | select(.head | startswith("starter/"))] | length')" 5
  assert_not "fleet.yml named no example repo when it was applied" grep -qE '^ *- name: .*example-site' "$W/applied.yml"
  assert "run-health-sha is done" regen --check run-health-sha
  unset GH_STUB_MERGE
}

sc_free() { # PLAN=free, and an owner who has one of the example repos
  begin free free acme-second
  gh repo create "$O/example-site-a" --public >/dev/null
  printf 'code-one\ncode-two\n' | GH_STUB_MERGE=merge setup --items none --no-machine; rc=$?
  assert_eq "a PLAN=free setup exits 0" "$rc" 0
  assert_not "no settings-admin App" grep -qE '^SETTINGS_ADMIN_APP_ID=[0-9]' "$CFG"
  assert_not "nor its install link" has "$OUT" "$O-settings-admin/installations"
  assert "the other two were made" bash -c 'grep -qE "^GUIDANCE_SYNC_APP_ID=[0-9]" "$1" && grep -qE "^SETTINGS_READ_APP_ID=[0-9]" "$1"' _ "$CFG"
  assert_not "no environment in the private repo-settings" grep -qF "repos/$O/repo-settings/environments/fleet-apply" <(grep PUT "$GH_LOG")
  assert "plugin-runtime-review is in the public registry" grep -qF "repos/$O/acsi-agentskills/environments/plugin-runtime-review" <(grep PUT "$GH_LOG")
  assert "the example repo the owner has stays in fleet.yml" grep -q "name: $O/example-site-a" <(main_of repo-settings repo-settings/fleet.yml)
  assert_not "the others go" grep -qE 'name: .*example-site-(b|platform)' <(main_of repo-settings repo-settings/fleet.yml)
  assert "it stays in repos.yml" grep -qE '^ *- example-site-a$' <(main_of _agent-guidance repos.yml)
  assert "and in the attached repos" grep -qxF "  $O/example-site-a" <(main_of _agent-guidance docs/routines/fleet-worker.md)
  assert "--items reaches add-content.sh" grep -qx 'add-content --items none' "$CALLS"
  assert_eq "--no-machine leaves the machine alone" "$(calls install-machine)" 0
  assert_not "and writes no settings.env" test -e "$HOME/.config/wsl-automation/settings.env"
  assert "the second owner is told what is theirs" has "$OUT" "bootstrap/apply-settings.sh --owner acme-second"
}

sc_dry() { # --dry-run writes nothing, on a new account and on a begun one
  begin dry
  rm "$HOME/.config/privacy-denylist.txt"; cfg=$(sha256sum "$CFG")
  setup --dry-run </dev/null; rc=$?
  assert_eq "a dry run on a new account exits 0" "$rc" 0
  assert "it reaches the last stage" finish_line
  assert "it warns of the missing denylist" has "$ERR" "no privacy denylist at $HOME/.config/privacy-denylist.txt"
  writes='"-X", "(POST|PUT|PATCH|DELETE)"|"(repo|pr)", "create"|"(variable|secret)", "set"|"extension", "install"'
  assert_not "it writes nothing to GitHub" grep -qE "$writes" "$GH_LOG"
  assert_eq "fleet.env is as it was" "$(sha256sum "$CFG")" "$cfg"
  assert_eq "HOME is as it was" "$(find "$HOME" -type f | wc -l | tr -d ' ')" 0
  setup </dev/null; rc=$?
  assert_eq "a real run without the denylist stops" "$rc" 1
  assert_not "before it writes anything" grep -qE "$writes" "$GH_LOG"
  echo 'jane q\. private' > "$HOME/.config/privacy-denylist.txt"
  bash "$KIT/bootstrap/create-repos.sh" --config "$CFG" >/dev/null 2>&1
  n=$(wc -l < "$GH_LOG"); refs=$(for r in "${BASE[@]}"; do bare "$r" for-each-ref; done)
  GH_STUB_NO_ACTIONS_LOCK=1 setup --dry-run </dev/null; rc=$?
  assert_eq "a dry run with the repos there exits 0" "$rc" 0
  assert_not "it writes nothing to GitHub either" grep -qE "$writes" <(tail -n +"$((n + 1))" "$GH_LOG")
  assert_eq "it pushes nothing" "$(for r in "${BASE[@]}"; do bare "$r" for-each-ref; done)" "$refs"
  assert "each script got its own dry run" bash -c '! grep -v -- "--dry-run" "$1" | grep -v "^preflight $"' _ "$CALLS"
  for bad in "--items" "--bogus"; do setup $bad </dev/null; assert_eq "$bad alone is refused" "$?" 1; done
  regen --check --starters skills-locks; assert_eq "--check refuses --starters" "$?" 1
  bash "$KIT/bootstrap/copy-starter.sh" --config "$CFG" --pr-only "$KIT/starter/wsl-automation" "$O/wsl-automation" >"$OUT" 2>"$ERR"
  assert_eq "--pr-only without a pushed branch is refused" "$?" 1
  assert "and says what to run" has "$ERR" "run copy-starter.sh without --pr-only first"
}

ALL=(fresh squash resume byhand free dry)
[ $# -gt 0 ] || set -- "${ALL[@]}"
for s in "$@"; do
  ( "sc_$s"; echo "$PASSES $FAILS" > "$T/$s.count" ) > "$T/$s.log" 2>&1 &
done
wait
for s in "$@"; do
  cat "$T/$s.log"
  if ! read -r p f < "$T/$s.count" 2>/dev/null; then p=0 f=1; echo "FAIL: scenario $s did not finish"; fi
  PASSES=$((PASSES + p)) FAILS=$((FAILS + f))
  if [ "$f" != 0 ]; then echo "--- $s: last output"; tail -n 12 "$T/$s/out" "$T/$s/err" 2>/dev/null; fi
done
printf '%d assertions passed, %d failed\n' "$PASSES" "$FAILS"
[ "$FAILS" = 0 ]
