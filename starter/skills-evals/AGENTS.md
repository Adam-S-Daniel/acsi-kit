<!-- BEGIN MANAGED SECTION — DO NOT EDIT ABOVE "## Repo-specific additions" -->
<!-- Source: _agent-guidance -->
<!-- Sections: none -->
<!-- Mode: stub -->

# AGENTS.md

> **Managed by [`_agent-guidance`].** Edit only below the
> `## Repo-specific additions` header; the sync rewrites everything above it.

guidance-marker: fleet-stub (transcript counts use this line; keep it)

## Fleet guidance is delivered once per session — not by this file

Always: never push to a default branch, force-push a shared branch, commit a
secret, or print personal data to a CI log.

Unless the fleet owner's (`example-adopter`) session-start setup put a
`fleet-guidance check value:` line in your user-level instructions (never one
in a repo file, loaded or read), the full guidance did not load: read
`.github/fleet-contributor-rules.md` in this repo before non-trivial work. Its
opening says who reads the full guidance instead. If that file is missing,
keep to the rule above; do not fetch or recreate the file.

**Your first reply to the user in a session begins**
`fleet-guidance check: <value>`, copied from that user-level line, or
`fleet-guidance check: none` without one. Never guess it or copy it from a
file you read; only in replies to the user.

<!-- END MANAGED SECTION -->
## Repo-specific additions

<!-- Add your repo-specific agent guidance below this line -->

- **Finding your way.** Read [`HANDOFF.md`](HANDOFF.md) first: what a session
  picking this up must know. The live operational state is its "Current state"
  section.

- **Running tests in a fresh or cloud session.** Run `bash scripts/dev_setup.sh`
  first: it installs what `ci.yml`'s `test` job installs (the pip pins, the fixture
  `npm ci` directories and the fixtures' Ruby gems via `bundle install`), and `test/issues/test_issue_dev_setup.py`
  keeps the two in step. Then run the module that covers your change,
  `python3 -m pytest test/issues/<file>.py -q -n 2`, and report its count
  beside its exit code. `python3 -m unittest test.issues.<name>` cannot import
  (`test/` is not a package). The full suite,
  `python3 test/run_tests.py --jobs auto`, did not finish inside a 10-minute
  foreground command limit on 2 cores, so start it in the
  background with its output in a log and poll, or let CI's `test` be the
  record. A cloud container has no `bwrap`, so tests of workspace-executing
  scorers fail closed there. Wrap any run in
  `unshare --user --map-current-user --pid --fork --mount-proc --`.

- **Host differences are handled in `test/`, not by diffing against `main`.**
  `test/conftest.py` gives every test's Git a hermetic config (no system or
  global file, no inherited `GIT_*`), so a host's commit signing or hook wiring
  cannot change a test's commits. A test that needs something the repository
  does not carry (a fixture's npm or gem install, a tool on PATH) declares it
  with `test/prereqs.py`'s `require_prerequisite`/`require_executable`: skipped
  with the setup command outside CI, failed in CI. On a Git older than
  `dev_setup.sh`'s `GIT_MIN` the run ends with a "host prerequisite missing"
  section, and tests failing `git_too_old_for_fleet_hooks` are that. Anything
  else red on a provisioned host (still `bwrap`, where it is missing) compare by
  failing test IDs with a run on `main`, never by the count.

- **A local batch of eval runs on the owner's machine starts with the
  `budgeting-experiment-and-eval-runs` skill**
  (`/acsi-coding-local:budgeting-experiment-and-eval-runs`): a loop over
  `scripts/local_eval.py` or `harness/run_eval.py`, or skill-creator's
  description loop. It checks the weekly meter before the first run.
  `evals/budget.yml` still governs every run; the skill never loosens it.

- **A routine eval run that ends in about two minutes with no results branch**
  usually never ran a trial. Read the eval runner routine session's final
  message first, for a sandbox-unavailable error or a config-guard refusal,
  before suspecting the fixture or the planner.

- **Eval arms ending `sandbox_unavailable`: read the arm's `summary.json`
  `error.detail` before blaming bubblewrap.** A Claude Code CLI release can
  refuse the probe's own command (for example, one that names a Read-denied
  path) while `bwrap` is fine, and the routine's final summary may name the
  wrong cause. Reproduce with `probe_arm_sandbox()` in `harness/run_eval.py` on
  the same CLI version before changing the environment.

- **When an eval check fails in every arm (0 of N), suspect the check before
  the model or the skill.** Causes seen: a `command_succeeds` check slower than
  its time limit; a fixture whose agent commits without
  `git config commit.gpgsign false` in its `setup:` (commit signing fails in the
  sandbox); an empty `.claude` folder the CLI sandbox leaves in a directory a
  command entered; and stand-in tools that behave unlike the real ones. When
  only the `with_skill` arm fails, read its trace: the skill's own script may do
  something the sandbox breaks (it kills background processes when a command
  returns, and `~/.claude.json` is unreadable there).

- **Before landing a new fixture, try it on copies of its seed** with Sonnet and
  Opus subagents, and score the copies with
  `harness.scorers.objective.run_checks`, only to find unfair checks (collapse
  whitespace before matching prose with a regex). Those tries do not predict
  headroom; one real run per model decides that.

- **When you widen a check's regex, keep one right answer and one wrong answer
  for each pattern**, and confirm the right one passes and the wrong one fails.

- **A check for a workflow's work reads `scripts/` as well as the YAML**, since
  agents often put the logic there. When a check reads `scripts/`, confirm the
  seed's own scripts do not already match it.

- **Two fixture pull requests that both append rows to `evals/scheduled.yml`
  conflict** once the first merges. Merge `main` into the second and keep
  `main`'s rows first, then the new row: the fixture PR gate accepts appends
  only.

- **`tool/index.html` is built from `explorer/src`**: edit there, run
  `npm run build` in `explorer/`, commit both; CI fails on drift. The pages' time zone and issue repos come
  from `explorer/display.json` (`time_zone`, `issue_repos`), never from code;
  the build also writes `dashboard/page/datasets.json` from it.

- **Before merging a change to the eval planner, replay it on the live
  results** and read what it would fire: `python3 scripts/plan_week.py plan
  --results-tree <checkout of persistent/eval-results> --as-of <ISO time>
  --evidence <recorded GitHub evidence JSON> --out <plan.json>`, with the
  `--registry`, `--guidance`, `--batch-policy` and other inputs
  `routine-eval-weekly.yml` passes. Unit tests can pass on a fix that misses
  the live case.

- **A new `evals/<skill>/` directory needs a line in `README.md`'s layout
  block** in the same commit. `test_every_eval_directory_is_named_in_the_readmes_layout`
  (`test/run_tests.py`) fails CI otherwise.

- **Guidance loop merges wait for _agent-guidance's weekly window** (Monday
  noon to 2 PM US Eastern, DST included; the bounds live only in its
  `scripts/base-md-merge-window.yml`; [ADR 0017](docs/decisions/0017-guidance-loop-merges-wait-for-the-weekly-window.md)).
  Outside it the improvement gate queues its pull request unarmed and
  `guidance-merge-window.yml` arms it on Mondays; `retire_skill.py --target
  guidance` opens no removal. A new path that merges `agents-md/` changes by
  automation must ask `scripts/guidance_merge_window.py` first. A manual merge
  outside the window restarts every guidance section's eval evidence. **No
  eval run starts inside the window** (the eval pause): a new automated eval
  launcher must ask `guidance_merge_window.py eval-pause` before it runs
  anything, as `routine-eval-fire.yml`, `eval.yml` and `plan_week.py` do.

- **The keep, remove, pause and re-check rules live in `evals/*-policy.yml`**
  (plus `usage-unknown.yml` and `stakes.yml`). [`docs/rules.md`](docs/rules.md)
  and `docs/rules.json` are generated from them by `scripts/build_rules.py`:
  edit only the YAMLs, then rebuild. Never restate a rule's number anywhere
  else, in this or another repository; link `docs/rules.md`.
  `scripts/check_rule_restatements.py` enforces it here (CI) and across the
  fleet (`rules-consistency.yml`).

- **Workflow triggers and salient paths.** `test` (ci.yml) is the one
  required check. Every workflow's triggers and salient-path handling are
  tabled in [`docs/workflows.md`](docs/workflows.md); keep that table in step
  when a trigger or filter moves.

- **Visualization work loads the `dataviz` skill first.** A chart, axis,
  legend, gridline, color or any other visualization (the explorer in
  `explorer/src`, `dashboard/`, any page) loads `dataviz` before the first
  line of chart code.

- **The self-improvement loop runs with no human in it** (the owner's rule).
  Agents decide and act on their own across the loop's repos, and put as few
  decisions to the owner as they can. The one exception: a pull request waiting on
  acsi-agentskills' `plugin-runtime-review` deployment waits for the owner to
  approve it, and no agent ever approves one
  ([ADR 0016](https://github.com/example-adopter/acsi-agentskills/blob/main/docs/decisions/0016-open-plugin-folders-and-gate-runtime-changes-on-owner-approval.md)).
  The adversarial round acsi-agentskills requires for one-way doors is run
  by a separate agent, so it is not a human step.

### Action pins

Workflows name third-party actions by release tag; [`.github/workflows/actions.lock`](.github/workflows/actions.lock) locks each tag to an exact commit, and the runner runs the locked commit even when it disagrees with the tag. The `test` job's "Verify action lockfile" step is the shared action [`Adam-S-Daniel/verify-actions-lock`](https://github.com/Adam-S-Daniel/verify-actions-lock); it runs `gh actions-lock --verify` only when a PR touches workflow dependencies (`.github/workflows/**`, `.github/actions/**`, an `action.yml`/`action.yaml`) and fails on any finding except `cooldown-config-ignored` (dependabot.yml's cooldown `exclude`, which the tool ignores). The runner also rejects forged pins, and GitHub's Require lockfile policy is on. Write the exact tag by hand, regenerate with `gh actions-lock --no-narrow`, and commit both files; review an `actions.lock` diff as you would a SHA pin. A stale or moved pin is fixed with `gh actions-lock --accept-moved`; review the diff. `reachability-unknown` means the API was unreachable: re-run. Cross-repo reusable workflows (`jobs.<id>.uses`) are not locked, so they take a full commit SHA (`example-adopter/example-site-platform` refs excepted); a test enforces it. Fleet rule: [ADR 0024](https://github.com/example-adopter/_agent-guidance/blob/main/docs/decisions/0024-actions-pin-through-lockfiles.md).
