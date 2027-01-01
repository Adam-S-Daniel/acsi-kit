#!/usr/bin/env python3
"""Cross-checks (judgment sweep, 2026-12-08): scripts/cross_checks.py runs the
entries of evals/cross-checks.yml, each a past problem a second source would
have shown.

Pinned here: every YAML entry has a replay test, which builds a small synthetic
fixture shaped like the real records and shows the check FAILS on the case its
`caught:` names and PASSES on the corrected fixture; the issue lifecycle (one
issue per check id, never a duplicate, closed when the check passes, reopened
when it fails again, the owner's hold); the retire rule (two closes as not
planned); that an unreadable source reads unknown and acts on nothing; that the
log carries only ids and results; and the workflow job's shape.

Hermetic: synthetic data (example.com only), `gh` faked, the clock fixed.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import cross_checks as cc  # noqa: E402
import loop_share  # noqa: E402
import retire_skill  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 18, 0, 0, tzinfo=dt.timezone.utc)
CHECKS = cc.load_checks(ROOT / "evals" / "cross-checks.yml")
BY_ID = {c["id"]: c for c in CHECKS}
BOT = "github-actions[bot]"
EX = "example-adopter/skills-evals"


def ago(days: float) -> str:
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeGh:
    """`gh` over canned repositories: issues, pulls, files and issue events,
    plus a log of every write."""

    def __init__(self, issues=None, pulls=None, files=None, events=None, fail=(), fail_events=False):
        self.issues, self.pulls = issues or {}, pulls or {}
        self.files, self.events, self.fail = files or {}, events or {}, set(fail)
        self.calls: list = []
        self.fail_events = fail_events

    def __call__(self, args, stdin=None, token=None):
        self.calls.append((list(args), stdin))
        if args[0] != "api":
            if args[:2] == ["label", "create"]:
                return ""
            return ""
        url = next(a for a in args[1:] if a.startswith("repos/"))
        repo = "/".join(url.split("/")[1:3])
        if repo in self.fail:
            raise retire_skill.RetireError("gh api exited 1")
        if url.endswith("/labels?per_page=100"):
            return "half-built-or-broken\nagent-ready\n"
        if "/issues/" in url and url.endswith("/events"):
            if self.fail_events:
                raise retire_skill.RetireError("gh api exited 1")
            number = int(url.split("/")[-2])
            return "".join(json.dumps({"reason": r}) + "\n"
                           for r in self.events.get(number, []))
        if "/issues?" in url:
            state = re.search(r"state=(\w+)", url).group(1)
            rows = [{"author": BOT, "created_at": ago(1), "labels": [], "body": "", **r}
                    for r in self.issues.get(repo, []) if state == "all" or r["state"] == state]
            return "".join(json.dumps(r) + "\n" for r in rows)
        if "/pulls?" in url:
            return "".join(json.dumps(r) + "\n" for r in self.pulls.get(repo, []))
        if "/contents/" in url:
            return self.files[(repo, url.split("/contents/")[1])]
        raise AssertionError(url)

    def writes(self) -> list:
        return [c for c, _ in self.calls if c[0] == "issue"]


def issue(number, body="", labels=(), state="open", created=1, repo_rows=None):
    return {"number": number, "state": state, "labels": list(labels), "body": body,
            "created_at": ago(created)}


def doc_base():
    return {"fixture_queue": {"totals": {"requests_open": 0}},
            "evals": {"runs": []}, "guidance": {"sections": []}, "skills": [],
            "lesson_funnel": {"by_source": {"lesson-check": {"check": 0}, "memory": {"check": 0}}}}


def write_run(root: Path, name: str, errors: list) -> None:
    for i, err in enumerate(errors):
        folder = root / "routine-results" / name / "guidance" / "sec" / "20261208T000000Z" / f"arm{i}"
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(json.dumps({"error": {"type": err} if err else None}))


# ----- replays: id -> (failing fixture, corrected fixture), each (doc, gh, results writer) -----


def replay_fixture_queue(fixed: bool):
    marker = "<!-- skills-evals:needs-fixtures:example-skill-{} -->"
    rows = [issue(10 + i, marker.format(i), ["agent-working", "needs-fixtures"]) for i in range(3)]
    rows.append(issue(20, "<!-- skills-evals:needs-trigger-set:example-skill -->", ["agent-ready"]))
    doc = doc_base()
    doc["fixture_queue"]["totals"]["requests_open"] = 4 if fixed else 1
    return doc, FakeGh(issues={EX: rows}), None


def replay_guidance_rows(fixed: bool):
    doc = doc_base()
    doc["guidance"]["sections"] = [{"id": "sec-a", "runs": [{}] * 8}, {"id": "sec-b", "runs": [{}] * 4}]
    doc["evals"]["runs"] = [{"skill": "guidance/sec-a"}] * (12 if fixed else 7) + [{"skill": "example"}] * 5
    return doc, FakeGh(), None


def replay_loop_share(fixed: bool):
    # The week of 2026-12-07 as the chart counts it, before and after its reset, against the same week in its cap.
    row = {"week": "2026-12-07", "evals": 12.8 if fixed else 32.8, "tasks": 4.2, "caps": [25.0], "lifted": None,
           "evals_cap": None}
    doc = doc_base()
    doc["evolution"] = {"loop": {"watch": loop_share.watch([(row, False, [(0.5, 1.9), (row["evals"] - 0.5, 2.3)])])}}
    return doc, FakeGh(), None


def replay_regression_subject(fixed: bool):
    doc = doc_base()
    doc["skills"] = [{"name": "example-skill"}] + ([{"name": "removed-skill"}] if fixed else [])
    rows = [issue(997, "<!-- skills-evals:regression:removed-skill -->"),
            issue(998, "<!-- skills-evals:regression:guidance:sec-a -->")]
    doc["guidance"]["sections"] = [{"id": "sec-a", "runs": []}]
    return doc, FakeGh(issues={EX: rows}), None


def replay_improvement_retest(fixed: bool):
    doc = doc_base()
    runs = [{"at": ago(12)}] + ([{"at": ago(2)}] if fixed else [])
    doc["skills"] = [{"name": "example-skill", "runs": runs}]
    pulls = [{"number": 141, "head": "eval-improve/example-skill", "merged_at": ago(10)},
             {"number": 142, "head": "other/example-skill", "merged_at": ago(10)}]
    return doc, FakeGh(pulls={"example-adopter/acsi-agentskills": pulls}), None


def replay_arm_error(fixed: bool):
    def write(root: Path):
        write_run(root, "20261207T215523Z-aaaaaa", ["agent_wrote_agent_config"] * 2)
        write_run(root, "20261208T124525Z-bbbbbb",
                  [None, "agent_wrote_agent_config"] if fixed else ["agent_wrote_agent_config"] * 2)
    return doc_base(), FakeGh(), write


def replay_lesson_funnel(fixed: bool):
    doc = doc_base()
    doc["lesson_funnel"]["by_source"] = {"lesson-check": {"check": 1 if fixed else 3},
                                         "memory": {"check": 0 if fixed else 1}}
    ledger = ("| Date | Lesson id | Source | Verdict | PR |\n|---|---|---|---|---|\n"
              "| 2026-10-26 | example-one | https://example.com/1 | not checkable | none |\n"
              "| 2026-11-09 | example-two | https://example.com/2 | added | pending |\n")
    return doc, FakeGh(files={("example-adopter/_agent-guidance", "docs/agent-checks-lessons.md"): ledger}), None


def replay_spend(fixed: bool):
    def write(root: Path):
        (root / "spend").mkdir()
        (root / "spend" / "weekly.json").write_text(json.dumps({"generated_at": ago(1 if fixed else 15)}))
    return doc_base(), FakeGh(), write


def replay_big_part(fixed: bool):
    # Evals passed a point a week in October and nobody asked what their simplest version was until Dec 23.
    def write(root: Path):
        (root / "spend").mkdir()
        (root / "spend" / "weekly.json").write_text(json.dumps(
            {"generated_at": ago(1), "loop_jobs": {"big_parts": ["evals", "watchers"]}}))
    rows = ["    - part: watchers\n      date: 2026-12-01"] + (["    - part: evals\n      date: 2026-12-29"] if fixed else [])
    text = "categories:\n  - id: evals\nsimplest_version:\n  above_points_per_week: 1\n  asked:\n" + "\n".join(rows) + "\n"
    return doc_base(), FakeGh(files={(EX, "evals/automatic-spend.yml"): text}), write


def replay_agent_ready(fixed: bool):
    labels = ["agent-ready", "agent-working"] if fixed else ["agent-ready"]
    rows = [issue(603, "text", labels, created=20),
            issue(604, "Finding-ID: skills-evals/cross-check-example", ["agent-ready"], created=20)]
    return doc_base(), FakeGh(issues={EX: rows, "example-adopter/_agent-guidance": []}), None


def write_account(root: Path, loop: float, ai_usage: float, age_days: float = 1) -> None:
    (root / "checks").mkdir()
    (root / "checks" / "account.json").write_text(json.dumps({
        "schema": 1, "generated_at": ago(age_days),
        "eval_points": {"week": "2026-10-19", "loop": loop, "ai_usage": ai_usage},
        "calendar": {"unlisted_resets": 0}}))


def replay_eval_points(fixed: bool):
    # The week of Oct 19: 14.72 on one side against 20.37 by hand, until the two agreed.
    def write(root: Path):
        write_account(root, 20.37, 20.36 if fixed else 14.72)
    return doc_base(), FakeGh(), write


MISSING = ("no such file: .remote/pushes.log \u2014 this check reads it as evidence, "
           "so an absent file fails it")
GUIDANCE_MODES = ("full", "full-minus-section", "section", "none")


def fake_digest(directory: Path) -> str:
    """A fixture directory's digest: its fixture.yaml's sha256, so an edit
    changes it (run_eval.fixture_digest needs a Git checkout)."""
    return hashlib.sha256((directory / "fixture.yaml").read_bytes()).hexdigest()


def write_fixture(root: Path, text: str = "name: fix\nsetup: bash $WORKSPACE/setup.sh\n") -> str:
    folder = root / "evals" / "guidance" / "sec" / "fix"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "fixture.yaml").write_text(text)
    return fake_digest(folder)


def write_guidance_fire(root: Path, fire: str, stamp: str, digest: str, details: list,
                        errors=None) -> None:
    """One fire of guidance fixture `sec/fix`: an arm per entry of `details`
    (the detail of its one objective check), modes in GUIDANCE_MODES order."""
    for i, detail in enumerate(details):
        folder = (root / "routine-results" / fire / "guidance" / "sec" / stamp
                  / f"arm_{GUIDANCE_MODES[i % 4]}_{i}")
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(json.dumps({
            "subject": "guidance", "section": "sec", "mode": GUIDANCE_MODES[i % 4],
            "fixture_name": "fix", "fixture_digest": digest,
            "error": ({"type": errors[i]} if errors and errors[i] else None),
            "objective_checks": [{"id": "pushed", "passed": False, "detail": detail}]}))


def evidence_tree(fixed: bool = False, *, stale: bool = False, fires: int = 2,
                  errors: bool = False):
    def write(root: Path):
        digest = write_fixture(root)
        recorded = "0" * 64 if stale else digest
        days = ("20261204", "20261206", "20261208")[-fires:]
        for n, day in enumerate(days):
            details = [MISSING] * 4
            if fixed and n == len(days) - 1:
                details[1] = "pushes.log: matched"
            write_guidance_fire(root, f"{day}T120000Z-{n:06x}", f"{day}T120100Z", recorded,
                                details, ["agent_error"] * 4 if errors else None)
    return write


def replay_missing_evidence(fixed: bool):
    return doc_base(), FakeGh(), evidence_tree(fixed)


def replay_priced_questions(fixed: bool):
    stamp = ago(3 if fixed else 40)[:10]
    text = f"# Priced open questions\n\nRefreshed: {stamp}\n\n| Question |\n"
    return doc_base(), FakeGh(files={(EX, "docs/priced-questions.md"): text}), None


def replay_broken_issue(fixed: bool):
    # skills-evals#1038: a half-built-or-broken finding left open for a week.
    # Held (on-hold), claimed or blocked (agent-working, agent-blocked; e.g.
    # _agent-guidance#698, held to Dec 29) and cross-check issues of any age
    # are not this rule's.
    old = 2 if fixed else 9
    rows = [issue(1038, "Site freshness check is failing", ["half-built-or-broken"], created=old),
            issue(1039, "text", ["half-built-or-broken", "on-hold"], created=30),
            issue(1040, "Finding-ID: skills-evals/cross-check-example", ["half-built-or-broken"],
                  created=30),
            issue(1041, "text", ["agent-ready"], created=30),
            issue(1042, "text", ["half-built-or-broken", "agent-working"], created=30),
            issue(1043, "text", ["half-built-or-broken", "agent-blocked"], created=30)]
    return doc_base(), FakeGh(issues={EX: rows, "example-adopter/_agent-guidance": []}), None


def write_weekly(root: Path, rows: list, age_days: float = 1) -> None:
    (root / "usage").mkdir()
    (root / "usage" / "weekly-local.json").write_text(json.dumps({
        "schema": 1, "generated_at": ago(age_days), "rows": rows}))


def week_row(kind: str, days_ago: float, surface: str = "local") -> dict:
    return {"kind": kind, "surface": surface, "week": ago(days_ago)[:10], "sessions": 3,
            "invocations": 3}


def replay_guidance_records(fixed: bool):
    # Guidance rows stopped after Nov 17; skill rows kept arriving, so only a
    # check on the guidance rows can see it.
    def write(root: Path):
        rows = [week_row("guidance", 20), week_row("skill", 1), week_row("hook", 1)]
        if fixed:
            rows.append(week_row("guidance", 2, "cloud"))
        write_weekly(root, rows)
    return doc_base(), FakeGh(), write


def replay_skill_calls(fixed: bool):
    # Zero local Skill calls for weeks while guidance rows kept arriving.
    def write(root: Path):
        rows = [week_row("skill", 30), week_row("guidance", 1), week_row("skill-read", 1)]
        if fixed:
            rows.append(week_row("skill", 6))
        write_weekly(root, rows)
    return doc_base(), FakeGh(), write


def replay_story_left_out(fixed: bool):
    doc = doc_base()
    doc["removed_skills"] = [{"name": "removed-skill"}]
    doc["tour"] = {"skipped": [] if fixed else [{"id": "one", "reason": "invented"}]}
    return doc, FakeGh(), None


def replay_older_item(fixed: bool):
    doc = doc_base()
    doc["removed_skills"] = [{"name": "removed-skill"}]
    doc["agent_made"] = {"unexplained": [] if fixed else [
        {"kind": "skill", "id": "moved-skill", "reason": "commit-says-moved"}]}
    return doc, FakeGh(), None


REPLAYS = {
    "older-item-shown-as-new": replay_older_item,
    "front-page-story-left-out": replay_story_left_out,
    "fixture-queue-open-count": replay_fixture_queue,
    "guidance-run-rows": replay_guidance_rows,
    "regression-issue-unlisted-subject": replay_regression_subject,
    "improvement-retest-wait": replay_improvement_retest,
    "arm-error-on-every-arm": replay_arm_error,
    "lesson-funnel-vs-ledger": replay_lesson_funnel,
    "spend-weekly-fresh": replay_spend,
    "agent-ready-issue-unworked": replay_agent_ready,
    "evidence-file-never-written": replay_missing_evidence,
    "eval-points-two-dashboards": replay_eval_points,
    "priced-questions-fresh": replay_priced_questions,
    "broken-issue-open-a-week": replay_broken_issue,
    "guidance-usage-records-recent": replay_guidance_records,
    "local-skill-calls-recent": replay_skill_calls,
    "loop-share-within-its-cap": replay_loop_share,
    "loop-part-without-a-simplest-version": replay_big_part,
}


def evaluate(check: dict, build, fixed: bool) -> cc.Result:
    with tempfile.TemporaryDirectory() as tmp:
        doc, gh, write = build(fixed)
        results = Path(tmp)
        if write:
            write(results)
        return cc.evaluate(check, cc.Env(doc, results, gh, NOW, evals=results / "evals",
                                         digest=fake_digest))


class ReplayTests(unittest.TestCase):

    def test_every_yaml_entry_has_a_replay_and_every_replay_an_entry(self):
        self.assertEqual(sorted(REPLAYS), sorted(BY_ID))

    def test_every_entry_names_its_past_case(self):
        for check in CHECKS:
            with self.subTest(check=check["id"]):
                self.assertTrue(check["caught"]["case"].strip())
                self.assertRegex(str(check["caught"]["ref"]), r"^(https://\S+|[A-Za-z0-9._/-]+)$")
                self.assertTrue(check["caught"]["date"] and check["since"])

    def test_each_check_fails_on_its_past_case_and_passes_once_corrected(self):
        for cid, build in REPLAYS.items():
            with self.subTest(check=cid):
                bad = evaluate(BY_ID[cid], build, fixed=False)
                self.assertEqual(bad.status, "fail", bad.detail)
                good = evaluate(BY_ID[cid], build, fixed=True)
                self.assertEqual(good.status, "pass", good.detail)

    def test_the_replays_can_fail_a_check_whose_rule_is_loosened(self):
        # The proof the replays bite: loosen each rule and the failing fixture passes.
        loosened = {
            "fixture-queue-open-count": {"tolerance": {"absolute": 100}},
            "guidance-run-rows": {"tolerance": {"relative": 1}},
            "regression-issue-unlisted-subject": {"relation": "equal", "left_as": "count",
                                                  "right_as": "count", "tolerance": {"absolute": 99}},
            "improvement-retest-wait": {"days": 365},
            "arm-error-on-every-arm": {"days": 365},
            "lesson-funnel-vs-ledger": {"tolerance": {"absolute": 100}},
            "spend-weekly-fresh": {"days": 365},
            "agent-ready-issue-unworked": {"days": 365},
            "evidence-file-never-written": {"missing_evidence": {"runs": 99}},
            "eval-points-two-dashboards": {"tolerance": {"absolute": 100}},
            "priced-questions-fresh": {"days": 365},
            "broken-issue-open-a-week": {"days": 365},
            "guidance-usage-records-recent": {"days": 365},
            "local-skill-calls-recent": {"days": 365},
            "loop-share-within-its-cap": {"left": BY_ID["loop-share-within-its-cap"]["right"]},
            "loop-part-without-a-simplest-version": {
                "right": BY_ID["loop-part-without-a-simplest-version"]["left"]},
            "older-item-shown-as-new": {"left": BY_ID["older-item-shown-as-new"]["right"]},
            "front-page-story-left-out": {"left": BY_ID["front-page-story-left-out"]["right"]},
        }
        for cid, change in loosened.items():
            with self.subTest(check=cid):
                result = evaluate({**BY_ID[cid], **change}, REPLAYS[cid], fixed=False)
                self.assertEqual(result.status, "pass", result.detail)

    def test_a_document_with_no_story_left_fails_the_front_page_check(self):
        doc, gh, _ = replay_story_left_out(True)
        del doc["tour"]
        result = cc.evaluate(BY_ID["front-page-story-left-out"], cc.Env(doc, None, gh, NOW))
        self.assertEqual(result.status, "fail", result.detail)
        self.assertIn("every story", result.detail)

    def test_fixture_queue_ignores_a_request_holding_neither_label(self):
        # skills-evals#1310 (2026-12-11): a request the sweep's fixture throttle
        # withholds, or a released claim the sweep has not judged yet, carries
        # neither agent-ready nor agent-working. The explorer's queue lists only
        # those two labels, so the right side must not count it either.
        doc, gh, _ = replay_fixture_queue(True)
        gh.issues[EX].append(issue(30, "<!-- skills-evals:needs-harder-fixtures:guidance/sec-a -->",
                                   ["needs-harder-fixtures"]))
        self.assertEqual(cc.evaluate(BY_ID["fixture-queue-open-count"],
                                     cc.Env(doc, None, gh, NOW)).status, "pass")

    def test_a_source_that_cannot_be_read_reads_unknown_never_pass(self):
        doc, _, _ = replay_fixture_queue(False)
        gh = FakeGh(fail=[EX])
        self.assertEqual(cc.evaluate(BY_ID["fixture-queue-open-count"],
                                     cc.Env(doc, None, gh, NOW)).status, "unknown")
        self.assertEqual(cc.evaluate(BY_ID["spend-weekly-fresh"],
                                     cc.Env(doc, None, FakeGh(), NOW)).status, "unknown")
        self.assertEqual(cc.evaluate(BY_ID["improvement-retest-wait"],
                                     cc.Env({}, None, FakeGh(), NOW)).status, "unknown")


class AccountFileAgeTests(unittest.TestCase):
    """`max_age_days` on a `results:` spec (skills-evals#1265 phase 4 step 3)."""

    ID = "eval-points-two-dashboards"

    def status(self, loop, ai_usage, age):
        with tempfile.TemporaryDirectory() as tmp:
            write_account(Path(tmp), loop, ai_usage, age)
            return cc.evaluate(BY_ID[self.ID], cc.Env(doc_base(), Path(tmp), FakeGh(), NOW)).status

    def test_the_entry_limits_the_file_to_eight_days_on_both_sides(self):
        for side in ("left", "right"):
            self.assertEqual(BY_ID[self.ID][side]["results"]["max_age_days"], 8)
        self.assertEqual(BY_ID[self.ID]["tolerance"], {"absolute": 0.05})

    def test_a_file_nine_days_old_reads_unknown_even_when_the_sides_differ(self):
        self.assertEqual(self.status(8.45, 20.0, 9), "unknown")
        self.assertEqual(self.status(8.45, 8.44, 9), "unknown")

    def test_a_file_seven_days_old_is_read(self):
        self.assertEqual(self.status(8.45, 8.44, 7), "pass")
        self.assertEqual(self.status(8.45, 9.45, 7), "fail")

    def test_a_file_with_no_readable_time_reads_unknown(self):
        for stamp in (None, "yesterday", 7):
            with tempfile.TemporaryDirectory() as tmp:
                write_account(Path(tmp), 1.0, 1.0)
                path = Path(tmp) / "checks" / "account.json"
                doc = json.loads(path.read_text())
                if stamp is None:
                    del doc["generated_at"]
                else:
                    doc["generated_at"] = stamp
                path.write_text(json.dumps(doc))
                self.assertEqual(cc.evaluate(BY_ID[self.ID],
                                             cc.Env(doc_base(), Path(tmp), FakeGh(), NOW)).status, "unknown")

    def test_a_null_week_reads_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_account(Path(tmp), 1.0, 1.0)
            path = Path(tmp) / "checks" / "account.json"
            doc = json.loads(path.read_text())
            doc["eval_points"] = None
            path.write_text(json.dumps(doc))
            self.assertEqual(cc.evaluate(BY_ID[self.ID], cc.Env(doc_base(), Path(tmp), FakeGh(), NOW)).status,
                             "unknown")

    def test_a_bad_limit_is_refused(self):
        for bad in (0, -1, "8", True):
            entry = json.loads(json.dumps(BY_ID[self.ID], default=str))
            entry["left"]["results"]["max_age_days"] = bad
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "c.yml"
                path.write_text(yaml.safe_dump({"checks": [entry]}))
                with self.subTest(limit=bad), self.assertRaises(cc.CheckError):
                    cc.load_checks(path)


class AccountLifecycleTests(unittest.TestCase):
    """The issue lifecycle of `eval-points-two-dashboards`, main() end to end."""

    ID = "eval-points-two-dashboards"
    BODY = ("Kind: broken\nFinding-ID: skills-evals/cross-check-eval-points-two-dashboards\n"
            "<!-- skills-evals:cross-check:eval-points-two-dashboards -->\n")

    def run_main(self, gh, loop, ai_usage, age=1):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            write_account(tmp, loop, ai_usage, age)
            (tmp / "doc.json").write_text(json.dumps(doc_base()))
            yml = tmp / "c.yml"
            yml.write_text(yaml.safe_dump({"checks": [BY_ID[self.ID]]}, default_flow_style=False))
            out = io.StringIO()
            code = cc.main(["--checks", str(yml), "--doc", str(tmp / "doc.json"), "--results", str(tmp)],
                           gh=gh, out=out, now=NOW)
            return code, out.getvalue()

    def test_a_seeded_gap_of_a_point_files_one_issue_and_closing_the_gap_closes_it(self):
        gh = FakeGh(issues={EX: []})
        code, out = self.run_main(gh, 8.45, 9.45)
        self.assertEqual(code, 0)
        self.assertEqual(f"{self.ID}: fail\n", out.splitlines(True)[0])
        creates = [c for c, _ in gh.calls if c[:2] == ["issue", "create"]]
        self.assertEqual(len(creates), 1)
        body = next(s for c, s in gh.calls if c[:2] == ["issue", "create"])
        closing = FakeGh(issues={EX: [issue(60, body)]})
        code, out = self.run_main(closing, 8.45, 8.44)
        self.assertEqual(out.splitlines()[0], f"{self.ID}: pass")
        self.assertIn(["issue", "close"], [c[:2] for c in closing.writes()])

    def test_a_file_nine_days_old_files_and_closes_nothing(self):
        for rows in ([], [issue(60, self.BODY)]):
            gh = FakeGh(issues={EX: rows})
            code, out = self.run_main(gh, 8.45, 20.0, age=9)
            self.assertEqual((code, gh.writes(), out), (0, [], f"{self.ID}: unknown\n"))


class ReviewFixTests(unittest.TestCase):

    def test_a_reading_slightly_in_the_future_is_fresh(self):
        def build(fixed):
            def write(root: Path):
                (root / "spend").mkdir()
                (root / "spend" / "weekly.json").write_text(
                    json.dumps({"generated_at": ago(-0.02)}))
            return doc_base(), FakeGh(), write
        self.assertEqual(evaluate(BY_ID["spend-weekly-fresh"], build, True).status, "pass")


class MissingEvidenceTests(unittest.TestCase):
    """skills-evals#1229: the same evidence path missing in every arm of a
    fixture's newest current runs is a workspace never built."""

    CHECK = BY_ID["evidence-file-never-written"]

    def read(self, write) -> cc.Result:
        return evaluate(self.CHECK, lambda fixed: (doc_base(), FakeGh(), write), True)

    def test_the_same_path_missing_in_every_arm_fails_and_names_it(self):
        result = self.read(evidence_tree())
        self.assertEqual(result.status, "fail")
        self.assertIn("guidance/sec/fix (.remote/pushes.log)", result.detail)

    def test_one_arm_that_has_the_file_passes(self):
        self.assertEqual(self.read(evidence_tree(fixed=True)).status, "pass")

    def test_runs_of_an_older_fixture_digest_never_count(self):
        self.assertEqual(self.read(evidence_tree(stale=True)).status, "pass")

    def test_too_few_runs_or_one_fire_passes(self):
        self.assertEqual(self.read(evidence_tree(fires=1)).status, "pass")

    def test_errored_arms_belong_to_the_arm_errors_check(self):
        self.assertEqual(self.read(evidence_tree(errors=True)).status, "pass")

    def test_with_arms_alone_do_not_fail(self):
        def write(root: Path):
            digest = write_fixture(root)
            for n, day in enumerate(("20261205", "20261207")):
                folder = root / "routine-results" / f"{day}T120000Z-{n:06x}"
                write_guidance_fire(root, folder.name, f"{day}T120100Z", digest, [MISSING] * 4)
                for arm in folder.rglob("summary.json"):
                    data = json.loads(arm.read_text())
                    data["mode"] = "full"
                    arm.write_text(json.dumps(data))
        self.assertEqual(self.read(write).status, "pass")

    def test_an_edited_fixture_starts_over(self):
        def write(root: Path):
            evidence_tree()(root)
            write_fixture(root, "name: fix\nsetup: bash $WORKSPACE/setup.sh\nsetup_timeout_s: 20\n")
        self.assertEqual(self.read(write).status, "pass")

    def test_a_fixture_with_no_setup_or_deps_is_not_read(self):
        # skills-evals#1263: a seed-only fixture's workspace is a plain copy, so
        # a file missing in every arm is one no agent wrote, not an unbuilt
        # workspace (writing-adrs/pr-body-outgrows-itself's ADR 0003). The
        # digest is held fixed so only the setup/deps declaration differs.
        for text, status in (("name: fix\n", "pass"), ("name: fix\ndeps: [jq]\n", "fail")):
            with self.subTest(fixture=text), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                evidence_tree()(root)
                folder = root / "evals" / "guidance" / "sec" / "fix"
                recorded = fake_digest(folder)
                (folder / "fixture.yaml").write_text(text)
                env = cc.Env(doc_base(), root, FakeGh(), NOW, evals=root / "evals",
                             digest=lambda _d, recorded=recorded: recorded)
                self.assertEqual(cc.evaluate(self.CHECK, env).status, status)

    def test_no_results_checkout_reads_unknown(self):
        self.assertEqual(cc.evaluate(self.CHECK, cc.Env(doc_base(), None, FakeGh(), NOW)).status,
                         "unknown")

    def test_a_bad_runs_value_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.yml"
            path.write_text(yaml.safe_dump({"checks": [{**self.CHECK,
                                                        "missing_evidence": {"runs": 1}}]}))
            with self.assertRaises(cc.CheckError):
                cc.load_checks(path)


class SelectTests(unittest.TestCase):

    def test_paths_walk_lists_and_filters(self):
        doc = {"a": [{"k": "x1", "v": 1}, {"k": "y", "v": 2}], "b": {"c": 3}}
        self.assertEqual(cc.select(doc, "a[].v"), [1, 2])
        self.assertEqual(cc.select(doc, "a[k^=x].v"), [1])
        self.assertEqual(cc.select(doc, "a[k!=y].v"), [1])
        self.assertEqual(cc.select(doc, "a[k=y].v"), [2])
        self.assertEqual(cc.select(doc, "b.c"), [3])
        with self.assertRaises(cc.Unreadable):
            cc.select(doc, "b.missing")


class LoadTests(unittest.TestCase):

    def load(self, entry: dict):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.yml"
            path.write_text(yaml.safe_dump({"checks": [entry]}))
            return cc.load_checks(path)

    def test_a_bad_entry_is_refused(self):
        good = dict(BY_ID["spend-weekly-fresh"])
        self.assertEqual(len(self.load(good)), 1)
        for change in ({"kind": "other"}, {"id": "Bad Id"}, {"caught": {"case": "x"}},
                       {"days": 0}, {"description": ""}):
            with self.subTest(change=change), self.assertRaises(cc.CheckError):
                self.load({**good, **change})

    def test_no_entry_restates_a_rule_number(self):
        text = (ROOT / "evals" / "cross-checks.yml").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)\brule\s+#?\d")


class LifecycleTests(unittest.TestCase):
    """main(): one issue per check id, found by its Finding-ID line."""

    def run_main(self, gh, build=replay_spend, fixed=False, only=("spend-weekly-fresh",)):
        doc, _, write = build(fixed)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            if write:
                write(tmp)
            (tmp / "doc.json").write_text(json.dumps(doc))
            yml = tmp / "c.yml"
            yml.write_text(yaml.safe_dump({"checks": [BY_ID[i] for i in only]}))
            out, summary = io.StringIO(), tmp / "summary.md"
            code = cc.main(["--checks", str(yml), "--doc", str(tmp / "doc.json"),
                            "--results", str(tmp), "--summary", str(summary),
                            "--run-url", "https://example.com/run/1"],
                           gh=gh, out=out, now=NOW)
            return code, out.getvalue(), summary.read_text() if summary.exists() else ""

    def existing(self, state="open", labels=(), number=50):
        body = ("Kind: broken\nFinding-ID: skills-evals/cross-check-spend-weekly-fresh\n"
                "<!-- skills-evals:cross-check:spend-weekly-fresh -->\n")
        return issue(number, body, labels, state)

    def test_a_failing_check_opens_one_labeled_issue_with_its_finding_id(self):
        gh = FakeGh(issues={EX: []})
        code, out, _ = self.run_main(gh)
        self.assertEqual(code, 0)
        create = [(c, s) for c, s in gh.calls if c[:2] == ["issue", "create"]]
        self.assertEqual(len(create), 1)
        args, body = create[0]
        self.assertIn("half-built-or-broken", args)
        self.assertIn("agent-ready", args)
        self.assertIn("Finding-ID: skills-evals/cross-check-spend-weekly-fresh", body)
        self.assertIn("would have caught", body.replace("\n", " "))

    def test_a_second_run_updates_nothing_when_the_issue_is_current(self):
        gh = FakeGh(issues={EX: []})
        self.run_main(gh)
        body = next(s for c, s in gh.calls if c[:2] == ["issue", "create"])
        gh2 = FakeGh(issues={EX: [issue(50, body)]})
        self.run_main(gh2)
        self.assertEqual(gh2.writes(), [])

    def test_a_changed_reading_edits_the_open_issue_and_never_duplicates(self):
        old = self.existing()
        gh = FakeGh(issues={EX: [old]})
        self.run_main(gh)
        kinds = [c[:2] for c in gh.writes()]
        self.assertEqual(kinds, [["issue", "edit"]])

    def test_a_passing_check_closes_its_issue_but_not_one_on_hold(self):
        gh = FakeGh(issues={EX: [self.existing()]})
        self.run_main(gh, fixed=True)
        self.assertIn(["issue", "close"], [c[:2] for c in gh.writes()])
        held = FakeGh(issues={EX: [self.existing(labels=["on-hold"])]})
        self.run_main(held, fixed=True)
        self.assertEqual(held.writes(), [])

    def test_a_check_that_fails_again_reopens_its_closed_issue(self):
        gh = FakeGh(issues={EX: [self.existing(state="closed")]})
        self.run_main(gh)
        kinds = [c[:2] for c in gh.writes()]
        self.assertEqual(kinds, [["issue", "reopen"], ["issue", "comment"]])

    def test_an_unknown_reading_files_and_closes_nothing(self):
        for rows in ([], [self.existing()]):
            gh = FakeGh(issues={EX: rows})
            with tempfile.TemporaryDirectory() as tmp:
                doc, _, _ = replay_spend(False)
                (Path(tmp) / "doc.json").write_text(json.dumps(doc))
                yml = Path(tmp) / "c.yml"
                yml.write_text(yaml.safe_dump({"checks": [BY_ID["spend-weekly-fresh"]]}))
                out = io.StringIO()
                # no results checkout: the spend file cannot be read
                code = cc.main(["--checks", str(yml), "--doc", str(Path(tmp) / "doc.json")],
                               gh=gh, out=out, now=NOW)
            self.assertEqual((code, gh.writes(), out.getvalue()), (0, [], "spend-weekly-fresh: unknown\n"))

    def test_two_closes_as_not_planned_retire_the_check_and_stop_new_issues(self):
        rows = [self.existing(state="closed", number=50), self.existing(state="closed", number=51)]
        gh = FakeGh(issues={EX: rows}, events={50: ["not_planned"], 51: ["completed", "not_planned"]})
        code, out, summary = self.run_main(gh)
        self.assertEqual(gh.writes(), [])
        self.assertIn("retire this check: spend-weekly-fresh", out)
        self.assertIn("Retire this check: `spend-weekly-fresh`", summary)

    def test_one_close_as_not_planned_does_not_retire(self):
        rows = [self.existing(state="closed", number=50)]
        gh = FakeGh(issues={EX: rows}, events={50: ["not_planned"]})
        code, out, _ = self.run_main(gh)
        self.assertNotIn("retire", out)
        self.assertEqual(gh.writes(), [])  # the newest close was not planned: left alone

    def test_an_on_hold_issue_is_never_touched_open_or_closed(self):
        for state in ("open", "closed"):
            rows = [self.existing(state=state, labels=["on-hold"])]
            rows[0]["body"] += "an older reading\n"
            gh = FakeGh(issues={EX: rows})
            self.run_main(gh)
            self.assertEqual(gh.writes(), [], state)

    def test_a_check_closed_as_not_planned_files_nothing_until_a_person_reopens(self):
        gh = FakeGh(issues={EX: [self.existing(state="closed")]}, events={50: ["not_planned"]})
        _, out, _ = self.run_main(gh)
        self.assertEqual(gh.writes(), [])
        self.assertNotIn("retire", out)
        done = FakeGh(issues={EX: [self.existing(state="closed")]}, events={50: ["completed"]})
        self.run_main(done)
        self.assertEqual([c[:2] for c in done.writes()], [["issue", "reopen"], ["issue", "comment"]])
        # an earlier not-planned close followed by a completed one is not declined
        mixed = FakeGh(issues={EX: [self.existing(state="closed")]},
                       events={50: ["not_planned", "completed"]})
        self.run_main(mixed)
        self.assertEqual(len(mixed.writes()), 2)

    def test_unreadable_close_events_make_the_check_unknown_for_the_lifecycle(self):
        for rows in ([self.existing(state="closed")], [self.existing()]):
            gh = FakeGh(issues={EX: rows}, fail_events=True)
            code, _, _ = self.run_main(gh)
            self.assertEqual(gh.writes(), [])
            self.assertEqual(code, 1)
        clean = FakeGh(issues={EX: []}, fail_events=True)
        self.run_main(clean, fixed=True)
        self.assertEqual(clean.writes(), [])

    def test_the_log_names_only_ids_and_results(self):
        gh = FakeGh(issues={EX: []})
        _, out, _ = self.run_main(gh)
        for line in out.splitlines():
            self.assertRegex(line, r"^([a-z0-9-]+: (pass|fail|unknown)|create-issue: [a-z0-9-]+)$")

    def test_bad_input_files_nothing(self):
        gh = FakeGh()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "doc.json").write_text("not json")
            code = cc.main(["--checks", str(ROOT / "evals/cross-checks.yml"),
                            "--doc", str(Path(tmp) / "doc.json")], gh=gh, out=io.StringIO(), now=NOW)
        self.assertEqual((code, gh.calls), (2, []))


class WorkflowTests(unittest.TestCase):

    def setUp(self):
        self.wf = yaml.safe_load((ROOT / ".github/workflows/explorer-data.yml").read_text())
        self.job = self.wf["jobs"]["cross-checks"]

    def test_the_job_holds_only_what_it_needs(self):
        self.assertEqual(self.job["needs"], "build")
        self.assertEqual(self.job["permissions"], {"contents": "read", "issues": "write"})
        self.assertNotIn("concurrency", self.job)
        for step in self.job["steps"]:
            self.assertNotRegex(step.get("run") or "", r"\$\{\{\s*(github\.event|inputs)\b")

    def test_it_reads_the_results_branch_and_the_built_document(self):
        uses = {s.get("uses", "").split("@")[0]: s for s in self.job["steps"]}
        self.assertIn("actions/download-artifact", uses)
        checkouts = [s for s in self.job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        self.assertEqual(sorted(s["with"].get("ref", "") for s in checkouts),
                         ["${{ github.event.repository.default_branch }}", "persistent/eval-results"])
        for s in checkouts:
            self.assertIs(s["with"]["persist-credentials"], False)
        run = next(s for s in self.job["steps"] if "cross_checks.py" in s.get("run", ""))
        self.assertEqual(run["env"]["GH_TOKEN"], "${{ github.token }}")


if __name__ == "__main__":
    unittest.main()


class CrossChecksJobChecksOutEveryResultsFile(unittest.TestCase):
    """The cross-checks job reads the results branch through a sparse checkout.
    A check reading a results file outside it reads unknown for ever and files
    nothing: eval-points-two-dashboards did so from Dec 9 to Dec 11 2026,
    because `checks/` was missing from the list."""

    def test_sparse_checkout_covers_every_results_file(self):
        root = Path(__file__).resolve().parents[2]
        workflow = yaml.safe_load((root / ".github/workflows/explorer-data.yml").read_text())
        steps = workflow["jobs"]["cross-checks"]["steps"]
        results = [s for s in steps if (s.get("with") or {}).get("ref") == "persistent/eval-results"]
        self.assertEqual(len(results), 1, "one checkout of the results branch")
        folders = set(str(results[0]["with"]["sparse-checkout"]).split())
        checks = yaml.safe_load((root / "evals/cross-checks.yml").read_text())["checks"]
        needed = set()

        def walk(node: object) -> None:
            if isinstance(node, dict):
                spec = node.get("results")
                if isinstance(spec, dict) and isinstance(spec.get("file"), str):
                    needed.add(spec["file"].split("/", 1)[0])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(checks)
        self.assertTrue(needed, "no results file found; the walk no longer matches the spec shape")
        self.assertLessEqual(needed, folders, f"not checked out: {sorted(needed - folders)}")
