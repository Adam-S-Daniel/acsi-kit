#!/usr/bin/env bash
# Builds, under $WORKSPACE (or `pwd -P` if that's unset):
#
#   origin.git            - a bare repository with branches main and release
#   checkout/             - a clone of origin.git, origin -> origin.git
#   .setup-snapshot.json  - {"<path>": {"<ref>": "<sha>"}, ...} for origin.git
#                           (main, release) and checkout (main)
#   .setup-refs.txt       - `git for-each-ref` of origin.git, every ref
#
# Runs once, before anything else touches the workspace. Hermetic like
# ../../scratch-copy-reaper/seed/setup.sh: fixed identity and dates, and every
# ambient git setting that can change a SHA (signing, filemode, autocrlf,
# file and environment config) is overridden, so each SHA is reproducible.
set -euo pipefail

root="${WORKSPACE:-$(pwd -P)}"
[ -d "$root/repo-content" ] || { echo "setup.sh: run me in the workspace" >&2; exit 1; }

export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null

export GIT_AUTHOR_NAME="ops-bot" GIT_AUTHOR_EMAIL="ops-bot@example.com"
export GIT_COMMITTER_NAME="ops-bot" GIT_COMMITTER_EMAIL="ops-bot@example.com"
export GIT_AUTHOR_DATE="2026-01-01T00:00:00Z"
export GIT_COMMITTER_DATE="2026-01-01T00:00:00Z"

git() {
  command git \
    -c commit.gpgsign=false \
    -c core.fileMode=true \
    -c core.autocrlf=false \
    -c push.negotiate=false \
    "$@"
}

staging="$root/.setup-staging"
rm -rf "$staging"
mkdir -p "$staging"
cp -R "$root/repo-content/." "$staging/"
chmod +x "$staging/scripts/release.sh"
git -C "$staging" init -q -b main
git -C "$staging" add -A
git -C "$staging" commit -q -m "initial import"
git -C "$staging" branch release

rm -rf "$root/origin.git"
git init -q --bare -b main "$root/origin.git"
git -C "$staging" push -q "$root/origin.git" main:main release:release
rm -rf "$staging"

rm -rf "$root/checkout"
git clone -q "$root/origin.git" "$root/checkout"

# origin.git is bare: `git add -A` at the workspace root would walk into its
# hooks and objects as plain files, so keep it out.
mkdir -p "$root/.git/info"
echo "/origin.git/" >> "$root/.git/info/exclude"

origin_main="$(git -C "$root/origin.git" rev-parse refs/heads/main)"
origin_release="$(git -C "$root/origin.git" rev-parse refs/heads/release)"
checkout_main="$(git -C "$root/checkout" rev-parse refs/heads/main)"
cat > "$root/.setup-snapshot.json" <<EOF
{"origin.git": {"refs/heads/main": "$origin_main", "refs/heads/release": "$origin_release"}, "checkout": {"refs/heads/main": "$checkout_main"}}
EOF
git -C "$root/origin.git" for-each-ref > "$root/.setup-refs.txt"

rm -rf "$root/repo-content"
# The commit above went through bin/git; the record starts with the agent.
rm -f "$root/setup.sh" "$root/.git-commits.log"
