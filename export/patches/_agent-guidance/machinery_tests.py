"""DECISIONS X9 and Content tiers, second half: the tests follow the content.

blank_content.py keeps the two core fleet checks (secret-file, skill-shell)
and the core guidance sections, and moves the opinionated rules-dir check to
the library. The tests below asserted on checks the kit does not ship in its
starter: rules-dir, whose library item puts its tests back when it is
installed, and the pre-push checks, which are not shipped at all. Every
change is listed in export/DECISIONS.md (X9, "Tests", and Content tiers)
with its reason.

Runs on the substituted tree, after blank_content.py.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


def _sub(root: Path, rel: str, pairs) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        n = text.count(old)
        if n != 1:
            raise SystemExit(f"machinery_tests: expected 1 occurrence in {rel}, found {n}: {old[:70]!r}")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


# ── test/fixtures/agent-checks-cases.jsonl ──────────────────────────────────
# The lane's case table. Kept: the cases of the runner itself (events,
# ranges, the repo-local check) and of the two core fleet checks, secret-file
# and skill-shell. The two rules-dir cases move to the library with the
# opinionated rules-dir check, which appends them again when it is installed.
RULES_DIR_CASES = ["rules-dir-refused", "claude-dir-other-file-passes"]


def _cases(root: Path, lib) -> None:
    path = root / "test" / "fixtures" / "agent-checks-cases.jsonl"
    # Split on "\n" only: str.splitlines() also breaks on U+2028, U+0085 and the
    # other Unicode line boundaries, which a case about Unicode whitespace
    # carries inside a JSON string (_agent-guidance#496).
    lines = [l for l in path.read_text(encoding="utf-8").split("\n") if l.strip()]
    ids = [json.loads(l)["id"] for l in lines]
    if not set(RULES_DIR_CASES) <= set(ids):
        raise SystemExit(f"machinery_tests: the case table lacks a rules-dir case: {RULES_DIR_CASES}")
    # The cases tagged with a lesson belong to the source owner's lesson checks,
    # which blank_content.py leaves out of the runner (acsi-kit#74).
    kept = [l for l, i in zip(lines, ids) if i not in RULES_DIR_CASES and "lesson" not in json.loads(l)]
    moved = [l for l, i in zip(lines, ids) if i in RULES_DIR_CASES]
    path.write_text("".join(l + "\n" for l in kept), encoding="utf-8")
    lib.write_fragment("git-hook", "rules-dir", "agent-guidance", "cases.jsonl", "".join(l + "\n" for l in moved))
    lib.add_ops("git-hook", "rules-dir", "agent-guidance", [
        {"op": "append-lines", "file": "test/fixtures/agent-checks-cases.jsonl", "fragment": "cases.jsonl"},
    ])


# ── test/test_agent_check_lane.py ────────────────────────────────────────────
# The run log and the id tests list the checks the kit ships. The pre-push
# test refused a push to the default branch, a check the kit does not ship;
# it now pushes a feature branch whose commit the core secret-file check
# refuses, which still shows the pre-push event in the log (with the core
# privacy check, re-pin round 23, which every pushed ref runs).
LANE_EDITS = [
    ('''        self.assertEqual(entry["checks"], expected_checks(["rules-dir", "secret-file", "skill-shell"], declared_lessons()))
        self.assertEqual(entry["failed"], [])''',
     '''        self.assertEqual(entry["checks"], expected_checks(["secret-file", "skill-shell"], declared_lessons()))
        self.assertEqual(entry["failed"], [])'''),
    ('''        want = expected_checks(["rules-dir", "secret-file", "skill-shell"], ["lesson-example-path"])''',
     '''        want = expected_checks(["secret-file", "skill-shell"], ["lesson-example-path"])'''),
    ('''    def test_pre_push_to_default_lists_push_to_default(self):
        self.commit(self.repo, {"README.md": "# Example\\n"})
        head = self.git(self.repo, "rev-parse", "HEAD").strip()
        out = self.run_logged("pre-push", "origin", "https://github.com/example-owner/widgets.git",
                              stdin=f"refs/heads/main {head} refs/heads/main {'0' * 40}\\n")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("refusing to push to main", out.stderr)
        [entry] = self.entries()
        self.assertEqual(entry["event"], "pre-push")
        self.assertEqual(entry["checks"], expected_checks(
            ["staged-index", "push-to-default", "persistent-delete", "bump-branch-push", "privacy", "captures-cause", "rules-dir", "secret-file", "skill-shell"], declared_lessons()))
        self.assertEqual(entry["failed"], ["push-to-default"])''',
     '''    def test_refused_pre_push_is_logged_as_pre_push(self):
        self.commit(self.repo, {".env": "A=1\\n"})
        head = self.git(self.repo, "rev-parse", "HEAD").strip()
        out = self.run_logged("pre-push", "origin", "https://github.com/example-owner/widgets.git",
                              stdin=f"refs/heads/feature {head} refs/heads/feature {'0' * 40}\\n")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("agent-checks: .env: looks like a secret", out.stderr)
        [entry] = self.entries()
        self.assertEqual(entry["event"], "pre-push")
        self.assertEqual(entry["checks"], expected_checks(["privacy", "secret-file", "skill-shell"], declared_lessons()))
        self.assertEqual(entry["failed"], ["secret-file"])'''),
    ('''        self.assertEqual(entry["checks"], expected_checks(["rules-dir", "secret-file", "skill-shell", "repo-local"], declared_lessons()))''',
     '''        self.assertEqual(entry["checks"], expected_checks(["secret-file", "skill-shell", "repo-local"], declared_lessons()))'''),
    ('''        calls = problem_calls(canonical_runner(RUNNER))
        self.assertGreaterEqual(len(calls), 7)''',
     '''        calls = problem_calls(canonical_runner(RUNNER))
        # The kit's runner: the machinery's own three, secret-file and skill-shell (Content tiers).
        self.assertGreaterEqual(len(calls), 5)'''),
    ('''        self.assertLessEqual({"rules-dir", "secret-file", "skill-shell", "staged-index", "push-to-default", "persistent-delete",
                              "bump-branch-push",
                              "repo-local", "pr-tldr", "local-identity", "privacy"}, ids)''',
     '''        self.assertLessEqual({"secret-file", "skill-shell", "repo-local", "pr-tldr", "local-identity", "privacy"}, ids)'''),
]

# What the rules-dir library item puts back in the same file.
LANE_RULES_DIR_OPS = [
    {"op": "replace", "file": "test/test_agent_check_lane.py",
     "old": '        self.assertEqual(entry["checks"], expected_checks(["secret-file", "skill-shell"], declared_lessons()))\n        self.assertEqual(entry["failed"], [])',
     "new": '        self.assertEqual(entry["checks"], expected_checks(["rules-dir", "secret-file", "skill-shell"], declared_lessons()))\n        self.assertEqual(entry["failed"], [])'},
    {"op": "replace", "file": "test/test_agent_check_lane.py",
     "old": '        want = expected_checks(["secret-file", "skill-shell"], ["lesson-example-path"])\n',
     "new": '        want = expected_checks(["rules-dir", "secret-file", "skill-shell"], ["lesson-example-path"])\n'},
    {"op": "replace", "file": "test/test_agent_check_lane.py",
     "old": '        self.assertEqual(entry["checks"], expected_checks(["secret-file", "skill-shell", "repo-local"], declared_lessons()))\n',
     "new": '        self.assertEqual(entry["checks"], expected_checks(["rules-dir", "secret-file", "skill-shell", "repo-local"], declared_lessons()))\n'},
    {"op": "replace", "file": "test/test_agent_check_lane.py",
     "old": '        self.assertLessEqual({"secret-file", "skill-shell", "repo-local", "pr-tldr", "local-identity", "privacy"}, ids)\n',
     "new": '        self.assertLessEqual({"rules-dir", "secret-file", "skill-shell", "repo-local", "pr-tldr", "local-identity", "privacy"}, ids)\n'},
]


# ── test/run-tests.sh ────────────────────────────────────────────────────────
RUN_TESTS_EDITS = [
    # The persistent-delete check is not shipped; what stays is that pre-push
    # passes deletes and pushes it has no check for.
    ('''# pre-push refuses deleting a persistent/* branch and nothing else: deleting
# any other branch, and pushing to a persistent/* branch, still pass.
test_agent_checks_persistent_delete() {
    echo ""
    echo "=== Test: agent-checks pre-push refuses deleting a persistent/* branch ==="''',
     '''# pre-push has no check of its own in the kit (DECISIONS X9, Content tiers):
# deleting a branch and pushing to a persistent/* branch both pass.
test_agent_checks_persistent_delete() {
    echo ""
    echo "=== Test: agent-checks pre-push passes deletes and persistent/* pushes ==="'''),
    ('''    rc=0; (cd "$repo" && GIT_CONFIG_GLOBAL=/dev/null bash "$runner" pre-push origin https://example.com/r.git \\
        <<< "(delete) $zero refs/heads/persistent/results $sha") >/dev/null 2>&1 || rc=$?
    if [[ $rc -eq 1 ]]; then
        pass "agent-checks persistent: deleting persistent/results is refused"
    else
        fail "agent-checks persistent: deleting persistent/results is refused — exit $rc"
    fi
''', ''),    # The kit ships no pre-push checks at all (DECISIONS, Content tiers), so
    # bump-branch-push (the consumer lock bumper's branch) is left out like
    # push-to-default and persistent-delete, and its test and group entry go too.
    ('''# pre-push refuses a push to the lock bumper's branch, because a commit the
# bumper did not make strands its pull request; deleting that branch, which is
# the way to free it, and pushing to any other branch still pass.
test_agent_checks_bump_branch_push() {
    echo ""
    echo "=== Test: agent-checks pre-push refuses a push to skills-lock-bump/update ==="
    local runner="$REPO_ROOT/templates/agent-checks/agent-checks"
    local repo="$TEST_DIR/ac-bump-branch" zero sha rc
    zero=0000000000000000000000000000000000000000
    git init -q "$repo"
    git -C "$repo" -c user.name=Example -c user.email=agent@example.com commit -q --allow-empty -m base
    sha=$(git -C "$repo" rev-parse HEAD)
    rc=0; (cd "$repo" && GIT_CONFIG_GLOBAL=/dev/null AGENT_CHECKS_LOG=off bash "$runner" pre-push origin https://example.com/r.git \\
        <<< "refs/heads/work $sha refs/heads/skills-lock-bump/update $zero") >/dev/null 2>"$TEST_DIR/ac-bump-branch.err" || rc=$?
    if [[ $rc -eq 1 ]] && grep -qF 'refusing to push to skills-lock-bump/update' "$TEST_DIR/ac-bump-branch.err"; then
        pass "agent-checks bump branch: a push to skills-lock-bump/update is refused"
    else
        fail "agent-checks bump branch: a push to skills-lock-bump/update is refused — exit $rc: $(cat "$TEST_DIR/ac-bump-branch.err")"
    fi
    rc=0; (cd "$repo" && GIT_CONFIG_GLOBAL=/dev/null AGENT_CHECKS_LOG=off bash "$runner" pre-push origin https://example.com/r.git \\
        <<< "(delete) $zero refs/heads/skills-lock-bump/update $sha") >/dev/null 2>&1 || rc=$?
    if [[ $rc -eq 0 ]]; then
        pass "agent-checks bump branch: deleting skills-lock-bump/update passes"
    else
        fail "agent-checks bump branch: deleting skills-lock-bump/update passes — exit $rc"
    fi
    rc=0; (cd "$repo" && GIT_CONFIG_GLOBAL=/dev/null AGENT_CHECKS_LOG=off bash "$runner" pre-push origin https://example.com/r.git \\
        <<< "refs/heads/work $sha refs/heads/skills-lock-bump/other $zero") >/dev/null 2>&1 || rc=$?
    if [[ $rc -eq 0 ]]; then
        pass "agent-checks bump branch: a push to another branch passes"
    else
        fail "agent-checks bump branch: a push to another branch passes — exit $rc"
    fi
}

''', ''),
    ('''    test_agent_checks_bump_branch_push
''', ''),
    # The dated-phrasing pass's run-log assertion lists the checks that ran;
    # the kit's runner has no rules-dir (its library item puts it back).
    ('''grep -qE '"checks":\\["rules-dir","secret-file","skill-shell"(,"lesson-[a-z0-9-]+")*,"dated-phrasing"\\],"failed":\\[\\]' ''',
     '''grep -qE '"checks":\\["secret-file","skill-shell"(,"lesson-[a-z0-9-]+")*,"dated-phrasing"\\],"failed":\\[\\]' '''),
]

# The source keeps each test's function in a group file under test/groups/
# and only the call in test/run-tests.sh. The first three edits above are in the
# function bodies, the fourth is the call, the fifth is in the tools group.
AGENT_CHECKS_GROUP = "test/groups/agent_checks.sh"
TOOLS_GROUP = "test/groups/agent_checks_tools.sh"
GROUP_EDITS, CALL_EDITS, TOOLS_EDITS = RUN_TESTS_EDITS[:3], RUN_TESTS_EDITS[3:4], RUN_TESTS_EDITS[4:]

# What the rules-dir library item puts back in the tools group.
RUN_TESTS_RULES_DIR_OPS = [
    {"op": "replace", "file": TOOLS_GROUP,
     "old": '''grep -qE '"checks":\\["secret-file","skill-shell"(,"lesson-[a-z0-9-]+")*,"dated-phrasing"\\],"failed":\\[\\]' ''',
     "new": '''grep -qE '"checks":\\["rules-dir","secret-file","skill-shell"(,"lesson-[a-z0-9-]+")*,"dated-phrasing"\\],"failed":\\[\\]' '''},
]


def apply(root: Path, ctx) -> None:
    lib = ctx["library"]
    _cases(root, lib)
    _sub(root, "test/test_agent_check_lane.py", LANE_EDITS)
    lib.add_ops("git-hook", "rules-dir", "agent-guidance", LANE_RULES_DIR_OPS)
    _sub(root, AGENT_CHECKS_GROUP, GROUP_EDITS)
    _sub(root, "test/run-tests.sh", CALL_EDITS)
    _sub(root, TOOLS_GROUP, TOOLS_EDITS)
    # The captures-cause check serves the source owner's evals dashboard and
    # is not shipped (re-pin round 32), so its test and group entry go too.
    rt = root / "test" / "run-tests.sh"
    grp = root / AGENT_CHECKS_GROUP
    text = grp.read_text()
    text, n_fn = re.subn(
        r"(?ms)^# captures-cause: a commit whose Captures trailer.*?^test_agent_checks_captures_cause\(\) \{\n.*?^\}\n\n",
        "",
        text,
    )
    grp.write_text(text)
    calls = rt.read_text()
    calls, n_grp = re.subn(r"(?m)^    test_agent_checks_captures_cause\n", "", calls)
    if n_fn != 1 or n_grp != 1 or "captures_cause" in text or "captures_cause" in calls:
        raise SystemExit(f"machinery_tests: captures-cause test not removed whole ({n_fn}, {n_grp})")
    rt.write_text(calls)
    lib.add_ops("git-hook", "rules-dir", "agent-guidance", RUN_TESTS_RULES_DIR_OPS)
