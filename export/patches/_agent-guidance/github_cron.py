"""The starter's crons are GitHub's own, not a private scheduler's.

export/schedules.py writes every scheduler entry back into its workflow as
`on: schedule` and removes the scheduler files. This patch makes the rest of
the tree agree with that:

- `workflow-rules` loses its rule against adding a cron: an adopter's fleet
  has nowhere else to put one;
- `scripts/sync.sh` delivers `dependabot-auto-merge.yml` alone, because the
  template now carries its own weekly cron;
- comments and tests that say the scheduler dispatches a workflow say what
  holds in the starter. `scripts/check-cron-coverage.js` still reads a
  scheduler file for an adopter who runs a scheduler of their own.

Runs on the substituted tree, before schedules.py, so the `on:` blocks here
have no `schedule:` yet.
"""

from __future__ import annotations

from pathlib import Path

SCHED = ".github/scheduler.d/dependabot-auto-merge.yml"

RULES = [
    ("check: six rules every\n * GitHub", "check: five rules every\n * GitHub"),
    (""" *   schedule      it adds a cron to `on: schedule` (one the base version of
 *                 the file does not have). The fleet's crons run on the AWS
 *                 workflow scheduler (private-infra-repo docs/scheduler.md), listed in
 *                 .github/scheduler.yml or .github/scheduler.d/, and the
 *                 workflow keeps only `workflow_dispatch`; a cron left in the
 *                 file also fires a second, late run. A repo on
 *                 KEEPS_GITHUB_CRON (private-infra-repo's EXCLUDED_REPOS) is exempt.
""", ""),
    ("""// Repos whose crons stay in `on: schedule`: private-infra-repo's EXCLUDED_REPOS
// (scheduler/discovery.py) and repos.yml's `exclude:`. acsi-kit is cloned by
// adopters, and a clone has no scheduler to dispatch its runs.
const KEEPS_GITHUB_CRON = ["acsi-kit"];
""", ""),
    ("""// The repository's name: GITHUB_REPOSITORY in CI, else the origin remote.
function repoName() {
  let r = String(process.env.GITHUB_REPOSITORY || "");
  if (!r) {
    try {
      r = git("remote", "get-url", "origin").trim();
    } catch (e) {
      r = "";
    }
  }
  return r.replace(/\\.git$/, "").split(/[/:]/).pop().toLowerCase();
}

// The crons of a workflow's `on: schedule`, as trimmed strings.
function cronsOf(doc) {
  const on = doc && typeof doc === "object" && !Array.isArray(doc) ? triggers(doc) : {};
  return list(on.schedule).map((s) => (s && typeof s.cron === "string" ? s.cron.trim() : "")).filter(Boolean);
}

""", ""),
    ("function checkWorkflow(file, doc, lock, required, baseCrons, keepsCron) {",
     "function checkWorkflow(file, doc, lock, required) {"),
    ("""  // schedule
  if (!keepsCron) {
    const added = cronsOf(doc).filter((c) => !baseCrons.has(c));
    if (added.length) {
      refuse("schedule", `it adds ${added.map((c) => `cron "${c}"`).join(", ")} to on: schedule. The fleet's crons run on the AWS workflow scheduler (private-infra-repo docs/scheduler.md): list the schedule under this workflow's file name in .github/scheduler.yml (or a file in .github/scheduler.d/), in exactly this form: ${path.basename(file)}: {schedules: [${added.map((c) => `{cron: "${c}"}`).join(", ")}]}. Keep a workflow_dispatch trigger and leave on: schedule out, or GitHub also starts a second, late run.`);
    }
  }
""", ""),
    ("  const keepsCron = KEEPS_GITHUB_CRON.includes(repoName());\n", ""),
    ("""    let baseCrons = new Set();
    const before = base ? blob(base, file) : null;
    if (before !== null) {
      try {
        baseCrons = new Set(cronsOf(YAML.parse(before)));
      } catch (e) {
        baseCrons = new Set();
      }
    }
    checkWorkflow(file, doc, lock, required, baseCrons, keepsCron);
""", "    checkWorkflow(file, doc, lock, required);\n"),
]

SWEEP = [
    (f"""#   - once a week the fleet's workflow scheduler starts it whatever is open
#     ({SCHED}), so a PR still lands if
#     that daily look is broken.
""", """#   - once a week it starts on its own cron, whatever is open, so a PR
#     still lands if that daily look is broken.
"""),
    ("  # The weekly run (the fleet's workflow scheduler) and a run by hand.\n  workflow_dispatch:\n",
     "  # A run by hand.\n  workflow_dispatch:\n"),
]

EDITS = {
    ".githooks/workflow-rules.js": RULES,
    "templates/agent-checks/workflow-rules.js": RULES,
    ".github/workflows/dependabot-auto-merge.yml": SWEEP,
    "templates/dependabot-auto-merge/dependabot-auto-merge.yml": SWEEP,

    ".github/scheduler.yml": [
        ("  # on Tuesdays (templates/dependabot-auto-merge/scheduler.d/).\n",
         "  # on Tuesdays (templates/dependabot-auto-merge/).\n"),
    ],
    ".github/workflows/article-watch.yml": [
        ("""# * workflow_dispatch only (the workflow scheduler starts it): no pull_request
#   or push, so no path filter and not a required check.
#   scheduled-run-health.yml reports failed scheduled runs.
""", """# * schedule and workflow_dispatch only: no pull_request or push, so no path
#   filter and not a required check. scheduled-run-health.yml reports failed
#   scheduled runs.
"""),
    ],
    ".github/workflows/scheduled-run-health.yml": [
        ("last 48h of scheduled (cron or workflow scheduler)\n", "last 48h of scheduled\n"),
    ],
    ".github/workflows/actions-minutes.yml": [
        ("""
# Its daily schedule is in .github/scheduler.yml, for the fleet's workflow
# scheduler (private-infra-repo docs/scheduler.md), so it carries no on: schedule.
on:
""", "\non:\n"),
    ],
    ".github/workflows/dependabot-sweep-fire.yml": [
        ("""# Its daily schedule is in .github/scheduler.yml, for the fleet's workflow
# scheduler. A failed run is reported by this repo's scheduled-run-health.
""", "# A failed run is reported by this repo's scheduled-run-health.\n"),
    ],
    ".github/workflows/fleet-worker-fire.yml": [
        ("""# * workflow_dispatch only (the workflow scheduler starts it). No pull_request
#   or push, so no path filter and not a required check.
#   scheduled-run-health.yml reports failed scheduled runs.
""", """# * schedule and workflow_dispatch only. No pull_request or push, so no path
#   filter and not a required check. scheduled-run-health.yml reports failed
#   scheduled runs.
"""),
        ("""#   fires only when its cron line is on that cadence. Each cron line in
#   .github/scheduler.yml names the longest cadence its slots belong to, and
#   the line (the scheduler's schedule_line input) is the test. For the
""", """#   fires only when its cron line is on that cadence. Each cron line below
#   names the longest cadence its slots belong to, and the line
#   (github.event.schedule) is the test. For the
"""),
        ("""          Set by the workflow scheduler (.github/scheduler.yml): the cron line
          this run stands for. Leave empty for a person's own fire.
""", """          Leave empty. A scheduled run reads its cron line from the event, and
          a run by hand fires whatever the cadence is.
"""),
        ("""          # The fleet's workflow scheduler starts the
          # scheduled fires by dispatch, naming the cron line as an input; a
          # leftover GitHub schedule event names it in the payload.
""", "          # A schedule event names its cron line in the payload.\n"),
    ],
    "README.md": [
        ("""This repo's crons live in `.github/scheduler.yml`, not in `on.schedule:`; the
fleet's workflow scheduler dispatches each workflow at its slot. A scheduled
workflow fails""", """A `schedule:`-triggered workflow fails"""),
    ],
    ".github/workflows/sync.yml": [
        ("""      # Written when missing and overwritten when drifted (scripts/sync.sh),
      # together with its .github/scheduler.d/ schedule.
""", "      # Written when missing and overwritten when drifted (scripts/sync.sh).\n"),
    ],
    "docs/routines/handoff-measurements.md": [
        ("""  `add-received-from-addresses` run dispatched by
  `asd-fleet-workflow-scheduler[bot]` after 2026-12-15T16:33Z, record its
""", """  scheduled `add-received-from-addresses` run after 2026-12-15T16:33Z, record its
"""),
    ],
    "docs/decisions/0057-the-dependabot-sweep-runs-where-a-pull-request-is-open.md": [
        ("""- **Each repo keeps one run a week.** The template's
  `scheduler.d/dependabot-auto-merge.yml` asks the workflow scheduler for
  Tuesday 06:47 UTC, whatever is open, so a Dependabot pull request still
""", """- **Each repo keeps one run a week.** The template's own cron starts it on
  Tuesday at 06:47 UTC, whatever is open, so a Dependabot pull request still
"""),
    ],
    "scripts/check-cron-coverage.js": [
        (""" *      under `.github/scheduler.d/`), which the
 *      fleet's workflow scheduler dispatches (private-infra-repo docs/scheduler.md;
 *      such a workflow carries no `on.schedule:`, so GitHub never starts a
 *      second, late run) — a caller that can never fire watches nothing;
""", """ *      under `.github/scheduler.d/`), for a workflow scheduler of your own
 *      that dispatches it — a caller that can never fire watches nothing;
"""),
        ("""// `.github/scheduler.d/` schedule: the fleet's workflow scheduler dispatches
// each on time, through its workflow_dispatch trigger. A top-level
""", """// `.github/scheduler.d/` schedule. The starters have neither; a fleet that
// runs a workflow scheduler of its own may, and that scheduler dispatches
// each workflow through its workflow_dispatch trigger. A top-level
"""),
    ],
    "scripts/dependabot-sweep-fire.js": [
        (""" * The weekly run the fleet's workflow scheduler starts in every repo
 * (.github/scheduler.d/dependabot-auto-merge.yml there) covers a day this
 * script does not run at all.
""", """ * The weekly cron of every repo's own sweep covers a day this script does
 * not run at all.
"""),
    ],
    "scripts/sync.sh": [
        ("""# The workflow's schedule, for the fleet's workflow scheduler (private-infra-repo
# docs/scheduler.md): the workflow carries no on.schedule of its own, so the
# two files are one managed unit, written and compared together.
AUTOMERGE_SCHED_REL_PATH=".github/scheduler.d/dependabot-auto-merge.yml"
""", ""),
        ("""    if [[ -s "$AUTOMERGE_TEMPLATE_DIR/dependabot-auto-merge.yml" \\
            && -s "$AUTOMERGE_TEMPLATE_DIR/scheduler.d/dependabot-auto-merge.yml" ]]; then
""", """    if [[ -s "$AUTOMERGE_TEMPLATE_DIR/dependabot-auto-merge.yml" ]]; then
"""),
        ("""                || ( -e "$AUTOMERGE_WF_REL_PATH" && ! -f "$AUTOMERGE_WF_REL_PATH" ) \\
                || -L .github/scheduler.d || ( -e .github/scheduler.d && ! -d .github/scheduler.d ) \\
                || -L "$AUTOMERGE_SCHED_REL_PATH" \\
                || ( -e "$AUTOMERGE_SCHED_REL_PATH" && ! -f "$AUTOMERGE_SCHED_REL_PATH" ) ]]; then
""", """                || ( -e "$AUTOMERGE_WF_REL_PATH" && ! -f "$AUTOMERGE_WF_REL_PATH" ) ]]; then
"""),
        ("$AUTOMERGE_WF_REL_PATH or $AUTOMERGE_SCHED_REL_PATH (or a folder above them) is a symlink",
         "$AUTOMERGE_WF_REL_PATH (or .github, .github/workflows) is a symlink"),
        ("""            if cmp -s "$AUTOMERGE_TEMPLATE_DIR/dependabot-auto-merge.yml" "$AUTOMERGE_WF_REL_PATH" \\
                && cmp -s "$AUTOMERGE_TEMPLATE_DIR/scheduler.d/dependabot-auto-merge.yml" "$AUTOMERGE_SCHED_REL_PATH"; then
""", """            if cmp -s "$AUTOMERGE_TEMPLATE_DIR/dependabot-auto-merge.yml" "$AUTOMERGE_WF_REL_PATH"; then
"""),
        ("Would write $AUTOMERGE_WF_REL_PATH and $AUTOMERGE_SCHED_REL_PATH (Dependabot",
         "Would write $AUTOMERGE_WF_REL_PATH (Dependabot"),
        ("""                mkdir -p "$(dirname "$AUTOMERGE_SCHED_REL_PATH")"
                cp "$AUTOMERGE_TEMPLATE_DIR/scheduler.d/dependabot-auto-merge.yml" "$AUTOMERGE_SCHED_REL_PATH"
""", ""),
        ("""add_paths+=("$AUTOMERGE_WF_REL_PATH" "$AUTOMERGE_SCHED_REL_PATH")""",
         """add_paths+=("$AUTOMERGE_WF_REL_PATH")"""),
        ("""on a day _agent-guidance finds a Dependabot PR open here, and once a week
whatever is open: .github/scheduler.d/dependabot-auto-merge.yml holds that
weekly schedule for the fleet's workflow scheduler (_agent-guidance ADR 0057).
Both files are managed by _agent-guidance's
templates/dependabot-auto-merge/ and are overwritten on the next sync if they
drift, so change the template, not this copy."
""", """on a day _agent-guidance finds a Dependabot PR open here, and once a week
whatever is open (_agent-guidance ADR 0057). The file is managed by
_agent-guidance's templates/dependabot-auto-merge/
and is overwritten on the next sync if it drifts, so change the template,
not this copy."
"""),
        ("""    # The auto-merge workflow's schedule file rides with it: landing one
    # without the other would leave the sweep unscheduled, or scheduled twice.
    mapfile -t wf_paths < <(git diff --cached --name-only -- .github/workflows/ "$AUTOMERGE_SCHED_REL_PATH")
""", """    mapfile -t wf_paths < <(git diff --cached --name-only -- .github/workflows/)
"""),
    ],

    "test/groups/agent_checks_tools.sh": [
        ("""    wr_case "a workflow that adds a GitHub cron" refuse:schedule "$(wr_wf cron)"
    # The scheduler's manual is in a private repo, so the refusal must carry the
    # whole entry: an agent that had to guess its shape left out `schedules:`.
    local entry; entry=$(sed -n 's/.*in exactly this form: \\(.*\\)\\. Keep a workflow_dispatch.*/\\1/p' <<< "$wr_got")
    if node -e '
        const d = require(process.argv[1]).parse(process.argv[2]);
        const c = d["w.yml"].schedules[0].cron;
        process.exit(typeof c === "string" && c.split(" ").length === 5 ? 0 : 1);
    ' "$REPO_ROOT/node_modules/yaml" "$entry" 2>/dev/null; then
        pass "workflow-rules: the cron refusal shows a scheduler.yml entry that parses"
    else
        fail "workflow-rules: the cron refusal shows a scheduler.yml entry that parses — got: $entry"
    fi
    if""", """    if"""),
        ("""    # The schedule rule refuses only a cron the change adds, and never in a
    # repo that keeps GitHub's cron (KEEPS_GITHUB_CRON).
    git -C "$repo" checkout -q -B case "$WR_BASE"
    wr_wf cron > "$repo/.github/workflows/w.yml"
    ra_commit "$repo" "a cron already on the base"
    local wr_cron_base; wr_cron_base=$(git -C "$repo" rev-parse HEAD)
    printf '# an edit that keeps the cron\\n' >> "$repo/.github/workflows/w.yml"
    ra_commit "$repo" "keep the cron"
    head=$(git -C "$repo" rev-parse HEAD)
    wr_run "$repo" "$wr_cron_base" "$head"
    if [[ $wr_rc -eq 0 && "$wr_got" != *"(workflow-rules: schedule)"* ]]; then
        pass "workflow-rules: an edit that keeps an existing cron passes"
    else
        fail "workflow-rules: an edit that keeps an existing cron passes — exit $wr_rc: $(head -2 <<< "$wr_got")"
    fi
    git -C "$repo" checkout -q -B case "$WR_BASE"
    wr_wf cron > "$repo/.github/workflows/w.yml"
    ra_commit "$repo" "a cron in the adoption kit"
    head=$(git -C "$repo" rev-parse HEAD)
    wr_run "$repo" "$WR_BASE" "$head" "" GITHUB_REPOSITORY=example-org/acsi-kit
    if [[ $wr_rc -eq 0 && "$wr_got" != *"(workflow-rules: schedule)"* ]]; then
        pass "workflow-rules: a repo that keeps GitHub's cron may add one"
    else
        fail "workflow-rules: a repo that keeps GitHub's cron may add one — exit $wr_rc: $(head -2 <<< "$wr_got")"
    fi
""", """    # A fleet's crons are GitHub's own, so a pull request may add one.
    git -C "$repo" checkout -q -B case "$WR_BASE"
    wr_wf cron > "$repo/.github/workflows/w.yml"
    ra_commit "$repo" "add a cron"
    head=$(git -C "$repo" rev-parse HEAD)
    wr_run "$repo" "$WR_BASE" "$head"
    if [[ $wr_rc -eq 0 && "$wr_got" != *"(workflow-rules: "* ]]; then
        pass "workflow-rules: a workflow may add a cron"
    else
        fail "workflow-rules: a workflow may add a cron — exit $wr_rc: $(head -2 <<< "$wr_got")"
    fi
"""),
        ("""        pass "workflow-rules: every workflow in this repo keeps the six rules"
    else
        fail "workflow-rules: every workflow in this repo keeps the six rules —""",
         """        pass "workflow-rules: every workflow in this repo keeps the five rules"
    else
        fail "workflow-rules: every workflow in this repo keeps the five rules —"""),
    ],
    "test/groups/automerge.sh": [
        (f"Would write $wf and {SCHED} (Dependabot auto-merge sweep, missing)\"",
         "Would write $wf (Dependabot auto-merge sweep, missing)\""),
        (f"Would write $wf and {SCHED} (Dependabot auto-merge sweep, drifted)\"",
         "Would write $wf (Dependabot auto-merge sweep, drifted)\""),
        (f"Would write $wf and {SCHED} (Dependabot auto-merge sweep, missing) (pull",
         "Would write $wf (Dependabot auto-merge sweep, missing) (pull"),
        (f"""    if cmp -s <(am_show am-none {SCHED}) "$tmpl/scheduler.d/dependabot-auto-merge.yml" \\
       && cmp -s <(am_show am-drift {SCHED}) "$tmpl/scheduler.d/dependabot-auto-merge.yml"; then
        pass "auto-merge (sync): the workflow's schedule file for the workflow scheduler comes with it, byte for byte"
    else
        fail "auto-merge (sync): the workflow's schedule file for the workflow scheduler comes with it, byte for byte"
    fi
""", ""),
        (f"""    if [[ "$got" == "{SCHED} $wf " ]]; then
        pass "auto-merge (sync): the commit carries exactly the workflow and its schedule file"
    else
        fail "auto-merge (sync): the commit carries exactly the workflow and its schedule file — files: $got"
""", """    if [[ "$got" == "$wf " ]]; then
        pass "auto-merge (sync): the commit carries exactly the workflow"
    else
        fail "auto-merge (sync): the commit carries exactly the workflow — files: $got"
"""),
        (f'"$got" == "{SCHED} $lk_lock_rel $wf "', '"$got" == "$lk_lock_rel $wf "'),
        (f"agents-md-sync/workflows: {SCHED}, .github", "agents-md-sync/workflows: .github"),
    ],
    "test/groups/drift.sh": [
        ("""    # The real caller carries no on.schedule: the fleet's workflow scheduler
    # dispatches it from .github/scheduler.yml. Most cases below test a
    # GitHub-cron caller, so they use a copy with the cron put back right
    # under `on:` (where case 5's sed expects it); the 8s cases test the
    # scheduler.yml path with the real file.
    local caller="$TEST_DIR/cron-caller.yml"
    mkdir -p "$TEST_DIR"
    if grep -q '^  schedule:$' "$real_caller"; then
        cp "$real_caller" "$caller"
    else
        awk '{print} /^on:$/ {print "  schedule:"; print "    - cron: '"'"'47 8 * * *'"'"'"}' \\
            "$real_caller" > "$caller"
    fi
""", """    # Most cases below use the real caller, which GitHub's cron starts; the 8s
    # cases use a copy with no schedule of its own.
    local caller="$TEST_DIR/cron-caller.yml" unscheduled_caller="$TEST_DIR/cron-caller-unscheduled.yml"
    mkdir -p "$TEST_DIR"
    cp "$real_caller" "$caller"
    awk '/^  schedule:$/ {skip = 1; next} skip && /^    / {next} {skip = 0; print}' \\
        "$real_caller" > "$unscheduled_caller"
"""),
        ("""    # ── 8s. Schedules the fleet's workflow scheduler dispatches ───────────
    #
""", """    # ── 8s. Schedules a workflow scheduler of your own dispatches ─────────
    #
"""),
        ("""        cp "$real_caller" "$root/$1/.github/workflows/scheduled-run-health.yml"
    }

    cron_sched_repo schedok
""", """        cp "$unscheduled_caller" "$root/$1/.github/workflows/scheduled-run-health.yml"
    }

    cron_sched_repo schedok
"""),
    ],
    "test/groups/self_hosted.sh": [
        ("""    # The cron is in .github/scheduler.yml, which the fleet's workflow
    # scheduler dispatches from; a cron left in the workflow would only start
    # a second, late run of each slot.
    if yaml_field "$wf" "on.schedule" >/dev/null 2>&1; then
        fail "bump workflow: on.schedule is set again — its cron belongs in .github/scheduler.yml"
    else
        pass "bump workflow: no on.schedule; the workflow scheduler dispatches it"
    fi
    local got_cron
    if got_cron=$(node -e '
const YAML = require(process.argv[1] + "/node_modules/yaml");
const doc = YAML.parse(require("node:fs").readFileSync(process.argv[1] + "/.github/scheduler.yml", "utf8"));
process.stdout.write(String(doc["skills-lock-bump.yml"].schedules[0].cron));
' "$REPO_ROOT" 2>/dev/null) \\
       && [[ "$got_cron" == "41 1,7,13,19 * * *" ]]; then
        pass "bump workflow: .github/scheduler.yml schedules it at 41 1,7,13,19 * * *"
    else
        fail "bump workflow: .github/scheduler.yml should schedule it at '41 1,7,13,19 * * *', got '${got_cron:-nothing}'"
    fi
    for field in "on.repository_dispatch.types.0:skills-lock-bump" \\
""", """    for field in "on.schedule.0.cron:41 1,7,13,19 * * *" \\
                 "on.repository_dispatch.types.0:skills-lock-bump" \\
"""),
        ("""    local tmpl_sched="$REPO_ROOT/templates/dependabot-auto-merge/scheduler.d/dependabot-auto-merge.yml"
    local sched="$REPO_ROOT/.github/scheduler.d/dependabot-auto-merge.yml"
    if cmp -s "$tmpl_sched" "$sched"; then
        pass "auto-merge: the repo's schedule file is byte-identical to the template's"
    else
        fail "auto-merge: $sched differs from $tmpl_sched — edit the template and copy it over the repo copy"
    fi
""", ""),
        ("""const keys = Object.keys(doc || {});
const s = (doc["dependabot-auto-merge.yml"] || {}).schedules || [];
process.exit(keys.length === 1 && s.length === 1 && s[0].cron === "47 6 * * 2" ? 0 : 1);
' "$REPO_ROOT" "$tmpl_sched"; then
        pass "auto-merge: the template schedules only dependabot-auto-merge.yml, weekly on Tuesday at 06:47"
    else
        fail "auto-merge: $tmpl_sched should schedule only dependabot-auto-merge.yml, once, at 47 6 * * 2 (""",
         """const s = ((doc || {}).on || {}).schedule || [];
process.exit(s.length === 1 && s[0].cron === "47 6 * * 2" ? 0 : 1);
' "$REPO_ROOT" "$tmpl_wf"; then
        pass "auto-merge: the template runs weekly, on Tuesday at 06:47"
    else
        fail "auto-merge: $tmpl_wf should have one cron, 47 6 * * 2 ("""),
        ("""    # ── Structural: one job, no `uses:`, only the two dispatch triggers ───
""", """    # ── Structural: one job, no `uses:`, only the three triggers ──────────
"""),
        ("""        # No `schedule`: the fleet's workflow scheduler dispatches it from
        # .github/scheduler.d/dependabot-auto-merge.yml, so GitHub's cron
        # would only start a second, late run of each slot.
        # repository_dispatch""", "        # repository_dispatch"),
        ("""== "trigger repository_dispatch,trigger workflow_dispatch," ]]; then
            pass "auto-merge: the only triggers are workflow_dispatch and repository_dispatch"
        else
            fail "auto-merge: the only triggers should be workflow_dispatch and repository_dispatch —""",
         """== "trigger repository_dispatch,trigger schedule,trigger workflow_dispatch," ]]; then
            pass "auto-merge: the only triggers are schedule, workflow_dispatch and repository_dispatch"
        else
            fail "auto-merge: the only triggers should be schedule, workflow_dispatch and repository_dispatch —"""),
    ],
    "test/run-tests.sh": [
        ("""                mkdir -p "$work/$name/.github/scheduler.d"
                cp "$REPO_ROOT/templates/dependabot-auto-merge/scheduler.d/dependabot-auto-merge.yml" "$work/$name/.github/scheduler.d/"
                lk_lock missing""", "                lk_lock missing"),
        ("""                mkdir -p "$work/$name/.github/scheduler.d"
                cp "$REPO_ROOT/templates/dependabot-auto-merge/scheduler.d/dependabot-auto-merge.yml" "$work/$name/.github/scheduler.d/"
                lk_lock consistent""", "                lk_lock consistent"),
        ("""    [[ "$2" == .github/workflows/* || "$2" == .github/scheduler.d/* ]] \\
""", """    [[ "$2" == .github/workflows/* ]] \\
"""),
        ("decision 7): six rules on the workflow files a", "decision 7): five rules on the workflow files a"),
    ],
    "test/test-actions-minutes.js": [
        ("""  // The fleet's workflow scheduler runs it: no on: schedule in the file, and
  // a schedule under its name in .github/scheduler.yml.
  assert.equal(wf.on.schedule, undefined);
  assert.ok("workflow_dispatch" in wf.on);
  const sched = YAML.parse(fs.readFileSync(path.join(ROOT, ".github", "scheduler.yml"), "utf8"));
  assert.ok(sched["actions-minutes.yml"].schedules[0].cron.split(" ")[0] !== "0");
""", """  assert.ok("workflow_dispatch" in wf.on);
  assert.ok(wf.on.schedule[0].cron.split(" ")[0] !== "0");
"""),
    ],
    "test/test-dependabot-config-health.js": [
        ("""test("workflow shape: the only trigger is workflow_dispatch, scheduled from .github/scheduler.yml", () => {
  // The fleet's workflow scheduler dispatches it on time; a cron left in the
  // workflow would only start a second, late run of each slot.
""", """test("workflow shape: the only triggers are its one cron and workflow_dispatch", () => {
"""),
        ("""  assert.deepEqual(Object.keys(on).sort(), ["workflow_dispatch"]);
  const sched = YAML.parse(fs.readFileSync(path.join(__dirname, "..", ".github", "scheduler.yml"), "utf8"));
  assert.equal(sched["dependabot-config-health.yml"].schedules.length, 1);
""", """  assert.deepEqual(Object.keys(on).sort(), ["schedule", "workflow_dispatch"]);
  assert.equal(on.schedule.length, 1);
"""),
    ],
    "test/test-dependabot-sweep-fire.js": [
        ("""const TEMPLATE_SCHED = path.join(ROOT, "templates", "dependabot-auto-merge", "scheduler.d", "dependabot-auto-merge.yml");
""", ""),
        ("""const SCHEDULER = path.join(ROOT, ".github", "scheduler.yml");
""", ""),
        ("""  const fireSched = YAML.parse(read(SCHEDULER))["dependabot-sweep-fire.yml"].schedules;
""", """  const fireSched = triggers(YAML.parse(read(FIRE_WORKFLOW))).schedule;
"""),
        ("""  const own = YAML.parse(read(TEMPLATE_SCHED))["dependabot-auto-merge.yml"].schedules;
""", """  const own = triggers(YAML.parse(read(TEMPLATE))).schedule;
"""),
        ("""  // The fleet's workflow scheduler ticks at minutes ending in 2 and 7.
  for (const m of [fMin, oMin]) assert.match(m, /^[0-5]?[27]$/);
""", ""),
        ("""test("workflow shape: dispatch only, scheduled from .github/scheduler.yml", () => {
  const on = triggers(fireDoc());
  assert.deepEqual(Object.keys(on), ["workflow_dispatch"]);
""", """test("workflow shape: its cron and a run by hand are the only triggers", () => {
  const on = triggers(fireDoc());
  assert.deepEqual(Object.keys(on), ["schedule", "workflow_dispatch"]);
"""),
        ("""test("template: the sweep's triggers are workflow_dispatch and this one repository_dispatch type", () => {
""", """test("template: the sweep's triggers are its cron, workflow_dispatch and this one repository_dispatch type", () => {
"""),
        ("""    assert.deepEqual(Object.keys(on).sort(), ["repository_dispatch", "workflow_dispatch"], file);
""", """    assert.deepEqual(Object.keys(on).sort(), ["repository_dispatch", "schedule", "workflow_dispatch"], file);
"""),
    ],
    "test/test-fleet-worker-fire.js": [
        ("""// The fleet's workflow scheduler dispatches it as this bot, from
// .github/scheduler.yml, naming the cron line as the schedule_line input.
const SCHEDULER_BOT = 'asd-fleet-workflow-scheduler[bot]';
""", ""),
        ("""  assert.deepEqual(Object.keys(d.on), ['workflow_dispatch'], 'no on.schedule: the workflow scheduler dispatches it');
""", """  assert.deepEqual(Object.keys(d.on), ['schedule', 'workflow_dispatch']);
"""),
        ("""  const sched = YAML.parse(fs.readFileSync(path.join(root, '.github/scheduler.yml'), 'utf8'))['fleet-worker-fire.yml'];
  assert.deepEqual(sched.schedules, LINES.map(cron => ({ cron, inputs: { schedule_line: cron } })));
""", """  assert.deepEqual(d.on.schedule, LINES.map(cron => ({ cron })));
"""),
        ("""    SCHEDULED: `\\${{ github.event_name == 'schedule' || github.actor == '${SCHEDULER_BOT}' }}`,
""", """    SCHEDULED: "${{ github.event_name == 'schedule' }}",
"""),
        ("""// event 'scheduler' is the workflow scheduler's dispatch: a workflow_dispatch
// event whose actor is its bot, with the cron line as an input.
""", ""),
        ("""    else if (expr === `\\${{ github.event_name == 'schedule' || github.actor == '${SCHEDULER_BOT}' }}`) {
      out[name] = String(event === 'schedule' || event === 'scheduler');
""", """    else if (expr === "${{ github.event_name == 'schedule' }}") {
      out[name] = String(event === 'schedule');
"""),
        ("      out[name] = event === 'schedule' || event === 'scheduler' ? line : '';\n",
         "      out[name] = event === 'schedule' ? line : '';\n"),
        ("""    fs.writeFileSync(eventPath, JSON.stringify(event === 'schedule' ? { schedule: line }
      : event === 'scheduler' ? { inputs: { schedule_line: line } } : {}));
""", """    fs.writeFileSync(eventPath, JSON.stringify(event === 'schedule' ? { schedule: line } : {}));
"""),
        ("GITHUB_EVENT_NAME: event === 'scheduler' ? 'workflow_dispatch' : event, ", "GITHUB_EVENT_NAME: event, "),
        ("""    // The workflow scheduler's dispatch is thinned like a schedule event.
    [{ every: '24', line: '20 3,9,15,21 * * *', event: 'scheduler' }, 0],
    [{ every: '24', line: '20 0 * * 0,1,3-6', event: 'scheduler' }, 1],
    [{ every: '168', line: '20 0 * * 2', event: 'scheduler' }, 1],
""", ""),
    ],
    "test/test-impact-report.js": [
        ("""test("workflow: dispatch only, never a PR or push trigger, scheduled from .github/scheduler.yml", () => {
  // The fleet's workflow scheduler dispatches it on time; a cron left in the
  // workflow would only start a second, late run of each slot.
  assert.deepEqual(Object.keys(WF.on).sort(), ["workflow_dispatch"]);
  const sched = YAML.parse(fs.readFileSync(path.join(ROOT, ".github/scheduler.yml"), "utf8"));
  assert.equal(sched["impact-report.yml"].schedules.length, 1);
""", """test("workflow: one cron and a run by hand, never a PR or push trigger", () => {
  assert.deepEqual(Object.keys(WF.on).sort(), ["schedule", "workflow_dispatch"]);
  assert.equal(WF.on.schedule.length, 1);
"""),
    ],
}


def apply(root: Path, ctx) -> None:
    for rel, edits in EDITS.items():
        path = root / rel
        text = path.read_text(encoding="utf-8")
        for old, new in edits:
            if text.count(old) != 1:
                raise RuntimeError(f"{rel}: expected one occurrence of {old[:70]!r}, found {text.count(old)}")
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")
