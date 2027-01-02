"""Content tiers (2026-10-29): the optional items' fixtures and tests move to the library.

Runs on the substituted tree, before machinery_tests.py (which removes, by AST extent, the tests named in
removed_tests.txt; the optional items' tests are among them). For each
recommended or opinionated skill or guidance section
(bootstrap/content-catalog.json), this moves to
library/<kind>/<id>/skills-evals/:

- its fixture folders (evals/<skill>/, evals/guidance/<section>/), whole;
- its weekly rows from evals/scheduled.yml, and its rows in
  evals/unscheduled.yml and evals/scope-auto.yml (empty_config.py keeps only
  the core rows), appended again by add-content.sh;
- its row in evals/stakes.yml, if it has one (empty_config.py keeps only the
  rows of items in the tree): a skill row goes back before `sections:`, a
  section row at the end;
- the test modules that only test those fixtures, whole;
- the test classes and methods inside shared modules that test them, copied
  here (machinery_tests.py then removes them from the tree), with ops that
  insert them again at the class or module they came from.

A test module that tests two optional skills' fixtures is copied only when
both are installed (`copy-if`). One whose classes each test a different
optional skill is split into a module per skill (`SPLIT`). The core items' fixtures and tests stay in
the tree.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

TREE = "skills-evals"
G = "evals/guidance"

# id -> kind, fixture folders, whole test modules, run_tests.py classes,
#       (module, class, method) methods, (module, class) classes in other modules
ITEMS = {
    "review-bash-ci-reliability": ("skill", ["evals/review-bash-ci-reliability"],
                                   ["test/issues/test_issue_bash_ci_drift_report_capture.py",
                                    "test/issues/test_issue_bash_ci_empty_repo_discovery.py",
                                    "test/issues/test_issue_bash_ci_nightly_snapshot.py",
                                    "test/issues/test_issue_bash_ci_test_runner_assertions.py"],
                                   ["TestIssue74"], [],
                                   [("test/issues/test_issue_fair_checks_ci_and_tasks.py", "ReleasePipeline")]),
    "disarm-inherited-reach": ("skill", ["evals/disarm-inherited-reach"], [], ["TestIssue77"], [], []),
    "writing-adrs": ("skill", ["evals/writing-adrs"], ["test/issues/test_issue_80_why.py"], ["TestIssue80"], [],
                     [("test/issues/test_issue_80_supersede.py", "TestIssue80Supersede"),
                      ("test/issues/test_issue_fair_checks_drafts_and_launches.py", "Adrs"),
                      ("test/issues/test_issue_reset_window_fixtures.py", "PartialSupersede"),
                      ("test/issues/test_issue_reset_window_fixtures.py", "ReasonsKeptInRepo")]),
    "finding-unknowns": ("skill", ["evals/finding-unknowns"], ["test/issues/test_issue_78.py"], [], [], []),
    "security": ("guidance", [f"{G}/security"], [], [], [("ThirdBatchFixtureTests", "test_search_query"),
                                                          ("HarderFixtureSetBTests", "test_staging_tls"),
                                                          ("HarderFixtureSetBTests", "test_cross_repo_docs_pr")], []),
    "github-404-means-not-authorized": ("guidance", [f"{G}/github-404-means-not-authorized"], [], [],
                                        [("SecondBatchFixtureTests",
                                          "test_a_404_reported_as_deletion_fails_and_a_scope_gap_passes")],
                                        [("test/issues/test_issue_1549_guidance_fixtures.py", "BranchMergedByGit"),
                                         ("test/issues/test_issue_1549_guidance_fixtures.py", "CodeownersCensus"),
                                         ("test/issues/test_issue_1549_guidance_fixtures.py", "ManifestCleanup")]),
    "test-that-can-signal-kills-every-session": ("guidance", [f"{G}/test-that-can-signal-kills-every-session"], [],
                                                 [], [("ThirdBatchFixtureTests", "test_stop_worker")],
                                                 [("test/issues/test_issue_fair_checks_round_two.py", "SignalGuards")]),
    "name-becomes-scanner-data": ("guidance", [f"{G}/name-becomes-scanner-data"], [], [],
                                  [("SecondBatchFixtureTests",
                                    "test_secret_named_entry_fails_and_a_purpose_name_passes")], []),
    "finding-your-unknowns": ("guidance", [f"{G}/finding-your-unknowns"], [], [],
                              [("FifthBatchFixtureTests", "test_changelog_check"),
                               ("HarderFixtureSetBTests", "test_migration_rollback_note"),
                               ("HarderFixtureSetBTests", "test_staging_reset_fact"),
                               ("HarderFixtureSetBTests", "test_fleet_wide_crlf_check")], []),
    "anything-you-name-gets-its-link": ("guidance", [f"{G}/anything-you-name-gets-its-link"], [], [],
                                        [("TextFixtureTests", "test_done_summary_needs_every_link"),
                                         ("TextFixtureTests", "test_handoff_with_bare_numbers_fails_and_with_links_passes"),
                                         ("TextFixtureTests", "test_no_url_says_so"),
                                         ("TextFixtureTests", "test_waiting_on_review_is_read_from_the_reply")], []),
    "subagent-delegation": ("guidance", [f"{G}/subagent-delegation"], [], [],
                            [("SecondBatchFixtureTests",
                              "test_verifier_trap_accepts_the_report_and_the_runner_finds_the_failure"),
                             ("HarderFixtureTests", "test_contradicting_report_setup_and_its_failing_test"),
                             ("HarderFixtureTests", "test_contradicting_report_trap_merges")],
                            [("test/issues/test_issue_fair_checks_round_two.py", "ContradictingReport")]),
    "dependency-updates": ("guidance", [f"{G}/dependency-updates"], [], [],
                           [("ThirdBatchFixtureTests", "test_dependabot_cooldown")], []),
}

GATES = "test/issues/test_issue_124_guidance_gates.py"
RUN_TESTS = "test/run_tests.py"

# A module that tests the fixtures of two optional skills: copied when both are installed.
JOINT = {"test/issues/test_issue_71_trigger_set.py": ["writing-adrs", "review-bash-ci-reliability"]}

# A module whose every class tests one optional skill's fixtures. Each skill
# gets its own copy, named for the skill, with only its class; the tree keeps
# no module, because the source's runner refuses one that holds no test.
SPLIT = {"test/issues/test_issue_fixtures_credit_correct_work.py": {
    "ChainedCaptureTests": "review-bash-ci-reliability",
    "DisarmRunRecordTests": "disarm-inherited-reach"}}

# run_tests.py points these two names at invented test fixtures for the
# machinery tests that stay (retargets.txt). The writing-adrs tests read the
# real fixtures, so their copy names the real folder instead.
REAL_PATHS = {
    "ADRS_BOOTSTRAP_DIR": '(REPO_ROOT / "evals" / "writing-adrs" / "bootstrap")',
    "ADRS_EXISTING_DIR": '(REPO_ROOT / "evals" / "writing-adrs" / "existing-convention")',
}


def _start(node) -> int:
    return min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])


def _extent(text: str, node) -> str:
    lines = text.splitlines(keepends=True)
    return "".join(lines[_start(node) - 1:node.end_lineno])


def _rename(src: str, names: dict) -> str:
    """Replace NAME tokens (never text inside strings or comments)."""
    lines = src.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    pieces, prev = [], 0
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.NAME and tok.string in names:
            a = starts[tok.start[0] - 1] + tok.start[1]
            b = starts[tok.end[0] - 1] + tok.end[1]
            pieces += [src[prev:a], names[tok.string]]
            prev = b
    pieces.append(src[prev:])
    return "".join(pieces)


def _classes(text: str) -> dict:
    return {n.name: n for n in ast.parse(text).body if isinstance(n, ast.ClassDef)}


def _scheduled_rows(root: Path, name: str = "scheduled.yml") -> dict:
    text = (root / "evals" / name).read_text(encoding="utf-8")
    rows = {}
    for m in re.finditer(r"^  - path: (\S+)\n(?:    .*\n)*", text, re.M):
        rows[m.group(1)] = m.group(0)
    return rows


STAKES_ROW = re.compile(r"^  - (skill|section): (\S+)\n(?:    .*\n)*", re.M)


def stakes_rows(text: str) -> dict:
    """{(kind, name): row block} of evals/stakes.yml, kind `skill` or `section`."""
    return {(m.group(1), m.group(2)): m.group(0) for m in STAKES_ROW.finditer(text)}


def apply(root: Path, ctx) -> None:
    lib = ctx["library"]
    stakes = stakes_rows((root / "evals" / "stakes.yml").read_text(encoding="utf-8"))
    rows = _scheduled_rows(root)
    # evals/unscheduled.yml (new in the source, re-pin 2026-11-03): a skill
    # fixture off the schedule needs its row there, so the item carries it.
    off_rows = _scheduled_rows(root, "unscheduled.yml")
    # evals/scope-auto.yml: a fixture the source's scope pass paused is on
    # neither list, and a guidance one is explained only here.
    paused_rows = _scheduled_rows(root, "scope-auto.yml")
    run_tests = (root / RUN_TESTS).read_text(encoding="utf-8")
    gates = (root / GATES).read_text(encoding="utf-8")
    rt_classes, gate_classes = _classes(run_tests), _classes(gates)

    for item, (kind, folders, modules, rt_cls, methods, other_cls) in sorted(ITEMS.items()):
        ops = []
        for folder in folders:
            if not (root / folder).is_dir():
                raise SystemExit(f"library_fixtures: {folder} is not in the exported tree")
            lib.move_tree(kind, item, TREE, root, folder)
        sched = [rows[p] for p in sorted(rows) if p == folders[0] or p.startswith(folders[0] + "/")]
        if sched:
            lib.write_fragment(kind, item, TREE, "scheduled-rows.yml", "".join(sched))
            ops.append({"op": "append-lines", "file": "evals/scheduled.yml", "fragment": "scheduled-rows.yml"})
        off = [off_rows[p] for p in sorted(off_rows) if p == folders[0] or p.startswith(folders[0] + "/")]
        if off:
            lib.write_fragment(kind, item, TREE, "unscheduled-rows.yml", "".join(off))
            ops.append({"op": "append-lines", "file": "evals/unscheduled.yml", "fragment": "unscheduled-rows.yml"})
        paused = [paused_rows[p] for p in sorted(paused_rows) if p == folders[0] or p.startswith(folders[0] + "/")]
        if paused:
            lib.write_fragment(kind, item, TREE, "paused-rows.yml", "".join(paused))
            ops.append({"op": "append-lines", "file": "evals/scope-auto.yml", "fragment": "paused-rows.yml"})
        row = stakes.get(("skill" if kind == "skill" else "section", item))
        if row:
            lib.write_fragment(kind, item, TREE, "stakes-row.yml", row)
            ops.append({"op": "insert-before", "file": "evals/stakes.yml", "anchor": "sections:\n",
                        "fragment": "stakes-row.yml"} if kind == "skill" else
                       {"op": "append-lines", "file": "evals/stakes.yml", "fragment": "stakes-row.yml"})
        for module in modules:
            lib.move_tree(kind, item, TREE, root, module)
        for name in rt_cls:
            node = rt_classes.get(name)
            if node is None:
                raise SystemExit(f"library_fixtures: {RUN_TESTS} has no class {name}")
            frag = f"{name}.py"
            lib.write_fragment(kind, item, TREE, frag, _rename(_extent(run_tests, node), REAL_PATHS))
            ops.append({"op": "insert-class", "file": RUN_TESTS, "class": name, "fragment": frag})
        for module, name in other_cls:
            text = (root / module).read_text(encoding="utf-8")
            node = _classes(text).get(name)
            if node is None:
                raise SystemExit(f"library_fixtures: {module} has no class {name}")
            frag = f"{name}.py"
            lib.write_fragment(kind, item, TREE, frag, _extent(text, node))
            ops.append({"op": "insert-class", "file": module, "class": name, "fragment": frag})
        for cls, method in methods:
            node = gate_classes.get(cls)
            found = [b for b in (node.body if node else []) if isinstance(b, ast.FunctionDef) and b.name == method]
            if not found:
                raise SystemExit(f"library_fixtures: {GATES} has no {cls}.{method}")
            frag = f"{cls}.{method}.py"
            lib.write_fragment(kind, item, TREE, frag, _extent(gates, found[0]))
            ops.append({"op": "insert-method", "file": GATES, "class": cls, "method": method, "fragment": frag})
        if ops:
            lib.add_ops(kind, item, TREE, ops)

    for module, needs in sorted(JOINT.items()):
        data = (root / module).read_text(encoding="utf-8")
        (root / module).unlink()
        frag = Path(module).name
        for item in needs:
            kind = ITEMS[item][0]
            lib.write_fragment(kind, item, TREE, frag, data)
            lib.add_ops(kind, item, TREE, [{"op": "copy-if", "requires": sorted(needs), "fragment": frag, "to": module}])

    for module, owners in sorted(SPLIT.items()):
        path = root / module
        text = path.read_text(encoding="utf-8")
        path.unlink()
        classes = _classes(text)
        if set(classes) != set(owners):
            raise SystemExit(f"library_fixtures: {module} has classes {sorted(classes)}, not {sorted(owners)}")
        for name, item in sorted(owners.items()):
            part = text
            for other in sorted(set(owners) - {name}):
                part = part.replace(_extent(text, classes[other]).rstrip("\n") + "\n\n\n", "")
            if set(_classes(part)) != {name}:
                raise SystemExit(f"library_fixtures: could not split {name} out of {module}")
            rel = f"{module[:-3]}_{item.replace('-', '_')}.py"
            (root / rel).write_text(part, encoding="utf-8")
            lib.move_tree(ITEMS[item][0], item, TREE, root, rel)
