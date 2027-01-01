#!/usr/bin/env python3
"""Weekly spend totals: the `claude/spend-<timestamp>` ingest lane.

The private dashboard refresh (`dashboard/build.py --spend`) pushes
`claude/spend-<YYYYMMDDTHHMMSSZ>` adding exactly `spend/weekly.json` in
explorer/schema.json's `$defs.spend_file` shape. `spend-pushed.yml` only
signals; `routine-eval-ingest.yml` (default branch copy) judges the branch
with `ingest_routine_results.validate_spend` and writes the file to
`persistent/eval-results` at `spend/weekly.json`, where
`explorer_public.build_spend` reads it when evals/public-export.yml
`include_spend` is true. What is pinned here, mirroring the cost lane's
tests in test_issue_routine_eval_ingest.py:

  * the branch adds exactly one regular file at exactly `spend/weekly.json`,
    under the size cap, valid against `$defs.spend_file`, weekly totals only
    (no key outside SPEND_KEYS / SPEND_WEEK_KEYS, Monday weeks, no repeat,
    a plain plan name, no session/thread/message/trigger id or `@`), and
    every rejection stages nothing and never quotes the content;
  * `resolve` names `kind=spend` for the branch, and no eval or cost name
    is ever a spend name, and back;
  * `place --kind spend` replaces an older file, keeps a newer one
    (`stale=true`, exit 0) and refuses a non-file destination;
  * a locked week is written once (skills-evals#1274, W4): a week row that carries `locked_at` on the
    results branch must come back exactly as it is there, from `validate_spend` (with the results ref,
    which the workflow always gives) and again from `place`;
  * the signal workflow is a filtered push with no reach that no other push
    workflow shares, the ingest listens for it, and the ingest wakes
    explorer-data.yml, whose builder reads the placed file.

Fixtures are built in-test in temporary git repositories. Hermetic.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from fnmatch import fnmatch
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
REPO_ROOT = TEST_DIR.parent.parent
sys.path.insert(0, str(TEST_DIR))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "harness"))

from test_issue_routine_eval_ingest import (  # noqa: E402
    INGEST, MARKER, SPEND_SIGNAL, WORKFLOWS, GitCase, load, triggers)

import explorer_public  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402

STAMP = "20261104T120000Z"
SPEND_BRANCH = f"claude/spend-{STAMP}"
SCHEMA = REPO_ROOT / "explorer" / "schema.json"
EXPLORER_DATA = WORKFLOWS / "explorer-data.yml"


def spend_doc(**changes) -> dict:
    """A file in the shape dashboard/build.py's spend_file writes."""
    doc = {"schema": 1, "generated_at": "2026-11-04T12:00:00Z", "plan": "Max 20x",
           "weeks": [
               {"week": "2026-10-26", "table": "2026-11-20", "eval_runs": 12, "plan_meter_points": 31.25,
                "api_usd": 40.125, "thread_spend_usd": 18.5, "cost_per_verdict": None},
               {"week": "2026-11-02", "table": "2026-11-20", "eval_runs": 3, "plan_meter_points": 7.0,
                "api_usd": 9.75, "thread_spend_usd": 4.0, "run_usd": 1.3333333333333333,
                "plan": "Max 20x"}]}
    doc.update(changes)
    return doc


def spend_bytes(doc: dict) -> bytes:
    return json.dumps(doc, indent=1).encode("utf-8")


class SpendBranchTests(GitCase):

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "main")
        self.git("checkout", "-q", "-b", SPEND_BRANCH)

    def validate_spend(self, branch=SPEND_BRANCH):
        return ingest.validate_spend(str(self.repo), "main", branch, branch, None,
                                     self.tmp / "staged", SCHEMA)

    def assertSpendRejected(self, pattern):
        with self.assertRaisesRegex(ingest.Rejected, pattern) as caught:
            self.validate_spend()
        self.assertNotIn(MARKER, str(caught.exception))
        staged = self.tmp / "staged"
        self.assertFalse(staged.exists() and any(p.is_file() for p in staged.rglob("*")),
                         "a rejected branch stages nothing")

    def test_accepts_the_file_and_stages_its_exact_bytes(self):
        data = spend_bytes(spend_doc())
        sha = self.commit({ingest.SPEND_SOURCE: data})
        result = self.validate_spend()
        self.assertEqual(result, {"run_id": STAMP, "sha": sha, "files": "1"})
        self.assertEqual((self.tmp / "staged" / ingest.SPEND_DEST).read_bytes(), data)
        self.assertEqual([p for p in (self.tmp / "staged").rglob("*") if p.is_file()],
                         [self.tmp / "staged" / ingest.SPEND_DEST])

    def test_every_week_must_name_its_weight_table(self):
        """skills-evals#1274 W0: a row without `table`, or with one that is not a table id, is refused.
        The schema names the key (its path) for a malformed one and `required` for a missing one."""
        for label, change in (("none", None), ("empty", ""), ("a path", "../2026-11-20"),
                              ("a number", 2026), ("too long", "x" * 65), ("a space", "2026 11")):
            with self.subTest(label):
                doc = spend_doc()
                if change is None:
                    del doc["weeks"][1]["table"]
                else:
                    doc["weeks"][1]["table"] = change
                self.commit({ingest.SPEND_SOURCE: spend_bytes(doc)})
                self.assertSpendRejected("weeks/1/table|required")
                self.git("reset", "-q", "--hard", "main")

    def test_a_total_in_the_dashboards_shape_is_accepted(self):
        # The shape dashboard/build.py's spend_file writes (#980): since the
        # first week, over the decided verdicts, split into its three parts.
        total = {"since": "2026-10-19", "verdicts": 12, "usd": 5541.65, "run_usd": 991.75,
                 "thread_spend_usd": 4335.49, "api_usd": 214.41, "cost_per_verdict": 461.8}
        doc = spend_doc(total=total)
        doc["weeks"] = [{k: v for k, v in w.items() if k != "cost_per_verdict"} | {"run_usd": 1.0}
                        for w in doc["weeks"]]
        data = spend_bytes(doc)
        self.commit({ingest.SPEND_SOURCE: data})
        self.validate_spend()
        self.assertEqual((self.tmp / "staged" / ingest.SPEND_DEST).read_bytes(), data)

    def test_a_minimal_file_is_accepted(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(
            {"schema": 1, "generated_at": "2026-11-04T12:00:00Z", "weeks": []})})
        self.assertEqual(self.validate_spend()["files"], "1")

    def test_rejects_a_second_file(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc()),
                     "spend/sessions.json": b"{}\n"})
        self.assertSpendRejected("exactly one file")

    def test_rejects_a_wrong_path(self):
        for path in ("spend/weekly-2.json", "spend.json", f"spend/{STAMP}/weekly.json",
                     f"eval-results/{STAMP}/weekly.json", "explorer/latest.json"):
            with self.subTest(path=path):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                self.commit({path: spend_bytes(spend_doc())})
                self.assertSpendRejected("not 'spend/weekly.json'")

    def test_rejects_a_modified_main_file(self):
        self.commit({"README.md": spend_bytes(spend_doc())})
        self.assertSpendRejected("only additions")

    def test_rejects_an_executable_bit(self):
        self.write({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        os.chmod(self.repo / ingest.SPEND_SOURCE, 0o755)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "spend")
        self.assertSpendRejected("mode 100755")

    def test_rejects_an_oversized_file(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc()) + b" " * ingest.SPEND_CAP})
        self.assertSpendRejected("over the")

    def test_rejects_per_session_per_thread_and_id_fields(self):
        week = dict(spend_doc()["weeks"][0])
        cases = {
            "top-level sessions": spend_doc(sessions=[{"cost": 1}]),
            "top-level thread rows": spend_doc(threads={"x": 1}),
            "a week's session id": spend_doc(weeks=[{**week, "session_id": MARKER}]),
            "a week's thread rows": spend_doc(weeks=[{**week, "threads": [MARKER]}]),
            "a week's per-thread spend": spend_doc(weeks=[{**week, "thread": 1.0}]),
        }
        for label, doc in cases.items():
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                self.commit({ingest.SPEND_SOURCE: spend_bytes(doc)})
                self.assertSpendRejected("not a weekly total")

    def test_rejects_a_field_in_the_total_that_is_not_a_total(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(
            spend_doc(total={"since": "2026-10-19", "threads": [MARKER]}))})
        self.assertSpendRejected("the total carries")

    def test_rejects_ids_and_addresses_in_values(self):
        for label, plan, pattern in (
                ("thread id", "thread_Ab12Cd34", "trigger id"),
                ("session id", "cse_0123456789", "trigger id"),
                ("address", "owner@example.com", "plan name"),
                ("long", "x" * 41, "plan name")):
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc(plan=plan))})
                self.assertSpendRejected(pattern)
        # The id backstop on the whole text, reached directly.
        for text in ('{"thread_Ab12Cd34": 1}', '"session_x"', '"a@b"'):
            with self.subTest(text=text), self.assertRaises(ingest.Rejected):
                ingest.check_spend(spend_doc(), text, "'spend/weekly.json'")

    def test_rejects_schema_breaches_without_quoting_them(self):
        week = dict(spend_doc()["weeks"][0])
        for label, doc in {
                "schema version": spend_doc(schema=2),
                "no weeks": {"schema": 1, "generated_at": "2026-11-04T12:00:00Z"},
                "negative dollars": spend_doc(weeks=[{**week, "api_usd": -1}]),
                "string count": spend_doc(weeks=[{**week, "eval_runs": MARKER}]),
                "bad stamp": spend_doc(generated_at=MARKER),
                "bad week": spend_doc(weeks=[{**week, "week": MARKER}]),
                "no week": spend_doc(weeks=[{k: v for k, v in week.items() if k != "week"}]),
                }.items():
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                self.commit({ingest.SPEND_SOURCE: spend_bytes(doc)})
                self.assertSpendRejected(r"does not match \$defs\.spend_file")

    def test_rejects_weeks_that_are_not_distinct_mondays_and_a_missing_stamp(self):
        week = dict(spend_doc()["weeks"][0])
        for label, doc, pattern in (
                ("tuesday", spend_doc(weeks=[{**week, "week": "2026-10-27"}]), "Monday"),
                ("not a date", spend_doc(weeks=[{**week, "week": "2026-13-02"}]), "not a date"),
                ("repeat", spend_doc(weeks=[week, week]), "repeats"),
                ("no stamp", {k: v for k, v in spend_doc().items() if k != "generated_at"},
                 "no generated_at")):
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                self.commit({ingest.SPEND_SOURCE: spend_bytes(doc)})
                self.assertSpendRejected(pattern)

    def test_rejects_duplicate_keys_and_non_finite_numbers(self):
        good = spend_bytes(spend_doc()).decode()
        for label, text in (("duplicate", good.replace('"schema": 1', '"schema": 1, "schema": 1')),
                            ("nan", good.replace("31.25", "NaN"))):
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                self.commit({ingest.SPEND_SOURCE: text.encode()})
                with self.assertRaises(ingest.Rejected):
                    self.validate_spend()

    def test_rejects_bad_branch_names(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        for bad in (SPEND_BRANCH + "-x", "claude/spend-", "claude/spend-20261104",
                    f"claude/eval-spend-{STAMP}", f"claude/eval-{STAMP}-abcdef",
                    SPEND_BRANCH.lower()):
            with self.subTest(bad=bad), self.assertRaisesRegex(ingest.Rejected, "claude/spend-"):
                ingest.validate_spend(str(self.repo), "main", "HEAD", bad, None,
                                      self.tmp / "staged", SCHEMA)

    def test_rejects_a_moved_branch(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        with self.assertRaisesRegex(ingest.Rejected, "moved"):
            ingest.validate_spend(str(self.repo), "main", SPEND_BRANCH, SPEND_BRANCH,
                                  "0" * 40, self.tmp / "staged", SCHEMA)

    def test_main_validate_prints_kind_and_dest_and_a_rejection_is_red(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        schema = self.repo / "explorer" / "schema.json"
        schema.parent.mkdir()
        shutil.copy(SCHEMA, schema)  # main's copy, as the workflow's checkout has it
        argv = ["validate", "--repo", str(self.repo), "--base", "main",
                "--source", SPEND_BRANCH, "--branch", SPEND_BRANCH,
                "--out", str(self.tmp / "staged")]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ingest.main(argv), 0)
        lines = dict(line.split("=", 1) for line in out.getvalue().splitlines())
        self.assertEqual((lines["kind"], lines["dest"], lines["run_id"]),
                         ("spend", "spend/weekly.json", STAMP))
        self.commit({"spend/extra.json": b"{}\n"})
        shutil.rmtree(self.tmp / "staged")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(ingest.main(argv), 1)
        self.assertIn("rejected:", err.getvalue())

    def test_the_id_and_plan_patterns_are_the_explorers(self):
        self.assertEqual(ingest.FORBIDDEN_ID_RE.pattern,
                         explorer_public.FORBIDDEN_ID_RE.pattern)
        self.assertEqual(ingest.PLAN_RE.pattern, explorer_public._PLAN_RE.pattern)
        # The ingest still accepts the retired per-verdict week field, so a file
        # from a dashboard build older than the total is not rejected.
        # `locked_at` is the refresh's own bookkeeping (skills-evals#1274, W4), not published.
        # `scheduled_loop_points` is published as evolution.loop's `tasks` (scripts/loop_share.py).
        self.assertEqual(ingest.SPEND_WEEK_KEYS,
                         set(explorer_public.SPEND_WEEK_KEYS) | {"cost_per_verdict", "locked_at", "scheduled_loop_points"})
        self.assertEqual(ingest.SPEND_TOTAL_KEYS, set(explorer_public.SPEND_TOTAL_KEYS))
        self.assertEqual(ingest.SPEND_TABLE_RE.pattern, explorer_public._TABLE_RE.pattern)
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]["spend_file"]
        self.assertEqual(ingest.SPEND_KEYS, set(schema["properties"]))
        self.assertEqual(ingest.SPEND_WEEK_KEYS, set(schema["properties"]["weeks"]
                                                     ["items"]["properties"]))


class SpendResolveAndPlaceTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def event(self, branch) -> str:
        path = self.tmp / "event.json"
        path.write_text(json.dumps({"inputs": {"branch": branch}}), encoding="utf-8")
        return str(path)

    def test_resolve_names_the_kind_and_never_confuses_it(self):
        self.assertEqual(ingest.resolve_ingest("workflow_dispatch", self.event(SPEND_BRANCH)),
                         {"branch": SPEND_BRANCH, "sha": "", "run_id": STAMP, "kind": "spend"})
        run_id = "20261006T194256Z-f944ea"
        for branch, kind in ((f"claude/eval-{run_id}", "eval"),
                             (f"claude/eval-cost-{run_id}", "cost")):
            self.assertEqual(ingest.resolve_ingest("workflow_dispatch", self.event(branch))["kind"],
                             kind)
            self.assertIsNone(ingest.SPEND_BRANCH_RE.fullmatch(branch))
        for pattern in (ingest.BRANCH_RE, ingest.COST_BRANCH_RE):
            self.assertIsNone(pattern.fullmatch(SPEND_BRANCH))
        for bad in (SPEND_BRANCH + "-x", f"claude/eval-spend-{STAMP}"):
            with self.assertRaises(ingest.Rejected):
                ingest.resolve_ingest("workflow_dispatch", self.event(bad))

    def stage(self, doc: dict) -> Path:
        staged = self.tmp / "staged"
        (staged / "spend").mkdir(parents=True, exist_ok=True)
        (staged / ingest.SPEND_DEST).write_bytes(spend_bytes(doc))
        return staged

    def place(self, staged: Path, tree: Path) -> tuple[int, list[str]]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = ingest.main(["place", "--staged", str(staged), "--tree", str(tree),
                                "--kind", "spend"])
        return code, out.getvalue().splitlines()

    def test_latest_generated_wins_and_an_older_file_is_stale(self):
        tree = self.tmp / "tree"
        target = tree / ingest.SPEND_DEST
        older = spend_doc(generated_at="2026-11-01T00:00:00Z")
        newer = spend_doc(generated_at="2026-11-04T12:00:00Z")
        # First file: written.
        code, lines = self.place(self.stage(older), tree)
        self.assertEqual((code, "changed=true" in lines), (0, True))
        # A newer one replaces it.
        shutil.rmtree(self.tmp / "staged")
        code, lines = self.place(self.stage(newer), tree)
        self.assertEqual((code, "changed=true" in lines), (0, True))
        self.assertEqual(target.read_bytes(), spend_bytes(newer))
        # The same bytes again: nothing to commit.
        code, lines = self.place(self.tmp / "staged", tree)
        self.assertEqual((code, "changed=false" in lines, "stale=true" in lines),
                         (0, True, False))
        # An older one (a re-dispatched old branch) never rolls it back.
        shutil.rmtree(self.tmp / "staged")
        code, lines = self.place(self.stage(older), tree)
        self.assertEqual((code, "stale=true" in lines, "changed=false" in lines), (0, True, True))
        self.assertEqual(target.read_bytes(), spend_bytes(newer))
        # Without --kind spend the same difference is the eval rule: rejected.
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ingest.main(["place", "--staged", str(self.tmp / "staged"),
                                          "--tree", str(tree)]), 1)

    def test_a_directory_or_symlink_in_the_way_is_refused(self):
        tree = self.tmp / "tree"
        (tree / ingest.SPEND_DEST).mkdir(parents=True)
        code, _ = self.place(self.stage(spend_doc()), tree)
        self.assertEqual(code, 1)
        other = self.tmp / "other"
        other.mkdir()
        linked = self.tmp / "linked"
        linked.mkdir()
        (linked / "spend").symlink_to(other)
        code, _ = self.place(self.tmp / "staged", linked)
        self.assertEqual(code, 1)
        self.assertEqual(list(other.iterdir()), [])

    def test_the_placed_file_is_what_the_explorer_publishes(self):
        tree = self.tmp / "tree"
        doc = spend_doc()
        self.assertEqual(self.place(self.stage(doc), tree)[0], 0)
        built = explorer_public.build_spend(tree, True)
        self.assertEqual(built["generated_at"], doc["generated_at"])
        self.assertEqual([w["week"] for w in built["weeks"]], ["2026-11-02", "2026-10-26"])
        self.assertEqual(built["weeks"][0]["run_usd"], 1.3333333333333333)
        self.assertEqual(built["weeks"][1]["plan"], "Max 20x")
        self.assertIsNone(explorer_public.build_spend(tree, False))


LOCKED_AT = "2026-11-09T17:00:00Z"
#: What a locked row holds besides its week, table and stamp (is_locked_row's numbers).
FIGURES = {"eval_runs": 1, "plan_meter_points": 0.5, "run_usd": 1.0, "run_points": 2.0, "api_usd": 0,
           "thread_spend_usd": 3.0, "scheduled_usd": None, "scheduled_points": None}


def locked_doc(**changes) -> dict:
    """A results-branch file with its first week locked and its second open."""
    doc = spend_doc(**changes)
    doc["weeks"][0] = {**doc["weeks"][0], **FIGURES, "locked_at": LOCKED_AT, "run_usd": 1.25, "run_points": 7.5}
    return doc


class LockedWeekGateTests(GitCase):
    """The write-once rule at the gate (skills-evals#1274, W4, section 4.3): `validate_spend` compares the
    pushed file with the one on the results branch and rejects a locked row that differs or is missing."""

    RESULTS = "results"

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "main")
        self.git("checkout", "-q", "-b", SPEND_BRANCH)

    def validate_spend(self):
        return ingest.validate_spend(str(self.repo), "main", SPEND_BRANCH, SPEND_BRANCH, None,
                                     self.tmp / "staged", SCHEMA)

    def results_has(self, doc=None, *, raw: bytes | None = None, path=ingest.SPEND_SOURCE):
        """A results branch (a ref in the scratch repository) holding `doc` at the spend path, then back
        on the spend branch."""
        self.git("checkout", "-q", "main")
        self.git("checkout", "-q", "-B", self.RESULTS)
        self.commit({path: raw if raw is not None else spend_bytes(doc)})
        self.git("checkout", "-q", "main")
        self.git("checkout", "-q", "-B", SPEND_BRANCH)

    def validate_against_results(self, ref=RESULTS):
        return ingest.validate_spend(str(self.repo), "main", SPEND_BRANCH, SPEND_BRANCH, None,
                                     self.tmp / "staged", SCHEMA, results_ref=ref)

    def assertLockedRejected(self, pushed: dict, pattern="written once", day="2026-10-26"):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(pushed)})
        with self.assertRaisesRegex(ingest.Rejected, pattern) as caught:
            self.validate_against_results()
        self.assertIn(day, str(caught.exception))
        self.assertNotIn(MARKER, str(caught.exception))
        staged = self.tmp / "staged"
        self.assertFalse(staged.exists() and any(p.is_file() for p in staged.rglob("*")), "a rejection stages nothing")

    def test_a_file_that_keeps_the_locked_row_is_accepted_whatever_else_changes(self):
        there = locked_doc()
        self.results_has(there)
        pushed = locked_doc(generated_at="2026-11-10T12:00:00Z", total={"since": "2026-10-26", "verdicts": 3})
        # The open week moves, a week is added and a later one locks; the first row is as it was.
        pushed["weeks"][1] = {**pushed["weeks"][1], "eval_runs": 99, "api_usd": 1234.5}
        pushed["weeks"].append({"week": "2026-11-09", "table": "2026-11-20", **FIGURES, "locked_at": LOCKED_AT})
        self.commit({ingest.SPEND_SOURCE: spend_bytes(pushed)})
        self.assertEqual(self.validate_against_results()["files"], "1")

    def test_a_locked_row_that_differs_is_rejected_whichever_part_of_it_changed(self):
        self.results_has(locked_doc())
        for label, change in (("a figure", {"api_usd": 40.126}),
                              ("the table", {"table": "atlas-2026-10-29"}),
                              ("the stamp", {"locked_at": "2026-11-10T17:00:00Z"}),
                              ("the lock removed", {"locked_at": None}),
                              ("a key added", {"thread_spend_usd": 1.0, "cost_per_verdict": 2.0}),
                              ("a figure's type", {"eval_runs": 12.0})):
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                pushed = locked_doc()
                week = {**pushed["weeks"][0], **change}
                pushed["weeks"][0] = {k: v for k, v in week.items() if not (v is None and k == "locked_at")}
                self.assertLockedRejected(pushed, day="2026-10-26")

    def test_a_locked_row_that_is_missing_is_rejected(self):
        self.results_has(locked_doc())
        pushed = locked_doc()
        pushed["weeks"] = pushed["weeks"][1:]
        self.assertLockedRejected(pushed)

    def test_a_locked_row_moved_to_another_week_or_given_a_second_copy_is_rejected(self):
        self.results_has(locked_doc())
        pushed = locked_doc()
        pushed["weeks"][0] = {**pushed["weeks"][0], "week": "2026-11-09"}
        self.assertLockedRejected(pushed)

    def test_an_open_week_there_is_free_to_change_or_go(self):
        there = spend_doc()  # no row is locked
        self.results_has(there)
        pushed = spend_doc()
        pushed["weeks"] = [{**pushed["weeks"][0], **FIGURES, "locked_at": LOCKED_AT}]
        self.commit({ingest.SPEND_SOURCE: spend_bytes(pushed)})
        self.assertEqual(self.validate_against_results()["files"], "1")

    def test_a_row_with_a_stamp_but_a_missing_or_non_numeric_figure_is_never_accepted(self):
        """The gate and the refresh share one test of a locked row (`is_locked_row`), so a row the
        refresh could not read as locked cannot land and stall every later push."""
        for label, change in (("run_usd null", {"run_usd": None}), ("run_points missing", {"run_points": ...}),
                              ("eval_runs a string", {"eval_runs": "3"}), ("api_usd true", {"api_usd": True}),
                              ("thread_spend_usd null", {"thread_spend_usd": None}),
                              ("plan_meter_points missing", {"plan_meter_points": ...}),
                              ("scheduled_usd a string", {"scheduled_usd": "1"})):
            with self.subTest(label):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                pushed = spend_doc()
                row = {**pushed["weeks"][0], **FIGURES, "locked_at": LOCKED_AT}
                for key, value in change.items():
                    if value is ...:
                        del row[key]
                    else:
                        row[key] = value
                pushed["weeks"][0] = row
                self.commit({ingest.SPEND_SOURCE: spend_bytes(pushed)})
                with self.assertRaisesRegex(ingest.Rejected, "complete locked row|does not match"):
                    self.validate_spend()
        # The same row whole, and with null scheduled columns, is a locked row for both sides.
        row = {"week": "2026-10-26", "table": "2026-11-20", **FIGURES, "locked_at": LOCKED_AT}
        self.assertTrue(ingest.is_locked_row(row))
        self.assertTrue(ingest.is_locked_row({**row, "scheduled_usd": 1.5, "scheduled_points": 2}))
        self.assertTrue(ingest.is_locked_row({**row, "scheduled_loop_points": 1.5}))
        self.assertFalse(ingest.is_locked_row({**row, "scheduled_loop_points": "1.5"}))
        self.assertFalse(ingest.is_locked_row({k: v for k, v in row.items() if k != "locked_at"}))
        self.assertFalse(ingest.is_locked_row({**row, "locked_at": "2026-11-09"}))
        self.assertFalse(ingest.is_locked_row({**row, "run_usd": float("nan")}))
        self.assertFalse(ingest.is_locked_row("a row"))

    def test_a_results_branch_with_no_spend_file_locks_nothing(self):
        self.results_has(raw=b"{}\n", path="README.md")
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        self.assertEqual(self.validate_against_results()["files"], "1")

    def test_a_results_ref_that_cannot_be_read_is_a_rejection_never_a_pass(self):
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        with self.assertRaisesRegex(ingest.Rejected, "rev-parse failed"):
            self.validate_against_results(ref="refs/ingest/no-such-ref")
        # A results file that is not JSON cannot be compared, so it does not pass either.
        self.results_has(raw=b"not json")
        self.commit({ingest.SPEND_SOURCE: spend_bytes(spend_doc())})
        with self.assertRaisesRegex(ingest.Rejected, "cannot compare"):
            self.validate_against_results()

    def test_without_a_results_ref_the_check_is_off_and_the_cli_flag_turns_it_on(self):
        # The command line reads main's own schema, so the scratch repository carries it.
        self.git("checkout", "-q", "main")
        self.commit({"explorer/schema.json": SCHEMA.read_bytes()})
        self.git("checkout", "-q", "-B", SPEND_BRANCH)
        self.results_has(locked_doc())
        pushed = locked_doc()
        pushed["weeks"] = pushed["weeks"][1:]
        self.commit({ingest.SPEND_SOURCE: spend_bytes(pushed)})
        self.assertEqual(self.validate_spend()["files"], "1")
        argv = ["validate", "--repo", str(self.repo), "--base", "main", "--source", SPEND_BRANCH,
                "--branch", SPEND_BRANCH, "--out", str(self.tmp / "cli-staged")]
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(ingest.main([*argv, "--results-ref", self.RESULTS]), 1)
        self.assertIn("rejected:", err.getvalue())
        self.assertIn("2026-10-26", err.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ingest.main(argv), 0)
        self.assertIn("kind=spend", out.getvalue())

    def test_a_stamp_that_is_not_a_utc_second_is_rejected_on_any_branch(self):
        for stamp in ("2026-11-09", "yesterday", "2026-11-09T17:00:00+00:00", 1.0, ""):
            with self.subTest(stamp=stamp):
                self.git("checkout", "-q", "main")
                self.git("checkout", "-q", "-B", SPEND_BRANCH)
                pushed = spend_doc()
                pushed["weeks"][0] = {**pushed["weeks"][0], "locked_at": stamp}
                self.commit({ingest.SPEND_SOURCE: spend_bytes(pushed)})
                with self.assertRaises(ingest.Rejected):
                    self.validate_spend()


class LockedWeekPlaceTests(unittest.TestCase):
    """`place --kind spend` keeps the locked rows of the file it replaces, on the tree it is about to write."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    stage = SpendResolveAndPlaceTests.stage
    place = SpendResolveAndPlaceTests.place

    def test_a_replacement_that_edits_or_drops_a_locked_row_writes_nothing(self):
        tree = self.tmp / "tree"
        there = locked_doc(generated_at="2026-11-04T12:00:00Z")
        self.assertEqual(self.place(self.stage(there), tree)[0], 0)
        target = tree / ingest.SPEND_DEST
        for label, mutate in (("edited", lambda d: d["weeks"][0].update(eval_runs=13)),
                              ("dropped", lambda d: d["weeks"].pop(0))):
            with self.subTest(label):
                newer = locked_doc(generated_at="2026-11-05T12:00:00Z")
                mutate(newer)
                shutil.rmtree(self.tmp / "staged", ignore_errors=True)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code, _ = self.place(self.stage(newer), tree)
                self.assertEqual(code, 1)
                self.assertEqual(target.read_bytes(), spend_bytes(there), "the file is untouched")
        # A newer file that keeps it replaces the file; an older one is still stale, not an error.
        newer = locked_doc(generated_at="2026-11-05T12:00:00Z")
        newer["weeks"][1] = {**newer["weeks"][1], "eval_runs": 5}
        shutil.rmtree(self.tmp / "staged", ignore_errors=True)
        code, lines = self.place(self.stage(newer), tree)
        self.assertEqual((code, "changed=true" in lines), (0, True))
        older = locked_doc(generated_at="2026-11-01T00:00:00Z")
        older["weeks"].pop(0)
        shutil.rmtree(self.tmp / "staged", ignore_errors=True)
        code, lines = self.place(self.stage(older), tree)
        self.assertEqual((code, "stale=true" in lines), (0, True))
        self.assertEqual(target.read_bytes(), spend_bytes(newer))


class LockedWeekWorkflowTests(unittest.TestCase):
    """The ingest workflow always gives the gate the results branch for a spend branch, and only then."""

    def steps(self):
        return {s.get("name"): s for s in load(INGEST)["jobs"]["ingest"]["steps"]}

    def test_a_spend_branch_is_validated_against_a_fetched_results_branch(self):
        doc = load(INGEST)
        names = [s.get("name") for s in doc["jobs"]["ingest"]["steps"]]
        steps = self.steps()
        fetch = steps["Fetch the results branch for the locked-week check"]
        validate = steps["Validate and stage the results"]
        self.assertLess(names.index(fetch["name"]), names.index(validate["name"]))
        self.assertEqual(fetch["if"], "steps.resolve.outputs.kind == 'spend'")
        self.assertIn('"+refs/heads/persistent/eval-results:refs/ingest/results"', fetch["run"])
        self.assertIn("RESULTS_REF", validate["env"])
        self.assertIn("kind == 'spend'", validate["env"]["RESULTS_REF"])
        self.assertIn("refs/ingest/results", validate["env"]["RESULTS_REF"])
        self.assertIn('${RESULTS_REF:+--results-ref "$RESULTS_REF"}', validate["run"])
        # Neither value is interpolated into a run block.
        for step in (fetch, validate):
            self.assertNotIn("${{", step["run"])


def fires(branches, branch) -> bool:
    """GitHub's filter: a branch triggers when it matches a positive pattern
    and the LAST matching pattern is not a `!` one."""
    hit = False
    for pattern in branches:
        if fnmatch(branch, pattern.lstrip("!")):
            hit = not pattern.startswith("!")
    return hit


class SpendWorkflowTests(unittest.TestCase):

    def test_signal_is_a_filtered_push_with_no_reach(self):
        doc = load(SPEND_SIGNAL)
        on = triggers(doc)
        self.assertEqual(set(on), {"push"})
        self.assertEqual(on["push"]["branches"], ["claude/spend-*"])
        self.assertEqual(on["push"]["paths"],
                         [f"{ingest.SPEND_SOURCE.rsplit('/', 1)[0]}/**"])
        self.assertEqual(doc["permissions"], {})
        for job in doc["jobs"].values():
            self.assertNotIn("permissions", job)
            for step in job["steps"]:
                self.assertNotIn("uses", step, "the signal checks nothing out")

    def test_no_other_push_workflow_shares_a_spend_push(self):
        spend_on = triggers(load(SPEND_SIGNAL))["push"]
        self.assertTrue(fires(spend_on["branches"], SPEND_BRANCH))
        run_id = "20261006T194256Z-f944ea"
        for branch in (f"claude/eval-{run_id}", f"claude/eval-cost-{run_id}",
                       f"claude/eval-improve-{run_id}", f"claude/scaffold-{run_id}"):
            self.assertFalse(fires(spend_on["branches"], branch), branch)
        for other in sorted(WORKFLOWS.glob("*.yml")):
            if other == SPEND_SIGNAL:
                continue
            push = (triggers(load(other)) or {}).get("push")
            if not isinstance(push, dict) or "branches" not in push:
                continue  # unfiltered pushes are main-only workflows below
            with self.subTest(other=other.name):
                self.assertFalse(fires(push["branches"], SPEND_BRANCH)
                                 and ("paths" not in push or any(
                                     fnmatch(ingest.SPEND_SOURCE, p) for p in push["paths"])))
        # Negative control on the matcher itself.
        self.assertTrue(fires(["claude/*"], SPEND_BRANCH))

    def test_the_ingest_listens_and_wakes_the_explorer(self):
        on = triggers(load(INGEST))["workflow_run"]
        self.assertIn(load(SPEND_SIGNAL)["name"], on["workflows"])
        self.assertTrue(any(fnmatch(SPEND_BRANCH, p) for p in on["branches"]))
        explorer = triggers(load(EXPLORER_DATA))["workflow_run"]
        self.assertIn(load(INGEST)["name"], explorer["workflows"])
        self.assertEqual(explorer["types"], ["completed"])
        self.assertNotIn("branches", explorer, "a spend ingest must wake it too")

    def test_the_signal_is_locked(self):
        lock = (WORKFLOWS / "actions.lock").read_text(encoding="utf-8")
        self.assertIn(f"'.github/workflows/{SPEND_SIGNAL.name}': []", lock)

    def test_check_spend_alone_refuses_a_week_without_a_table(self):
        # The schema is one gate, check_spend another: each can fail alone.
        doc = copy.deepcopy(spend_doc())
        del doc["weeks"][0]["table"]
        with self.assertRaisesRegex(ingest.Rejected, "does not name its weight table"):
            ingest.check_spend(doc, json.dumps(doc), "'spend/weekly.json'")

    def test_the_week_key_guard_can_fail(self):
        # Negative control: a per-session row passes the schema alone
        # (spend_file allows extra keys), so check_spend is what stops it.
        import jsonschema  # noqa: PLC0415
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        doc = copy.deepcopy(spend_doc())
        doc["weeks"][0]["session_id"] = "x"
        jsonschema.Draft202012Validator(schema["$defs"]["spend_file"]).validate(doc)
        with self.assertRaisesRegex(ingest.Rejected, "not a weekly total"):
            ingest.check_spend(doc, json.dumps(doc), "'spend/weekly.json'")


if __name__ == "__main__":
    unittest.main()
