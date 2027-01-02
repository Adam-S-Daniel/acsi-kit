#!/usr/bin/env bash
# regenerate.sh [--config fleet.env] [--dry-run] [--check | --starters] [--track base|evals|all] <task>
#
# Rebuilds, after adoption, the generated files the export could not build
# offline (export/REGENERATE.md), with each repo's own tooling, and proposes
# each repo's result as a pull request on branch regenerate/<task>. --check
# changes nothing: it reads your repos' default branches and exits 0 when the
# task is done there, 1 when it is not (verify.sh regen:<task> runs this).
#
# --starters (setup-base.sh) puts a task's edits into the starter pull
# requests instead: a repo whose starter/<folder> branch is pushed and not
# merged is read at that branch, and its edit becomes one more commit there. No
# pull request is opened, and a repo with no such branch is left alone. Commits
# of an unmerged starter branch are pinned, so those pull requests must be
# merged with a merge commit; after a squash or rebase the pins name commits no
# default branch has, --check says so, and a plain run proposes the fix. Two
# edits stay out, because a repo's first pull request cannot run its own
# plugin-runtime-review gate (pull_request_target runs the base branch's copy):
# acsi-agentskills' fleet_pin_commit, and its actions.lock. A plain run
# proposes them after the merge, where that gate judges them.
#
# Tasks, in the order the quick start runs them:
#
#   example-repos  removes the example-site-* repos no owner of yours has from
#                  repo-settings' fleet.yml, _agent-guidance's repos.yml and
#                  its docs/routines/fleet-worker.md (lib/example_repos.py).
#   skills-locks   skills.lock in every repo. acsi-agentskills: its own generator
#                  pins its HEAD (`scripts/generate_skills_lock.py`), checked
#                  with --check and --check-current. acsi-agentskills-private: the
#                  same file, copied. _agent-guidance, repo-settings and
#                  wsl-automation: acsi-agentskills' generator run with --repo on
#                  a clone of your acsi-agentskills, keeping each lock's bundles.
#                  Merge the acsi-agentskills pull request first, then rerun for
#                  the copy in acsi-agentskills-private.
#   hook-pin       _agent-guidance repos.yml skills_bootstrap.ref: the
#                  acsi-agentskills commit whose .claude/hooks/skills-bootstrap.sh
#                  has the sha256 repos.yml already records (the export
#                  computed it). Refuses when your registry's hook bytes
#                  differ. Afterwards the nightly skills-lock-bump.yml keeps it
#                  current with scripts/bump-hook-pin.sh.
#   run-health-sha the places the base repos' code names a commit of the
#                  source owner's _agent-guidance become your _agent-guidance
#                  default branch's commit (all but one: the recipe in
#                  _agent-guidance's own docs/codex-cloud.md, which a Codex
#                  user pastes by hand, ships forty zeros, which fail closed;
#                  its comment says what to put there). In scheduled-run-health.yml (repo-settings,
#                  skills-evals, acsi-agentskills, wsl-automation) the
#                  forty-zero placeholder: a cross-repo reusable workflow takes
#                  a full sha. In the base repos' copies it also turns the
#                  commented schedule line into the daily schedule, which the
#                  starter leaves off until the pin. In acsi-agentskills, in the
#                  same pull request: scripts/cloud-env-setup.sh's
#                  fleet_pin_commit (the commit cloud sessions download the
#                  fleet-guidance installer at; until it is yours they print
#                  "fleet-guidance: setup skipped") and, in
#                  .github/workflows/ci.yml, the ref of the step that checks
#                  out the eval-protection gate (lib/guidance_pins.py).
#                  Each of the two is written only when it does not name a
#                  commit of your repo yet. When it is about to write
#                  fleet_pin_commit, it first refuses, changing nothing, if
#                  .claude/hooks/fleet-memory.sh at the new commit does not
#                  have the sha256 cloud-env-setup.sh records
#                  (fleet_pin_sha256, which it never writes); a pin that
#                  already names a commit of yours with that digest is left
#                  alone and not compared again.
#   codex-pin      wsl-automation scripts/sync-codex-cloud-environments.sh:
#                  bootstrap_revision and bootstrap_sha256 become your
#                  acsi-agentskills HEAD and its hook's digest, and
#                  fleet_pin_commit and fleet_pin_sha256 your _agent-guidance
#                  HEAD and the digest of its .claude/hooks/fleet-memory.sh;
#                  then the script's own test
#                  (tests/sync-codex-cloud-environments.test.sh) runs.
#   actions-lock   `gh actions-lock --no-narrow` in each repo that has
#                  .github/workflows/actions.lock, proposing any change;
#                  --check runs `gh actions-lock --verify`. Needs the gh
#                  extension: gh extension install github/gh-actions-lock.
#   account-week   skills-evals evals/account-week.yml, which ships with the
#                  source owner's allowance week, becomes yours
#                  (lib/account_week.py): anchor and cost_start are the last
#                  weekly reset before now, from WEEKLY_RESET (the day and time
#                  claude.ai's usage page shows, such as Mon 13:00) read in
#                  TIME_ZONE, both in fleet.env, with no reset history. A file
#                  that holds none of the shipped values is left alone.
#                  --check passes once none is left on the default branch.
#   evals-fleet    declares skills-evals in the two lists the base leaves it
#                  out of. repo-settings: merges repo-settings/fleet.evals.yml
#                  (the starter's skills-evals element) into
#                  repo-settings/fleet.yml and deletes the fragment, with
#                  lib/fleet_fragment.py (PyYAML: an element fleet.yml already
#                  declares is left as it is). _agent-guidance: appends
#                  skills-evals to repos.yml cron_coverage.fleet with
#                  lib/coverage_fleet.py (a list that names it is left as it
#                  is) and to the attached repos of
#                  docs/routines/fleet-worker.md, which a test holds to it;
#                  the starter's list leaves it out because a name
#                  neither owner has fails the daily Dependabot health check.
#                  The evals track's (export/DECISIONS.md C13), so it runs
#                  only once skills-evals exists; --check passes once fleet.yml
#                  declares OWNER/skills-evals with no fragment left and the
#                  coverage list names skills-evals.
#
# skills-evals is the evals track's: the tasks leave it alone while it does
# not exist (a base-only setup), and include it once it does; evals-fleet,
# which edits repo-settings and _agent-guidance for it, is the evals track's too (regen_track). --track base
# or --track evals limits a task to that track's repos (status.sh passes
# each step's track to --check, so the base steps never look at
# skills-evals); --track evals fails while skills-evals does not exist.
#
# Each task needs the starter pull requests of the repos it reads merged.
# Idempotent: a repo already current gets no commit and no pull request.
# Pushes only to regenerate/<task>, never with force, and checks the commit
# reached it (lib/pr.sh). Needs: git, gh, jq, python3 (PyYAML for hook-pin,
# run-health-sha and evals-fleet).

set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/common.sh
. "$HERE/lib/common.sh"
# shellcheck source=lib/pr.sh
. "$HERE/lib/pr.sh"
# shellcheck source=lib/run_health.sh
. "$HERE/lib/run_health.sh"

CHECK=0 STARTERS=0 TASK="" TRACK=all
parse_common_args "$@"
set -- "${REST_ARGS[@]}"
while [ $# -gt 0 ]; do
  case $1 in
    --check) CHECK=1 ;;
    --starters) STARTERS=1 ;;
    --track) [ $# -ge 2 ] || die "--track needs base, evals or all"; TRACK=$2; shift ;;
    --track=*) TRACK=${1#--track=} ;;
    -*) die "unknown option: $1" ;;
    *) [ -z "$TASK" ] || die "give one task"; TASK=$1 ;;
  esac
  shift
done
check_track "$TRACK"
[ "$CHECK$STARTERS" != 11 ] || die "--check reads the default branches; drop --starters"
# shellcheck disable=SC2034  # lib/pr.sh reads it
NO_PR=$STARTERS
[ -n "$TASK" ] || { usage; die "give a task: ${REGEN_TASKS[*]}"; }
known=0; for t in "${REGEN_TASKS[@]}"; do [ "$t" = "$TASK" ] && known=1; done
[ "$known" = 1 ] || die "unknown task: $TASK (expected one of: ${REGEN_TASKS[*]})"
require_tools git jq python3 "$GH"
load_config "$CONFIG"
O=$CFG_OWNER
NOT_DONE=0
# all: skills-evals counts once it exists (a base-only setup has none).
if [ "$TRACK" = all ] && ! evals_repo_exists; then TRACK=base; log "skip: $O/$EVALS_REPO does not exist yet (the evals track creates it)"; fi
# in_task <repo>: whether this run covers that repo.
in_task() { on_track "$TRACK" "$(regen_track "$TASK" "$1")"; }

# clone <repo>: a full clone of OWNER/<repo> at $BOOT_WORK/<repo> (once), on
# its default branch, or with --starters on its unmerged starter branch.
declare -A ON_STARTER=()
clone() {
  local d="$BOOT_WORK/$1" b
  if [ ! -d "$d" ]; then
    clone_repo "$O/$1" "$d"
    b=starter/$(kit_tree "$1")
    if [ "$STARTERS" = 1 ] && [ ! -e "$d/$(starter_file "$1")" ] \
        && git -C "$d" rev-parse -q --verify "refs/remotes/origin/$b" >/dev/null; then
      git -C "$d" checkout --quiet -B "$b" "origin/$b"
      ON_STARTER[$1]=1
    fi
  fi
  CLONE=$d
}
# has_commit <clone> <sha>: whether that commit is in the history of the branch
# the clone is on (its default branch, but for --starters). A commit that only
# some other branch holds does not count: deleting that branch loses it.
has_commit() { git -C "$1" merge-base --is-ancestor "$2" HEAD 2>/dev/null; }
# need <repo> <path>: the starter must be merged for this task to make sense.
need() {
  clone "$1"
  [ -e "$CLONE/$2" ] || die "$O/$1 has no $2 on its default branch: merge its starter pull request first"
}
notdone() { NOT_DONE=$((NOT_DONE + 1)); printf 'NOT DONE: %s\n' "$*"; }
current() { printf 'current: %s\n' "$*"; }

# propose <repo> <title> <body> <edit function> <path>...: run the edit on a
# regenerate/<task> branch of the clone and open a pull request for it.
propose() {
  local repo=$1 title=$2 body=$3 fn=$4; shift 4
  clone "$repo"
  local d=$CLONE default branch="regenerate/$TASK"
  default=$(default_branch_of "$d")
  if [ "$STARTERS" = 1 ]; then
    [ -n "${ON_STARTER[$repo]:-}" ] || { log "left alone: $O/$repo has no unmerged starter branch"; return 0; }
    branch=starter/$(kit_tree "$repo")
    # A dry run keeps the edits an earlier part of this task made here.
    [ "$DRY_RUN" = 1 ] || start_branch "$d" "$default" "$branch"
  else
    start_branch "$d" "$default" "$branch"
  fi
  "$fn" "$d"
  if git -C "$d" diff --quiet -- "$@" && [ -z "$(git -C "$d" status --porcelain -- "$@")" ] \
     && [ -z "$(git -C "$d" rev-list "origin/$default..HEAD")" ]; then
    skip "$O/$repo: already current"; return 0
  fi
  git -C "$d" --no-pager diff --stat -- "$@"
  open_pr "$d" "$O/$repo" "$default" "$branch" "$title" "$body" "$@"
}

# ------------------------------------------------------------ account-week
ACCOUNT_WEEK="$HERE/lib/account_week.py"
AW=evals/account-week.yml
edit_account_week() {
  python3 -I -B "$ACCOUNT_WEEK" write "$1/$AW" "$KIT/starter/skills-evals/$AW" \
    --reset "$CFG_WEEKLY_RESET" --zone "$CFG_TIME_ZONE" || die "could not write $AW (see above)"
}
task_account_week() {
  local rc=0
  need skills-evals scripts/plan_week.py
  python3 -I -B "$ACCOUNT_WEEK" check "$CLONE/$AW" "$KIT/starter/skills-evals/$AW" || rc=$?
  case $rc in
    0) current "$O/skills-evals $AW is your own allowance week"; return 0 ;;
    1) ;;
    *) exit 1 ;;
  esac
  if [ "$CHECK" = 1 ]; then
    notdone "$O/skills-evals $AW still has the allowance week the kit ships (its source owner's): set WEEKLY_RESET in fleet.env to the day and time yours resets, then run bootstrap/regenerate.sh$(config_arg) account-week"
    return 0
  fi
  require_time_zone
  [ -n "$CFG_WEEKLY_RESET" ] \
    || die "set WEEKLY_RESET in fleet.env to the day and time your weekly allowance resets, as claude.ai's Settings, Usage shows it, such as Mon 13:00 (read in TIME_ZONE)"
  propose skills-evals "Set the allowance week to your account's" \
    "Replaces the source owner's allowance week in $AW with yours: weeks start at your $CFG_WEEKLY_RESET reset ($CFG_TIME_ZONE), with no reset history, and the dashboard's costs start at the current week. Check it against the reset time claude.ai's Settings, Usage shows." \
    edit_account_week "$AW"
}

# ------------------------------------------------------------ example-repos
EXAMPLES="$HERE/lib/example_repos.py"
# absent_examples <repo>: EX_ABSENT is the example rows of that repo's lists
# that no owner of yours has. A row that names its owner is read there; a bare
# name counts as had when either owner has it.
absent_examples() {
  local names n o full found
  EX_ABSENT=()
  names=$(python3 -I -B "$EXAMPLES" names "$CLONE" "$(kit_tree "$1")") || die "could not read $O/$1's repo lists (see above)"
  for n in $names; do
    found=0
    while IFS= read -r o; do
      full=$o/$n
      if [[ $n == */* ]]; then full=$n; fi
      if gh_read "repos/$full"; then found=1; break; fi
      [ "$GH_HTTP" = 404 ] || die "could not read $full (HTTP $GH_HTTP)"
    done < <(owners)
    [ "$found" = 1 ] || EX_ABSENT+=("$n")
  done
}
edit_example_repos() { python3 -I -B "$EXAMPLES" drop "$1" "$EX_TREE" "${EX_ABSENT[@]}" >/dev/null || exit 1; }
task_example_repos() {
  local r files
  for r in $(regen_repos example-repos); do
    if [ "$r" = repo-settings ]; then files=(repo-settings/fleet.yml); else files=(repos.yml); fi
    need "$r" "${files[0]}"
    [ "$r" != _agent-guidance ] || [ ! -f "$CLONE/$WORKER_SPEC" ] || files+=("$WORKER_SPEC")
    absent_examples "$r"
    if [ ${#EX_ABSENT[@]} = 0 ]; then current "$O/$r ${files[0]} lists no example repo you lack"; continue; fi
    if [ "$CHECK" = 1 ]; then notdone "$O/$r ${files[0]} lists example repos neither owner has: ${EX_ABSENT[*]}"; continue; fi
    EX_TREE=$(kit_tree "$r")
    propose "$r" "Drop the example repos you do not have" \
      "Removes ${EX_ABSENT[*]}, which no owner of this fleet has: apply-settings.sh refuses a fleet.yml that names a missing repo, and the daily Dependabot health check fails on one in repos.yml (the kit's export/REGENERATE.md)." \
      edit_example_repos "${files[@]}"
  done
}

# ------------------------------------------------------------ skills-locks
REG_GEN=scripts/generate_skills_lock.py
# lock_ref_kept <registry clone> <skills.lock>: whether the commit it pins is
# in the registry's own history, so no branch deletion can lose it.
lock_ref_kept() { has_commit "$1" "$(jq -r '.generated_from // .ref // ""' "$2")"; }
lock_bundles() { jq -r '.bundles | join(",")' "$1"; }

edit_registry_lock() {
  (cd "$1" && python3 -I "$REG_GEN" --registry "$O/acsi-agentskills" --bundles "$(lock_bundles skills.lock)" -o skills.lock >/dev/null)
}
edit_private_lock() { cp "$REG_DIR/skills.lock" "$1/skills.lock"; }
edit_consumer_lock() {
  python3 -I "$REG_DIR/$REG_GEN" --repo "$REG_DIR" --registry "$O/acsi-agentskills" \
    --bundles "$(lock_bundles "$1/skills.lock")" -o "$1/skills.lock" >/dev/null
}

task_skills_locks() {
  local r
  need acsi-agentskills "$REG_GEN"; REG_DIR=$CLONE
  if [ "$CHECK" = 1 ]; then
    if lock_ref_kept "$REG_DIR" "$REG_DIR/skills.lock" && (cd "$REG_DIR" && python3 -I "$REG_GEN" --check >/dev/null 2>&1 && python3 -I "$REG_GEN" --check-current >/dev/null 2>&1); then
      current "$O/acsi-agentskills skills.lock pins a commit of its own and matches it"
    else notdone "$O/acsi-agentskills skills.lock (still the export's forty zeros, or stale)"; fi
    clone acsi-agentskills-private
    if cmp -s "$REG_DIR/skills.lock" "$CLONE/skills.lock" && ! grep -qF "$ZERO40" "$CLONE/skills.lock"; then
      current "$O/acsi-agentskills-private skills.lock is acsi-agentskills' copy"
    else notdone "$O/acsi-agentskills-private skills.lock differs from acsi-agentskills'"; fi
    for r in _agent-guidance repo-settings wsl-automation; do
      clone "$r"
      if lock_ref_kept "$REG_DIR" "$CLONE/skills.lock" && python3 -I "$REG_DIR/$REG_GEN" --repo "$REG_DIR" --check -o "$CLONE/skills.lock" >/dev/null 2>&1; then
        current "$O/$r skills.lock pins your acsi-agentskills"
      else notdone "$O/$r skills.lock (still pins the source registry's commit)"; fi
    done
    return 0
  fi
  local body="Regenerates skills.lock with acsi-agentskills' own scripts/generate_skills_lock.py, pinning your registry (the kit's export/REGENERATE.md). No skill content changes."
  if grep -qF "$ZERO40" "$REG_DIR/skills.lock" || ! lock_ref_kept "$REG_DIR" "$REG_DIR/skills.lock" || ! (cd "$REG_DIR" && python3 -I "$REG_GEN" --check >/dev/null 2>&1); then
    propose acsi-agentskills "Pin skills.lock to this registry" "$body" edit_registry_lock skills.lock
    if [ "$STARTERS" = 0 ]; then
      log "Merge that pull request, then run this again for acsi-agentskills-private and the consumers."
      return 0
    fi
  else current "$O/acsi-agentskills skills.lock"; fi
  propose acsi-agentskills-private "Copy acsi-agentskills' skills.lock" "$body" edit_private_lock skills.lock
  for r in _agent-guidance repo-settings wsl-automation; do
    need "$r" skills.lock
    propose "$r" "Pin skills.lock to your acsi-agentskills" "$body" edit_consumer_lock skills.lock
  done
}

# ------------------------------------------------------------ hook-pin
HOOK=.claude/hooks/skills-bootstrap.sh
repos_yml_pin() { # repos.yml -> "ref sha256"
  python3 -I - "$1" <<'PY'
import sys, yaml
b = (yaml.safe_load(open(sys.argv[1], encoding="utf-8")) or {}).get("skills_bootstrap") or {}
print(b.get("ref", ""), b.get("sha256", ""))
PY
}
hook_sha_at() { git -C "$REG_DIR" show "$1:$HOOK" 2>/dev/null | sha256_stdin; }
edit_hook_pin() {
  python3 -I - "$1/repos.yml" "$NEW_REF" <<'PY'
import re, sys, yaml
path, ref = sys.argv[1:3]
lines = open(path, encoding="utf-8").read().split("\n")
start = lines.index("skills_bootstrap:")
for i in range(start + 1, len(lines)):
    if lines[i] and not lines[i].startswith((" ", "#")):
        sys.exit("repos.yml: skills_bootstrap has no ref line")
    if re.fullmatch(r"  ref: [0-9a-f]{40}", lines[i]):
        lines[i] = f"  ref: {ref}"
        break
open(path, "w", encoding="utf-8").write("\n".join(lines))
got = (yaml.safe_load(open(path, encoding="utf-8")) or {})["skills_bootstrap"]["ref"]
if got != ref:
    sys.exit("repos.yml: the rewrite did not take")
PY
}
task_hook_pin() {
  local ref sum head
  need acsi-agentskills "$HOOK"; REG_DIR=$CLONE
  need _agent-guidance repos.yml
  read -r ref sum < <(repos_yml_pin "$CLONE/repos.yml")
  [[ $sum =~ ^[0-9a-f]{64}$ ]] || die "repos.yml skills_bootstrap.sha256 is not a sha256"
  if has_commit "$REG_DIR" "$ref" && [ "$(hook_sha_at "$ref")" = "$sum" ]; then
    current "$O/_agent-guidance repos.yml pins your acsi-agentskills hook"; return 0
  fi
  if [ "$CHECK" = 1 ]; then notdone "$O/_agent-guidance repos.yml skills_bootstrap.ref is not a commit of your acsi-agentskills with that hook"; return 0; fi
  head=$(git -C "$REG_DIR" rev-parse HEAD)
  [ "$(hook_sha_at "$head")" = "$sum" ] \
    || die "your acsi-agentskills $HOOK at $head does not have the sha256 repos.yml records; the two copies have drifted. Run _agent-guidance's scripts/bump-hook-pin.sh to re-pin both ref and sha256 after reviewing the hook."
  NEW_REF=$head
  propose _agent-guidance "Pin the skills-bootstrap hook to your acsi-agentskills" \
    "Sets repos.yml skills_bootstrap.ref to $head, the acsi-agentskills commit whose $HOOK has the sha256 repos.yml already records (the kit's export/REGENERATE.md)." \
    edit_hook_pin repos.yml
}

# ------------------------------------------------------------ run-health-sha
# The two more places acsi-agentskills names a commit of _agent-guidance
# (lib/guidance_pins.py finds and rewrites them): the commit cloud sessions
# download the fleet-guidance installer at, and the eval-protection gate's
# checkout in ci.yml.
REG=acsi-agentskills
CES=scripts/cloud-env-setup.sh
CI_YML=.github/workflows/ci.yml
FM=.claude/hooks/fleet-memory.sh
PINS="$HERE/lib/guidance_pins.py"
# pins <command> <file> <label> [args]: prints what it read; on a file of the
# wrong shape it prints one ERROR line naming <label> and returns 2.
pins() { python3 -I -B "$PINS" "$@"; }
# fm_sha_at <_agent-guidance clone> <commit>: the installer's sha256 there, or "" when it has none.
fm_sha_at() { git -C "$1" cat-file -e "$2:$FM" 2>/dev/null || return 0; git -C "$1" show "$2:$FM" | sha256_stdin; }
# in_guidance <_agent-guidance clone> <sha>: whether that is a commit of its history.
in_guidance() { has_commit "$1" "$2"; }
# registry_pins <_agent-guidance clone>: read both places from the registry's
# default branch, before anything is written anywhere. Sets RP_FLEET and
# RP_GATE to "" when that part is current, else to what is wrong with it.
# Any commit of your _agent-guidance passes, not only its HEAD: a later bump
# is still current.
registry_pins() {
  local ag=$1 reg commit sum ref at
  need "$REG" "$CES"; reg=$CLONE
  [ -e "$reg/$CI_YML" ] || die "$O/$REG has no $CI_YML on its default branch: merge its starter pull request first"
  commit=$(pins setup-read "$reg/$CES" "$O/$REG $CES") || exit 1
  sum=${commit#* } commit=${commit%% *}
  ref=$(pins gate-read "$reg/$CI_YML" "$O/$REG $CI_YML" "$O") || exit 1
  RP_FLEET="" RP_GATE=""
  if ! in_guidance "$ag" "$commit"; then
    RP_FLEET="fleet_pin_commit ${commit:0:12} is not a commit of your _agent-guidance, so cloud sessions cannot download the fleet-guidance installer"
  elif [ "$(fm_sha_at "$ag" "$commit")" != "$sum" ]; then
    RP_FLEET="$FM at fleet_pin_commit ${commit:0:12} does not have the sha256 fleet_pin_sha256 records (${sum:0:12})"
  fi
  in_guidance "$ag" "$ref" || RP_GATE="the step \"Check out the eval-protection gate\" checks out ${ref:0:12}, which is not a commit of your _agent-guidance"
  # About to write the gate's ref: prove that rewrite now, before any repo is
  # touched (gate-read already refused a file that could not be rewritten).
  if [ "$CHECK" = 0 ] && [ -n "$RP_GATE" ]; then pins gate-try "$reg/$CI_YML" "$O/$REG $CI_YML" "$O" "$AG_SHA" || exit 1; fi
  [ "$CHECK" = 0 ] && [ -n "$RP_FLEET" ] || return 0
  # About to write fleet_pin_commit: the installer at the new commit must be
  # the one the registry's digest line names, or cloud sessions would refuse it.
  at=$(fm_sha_at "$ag" "$AG_SHA")
  [ "$at" = "$sum" ] \
    || die "$O/_agent-guidance $FM at ${AG_SHA:0:12} has sha256 ${at:0:12}$([ -n "$at" ] || echo '(no such file)'), and $O/$REG $CES records ${sum:0:12} (fleet_pin_sha256): the two copies of the fleet-guidance installer have drifted. Nothing was changed. Bring the repo that is on the older kit up to the newer one (bootstrap/copy-starter.sh for that repo, then merge its pull request) and run this again."
}
edit_registry_pins() {
  if [ -n "$health" ]; then edit_run_health "$1"; fi   # task_run_health_sha's: a pin that is current stays
  if [ -n "$RP_FLEET" ]; then pins setup-set "$1/$CES" "$O/$REG $CES" "$AG_SHA" || exit 1; fi
  if [ -n "$RP_GATE" ]; then pins gate-set "$1/$CI_YML" "$O/$REG $CI_YML" "$O" "$AG_SHA" || exit 1; fi
}
task_run_health_sha() {
  local r pinned health
  need _agent-guidance .github/workflows/scheduled-run-health-reusable.yml
  AG_SHA=$(git -C "$CLONE" rev-parse HEAD); local ag=$CLONE
  RP_FLEET="" RP_GATE=""
  if in_task "$REG"; then registry_pins "$ag"; fi
  if [ "$STARTERS" = 1 ] && [ -n "$RP_FLEET" ]; then
    log "$O/$REG $CES: fleet_pin_commit waits for a pull request of its own after the merge, so the plugin-runtime-review approval covers it"
    RP_FLEET=""
  fi
  for r in $(regen_repos run-health-sha); do
    in_task "$r" || continue
    need "$r" "$RH"
    pinned=$(grep -oE 'scheduled-run-health-reusable\.yml@[0-9a-f]{40}' "$CLONE/$RH" | head -n1 | cut -d@ -f2 || true)
    health=""
    if [ -z "$pinned" ] || [ "$pinned" = "$ZERO40" ] || ! in_guidance "$ag" "$pinned" || grep -qxF -- "$RH_MARK" "$CLONE/$RH"; then
      health="$RH still calls the reusable at ${pinned:-no} sha, or has no schedule yet"
    fi
    if [ "$r" != "$REG" ]; then
      if [ -z "$health" ]; then current "$O/$r $RH calls your _agent-guidance at $pinned"; continue; fi
      if [ "$CHECK" = 1 ]; then notdone "$O/$r $health"; continue; fi
      propose "$r" "Call your _agent-guidance's scheduled-run-health reusable" \
        "Sets $AG_SHA, your _agent-guidance default branch (a cross-repo reusable workflow takes a full sha; the kit's export/REGENERATE.md), and starts the daily schedule, which waits for the pin." \
        edit_run_health "$RH"
      continue
    fi
    # The registry: three files, one pull request; each part has its own line.
    if [ -z "$health$RP_FLEET$RP_GATE" ]; then
      current "$O/$r $RH calls your _agent-guidance at $pinned, and $CES and $CI_YML name commits of it"; continue
    fi
    if [ "$CHECK" = 1 ]; then
      if [ -n "$health" ]; then notdone "$O/$r $health"; fi
      if [ -n "$RP_FLEET" ]; then notdone "$O/$r $CES: $RP_FLEET"; fi
      if [ -n "$RP_GATE" ]; then notdone "$O/$r $CI_YML: $RP_GATE"; fi
      continue
    fi
    propose "$r" "Name your _agent-guidance's commit in the three places that pin it" \
      "Sets $AG_SHA, your _agent-guidance default branch, wherever this repo still names a commit your _agent-guidance does not have: the scheduled-run-health reusable in $RH (a cross-repo reusable workflow takes a full sha), with its daily schedule; fleet_pin_commit in $CES, the commit cloud sessions download the fleet-guidance installer at ($FM there has the sha256 fleet_pin_sha256 already records, which is not changed); and the ref of the eval-protection gate's checkout in $CI_YML (the kit's export/REGENERATE.md)." \
      edit_registry_pins "$RH" "$CES" "$CI_YML"
  done
}

# ------------------------------------------------------------ codex-pin
CX=scripts/sync-codex-cloud-environments.sh
# Two pins in one file: the registry's skills-bootstrap hook (CX_BOOT) and
# _agent-guidance's fleet-guidance installer (CX_FLEET). Each is "" when
# current, else what is wrong; the edit writes only the ones that are not.
edit_codex_pin() {
  if [ -n "$CX_BOOT" ]; then
    sed -i.bak -e "s/^readonly bootstrap_revision='[0-9a-f]\{40\}'/readonly bootstrap_revision='$CX_REV'/" \
      -e "s/^readonly bootstrap_sha256='[0-9a-f]\{64\}'/readonly bootstrap_sha256='$CX_SUM'/" "$1/$CX"
    rm -f "$1/$CX.bak"
  fi
  if [ -n "$CX_FLEET" ]; then pins codex-set "$1/$CX" "$O/wsl-automation $CX" "$CX_FLEET_REV" "$CX_FLEET_SUM" || exit 1; fi
  (cd "$1" && bash tests/sync-codex-cloud-environments.test.sh >"$BOOT_WORK/cx-test.out" 2>&1) \
    || { tail -n 20 "$BOOT_WORK/cx-test.out" >&2; die "tests/sync-codex-cloud-environments.test.sh failed with the new pin"; }
  log "tests/sync-codex-cloud-environments.test.sh passed with the new pin"
}
task_codex_pin() {
  local rev sum ag frev fsum
  need acsi-agentskills "$HOOK"; REG_DIR=$CLONE
  need _agent-guidance "$FM"; ag=$CLONE
  need wsl-automation "$CX"
  rev=$(sed -n "s/^readonly bootstrap_revision='\([0-9a-f]\{40\}\)'$/\1/p" "$CLONE/$CX")
  sum=$(sed -n "s/^readonly bootstrap_sha256='\([0-9a-f]\{64\}\)'$/\1/p" "$CLONE/$CX")
  [ -n "$rev" ] && [ -n "$sum" ] || die "$CX has no bootstrap_revision/bootstrap_sha256 lines"
  frev=$(pins codex-read "$CLONE/$CX" "$O/wsl-automation $CX") || exit 1
  fsum=${frev#* } frev=${frev%% *}
  CX_BOOT="" CX_FLEET=""
  if [ "$rev" = "$ZERO40" ]; then CX_BOOT="bootstrap pin is still zeros"
  elif ! has_commit "$REG_DIR" "$rev" || [ "$(hook_sha_at "$rev")" != "$sum" ]; then CX_BOOT="bootstrap pin is not your registry"; fi
  if [[ $frev =~ ^1+$ ]] || [[ $fsum =~ ^1+$ ]]; then CX_FLEET="fleet-guidance pin is still the placeholder"
  elif ! in_guidance "$ag" "$frev"; then CX_FLEET="fleet_pin_commit ${frev:0:12} is not a commit of your _agent-guidance"
  elif [ "$(fm_sha_at "$ag" "$frev")" != "$fsum" ]; then CX_FLEET="$FM at fleet_pin_commit ${frev:0:12} does not have the sha256 fleet_pin_sha256 records"; fi
  if [ -z "$CX_BOOT$CX_FLEET" ]; then
    current "$O/wsl-automation $CX pins your acsi-agentskills hook and your _agent-guidance's fleet-guidance installer"; return 0
  fi
  if [ "$CHECK" = 1 ]; then
    if [ -n "$CX_BOOT" ]; then notdone "$O/wsl-automation $CX ($CX_BOOT)"; fi
    if [ -n "$CX_FLEET" ]; then notdone "$O/wsl-automation $CX ($CX_FLEET)"; fi
    return 0
  fi
  CX_REV=$(git -C "$REG_DIR" rev-parse HEAD)
  CX_SUM=$(hook_sha_at "$CX_REV")
  CX_FLEET_REV=$(git -C "$ag" rev-parse HEAD)
  CX_FLEET_SUM=$(fm_sha_at "$ag" "$CX_FLEET_REV")
  propose wsl-automation "Pin the Codex Cloud bootstrap to your acsi-agentskills and _agent-guidance" \
    "Sets whichever of the two pins is not yours yet: bootstrap_revision to $CX_REV with bootstrap_sha256, its $HOOK digest; and fleet_pin_commit to $CX_FLEET_REV with fleet_pin_sha256, the digest of your _agent-guidance's $FM there (the kit's export/REGENERATE.md). tests/sync-codex-cloud-environments.test.sh passes with it." \
    edit_codex_pin "$CX"
}

# ------------------------------------------------------------ actions-lock
LOCK=.github/workflows/actions.lock
edit_actions_lock() {
  (cd "$1" && "$GH" actions-lock --no-narrow >"$BOOT_WORK/al.out" 2>&1) \
    || { tail -n 20 "$BOOT_WORK/al.out" >&2; die "gh actions-lock --no-narrow failed in $(basename "$1")"; }
}
task_actions_lock() {
  local r
  "$GH" actions-lock --help >/dev/null 2>&1 || die "gh actions-lock is not installed: gh extension install github/gh-actions-lock"
  for r in "${FLEET_REPOS[@]}"; do
    in_task "$r" || continue
    if [ "$STARTERS" = 1 ] && [ "$r" = "$REG" ]; then
      log "left for after the merge: $O/$r $LOCK (its plugin-runtime-review gate judges a change to it)"; continue
    fi
    clone "$r"
    if [ ! -f "$CLONE/$LOCK" ]; then
      # The kit's tree ships one, so the repo will too once its starter pull
      # request is merged: until then the task is not done, not vacuously done.
      if [ "$CHECK" = 1 ] && [ -f "$HERE/../starter/$(kit_tree "$r")/$LOCK" ]; then
        notdone "$O/$r has no $LOCK yet (merge its starter pull request first)"
      else log "skip: $O/$r has no $LOCK"; fi
      continue
    fi
    if [ "$CHECK" = 1 ]; then
      if (cd "$CLONE" && "$GH" actions-lock --verify >/dev/null 2>&1); then current "$O/$r $LOCK verifies"
      else notdone "$O/$r $LOCK (gh actions-lock --verify reports findings)"; fi
      continue
    fi
    propose "$r" "Regenerate actions.lock" \
      "Runs gh actions-lock --no-narrow, as the repo's AGENTS.md says; review this diff as you would a sha pin (the kit's export/REGENERATE.md)." \
      edit_actions_lock "$LOCK"
  done
}

# ------------------------------------------------------------ evals-fleet
FRAG="repo-settings/fleet.evals.yml"
edit_evals_fleet() {
  python3 -I -B "$HERE/lib/fleet_fragment.py" merge "$1" || die "could not merge $FRAG into repo-settings/fleet.yml (see above)"
}
COVERAGE="$HERE/lib/coverage_fleet.py"
WORKER_SPEC=docs/routines/fleet-worker.md
edit_coverage_fleet() {
  python3 -I -B "$COVERAGE" add "$1/repos.yml" "$O/_agent-guidance repos.yml" "$EVALS_REPO" || exit 1
  # A copy from an older kit has no such spec, or no list in it.
  if grep -qs '^- \*\*Attached repos, the same for the Fleet worker' "$1/$WORKER_SPEC"; then
    python3 -I -B "$COVERAGE" attach "$1/$WORKER_SPEC" "$O/_agent-guidance $WORKER_SPEC" "$O/$EVALS_REPO" || exit 1
  fi
}
task_evals_fleet() {
  local rc files=(repos.yml)
  evals_repo_exists || die "$O/$EVALS_REPO does not exist (HTTP 404): the evals track creates it first (create-repos.sh $EVALS_REPO)"
  # repo-settings: fleet.yml declares it, and the fragment is gone.
  need repo-settings repo-settings/fleet.yml
  if python3 -I -B "$HERE/lib/fleet_fragment.py" check "$CLONE" "$O" >"$BOOT_WORK/frag.out" 2>&1; then
    current "$O/repo-settings repo-settings/fleet.yml declares $O/$EVALS_REPO"
  elif [ "$CHECK" = 1 ]; then
    sed -n 's/^NOT DONE: /&/p; s/^ERROR: /&/p' "$BOOT_WORK/frag.out"; NOT_DONE=$((NOT_DONE + 1))
  else
    propose repo-settings "Declare skills-evals in fleet.yml" \
      "Moves skills-evals' element from $FRAG into repo-settings/fleet.yml and deletes the fragment, so the next settings apply protects skills-evals (the kit's export/DECISIONS.md C13). Merge it once the eval-improve App's id is set as ROSTER_WRITER_APP_ID: fleet.yml then names it. The drift check on this pull request is red by design: it lists the settings that the apply after the merge makes, so read them and merge anyway." \
      edit_evals_fleet repo-settings/fleet.yml "$FRAG"
  fi
  # _agent-guidance: the audits' list names it, now that the repo exists.
  need _agent-guidance repos.yml
  [ ! -f "$CLONE/$WORKER_SPEC" ] || files+=("$WORKER_SPEC")
  rc=0; python3 -I -B "$COVERAGE" check "$CLONE/repos.yml" "$O/_agent-guidance repos.yml" "$EVALS_REPO" >"$BOOT_WORK/cov.out" || rc=$?
  case $rc in
    0) current "$O/_agent-guidance repos.yml cron_coverage.fleet names $EVALS_REPO" ;;
    1) if [ "$CHECK" = 1 ]; then cat "$BOOT_WORK/cov.out"; NOT_DONE=$((NOT_DONE + 1))
       else
         propose _agent-guidance "List skills-evals in cron_coverage.fleet" \
           "Adds skills-evals to repos.yml cron_coverage.fleet, now that the repo exists, so the Dependabot health check, the fleet worker and the prompt-audit sweep cover it, and to the repos docs/routines/fleet-worker.md attaches, which a test holds to that list. The starter's list leaves it out: a name neither owner has fails the daily health check (the kit's export/DECISIONS.md, Pro plan values and small fixes)." \
           edit_coverage_fleet "${files[@]}"
       fi ;;
    *) exit 1 ;;
  esac
}

[ "$CHECK" = 0 ] || [ "$DRY_RUN" = 0 ] || die "--check is read-only already; drop --dry-run"
log "Owner $O, task $TASK$([ "$CHECK" = 1 ] && echo ', CHECK')$([ "$DRY_RUN" = 1 ] && echo ', DRY RUN')$([ "$TRACK" = all ] || echo ", $TRACK track")"
covered=0
while IFS= read -r r; do in_task "$r" && covered=1; done < <(regen_repos "$TASK")
[ "$covered" = 1 ] || die "$TASK edits no repo of the $TRACK track"
case $TASK in
  example-repos) task_example_repos ;;
  skills-locks) task_skills_locks ;;
  hook-pin) task_hook_pin ;;
  run-health-sha) task_run_health_sha ;;
  codex-pin) task_codex_pin ;;
  actions-lock) task_actions_lock ;;
  account-week) task_account_week ;;
  evals-fleet) task_evals_fleet ;;
esac
if [ "$CHECK" = 1 ]; then
  if [ "$NOT_DONE" = 0 ]; then log "$TASK: done"; exit 0; fi
  log "$TASK: $NOT_DONE item(s) not done; run bootstrap/regenerate.sh$(config_arg) $TASK"; exit 1
fi
finish
