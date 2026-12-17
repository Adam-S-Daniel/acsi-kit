#!/usr/bin/env python3
"""Trace triggers (judgment loop, proposal 5; skills-evals#1297):
scripts/trace_triggers.py files one issue per part of the loop that earned a trace.

Pinned here: each trigger (merged pull requests in a part's files; a part's
cross-check issues opened or reopened again) fires at its count and not one
short; what does not count (bot, unmerged, before the last trace, another
part's files); the weekly cap, the start date and the days between traces;
the part whose trigger came first goes first; no second issue while one is
open (an on-hold one included); a missing config key fails descriptively; the
shipped map names every cross-check once and every skills-evals path it lists;
and the workflow job's shape.

Hermetic: synthetic data (example.com only), `gh` faked, the clock fixed.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import retire_skill  # noqa: E402
import trace_triggers as trc  # noqa: E402

SE = "example-adopter/skills-evals"
AG = "example-adopter/_agent-guidance"
BOT = retire_skill.ISSUE_AUTHOR
# Wednesday 2026-12-30 15:00 UTC = 10:00 Eastern; the week began Mon 2026-12-28.
NOW = dt.datetime(2026, 12, 30, 15, 0, 0, tzinfo=dt.timezone.utc)
PARTS = {
    "pa": {"name": "Part A", "cross_checks": ["check-a1", "check-a2"],
           "paths": {SE: ["scripts/a*.py", "harness/**"], AG: ["docs/routines/*.md"]}},
    "pb": {"name": "Part B", "cross_checks": ["check-b"], "paths": {SE: ["scripts/b.py"]}},
}
CONFIG = {"start_date": dt.date(2026, 12, 29), "max_per_week": 2, "merged_prs_threshold": 3,
          "cross_check_repeat": 2, "min_days_between_traces": 28, "parts": PARTS}
AFTER = "2026-12-29T10:00:00Z"  # after the start date (Dec 29 00:00 Eastern = 05:00Z)


def pr(number, merged=AFTER, login="someone", kind="User", updated=None):
    return {"number": number, "merged_at": merged, "updated_at": updated or merged or AFTER,
            "login": login, "type": kind}


def issue(number, kind, ident, state="open", created="2026-12-01T00:00:00Z", closed=None,
          labels=()):
    prefix = "trace" if kind == "trace" else "cross-check"
    return {"number": number, "body": f"Finding-ID: skills-evals/{prefix}-{ident}\n",
            "author": BOT, "state": state, "created_at": created, "closed_at": closed,
            "labels": list(labels)}


class FakeGh:
    """Answers the three listings by URL; records every call."""

    def __init__(self, issues=(), prs=None, files=None, events=None, unreadable=()):
        self.issues, self.prs, self.files = list(issues), prs or {}, files or {}
        self.events, self.unreadable, self.calls = events or {}, set(unreadable), []

    def __call__(self, args, stdin=None, token=None):
        self.calls.append((list(args), stdin))
        if args[0] != "api":
            return ""
        url = next(a for a in args[1:] if not a.startswith("--"))
        if "/labels?" in url:
            return "agent-ready\n"
        if url.startswith(f"repos/{SE}/issues?"):
            return "".join(json.dumps(i) + "\n" for i in self.issues)
        if "/events?" in url:
            number = int(url.split("/issues/")[1].split("/")[0])
            return "".join(json.dumps({"at": at}) + "\n" for at in self.events.get(number, []))
        repo = url.split("/")[1] + "/" + url.split("/")[2]
        if repo in self.unreadable:
            raise retire_skill.RetireError("gh api exited 1")
        if "/pulls?" in url:
            return "".join(json.dumps(p) + "\n" for p in self.prs.get(repo, []))
        if "/pulls/" in url:
            number = int(url.split("/pulls/")[1].split("/")[0])
            return "".join(json.dumps({"name": n, "was": w}) + "\n"
                           for n, w in self.files.get((repo, number), []))
        raise AssertionError(url)

    def listings(self):
        return [c for c in self.calls if c[0][0] == "api" and "/pulls?" in " ".join(c[0])]


def run(gh, config=CONFIG, now=NOW):
    issues = trc.fetch_issues(gh)
    return trc.plan(config, issues, trc.Reader(gh), now, None)


def creates(actions):
    return [a["finding"] for a in actions if a["action"] == "create-issue"]


def touching(path, *numbers, repo=SE):
    return {(repo, n): [(path, None)] for n in numbers}


class MergedPrs(unittest.TestCase):
    def three(self, **kw):
        prs = {SE: [pr(1), pr(2), pr(3)]}
        return FakeGh(prs=prs, files=touching("scripts/a1.py", 1, 2, 3), **kw)

    def test_fires_at_the_threshold(self):
        actions = run(self.three())
        self.assertEqual(creates(actions), ["skills-evals/trace-pa"])
        self.assertEqual(actions[0]["triggers"], ["merged-prs"])
        self.assertEqual(actions[0]["title"], "Trace pa: merged-prs")

    def test_one_short_does_not_fire(self):
        gh = FakeGh(prs={SE: [pr(1), pr(2)]}, files=touching("scripts/a1.py", 1, 2))
        self.assertEqual(run(gh), [])

    def test_counts_across_repositories(self):
        gh = FakeGh(prs={SE: [pr(1), pr(2)], AG: [pr(7)]},
                    files={**touching("harness/x/y.py", 1, 2), **touching("docs/routines/r.md", 7, repo=AG)})
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pa"])

    def test_another_parts_files_do_not_count(self):
        gh = FakeGh(prs={SE: [pr(1), pr(2), pr(3)]},
                    files={**touching("scripts/a1.py", 1, 2), **touching("README.md", 3)})
        self.assertEqual(run(gh), [])

    def test_a_glob_stays_inside_its_segment(self):
        gh = FakeGh(prs={SE: [pr(1), pr(2), pr(3)]}, files=touching("scripts/sub/a1.py", 1, 2, 3))
        self.assertEqual(run(gh), [])

    def test_a_pull_request_counts_once_per_part(self):
        many = [("scripts/a1.py", None), ("scripts/a2.py", None), ("harness/x.py", None)]
        gh = FakeGh(prs={SE: [pr(1), pr(2)]}, files={(SE, 1): many, (SE, 2): many})
        self.assertEqual(run(gh), [])

    def test_one_pull_request_can_count_toward_two_parts(self):
        both = [("scripts/a1.py", None), ("scripts/b.py", None)]
        gh = FakeGh(prs={SE: [pr(1), pr(2), pr(3)]}, files={(SE, n): both for n in (1, 2, 3)})
        self.assertEqual(sorted(creates(run(gh))), ["skills-evals/trace-pa", "skills-evals/trace-pb"])

    def test_a_renamed_file_counts_by_its_old_name(self):
        gh = FakeGh(prs={SE: [pr(1), pr(2), pr(3)]},
                    files={(SE, n): [("elsewhere/z.py", "scripts/a1.py")] for n in (1, 2, 3)})
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pa"])

    def test_bots_and_unmerged_pull_requests_do_not_count(self):
        prs = [pr(1), pr(2, login="dependabot[bot]", kind="Bot"), pr(3, login="x[bot]"),
               pr(4, merged=None, updated=AFTER)]
        gh = FakeGh(prs={SE: prs}, files=touching("scripts/a1.py", 1, 2, 3, 4))
        self.assertEqual(run(gh), [])

    def test_a_merge_before_the_start_date_does_not_count(self):
        before = "2026-12-29T04:59:59Z"  # Dec 28, 23:59 Eastern
        gh = FakeGh(prs={SE: [pr(1), pr(2), pr(3, merged=before)]},
                    files=touching("scripts/a1.py", 1, 2, 3))
        self.assertEqual(run(gh), [])
        on = "2026-12-29T05:00:00Z"
        gh = FakeGh(prs={SE: [pr(1), pr(2), pr(3, merged=on)]},
                    files=touching("scripts/a1.py", 1, 2, 3))
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pa"])

    def test_only_merges_after_the_last_trace_closed_count(self):
        closed = issue(9, "trace", "pa", "closed", closed="2026-11-20T00:00:00Z")
        old, new = "2026-11-19T00:00:00Z", "2026-12-20T00:00:00Z"
        prs = [pr(1, merged=old), pr(2, merged=old), pr(3, merged=new), pr(4, merged=new)]
        gh = FakeGh([closed], prs={SE: prs}, files=touching("scripts/a1.py", 1, 2, 3, 4))
        self.assertEqual(run(gh), [])
        prs.append(pr(5, merged=new))
        gh = FakeGh([closed], prs={SE: prs}, files=touching("scripts/a1.py", 1, 2, 3, 4, 5))
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pa"])

    def test_an_unreadable_repository_counts_as_none_and_is_named(self):
        gh = FakeGh(prs={SE: [pr(1), pr(2)], AG: [pr(7)]},
                    files={**touching("scripts/a1.py", 1, 2), **touching("docs/routines/r.md", 7, repo=AG)},
                    unreadable=[AG])
        reader = trc.Reader(gh)
        self.assertEqual(trc.plan(CONFIG, trc.fetch_issues(gh), reader, NOW, None), [])
        self.assertEqual(reader.unreadable, {AG})


class CrossChecks(unittest.TestCase):
    def test_opened_and_reopened_fire(self):
        issues = [issue(5, "cross-check", "check-a1", created="2026-12-29T12:00:00Z")]
        gh = FakeGh(issues, events={5: ["2026-12-30T01:00:00Z"]})
        actions = run(gh)
        self.assertEqual(creates(actions), ["skills-evals/trace-pa"])
        self.assertEqual(actions[0]["title"], "Trace pa: cross-check-repeat")

    def test_one_failure_does_not_fire(self):
        issues = [issue(5, "cross-check", "check-a1", created="2026-12-29T12:00:00Z")]
        self.assertEqual(run(FakeGh(issues)), [])

    def test_events_before_the_last_trace_do_not_count(self):
        issues = [issue(5, "cross-check", "check-a1", created="2026-11-01T00:00:00Z"),
                  issue(9, "trace", "pa", "closed", closed="2026-11-20T00:00:00Z")]
        # Opened and reopened before the trace closed: neither counts. One reopening after: short.
        gh = FakeGh(issues, events={5: ["2026-11-10T00:00:00Z", "2026-12-20T00:00:00Z"]})
        self.assertEqual(run(gh), [])
        gh = FakeGh(issues, events={5: ["2026-12-19T00:00:00Z", "2026-12-20T00:00:00Z"]})
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pa"])

    def test_two_checks_of_one_part_do_not_add_up(self):
        issues = [issue(5, "cross-check", "check-a1", created="2026-12-29T12:00:00Z"),
                  issue(6, "cross-check", "check-a2", created="2026-12-29T13:00:00Z")]
        self.assertEqual(run(FakeGh(issues)), [])

    def test_the_same_check_twice_among_several_fires(self):
        issues = [issue(5, "cross-check", "check-a1", created="2026-12-29T12:00:00Z"),
                  issue(6, "cross-check", "check-a2", created="2026-12-29T13:00:00Z")]
        gh = FakeGh(issues, events={6: ["2026-12-30T01:00:00Z"]})
        action = run(gh)[0]
        self.assertIn("`check-a2` (#6), `check-a2` (#6)", action["body"])

    def test_a_check_counts_toward_its_own_part_only(self):
        issues = [issue(5, "cross-check", "check-b", created="2026-12-29T12:00:00Z")]
        gh = FakeGh(issues, events={5: ["2026-12-30T01:00:00Z"]})
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pb"])

    def test_a_check_in_no_part_is_ignored(self):
        issues = [issue(5, "cross-check", "unmapped", created="2026-12-29T12:00:00Z"),
                  issue(6, "cross-check", "unmapped2", created="2026-12-29T13:00:00Z")]
        self.assertEqual(run(FakeGh(issues)), [])


class Lifecycle(unittest.TestCase):
    def fired(self, issues=(), **kw):
        prs = [pr(1, merged="2026-12-29T10:00:00Z"), pr(2, merged="2026-12-29T11:00:00Z"),
               pr(3, merged="2026-12-29T12:00:00Z")]
        return FakeGh(issues, prs={SE: prs}, files=touching("scripts/a1.py", 1, 2, 3), **kw)

    def test_no_second_issue_while_one_is_open(self):
        self.assertEqual(run(self.fired([issue(7, "trace", "pa")])), [])

    def test_an_on_hold_issue_is_left_alone(self):
        actions = run(self.fired([issue(7, "trace", "pa", labels=["on-hold"])]))
        self.assertEqual([(a["action"], a["issue"]) for a in actions], [("none", 7)])

    def test_days_between_traces(self):
        recent = issue(7, "trace", "pa", "closed", created="2026-12-01T00:00:00Z",
                       closed="2026-12-03T00:00:00Z")  # 27 days before NOW
        self.assertEqual(run(self.fired([recent])), [])
        old = issue(7, "trace", "pa", "closed", created="2026-12-01T00:00:00Z",
                    closed="2026-12-02T00:00:00Z")  # 28 days
        prs = [pr(n, merged=f"2026-12-29T1{n}:00:00Z") for n in range(3)]
        gh = FakeGh([old], prs={SE: prs}, files=touching("scripts/a1.py", 0, 1, 2))
        self.assertEqual(creates(run(gh)), ["skills-evals/trace-pa"])

    def test_before_the_start_date_nothing_is_filed_or_read(self):
        early = dt.datetime(2026, 12, 29, 4, 0, tzinfo=dt.timezone.utc)  # Dec 28, 23:00 ET
        gh = self.fired()
        actions = run(gh, now=early)
        self.assertEqual(creates(actions), [])
        self.assertEqual(gh.listings(), [])
        on = dt.datetime(2026, 12, 29, 5, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(creates(run(self.fired(), now=on)), ["skills-evals/trace-pa"])

    def test_weekly_cap_counts_trace_issues_of_any_state_this_week(self):
        both = [("scripts/a1.py", None), ("scripts/b.py", None)]
        prs = [pr(n, merged=f"2026-12-29T1{n}:00:00Z") for n in range(3)]
        files = {(SE, n): both for n in range(3)}
        filed = [issue(1, "trace", "other", "closed", created="2026-12-29T12:00:00Z",
                       closed="2026-12-29T13:00:00Z")]
        self.assertEqual(len(creates(run(FakeGh(filed, prs={SE: prs}, files=files)))), 1)
        last_week = [{**filed[0], "created_at": "2026-12-28T04:59:59Z"}]
        self.assertEqual(len(creates(run(FakeGh(last_week, prs={SE: prs}, files=files)))), 2)
        full = filed + [{**filed[0], "number": 2}]
        gh = FakeGh(full, prs={SE: prs}, files=files)
        self.assertEqual([a["action"] for a in run(gh)], ["none"])
        self.assertEqual(gh.listings(), [])

    def test_a_cross_check_issue_does_not_use_the_cap(self):
        filed = [issue(1, "cross-check", "unmapped", created="2026-12-29T12:00:00Z"),
                 issue(2, "cross-check", "unmapped2", created="2026-12-29T13:00:00Z")]
        self.assertEqual(creates(run(self.fired(filed))), ["skills-evals/trace-pa"])

    def test_the_earliest_trigger_goes_first_when_the_cap_holds_one(self):
        # Part pb's third merge came first (Dec 29), part pa's later (Dec 30).
        prs = [pr(1, merged="2026-12-29T10:00:00Z"), pr(2, merged="2026-12-29T11:00:00Z"),
               pr(3, merged="2026-12-29T12:00:00Z"), pr(4, merged="2026-12-30T10:00:00Z"),
               pr(5, merged="2026-12-30T11:00:00Z"), pr(6, merged="2026-12-30T12:00:00Z")]
        files = {**{(SE, n): [("scripts/b.py", None)] for n in (1, 2, 3)},
                 **{(SE, n): [("scripts/a1.py", None)] for n in (4, 5, 6)}}
        one_left = [issue(1, "trace", "older", "closed", created="2026-12-29T09:00:00Z",
                          closed="2026-12-29T09:30:00Z")]
        actions = run(FakeGh(one_left, prs={SE: prs}, files=files))
        self.assertEqual(creates(actions), ["skills-evals/trace-pb"])
        self.assertEqual([a["reason"] for a in actions if a["action"] == "none"],
                         ["the weekly cap holds it back"])

    def test_issue_text_follows_the_brief(self):
        action = run(self.fired())[0]
        self.assertEqual(action["labels"], ["agent-ready", "agent-authored"])
        body = action["body"]
        for text in ("Finding-ID: skills-evals/trace-pa", "<!-- skills-evals:trace:pa -->",
                     "Part A", "docs/judgment/trace-brief.md", "docs/judgment/check-brief.md",
                     "Opus subagent, medium effort, read-only", "Sonnet subagent, medium effort",
                     "`Refs` this issue", "never trace again from inside this issue",
                     f"{SE}#1"):
            self.assertIn(text, body)

    def test_other_issues_are_ignored(self):
        other = {**issue(7, "trace", "pa"), "body": "Finding-ID: skills-evals/diagnose-x-parked\n"}
        stranger = {**issue(8, "trace", "pa"), "author": "someone"}
        self.assertEqual(creates(run(self.fired([other, stranger]))), ["skills-evals/trace-pa"])


class Config(unittest.TestCase):
    FULL = {"start_date": "2026-12-29", "max_per_week": 2, "merged_prs_threshold": 3,
            "cross_check_repeat": 2, "min_days_between_traces": 28,
            "parts": {"pa": {"name": "A", "cross_checks": [], "paths": {SE: ["x/**"]}}}}

    def write(self, data):
        path = Path(tempfile.mkdtemp()) / "trace-parts.yml"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        return path

    def test_each_missing_key_fails_naming_it(self):
        for key in self.FULL:
            with self.subTest(key=key):
                part = {k: v for k, v in self.FULL.items() if k != key}
                with self.assertRaisesRegex(trc.TraceError, f"`{key}` is missing"):
                    trc.load_config(self.write(part))

    def test_each_missing_part_key_fails_naming_it(self):
        for key in ("name", "paths", "cross_checks"):
            with self.subTest(key=key):
                data = json.loads(json.dumps(self.FULL))
                del data["parts"]["pa"][key]
                with self.assertRaisesRegex(trc.TraceError, f"`pa` is missing `{key}`"):
                    trc.load_config(self.write(data))

    def test_bad_values_fail(self):
        for bad in ({"max_per_week": 0}, {"merged_prs_threshold": "x"}, {"start_date": "soon"},
                    {"min_days_between_traces": True}, {"parts": {}},
                    {"parts": {"pa": {"name": "A", "cross_checks": [], "paths": {SE: []}}}},
                    {"parts": {"pa": {"name": "A", "cross_checks": [], "paths": {"nope": ["x"]}}}},
                    {"parts": {"pa": {"name": "A", "cross_checks": [], "paths": {SE: ["/x"]}}}}):
            with self.subTest(bad=bad):
                with self.assertRaises(trc.TraceError):
                    trc.load_config(self.write({**self.FULL, **bad}))

    def test_a_cross_check_in_two_parts_fails(self):
        part = {"name": "A", "cross_checks": ["same"], "paths": {SE: ["x"]}}
        with self.assertRaisesRegex(trc.TraceError, "`same` is in both"):
            trc.load_config(self.write({**self.FULL, "parts": {"pa": part, "pb": part}}))

    def test_glob_syntax(self):
        match = lambda glob, name: bool(trc.glob_regex(glob).fullmatch(name))  # noqa: E731
        self.assertTrue(match("a/**", "a/b/c.py"))
        self.assertTrue(match("**/c.py", "c.py"))
        self.assertTrue(match("**/c.py", "a/b/c.py"))
        self.assertTrue(match("a/*.py", "a/b.py"))
        self.assertFalse(match("a/*.py", "a/b/c.py"))
        self.assertFalse(match("a/b?.py", "a/b/.py"))
        self.assertFalse(match("a.py", "axpy"))


class ShippedMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = trc.load_config(ROOT / "evals" / "trace-parts.yml")
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True,
                             text=True, check=False)
        cls.tracked = out.stdout.splitlines()

    def test_the_seven_parts_and_the_settings(self):
        self.assertEqual(list(self.config["parts"]), [f"p{i}" for i in range(1, 8)])
        self.assertEqual(self.config["parts"]["p5"]["name"], "Verdicts through to action")
        self.assertEqual(self.config["start_date"], dt.date(2026, 12, 29))
        self.assertEqual(self.config["max_per_week"], 2)
        self.assertEqual(self.config["cross_check_repeat"], 2)
        self.assertEqual(self.config["min_days_between_traces"], 28)

    def test_every_cross_check_is_in_exactly_one_part(self):
        checks = yaml.safe_load((ROOT / "evals" / "cross-checks.yml").read_text())["checks"]
        ids = sorted(c["id"] for c in checks)
        mapped = sorted(i for p in self.config["parts"].values() for i in p["cross_checks"])
        self.assertEqual(mapped, ids, "evals/trace-parts.yml: name the part of each cross-check")

    def test_every_skills_evals_glob_matches_a_tracked_file(self):
        if not self.tracked:
            self.skipTest("not a git checkout")
        for pid, part in self.config["parts"].items():
            for glob in part["paths"].get(SE, []):
                with self.subTest(part=pid, glob=glob):
                    rx = trc.glob_regex(glob)
                    self.assertTrue(any(rx.fullmatch(f) for f in self.tracked),
                                    f"{pid}: `{glob}` matches no file; update evals/trace-parts.yml")

    def test_no_skills_evals_file_is_in_two_parts(self):
        if not self.tracked:
            self.skipTest("not a git checkout")
        for name in self.tracked:
            owners = [pid for pid, p in self.config["parts"].items()
                      if trc.path_in_part(p, SE, name)]
            self.assertLessEqual(len(owners), 1, f"{name} is in {owners}")


class Main(unittest.TestCase):
    def go(self, gh, extra=(), config=None):
        out = io.StringIO()
        code = trc.main(["--config", str(config or ROOT / "evals" / "trace-parts.yml"), *extra],
                        gh=gh, out=out, now=NOW)
        return code, out.getvalue()

    def shipped_fired(self):
        prs = [pr(n, merged=f"2026-12-29T{10 + n // 6:02d}:{n % 6}0:00Z") for n in range(60)]
        return FakeGh(prs={SE: prs}, files={(SE, n): [("harness/gates.py", None)] for n in range(60)},
                      unreadable=[AG, "example-adopter/acsi-agentskills", "example-adopter/acsi-kit"])

    def test_files_the_issue_with_labels_and_body(self):
        gh = self.shipped_fired()
        code, out = self.go(gh)
        self.assertEqual(code, 0)
        create = [c for c in gh.calls if c[0][:2] == ["issue", "create"]]
        self.assertEqual(len(create), 1)
        args, stdin = create[0]
        self.assertIn("Trace p5: merged-prs", args)
        self.assertEqual([args[i + 1] for i, a in enumerate(args) if a == "--label"],
                         ["agent-ready", "agent-authored"])
        self.assertIn("Finding-ID: skills-evals/trace-p5", stdin)
        self.assertIn("create-issue: skills-evals/trace-p5", out)

    def test_dry_run_writes_nothing_and_names_unreadable_repositories(self):
        gh = self.shipped_fired()
        code, out = self.go(gh, ["--dry-run"])
        self.assertEqual(code, 0)
        self.assertFalse([c for c in gh.calls if c[0][0] != "api"])
        report = json.loads(out)
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["unreadable_repos"],
                         sorted([AG, "example-adopter/acsi-agentskills", "example-adopter/acsi-kit"]))
        self.assertEqual([a["title"] for a in report["actions"]], ["Trace p5: merged-prs"])

    def test_a_missing_config_key_is_exit_2(self):
        path = Path(tempfile.mkdtemp()) / "c.yml"
        path.write_text("start_date: 2026-12-29\n", encoding="utf-8")
        self.assertEqual(self.go(FakeGh(), config=path)[0], 2)

    def test_a_gh_failure_listing_issues_is_exit_1(self):
        def boom(args, stdin=None, token=None):
            raise retire_skill.RetireError("gh api exited 1")
        self.assertEqual(trc.main([], gh=boom, out=io.StringIO(), now=NOW), 1)


class Workflow(unittest.TestCase):
    def test_the_job_runs_the_script_with_cross_checks_permissions(self):
        wf = yaml.safe_load((ROOT / ".github/workflows/explorer-data.yml").read_text())
        job = wf["jobs"]["trace-triggers"]
        self.assertEqual(job["permissions"], wf["jobs"]["cross-checks"]["permissions"])
        self.assertNotIn("concurrency", job)
        runs = "\n".join(s.get("run", "") for s in job["steps"])
        self.assertIn("scripts/trace_triggers.py --config evals/trace-parts.yml", runs)
        checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
        self.assertIs(checkout["with"]["persist-credentials"], False)


if __name__ == "__main__":
    unittest.main()
