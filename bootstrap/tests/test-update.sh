#!/usr/bin/env bash
# test-update.sh: tests of copy-starter.sh --update (lib/three_way.py), which
# brings a repo filled from an older kit up to a newer one.
#
# No network: gh is the stub in tests/stubs and the git remotes are local bare
# repos. A temp kit holds a small invented starter/repo-settings in two
# versions; one pass uses the real starter/agent-skills.
#
# Run: bash tests/test-update.sh
# Exit 0 and "N assertions passed, 0 failed" mean it worked.

set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
B=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
K=$(cd "$B/.." && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/update-test.XXXXXX") || exit 1
trap 'rm -rf "${T:?}"' EXIT
PASSES=0 FAILS=0
ok()  { PASSES=$((PASSES + 1)); }
bad() { FAILS=$((FAILS + 1)); printf 'FAIL: %s\n' "$*"; }
assert()     { local d=$1; shift; if "$@" >/dev/null 2>&1; then ok; else bad "$d"; fi; }
assert_not() { local d=$1; shift; if "$@" >/dev/null 2>&1; then bad "$d"; else ok; fi; }
assert_eq()  { if [ "$2" = "$3" ]; then ok; else bad "$1: expected [$3], got [$2]"; fi; }
has() { grep -qF -- "$2" "$1"; }

export PATH="$B/tests/stubs:$PATH"
export TMPDIR="$T/tmp" HOME="$T/home"; mkdir -p "$TMPDIR" "$HOME"
export GH_LOG="$T/gh.log" GH_STUB_STATE="$T/gh.json"
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$T/gitconfig"
export BOOTSTRAP_GIT_BASE="file://$T/remotes" PREFLIGHT_OS=debian PREFLIGHT_WSL=0
export ADOPT_STATE_FILE="$T/state/adopt.json"
unset GH_TOKEN GITHUB_TOKEN WSL_AUTOMATION_SETTINGS
git config --global init.defaultBranch main
git config --global protocol.file.allow always
git config --global user.name You
git config --global user.email you@example.com
O=acme-example
OUT="$T/out" ERR="$T/err" CFG="$T/fleet.env"
printf '%s\n' "OWNER=$O" "OWNER_TWO=$O" PLAN=free CLAUDE_PLAN=max5x TIME_ZONE=UTC "OWNER_NAME=Acme Example" > "$CFG"
: > "$GH_LOG"; echo '{"repos": {}, "prs": {}}' > "$GH_STUB_STATE"

# ------------------------------------------------ the kit, and its helpers
# The kit is a git repo whose branches are its versions; use <branch> moves to one.
KIT="$T/kit"; S="$KIT/starter/repo-settings"
mkdir -p "$S"; cp -R "$B" "$KIT/bootstrap"; cp -R "$K/library" "$KIT/library"
git init -q -b v1 "$KIT"; echo __pycache__ > "$KIT/.git/info/exclude"
kit() { git -C "$KIT" "$@"; }
save_kit() { kit add -A && kit commit -qm "$1" && kit rev-parse HEAD; }
jqset() { jq "$@" "$GH_STUB_STATE" > "$T/s" && mv "$T/s" "$GH_STUB_STATE"; }
new_repo() { # <repo>: as create-repos.sh leaves it, and your clone of it
  local g="$T/remotes/$O/$1.git" w="$T/w/$1"
  git init -q --bare "$g"; git init -q "$w"
  bash -c '. "$1/lib/common.sh"; generated_readme "$2"' _ "$B" "$1" > "$w/README.md"
  git -C "$w" add -A && git -C "$w" commit -qm init && git -C "$w" remote add origin "$g" && git -C "$w" push -q origin HEAD:main
  jqset --arg r "$O/$1" --arg n "$1" '.repos[$r] = {full_name: $r, name: $n, visibility: "private", private: true, default_branch: "main", has_commits: true, labels: []}'
}
# merge_pr <repo> <branch> [--squash]: merges on the remote's main; your clone follows.
merge_pr() {
  local w="$T/w/$1"
  git -C "$w" fetch -q origin && git -C "$w" checkout -q -B main origin/main
  if [ "${3:-}" = --squash ]; then
    git -C "$w" merge -q --squash "origin/$2" >/dev/null && git -C "$w" commit -qm "Setup (#1)"
  else git -C "$w" merge -q --no-ff -m "Merge $2" "origin/$2"; fi
  git -C "$w" push -q origin main
  jqset --arg r "$O/$1" --arg b "$2" '(.prs[$r][]? | select(.head == $b)).state = "merged"'
}
edit() { git -C "$T/w/$1" add -A && git -C "$T/w/$1" commit -qm "my edit" && git -C "$T/w/$1" push -q origin main; }
swap() { sed "$1" "$2" > "$T/swap" && cat "$T/swap" > "$2"; } # <sed script> <file>
copy() { bash "$KIT/bootstrap/copy-starter.sh" --config "$CFG" "$@" >"$OUT" 2>"$ERR"; }
at() { git --git-dir="$T/remotes/$O/$1.git" show "$2:$3" 2>/dev/null; }
mode_of() { git --git-dir="$T/remotes/$O/$1.git" ls-tree "$2" "$3" | cut -c1-6; }
sha() { git --git-dir="$T/remotes/$O/$1.git" rev-parse -q --verify "refs/heads/$2"; }
plugin() { printf '{\n  "name": "%s",\n  "version": "%s"\n}\n' "$1" "$2"; }
row() { paste -sd' ' -; }

# ---------------------------------------------------------- version 1, merged
for f in untouched mine both clash gone gone-mine deleted deleted-same; do
  printf '%s\n' one two three four five six seven "$f" > "$S/$f.txt"
done
mkdir "$S/plug"; plugin up 1.0.0 > "$S/plug/plugin.json"; echo lock-1 > "$S/skills.lock"
printf '#!/bin/sh\n' > "$S/run.sh"; ln -s untouched.txt "$S/link"
echo "owner example-adopter" > "$S/names.txt"
# Three files that regenerate.sh writes your own commits into, between other lines.
pin() { printf "%$2s" '' | tr ' ' "$1"; }
hook() { printf 'skills_bootstrap:\n  # %s\n  ref: %s\n  # sha256 of the file\n  sha256: %s\n' "$1" "$2" "$3"; }
health() { printf 'on:\n  # %s\n%s\n  workflow_dispatch:\njobs:\n  a:\n    uses: you/r/.github/workflows/scheduled-run-health-reusable.yml@%s\n  b:\n    steps:\n      - uses: other/x@%s\n' "$@"; }
hook "old words" "$(pin 1 40)" "$(pin 2 64)" > "$S/repos.yml"
MARK="  # schedule-starts-with-the-pin: - cron: '47 8 * * *'" SCHED=$'  schedule:\n    - cron: \'47 8 * * *\''
health "old words" "$MARK" "$(pin 0 40)" "$(pin 3 40)" > "$S/health.yml"
echo lock-1 > "$S/actions.lock"
cp -R "$S" "$KIT/starter/wsl-automation"
V1=$(save_kit v1)
new_repo repo-settings
cd "$KIT" || exit 1   # the starter folders below are relative to it
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "an update of a repo the kit never filled exits 3" "$rc" 3
assert "and it names --from" has "$ERR" "--update --from <kit commit>"
copy starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "the setup copy exits 0" "$rc" 0
merge_pr repo-settings starter/repo-settings
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "an update with the same kit exits 0" "$rc" 0
assert "and has nothing to do" has "$OUT" "nothing to update"
assert_eq "and pushes nothing" "$(sha repo-settings kit-update/repo-settings)" ""

# ------------------------------- your edits, then version 2, one row of each
W1="$T/w/repo-settings"
echo mine >> "$W1/mine.txt"; swap 's/^one$/ONE/' "$W1/both.txt"; swap 's/^four$/mine/' "$W1/clash.txt"
echo mine >> "$W1/gone-mine.txt"; git -C "$W1" rm -q deleted.txt deleted-same.txt
plugin up 1.0.3 > "$W1/plug/plugin.json"; echo lock-mine > "$W1/skills.lock"; echo lock-mine > "$W1/actions.lock"; echo yours > "$W1/own.txt"; echo yours > "$W1/taken.txt"
hook "old words" "$(pin a 40)" "$(pin 2 64)" > "$W1/repos.yml"
health "old words" "$SCHED" "$(pin b 40)" "$(pin 3 40)" > "$W1/health.yml"
edit repo-settings
kit checkout -q -b v2
for d in "$S" "$KIT/starter/wsl-automation"; do
  swap 's/^two$/TWO/' "$d/untouched.txt"; swap 's/^seven$/SEVEN/' "$d/both.txt"; swap 's/^four$/kit/' "$d/clash.txt"
  swap 's/^four$/kit/' "$d/deleted.txt"; kit rm -q "$d/gone.txt" "$d/gone-mine.txt"
  plugin up 1.1.0 > "$d/plug/plugin.json"; echo lock-2 | tee "$d/actions.lock" > "$d/skills.lock"; echo kit > "$d/taken.txt"; echo new > "$d/new.txt"
  hook "new words" "$(pin 4 40)" "$(pin 5 64)" > "$d/repos.yml"
  health "new words" "$MARK" "$(pin 0 40)" "$(pin 6 40)" > "$d/health.yml"
  chmod +x "$d/run.sh"; ln -sfn both.txt "$d/link"; echo "and example-adopter again" >> "$d/names.txt"
done
save_kit v2 >/dev/null
main=$(sha repo-settings main)
copy --dry-run --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "the dry run exits 0" "$rc" 0
assert "the dry run counts each kind" has "$OUT" "1 added, 4 replaced, 4 merged, 1 removed, 6 need you"
assert_eq "the dry run pushes nothing" "$(sha repo-settings kit-update/repo-settings)" ""
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "the update exits 0" "$rc" 0
U=kit-update/repo-settings
assert_eq "main is not moved" "$(sha repo-settings main)" "$main"
assert_eq "an untouched file gets the new version" "$(at repo-settings $U untouched.txt | sed -n 2p)" TWO
assert_eq "with your names" "$(at repo-settings $U names.txt | row)" "owner $O and $O again"
assert_eq "a new file is added" "$(at repo-settings $U new.txt)" new
assert_eq "a file only you changed is left alone" "$(at repo-settings $U mine.txt | tail -n 1)" mine
assert_eq "changes on different lines are both kept" "$(at repo-settings $U both.txt | sed -n '1p;7p' | row)" "ONE SEVEN"
assert_eq "changes on the same line leave yours, with no conflict mark" "$(at repo-settings $U clash.txt | row)" "one two three mine five six seven clash"
assert_eq "an untouched file the kit dropped is removed" "$(at repo-settings $U gone.txt)" ""
assert_eq "a changed file the kit dropped stays" "$(at repo-settings $U gone-mine.txt | tail -n 1)" mine
assert_eq "a file you deleted stays deleted" "$(at repo-settings $U deleted.txt)" ""
assert_eq "a file of your own is left alone" "$(at repo-settings $U own.txt)" yours
assert_eq "and so is one at a path the kit now uses" "$(at repo-settings $U taken.txt)" yours
assert_eq "a plugin both sides raised gets the higher version plus one" "$(at repo-settings $U plug/plugin.json | jq -r .version)" 1.1.1
assert_eq "a rebuilt skills.lock is left alone" "$(at repo-settings $U skills.lock)" lock-mine
assert_eq "a commit the setup wrote stays, with its checksum" "$(at repo-settings $U repos.yml)" "$(hook "new words" "$(pin a 40)" "$(pin 2 64)")"
assert_eq "so does the schedule it starts, and a third party's commit moves on" "$(at repo-settings $U health.yml)" \
  "$(health "new words" "$SCHED" "$(pin b 40)" "$(pin 6 40)")"
assert_eq "an actions.lock that clashes is left alone" "$(at repo-settings $U actions.lock)" lock-mine
assert_eq "an executable bit arrives" "$(mode_of repo-settings $U run.sh)" 100755
assert_eq "a link arrives as a link" "$(mode_of repo-settings $U link) $(at repo-settings $U link)" "120000 both.txt"
for p in clash gone-mine deleted taken; do assert "$p.txt is listed" has "$ERR" "LISTED: $p.txt: "; done
assert "skills.lock is listed with its command" has "$ERR" "LISTED: skills.lock: both changed it; rebuild it with bootstrap/regenerate.sh skills-locks"
assert "and so is actions.lock" has "$ERR" "rebuild it with bootstrap/regenerate.sh actions-lock"
assert_not "a deleted file the kit left alone is not listed" has "$ERR" deleted-same
assert_eq "every commit is made under one identity, the kit's" "$(git --git-dir="$T/remotes/$O/repo-settings.git" log --format='%ae%n%ce' main..$U | sort -u)" \
  "$(git --git-dir="$T/remotes/$O/repo-settings.git" log -1 --format=%ae starter/repo-settings)"

# ---------------------------------- again while open, then merged, then v3
tip=$(sha repo-settings $U)
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "a second run while it is open exits 0" "$rc" 0
assert "and says so" has "$OUT" "pull request already open"
assert_eq "and leaves the branch" "$(sha repo-settings $U)" "$tip"
merge_pr repo-settings $U
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "after the merge there is nothing left" "$rc:$(grep -c 'nothing to update' "$OUT")" 0:1
assert_not "and a file you settled is not listed again" has "$ERR" "LISTED: clash.txt"
kit checkout -q -b v3
swap 's/^three$/THREE/' "$S/both.txt"; swap 's/^one$/kit one/' "$S/untouched.txt"
save_kit v3 >/dev/null
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "the next update exits 0" "$rc" 0
assert_eq "an edit kept by the last update is still yours" "$(at repo-settings $U both.txt | sed -n '1p;3p;7p' | row)" "ONE THREE SEVEN"
assert_eq "an untouched file moves on" "$(at repo-settings $U untouched.txt | sed -n 1p)" "kit one"
jqset --arg r "$O/repo-settings" '(.prs[$r][] | select(.state == "open")).state = "closed"'
copy --update starter/repo-settings "$O/repo-settings"; rc=$?
assert_eq "a leftover branch with no open pull request is refused" "$rc" 1
assert "with the command that deletes it" has "$ERR" "gh api -X DELETE repos/$O/repo-settings/git/refs/heads/$U"

# --------------------- a squashed history, and a copy you never changed
kit checkout -q v1
new_repo wsl-automation
copy starter/wsl-automation "$O/wsl-automation"; assert_eq "version 1 is copied" "$?" 0
merge_pr wsl-automation starter/wsl-automation --squash
kit checkout -q v2
copy --update starter/wsl-automation "$O/wsl-automation"; rc=$?
assert_eq "a squashed setup is refused" "$rc" 3
copy --update --from 0123456789 starter/wsl-automation "$O/wsl-automation"; rc=$?
assert_eq "--from a commit the kit does not have is refused" "$rc" 1
copy --update --from "$V1" starter/wsl-automation "$O/wsl-automation"; rc=$?
assert_eq "--from the old kit updates it" "$rc" 0
assert_not "nothing needs you in a copy you never changed" has "$ERR" LISTED
merge_pr wsl-automation kit-update/wsl-automation
cp -R "$KIT/starter/wsl-automation" "$T/new"
python3 -I "$B/lib/substitute.py" "$T/new" --owner "$O" --owner-two "$O" --name "Acme Example" --loop-bot "x[bot]" >/dev/null
assert_eq "it ends up equal to a new copy" "$(diff -r --no-dereference -x .git -x README.md "$T/new" "$T/w/wsl-automation" 2>&1)" ""

# ------------------------------------ content you chose is never taken away
id=disarm-inherited-reach
cp -R "$K/starter/agent-skills" "$KIT/starter/agent-skills"; save_kit "real tree" >/dev/null
cp -R "$KIT/library/skills/$id/agent-skills/files/." "$KIT/starter/agent-skills/"
new_repo acsi-agentskills
copy starter/agent-skills "$O/acsi-agentskills"; assert_eq "a starter with an optional skill is copied" "$?" 0
merge_pr acsi-agentskills starter/agent-skills
kit stash -qu
copy --update starter/agent-skills "$O/acsi-agentskills"; rc=$?
assert_eq "an update without that skill is refused" "$rc" 1
assert "and names the command that adds it" has "$ERR" "bootstrap/add-content.sh --config $CFG --items $id"

for a in --force --missing-only --no-pr --pr-only; do
  copy --update "$a" starter/repo-settings "$O/repo-settings"; assert_eq "--update refuses $a" "$?" 1
done
copy --from "$V1" starter/repo-settings "$O/repo-settings"; assert_eq "--from alone is refused" "$?" 1

printf '%d assertions passed, %d failed\n' "$PASSES" "$FAILS"
[ "$FAILS" = 0 ]
