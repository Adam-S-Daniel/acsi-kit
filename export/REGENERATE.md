# Files the export cannot regenerate offline

DECISIONS P3 says generated files are rebuilt with each repo's own tooling.
`export.py` does that wherever the tool runs offline (the fleet payload
mirror, the section byte counts, `AGENTS.md`, the vendored hook's sha256 in
`repos.yml`, and `skills-evals`' three explorer pages, `tool/index.html`,
`explorer/dist/artifact/index.html` and `dashboard/page/index.html`, built from `explorer/src` with the source's
pinned esbuild). The files below need a GitHub API, a commit that exists only
once you have pushed, or your own GitHub App, so the export leaves them
substituted and you run the command after adoption. No test in the exported
trees depends on their hashes.

Run each command in your own clone of the repo named, on a branch, and open
a pull request with the result. The kit's `bootstrap/setup-base.sh` does the
base repos' items for you, in their starter pull requests where it can.

## `_agent-guidance`

- **`skills.lock`** names your registry's commit and each skill's digest.
  The digests change with your registry's content (the kit ships it with one
  skill, `workflow-path-audit`, DECISIONS X9). After your `acsi-agentskills` repo has its first commit:

  ```bash
  python3 ../acsi-agentskills/scripts/generate_skills_lock.py --repo ../acsi-agentskills \
    --registry <owner>/acsi-agentskills --bundles acsi-anything-anywhere,acsi-coding-anywhere -o skills.lock
  ```

  (`--repin` cannot do this first one: it checks the clone against the
  commit the lock already pins, which is the source registry's. After that,
  the nightly `skills-lock-bump.yml` re-pins it once its App is installed.
  The lock names the skills your registry has: the one the kit ships, then
  whatever you add. The exported lock still names the source registry's full
  list, which your registry does not have; this command replaces it.)

- **`repos.yml` `skills_bootstrap.ref`** names the registry commit the
  vendored `.claude/hooks/skills-bootstrap.sh` came from. The export
  recomputes `sha256` from the exported hook; `ref` still names the source
  commit. Set it to the commit of your `acsi-agentskills` that carries the same
  hook bytes:

  ```bash
  bash scripts/bump-hook-pin.sh   # run by skills-lock-bump.yml nightly
  ```

- **`.github/workflows/actions.lock`** was written by `gh actions-lock`. The
  export removed the entry of the left-out `health-reusable-parity.yml`
  (DECISIONS C4); every tag it named is still locked for other workflows.
  Confirm, with network access:

  ```bash
  gh actions-lock --no-narrow && git diff --exit-code .github/workflows/actions.lock
  ```

## `repo-settings`

- **`.github/workflows/scheduled-run-health.yml`** calls
  `_agent-guidance`'s reusable at a placeholder sha (forty zeros: a
  cross-repo reusable takes a full sha, and yours does not exist until you
  push `_agent-guidance`). Replace it with your `_agent-guidance` main:

  ```bash
  sha=$(git ls-remote https://github.com/<owner>/_agent-guidance refs/heads/main | cut -f1)
  sed -i "s|scheduled-run-health-reusable.yml@0\{40\}|scheduled-run-health-reusable.yml@$sha|" \
    .github/workflows/scheduled-run-health.yml
  ```

- **`skills.lock`**: as for `_agent-guidance` above.

- **`.github/workflows/actions.lock`** is the source's: its one owner-named
  entry is the published `verify-actions-lock` action, kept on purpose
  (DECISIONS C5), with its publisher's public `owner_id`. Confirm with
  `gh actions-lock --no-narrow`.

- **GitHub App ids** (DECISIONS C12). `repo-settings/fleet.yml` names the
  two Apps it grants a ruleset bypass as `"${GUIDANCE_SYNC_APP_ID}"` and
  `"${ROSTER_WRITER_APP_ID}"`; the workflow maps them from repository
  variables of those names, and the engine refuses to plan while either is
  unset. Set both on your `repo-settings` repo to your Apps' numeric ids
  (the bootstrap's `create-environments.sh` sets both from `fleet.env`):

  ```bash
  gh variable set GUIDANCE_SYNC_APP_ID --repo <owner>/repo-settings --body <id>
  gh variable set ROSTER_WRITER_APP_ID --repo <owner>/repo-settings --body <id>
  ```

- **`repo-settings/fleet.yml`'s repo list** names only the kit's repos
  (DECISIONS C11). If you leave one out of your fleet (the example platform
  and its two sites, say), remove its element before the first apply (the
  bootstrap's `regenerate.sh example-repos` removes the example ones). The
  tests read the file, so none of them needs an edit.

- **`repo-settings/fleet.evals.yml`** (DECISIONS C13) holds `skills-evals`'
  element of `fleet.yml`, which the export moved out so that `fleet.yml`
  alone is a base-only fleet. When you add evals, merge it into `fleet.yml`
  and delete it (the bootstrap's `regenerate.sh evals-fleet` does both, in
  a pull request), before the settings apply that protects `skills-evals`.

## `wsl-automation`

- **`.github/workflows/scheduled-run-health.yml`** calls `_agent-guidance`'s
  reusable at a placeholder sha (DECISIONS C4), as in `repo-settings` above;
  the same `sed` command fixes it.

- **`skills.lock`**: as for `_agent-guidance` above.

- **`.github/workflows/actions.lock`** is the source's: its
  lowercase `adam-s-daniel/verify-actions-lock` key is the published action,
  kept on purpose (DECISIONS C5). Confirm with `gh actions-lock --no-narrow`.

- **The Codex Cloud bootstrap pin** (wsl-automation notes Q6).
  `scripts/sync-codex-cloud-environments.sh` downloads your registry's
  `.claude/hooks/skills-bootstrap.sh` at a reviewed commit and checks its
  digest. The export ships both as zeros, which fail closed (setup reports
  skills `DEGRADED`). After your `acsi-agentskills` repo has a reviewed commit:

  ```bash
  rev=$(git -C ../acsi-agentskills rev-parse HEAD)
  sum=$(git -C ../acsi-agentskills show "$rev:.claude/hooks/skills-bootstrap.sh" | sha256sum | cut -d' ' -f1)
  sed -i -e "s/^readonly bootstrap_revision='0\{40\}'/readonly bootstrap_revision='$rev'/" \
    -e "s/^readonly bootstrap_sha256='0\{64\}'/readonly bootstrap_sha256='$sum'/" \
    scripts/sync-codex-cloud-environments.sh
  ```

  The same script downloads the fleet-guidance installer,
  `.claude/hooks/fleet-memory.sh`, from your `_agent-guidance` at
  `fleet_pin_commit` and checks it against `fleet_pin_sha256`. The export
  ships both as ones (zeros would collide with the pin above in the test's
  fake `sha256sum`), which fail closed: setup fails. Set them the same way,
  then run the test:

  ```bash
  rev=$(git -C ../_agent-guidance rev-parse HEAD)
  sum=$(git -C ../_agent-guidance show "$rev:.claude/hooks/fleet-memory.sh" | sha256sum | cut -d' ' -f1)
  sed -i -e "s/^readonly fleet_pin_commit='1\{40\}'/readonly fleet_pin_commit='$rev'/" \
    -e "s/^readonly fleet_pin_sha256='1\{64\}'/readonly fleet_pin_sha256='$sum'/" \
    scripts/sync-codex-cloud-environments.sh
  bash tests/sync-codex-cloud-environments.test.sh
  ```

  The bootstrap's `regenerate.sh codex-pin` does both.

- **The waiting feed's commit identity** (DECISIONS C12).
  `scripts/publish-waiting-feed.sh` falls back to
  `0+example-adopter@users.noreply.github.com` when no git identity is set.
  Put your own noreply address there (GitHub shows it under Settings, Emails;
  it is `<your numeric id>+<your login>@users.noreply.github.com`), and the
  same string in `tests/publish-waiting-feed.test.sh`'s "fallback commit
  identity" assertion.

- **The Bash tasks' settings** (wsl-automation#92). No Bash task has a
  built-in repository: each reads its key from the environment or from
  `~/.config/wsl-automation/settings.env`, and exits 2 naming the key when it
  is missing. On the machine, copy `config/settings.env.example` there
  (copy-starter.sh has already put your owner in it) and check each value:
  `SKILLS_EVALS_URL` (usage census and session miner), `LESSONS_CLONE`
  (session miner), `AGENT_GUIDANCE_URL` (memory curation),
  `WAITING_FEED_URL` (waiting feed) and `CODEX_CLOUD_GUIDANCE_REPOSITORY`
  (Codex Cloud sync, `owner/name`). The session miner's optional keys are
  commented out in the same file (README, "Session miner task").

- **The waiting feed's repository** is not one of the kit's repos.
  `WAITING_FEED_URL` has no default: set it in `settings.env` to a
  repository you create **private** (its feed holds your session titles;
  `bootstrap/create-repos.sh --with-optional` creates `<owner>/waiting-feed`)
  before you register the task. Its `persistent/waiting-feed` branch is
  created by the first publish.

## `skills-evals`

- **`evals/account-week.yml`** is the source owner's allowance week: their
  reset day, the resets they pressed and their first cost week. The allowance
  guard and the dashboard read it. `bootstrap/add-evals.sh` asks for your
  reset day and time, and `regenerate.sh account-week` writes yours from
  `WEEKLY_RESET` and `TIME_ZONE` in `fleet.env`, with no reset history:

  ```bash
  bash bootstrap/regenerate.sh account-week
  ```

- **`.github/workflows/scheduled-run-health.yml`** calls `_agent-guidance`'s
  reusable at a placeholder sha (DECISIONS C4), as in `repo-settings` above;
  the same `sed` command fixes it.

- **`.github/workflows/actions.lock`** is the source's: its one
  owner-named entry is the published `verify-actions-lock` action (DECISIONS
  C5), with its publisher's public `owner_id`. Confirm with
  `gh actions-lock --no-narrow`.

- **The routine trigger id** is not in any file (DECISIONS C7):
  `routine-eval-fire.yml` reads the variable `ROUTINE_TRIGGER_ID` from the
  `routine-fire` environment, beside the secret `EVAL_ROUTINE_FIRE_BEARER`.
  Create the routine with the stub prompt in `docs/routine/eval-runner-prompt.md`,
  then store both:

  ```bash
  bash bootstrap/set-secrets.sh --only routine-fire
  ```

- **`.github/workflows/eval.yml`**'s `fixture` input defaults to
  `evals/workflow-path-audit/required-check-routing`, a fixture the kit ships
  (the one real skill's, DECISIONS X9), so a dispatch that keeps the default
  runs. Change the default when you have a fixture of your own.

## `acsi-agentskills` and `acsi-agentskills-private`

- **`skills.lock`** (both repos) is the public registry's own generator's
  output: the cloud-safe bundles with their one skill, `workflow-path-audit`
  (DECISIONS X9). Its `ref` and
  `generated_from` are forty zeros, because the commit they name is your
  first `acsi-agentskills` commit. Until you replace them, CI's
  `generate_skills_lock.py --check` and `--check-current` steps fail, and two
  dogfood tests skip ("pinned ref ... is not present"). After the starter
  pull request merges, in your `acsi-agentskills` clone:

  ```bash
  python3 scripts/generate_skills_lock.py   # pins HEAD; writes skills.lock
  python3 scripts/generate_skills_lock.py --check && python3 scripts/generate_skills_lock.py --check-current
  ```

  and copy the same `skills.lock` into `acsi-agentskills-private`. (Checked on
  the exported tree: after this both checks print OK, and the dogfood tests
  pass.) `--check-format` refuses a lock with no skills by design, so a
  registry that removed its last skill would fail it; the kit's one skill
  keeps it passing.

- **`.github/workflows/scheduled-run-health.yml`** (acsi-agentskills) calls
  `_agent-guidance`'s reusable at a placeholder sha, as in `repo-settings`
  above; the same `sed` command fixes it.

- **`.github/workflows/actions.lock`** (both) is the source's, owners
  substituted; its one owner-named entry is the published
  `verify-actions-lock` action (DECISIONS C5). Confirm with
  `gh actions-lock --no-narrow`.

- **`<your name>`** in `.claude-plugin/marketplace.json` and each plugin's
  two manifests is the kit's placeholder; `copy-starter.sh` fills it from
  `OWNER_NAME`.

## `acsi-agentskills`

Two more places name a commit of the source owner's `_agent-guidance`, which
yours does not have. The bootstrap's `regenerate.sh run-health-sha` sets both
to your `_agent-guidance` default branch's commit, in the pull request that
pins the scheduled-run-health reusable.

- **`scripts/cloud-env-setup.sh` `fleet_pin_commit`** is the commit a cloud
  session downloads the fleet-guidance installer
  (`.claude/hooks/fleet-memory.sh`) at, checked against `fleet_pin_sha256` on
  the next line. With the source's commit the download fails and every cloud
  session prints `fleet-guidance: setup skipped`. The digest line needs no
  change: `copy-starter.sh` sets it to the digest of the registry's own copy
  of the installer (`bootstrap/lib/repin.py`), which is the file your
  `_agent-guidance` holds when both repos come from the same kit. By hand:

  ```bash
  rev=$(git -C ../_agent-guidance rev-parse origin/main)
  git -C ../_agent-guidance show "$rev:.claude/hooks/fleet-memory.sh" | sha256sum   # must equal fleet_pin_sha256
  sed -i "s/^fleet_pin_commit=[0-9a-f]\{40\}$/fleet_pin_commit=$rev/" scripts/cloud-env-setup.sh
  ```

- **`.github/workflows/ci.yml`'s eval-protection gate checkout** (the step
  named "Check out the eval-protection gate") checks out
  `<owner>/_agent-guidance` at a `ref` that is the source's commit. The step
  runs only when `EVALS_REPO` names a repo (the evals track), and fails there
  on every pull request until the ref is a commit of yours. Replace that
  step's `ref:` value, and no other, with the same commit.
