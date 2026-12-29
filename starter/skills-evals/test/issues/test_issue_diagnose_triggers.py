#!/usr/bin/env python3
"""Diagnose triggers (judgment loop, proposal 4; skills-evals#1296):
scripts/diagnose_triggers.py files one issue per subject in a trigger's state.

Pinned here: each trigger (parked, cannot-discriminate, unused) fires on a
matching fixture and not on a near miss; the weekly cap and the start date;
the oldest-stuck subject first; no second issue for a Finding-ID (open, or
closed unless the script closed it for leaving the state); close-on-leave; the
owner's `on-hold`; a missing config key fails descriptively; and the workflow
job's shape.

Hermetic: synthetic data (example.com only), `gh` faked, the clock fixed.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import diagnose_triggers as dgn  # noqa: E402
import retire_skill  # noqa: E402

# Wednesday 2026-12-30 15:00 UTC; the week began Mon 2026-12-28.
NOW = dt.datetime(2026, 12, 30, 15, 0, 0, tzinfo=dt.timezone.utc)
CONFIG = {"start_date": dt.date(2026, 12, 29), "max_per_week": 3, "parked_days": 28}
BOT = retire_skill.ISSUE_AUTHOR


def skill(name, verdict=None, began=None, use_by=None):
    decisions = [{"fixture": None, "model": "m", "current": True, "from": began,
                  "to": began, "class": "x", "decided": None, "pair": None}] if began else []
    return {"name": name, "verdict": verdict, "decisions": decisions, "use_by": use_by}


def section(sid, verdict=None, began=None):
    return {**skill(sid, verdict, began), "id": sid}


def doc(skills=(), sections=()):
    return {"skills": list(skills), "guidance": {"sections": list(sections), "removed": []}}


def issue(number, key, trigger, state="open", labels=(), created="2026-12-01T00:00:00Z",
          body=None):
    text = body if body is not None else (
        f"Finding-ID: skills-evals/diagnose-{key}-{trigger}\n")
    return {"number": number, "body": text, "author": BOT, "state": state,
            "created_at": created, "labels": list(labels)}


class FakeGh:
    def __init__(self, issues=()):
        self.issues, self.calls = list(issues), []

    def __call__(self, args, stdin=None, token=None):
        self.calls.append((list(args), stdin))
        if args[0] == "api" and "/labels?" in args[2]:
            return "agent-ready\n"
        if args[0] == "api":
            return "".join(json.dumps(i) + "\n" for i in self.issues)
        return ""


def run(document, issues=(), config=CONFIG, now=NOW):
    return dgn.plan(document, list(map(_parsed, issues)), config, now, None)


def _parsed(i):
    return {**i, "created_at": dt.datetime.fromisoformat(i["created_at"].replace("Z", "+00:00"))}


def creates(actions):
    return [a["finding"] for a in actions if a["action"] == "create-issue"]


OLD = "2026-11-01"  # 59 days before NOW
NEAR = "2026-12-03"  # 27 days before NOW
EDGE = "2026-12-02"  # 28 days: not more than 28
DUE = {"state": "due", "removable_from": "2026-12-07"}


class Triggers(unittest.TestCase):
    def test_parked_fires_past_the_age(self):
        self.assertEqual(creates(run(doc([skill("alpha", "insufficient", OLD)]))),
                         ["alpha-parked"])

    def test_parked_near_misses(self):
        for began in (NEAR, EDGE, None):
            with self.subTest(began=began):
                self.assertEqual(creates(run(doc([skill("alpha", "insufficient", began)]))), [])
        self.assertEqual(creates(run(doc([skill("alpha", "keep", OLD)]))), [])

    def test_state_begins_at_the_earliest_current_cell(self):
        entry = skill("alpha", "insufficient", NEAR)
        entry["decisions"] += [{**entry["decisions"][0], "from": OLD},
                               {**entry["decisions"][0], "from": "2020-01-01", "current": False}]
        self.assertEqual(creates(run(doc([entry]))), ["alpha-parked"])

    def test_no_current_cell_dates_from_the_newest_run(self):
        # skills-evals#1296, Dec 29: subjects whose cells were all stale
        # (current: false) never read parked, however long untested.
        def stale(*days):
            entry = skill("alpha", "insufficient")
            entry["decisions"] = [{"fixture": None, "model": "m", "current": False,
                                   "from": d, "to": d, "class": "insufficient",
                                   "decided": None, "pair": None} for d in days]
            return entry
        self.assertEqual(creates(run(doc([stale("2020-01-01", OLD)]))), ["alpha-parked"])
        # A stale cell that ran recently: not parked yet.
        self.assertEqual(creates(run(doc([stale("2020-01-01", NEAR)]))), [])
        # A current cell wins over stale ones, even an older stale one.
        entry = stale("2020-01-01")
        entry["decisions"].append({**entry["decisions"][0], "from": NEAR, "to": NEAR,
                                   "current": True})
        self.assertEqual(creates(run(doc([entry]))), [])

    def test_cannot_discriminate_fires_for_skill_and_section(self):
        got = creates(run(doc([skill("alpha", "cannot-discriminate")],
                              [section("beta-one", "cannot-discriminate")])))
        self.assertEqual(sorted(got), ["alpha-cannot-discriminate",
                                       "guidance-beta-one-cannot-discriminate"])
        self.assertEqual(creates(run(doc([skill("alpha", "ceiling")]))), [])

    def test_unused_fires_on_due_only(self):
        self.assertEqual(creates(run(doc([skill("alpha", "keep", use_by=DUE)]))),
                         ["alpha-unused"])
        for state in ("date", "exempt", "unknown", "not-at-pace", "local-only"):
            with self.subTest(state=state):
                entry = skill("alpha", "keep", use_by={"state": state})
                self.assertEqual(creates(run(doc([entry]))), [])
        self.assertEqual(creates(run(doc([skill("alpha", "keep", use_by=None)]))), [])

    def test_issue_text_follows_the_brief(self):
        action = run(doc([skill("alpha", "insufficient", OLD)]))[0]
        self.assertEqual(action["title"], "Diagnose alpha: parked")
        self.assertEqual(action["labels"], ["agent-ready", "agent-authored"])
        body = action["body"]
        self.assertIn("Finding-ID: skills-evals/diagnose-alpha-parked", body)
        self.assertIn("<!-- skills-evals:diagnose:alpha-parked -->", body)
        for cause in dgn.CAUSES:
            self.assertIn(f"- {cause}", body)
        self.assertIn("never decides keep or remove", body)


class Cap(unittest.TestCase):
    def many(self, n):
        return doc([skill(f"s{i}", "insufficient", f"2026-10-{i + 1:02d}") for i in range(n)])

    def test_weekly_cap_and_oldest_first(self):
        got = creates(run(self.many(5)))
        self.assertEqual(got, ["s0-parked", "s1-parked", "s2-parked"])

    def test_issues_filed_this_week_count_any_state(self):
        filed = [issue(1, "x", "parked", "closed", created="2026-12-28T06:00:00Z"),
                 issue(2, "y", "unused", "open", created="2026-12-29T12:00:00Z")]
        self.assertEqual(creates(run(self.many(5), filed)), ["s0-parked"])

    def test_last_week_does_not_count(self):
        # Sunday 23:59 UTC is still last week; Monday 00:00 starts the new one.
        filed = [issue(1, "x", "parked", created="2026-12-27T23:59:59Z"),
                 issue(2, "y", "parked", created="2026-12-27T23:59:59Z"),
                 issue(3, "z", "parked", created="2026-12-27T23:59:59Z")]
        self.assertEqual(len(creates(run(self.many(5), filed))), 3)
        edge = [{**filed[0], "created_at": "2026-12-28T00:00:00Z", "number": n}
                for n in (4, 5, 6)]
        self.assertEqual(creates(run(self.many(5), edge)), [])

    def test_no_issue_before_the_start_date(self):
        early = dt.datetime(2026, 12, 28, 23, 0, tzinfo=dt.timezone.utc)  # Dec 28, 23:00 UTC
        self.assertEqual(creates(run(self.many(2), now=early)), [])
        on = dt.datetime(2026, 12, 29, 0, 0, tzinfo=dt.timezone.utc)  # Dec 29, 00:00 UTC
        self.assertEqual(len(creates(run(self.many(2), now=on))), 2)

    def test_week_start_is_monday_midnight_utc_in_every_season(self):
        summer = dt.datetime(2026, 7, 15, 12, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(dgn.week_start(summer).astimezone(dt.timezone.utc),
                         dt.datetime(2026, 7, 13, 0, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(dgn.week_start(NOW).astimezone(dt.timezone.utc),
                         dt.datetime(2026, 12, 28, 0, 0, tzinfo=dt.timezone.utc))


class Lifecycle(unittest.TestCase):
    D = doc([skill("alpha", "insufficient", OLD)])

    def test_no_duplicate_while_open(self):
        self.assertEqual(run(self.D, [issue(7, "alpha", "parked")]), [])

    def test_closed_issue_blocks_a_new_one(self):
        self.assertEqual(creates(run(self.D, [issue(7, "alpha", "parked", "closed")])), [])

    def test_a_left_state_close_allows_a_new_one(self):
        body = "Finding-ID: skills-evals/diagnose-alpha-parked\n\nLeft-state: 2026-12-01T00:00:00Z\n"
        self.assertEqual(creates(run(self.D, [issue(7, "alpha", "parked", "closed", body=body)])),
                         ["alpha-parked"])

    def test_close_when_the_subject_left(self):
        left = doc([skill("alpha", "keep", OLD)])
        actions = run(left, [issue(7, "alpha", "parked")])
        self.assertEqual([a["action"] for a in actions], ["close-issue"])
        self.assertIn("Left-state:", actions[0]["body"])
        cmds = [c[1:3] for c in dgn.commands(actions[0])]
        self.assertEqual(cmds, [["issue", "edit"], ["issue", "comment"], ["issue", "close"]])
        self.assertIn("completed", dgn.commands(actions[0])[2])

    def test_close_when_the_subject_is_gone(self):
        actions = run(doc(), [issue(7, "alpha", "unused")])
        self.assertEqual([a["action"] for a in actions], ["close-issue"])

    def test_on_hold_is_never_closed(self):
        actions = run(doc([skill("alpha", "keep")]), [issue(7, "alpha", "parked",
                                                              labels=["on-hold"])])
        self.assertEqual([a["action"] for a in actions], ["none"])

    def test_other_issues_are_ignored(self):
        other = issue(7, "x", "y", body="Finding-ID: skills-evals/cross-check-abc\n")
        self.assertEqual(run(doc(), [other]), [])

    def test_a_still_matching_open_issue_is_kept(self):
        self.assertEqual(run(self.D, [issue(7, "alpha", "parked")]), [])


class Config(unittest.TestCase):
    def write(self, data):
        tmp = tempfile.mkdtemp()
        path = Path(tmp) / "diagnose.yml"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return path

    def test_the_shipped_file_loads(self):
        cfg = dgn.load_config(ROOT / "evals" / "diagnose.yml")
        self.assertEqual(cfg["start_date"], dt.date(2026, 12, 29))
        self.assertEqual(cfg["max_per_week"], 3)

    def test_each_missing_key_fails_naming_it(self):
        full = {"start_date": "2026-12-29", "max_per_week": 3, "parked_days": 28}
        for key in full:
            with self.subTest(key=key):
                part = {k: v for k, v in full.items() if k != key}
                with self.assertRaisesRegex(dgn.DiagnoseError, f"`{key}` is missing"):
                    dgn.load_config(self.write(part))

    def test_bad_values_fail(self):
        for bad in ({"max_per_week": 0}, {"parked_days": "x"}, {"start_date": "soon"}):
            with self.subTest(bad=bad):
                data = {"start_date": "2026-12-29", "max_per_week": 3, "parked_days": 28, **bad}
                with self.assertRaises(dgn.DiagnoseError):
                    dgn.load_config(self.write(data))


class Main(unittest.TestCase):
    def go(self, document, issues=(), extra=()):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "latest.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        gh, out = FakeGh(issues), io.StringIO()
        code = dgn.main(["--doc", str(path), "--config", str(ROOT / "evals" / "diagnose.yml"),
                         *extra], gh=gh, out=out, now=NOW)
        return code, gh, out.getvalue()

    def test_files_the_issue_with_labels_and_body(self):
        code, gh, out = self.go(doc([skill("alpha", "insufficient", OLD)]))
        self.assertEqual(code, 0)
        create = [c for c in gh.calls if c[0][:2] == ["issue", "create"]]
        self.assertEqual(len(create), 1)
        args, stdin = create[0]
        self.assertIn("Diagnose alpha: parked", args)
        self.assertEqual([args[i + 1] for i, a in enumerate(args) if a == "--label"],
                         ["agent-ready", "agent-authored"])
        self.assertIn("Finding-ID: skills-evals/diagnose-alpha-parked", stdin)
        self.assertIn("create-issue: alpha-parked", out)

    def test_dry_run_writes_nothing(self):
        code, gh, _ = self.go(doc([skill("alpha", "insufficient", OLD)]), extra=["--dry-run"])
        self.assertEqual(code, 0)
        self.assertFalse([c for c in gh.calls if c[0][0] != "api"])

    def test_a_malformed_document_is_exit_2(self):
        code, _, _ = self.go({"skills": []})
        self.assertEqual(code, 2)

    def test_a_gh_failure_is_exit_1(self):
        def boom(args, stdin=None, token=None):
            raise retire_skill.RetireError("gh api exited 1")
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "latest.json"
        path.write_text(json.dumps(doc()), encoding="utf-8")
        self.assertEqual(dgn.main(["--doc", str(path), "--config",
                                   str(ROOT / "evals" / "diagnose.yml")],
                                  gh=boom, out=io.StringIO(), now=NOW), 1)


class Workflow(unittest.TestCase):
    def test_the_job_runs_the_script_with_cross_checks_permissions(self):
        wf = yaml.safe_load((ROOT / ".github/workflows/explorer-data.yml").read_text())
        job = wf["jobs"]["diagnose-triggers"]
        self.assertEqual(job["needs"], "build")
        self.assertEqual(job["permissions"], wf["jobs"]["cross-checks"]["permissions"])
        runs = "\n".join(s.get("run", "") for s in job["steps"])
        self.assertIn("scripts/diagnose_triggers.py", runs)


if __name__ == "__main__":
    unittest.main()
