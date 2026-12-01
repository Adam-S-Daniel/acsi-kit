#!/usr/bin/env python3
"""Each `loaded-copy` alert files its own issue (2026-11-28).

The alert (#562) was dashboard-only, and platform-release-and-bump's stale
cloud copy went unacted for days. scripts/copy_alert_issues.py files,
reopens or closes one `half-built-or-broken` issue per skill and surface.
Pinned here: the issue format, that an unknown surface never closes one, the
owner's hold, bad input filing nothing, and the workflow job's shape.

Hermetic: synthetic documents, `gh` faked, invented skill names.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import copy_alert_issues as cai  # noqa: E402
import retire_skill  # noqa: E402

STAMP = "2026-11-28T12:00:00Z"


def alert(name="example-skill", surface="cloud", loaded="aaaaaaaaaaaa", main="bbbbbbbbbbbb"):
    return {"kind": "loaded-copy", "subject": "skill", "name": name, "surface": surface,
            "loaded": loaded, "main": main}


def doc(alerts=(), skills=None):
    if skills is None:
        skills = [{"name": "example-skill",
                   "copies": {"alert": {"cloud": bool(alerts), "local": None}}}]
    return {"generated_at": STAMP, "alerts": list(alerts), "skills": skills}


def held(fixture="evals/example-skill/fx-one", model="claude-sonnet-5-5", reason="no context"):
    return {"kind": "not-schedulable", "subject": "skill", "name": "example-skill",
            "model": model, "fixture": fixture, "reason": reason}


def held_issue(number, fixture="evals/example-skill/fx-one", state="open", labels=()):
    return {"number": number, "state": state, "labels": list(labels),
            "body": f"Kind: broken\n{cai.held_marker(fixture)}\n\ntext\n"}


def issue(number, name="example-skill", surface="cloud", state="open", labels=()):
    return {"number": number, "state": state, "labels": list(labels),
            "body": f"Kind: broken\n{cai.marker(name, surface)}\n\ntext\n"}


class FakeGh:
    def __init__(self, issues, fail=False):
        self.issues, self.calls, self.fail = issues, [], fail

    def __call__(self, args, stdin=None, token=None):
        self.calls.append((args, stdin))
        if args[0] == "api" and "/labels" in args[2]:
            return "half-built-or-broken"
        if args[0] == "api":
            return "\n".join(json.dumps({**i, "author": retire_skill.ISSUE_AUTHOR})
                             for i in self.issues)
        if self.fail and args[0] == "issue":
            raise retire_skill.RetireError("boom")
        return ""


class CopyAlertIssueTests(unittest.TestCase):

    def run_it(self, document, issues, *extra, fail=False):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "latest.json"
            path.write_text(document if isinstance(document, str) else json.dumps(document),
                            encoding="utf-8")
            gh, out = FakeGh(issues, fail), io.StringIO()
            with contextlib.redirect_stderr(io.StringIO()):
                code = cai.main(["--doc", str(path), *extra], gh=gh, out=out)
        writes = [args[:3] if args[1] in ("reopen", "close", "comment") else args[:2]
                  for args, _ in gh.calls if args[0] == "issue"]
        return code, writes, gh.calls

    def test_a_new_alert_opens_one_issue_in_the_audits_format(self):
        code, writes, calls = self.run_it(doc([alert()]), [], "--run-url",
                                          "https://example.com/run/1")
        self.assertEqual((code, writes), (0, [["issue", "create"]]))
        args, body = next(c for c in calls if c[0][:2] == ["issue", "create"])
        self.assertEqual(args[args.index("--title") + 1],
                         "Loaded copy: cloud sessions load an old copy of example-skill")
        self.assertEqual(args[args.index("--label") + 1], "half-built-or-broken")
        lines = body.splitlines()
        self.assertEqual(lines[:4], ["Kind: broken", "Severity: medium",
                                     "Finding-ID: skills-evals/loaded-copy-example-skill-cloud",
                                     "<!-- skills-evals:loaded-copy:example-skill:cloud -->"])
        for text in ("`aaaaaaaaaaaa`", "`bbbbbbbbbbbb`", "Recommendation: fix", "skills.lock",
                     STAMP, "https://example.com/run/1"):
            self.assertIn(text, body)

    def test_an_open_issue_stands_and_a_closed_one_reopens(self):
        self.assertEqual(self.run_it(doc([alert()]), [issue(5)])[:2], (0, []))
        self.assertEqual(self.run_it(doc([alert()]), [issue(5, state="closed")])[1],
                         [["issue", "reopen", "5"], ["issue", "comment", "5"]])

    def test_a_cleared_alert_closes_only_when_the_surface_reads_clean(self):
        self.assertEqual(self.run_it(doc([]), [issue(5)])[1],
                         [["issue", "comment", "5"], ["issue", "close", "5"]])
        stale_source = doc([], [{"name": "example-skill", "copies": {
            "alert": {"cloud": None}, "loaded": [{"surface": "cloud", "digest": "a" * 12}]}}])
        self.assertEqual(self.run_it(stale_source, [issue(5)])[1], [])
        # The old uses left the window and none came since: nothing stale is loaded.
        no_uses = doc([], [{"name": "example-skill", "copies": {
            "alert": {"cloud": None}, "loaded": [{"surface": "local", "digest": "a" * 12}]}}])
        self.assertEqual(self.run_it(no_uses, [issue(5)])[1],
                         [["issue", "comment", "5"], ["issue", "close", "5"]])
        no_copies = doc([], [{"name": "example-skill", "copies": None}])
        self.assertEqual(self.run_it(no_copies, [issue(5)])[1], [])
        # A skill the document no longer lists is gone, so its issue closes.
        self.assertEqual(self.run_it(doc([], []), [issue(5)])[1],
                         [["issue", "comment", "5"], ["issue", "close", "5"]])
        # The owner's hold keeps it open.
        self.assertEqual(self.run_it(doc([]), [issue(5, labels=["on-hold"])])[1], [])

    def test_a_healed_surface_closes_its_issue(self):
        # The auto-heal (the owner, 2026-11-29): the fix is delivered and the old
        # copy is only aging out, so the alert left the document and the
        # issue closes; an unhealed true alert with no alert row stays open.
        for reason in ("usage", "delivery"):
            with self.subTest(reason):
                healed = doc([], [{"name": "example-skill", "copies": {
                    "alert": {"cloud": True}, "healed": {"cloud": reason},
                    "loaded": [{"surface": "cloud", "digest": "a" * 12}]}}])
                code, writes, calls = self.run_it(healed, [issue(5)])
                self.assertEqual(writes, [["issue", "comment", "5"], ["issue", "close", "5"]])
                comment = next(body for a, body in calls if a[:2] == ["issue", "comment"])
                self.assertIn("healed", comment)
        unhealed = doc([], [{"name": "example-skill", "copies": {
            "alert": {"cloud": True}, "healed": {"cloud": None},
            "loaded": [{"surface": "cloud", "digest": "a" * 12}]}}])
        self.assertEqual(self.run_it(unhealed, [issue(5)])[1], [])

    def test_another_markers_issue_is_not_this_scripts(self):
        other = {"number": 9, "state": "open", "labels": [],
                 "body": "<!-- skills-evals:fixture-queue:x -->\n"}
        self.assertEqual(self.run_it(doc([]), [other])[1], [])

    def test_bad_input_files_and_closes_nothing(self):
        for bad in ("not json", json.dumps({"alerts": []}),
                    json.dumps(doc([alert(loaded="g" * 12)])),
                    json.dumps(doc([alert(name="../x")])),
                    json.dumps(doc([alert(surface="web")]))):
            with self.subTest(bad=bad[:40]):
                code, writes, _ = self.run_it(bad, [issue(5)])
                self.assertEqual((code, writes), (2, []))

    def test_a_failed_write_is_exit_1(self):
        self.assertEqual(self.run_it(doc([alert()]), [], fail=True)[0], 1)

    def test_dry_run_writes_nothing(self):
        code, writes, _ = self.run_it(doc([alert()]), [], "--dry-run")
        self.assertEqual((code, writes), (0, []))


class HeldFixtureIssueTests(unittest.TestCase):
    """A not-schedulable alert files one agent-ready issue per held fixture."""

    run_it = CopyAlertIssueTests.run_it

    def test_one_issue_per_fixture_with_the_workers_label(self):
        alerts = [held(), held(model="claude-opus-5-5")]
        code, writes, calls = self.run_it(doc(alerts), [])
        self.assertEqual((code, writes), (0, [["issue", "create"]]))
        args, body = next(c for c in calls if c[0][:2] == ["issue", "create"])
        labels = [args[i + 1] for i, a in enumerate(args) if a == "--label"]
        self.assertEqual(labels, ["half-built-or-broken", "agent-ready"])
        self.assertEqual(args[args.index("--title") + 1],
                         "Not being evaluated: evals/example-skill/fx-one is held (no context)")
        self.assertEqual(body.splitlines()[:4], [
            "Kind: broken", "Severity: medium",
            "Finding-ID: skills-evals/not-schedulable-evals-example-skill-fx-one",
            "<!-- skills-evals:not-schedulable:evals/example-skill/fx-one -->"])
        self.assertIn("contextualize_fixtures.py", body)
        self.assertIn("guidance_revision", self.run_it(doc([held(reason="null pin")]), [])[2][-1][1])

    def test_the_finding_id_is_the_alerts(self):
        self.assertEqual(cai.finding_id(held()),
                         "skills-evals/not-schedulable-evals-example-skill-fx-one")
        self.assertEqual(cai.finding_id(alert()), "skills-evals/loaded-copy-example-skill-cloud")
        self.assertIsNone(cai.finding_id({"kind": "retire"}))

    def test_open_stands_closed_reopens_and_cleared_closes(self):
        self.assertEqual(self.run_it(doc([held()]), [held_issue(4)])[:2], (0, []))
        self.assertEqual(self.run_it(doc([held()]), [held_issue(4, state="closed")])[1],
                         [["issue", "reopen", "4"], ["issue", "comment", "4"]])
        self.assertEqual(self.run_it(doc([]), [held_issue(4)])[1],
                         [["issue", "comment", "4"], ["issue", "close", "4"]])
        self.assertEqual(self.run_it(doc([]), [held_issue(4, labels=["on-hold"])])[1], [])

    def test_a_bad_held_alert_files_and_closes_nothing(self):
        for bad in (held(fixture="evals/../x"), held(fixture="elsewhere/x"),
                    held(reason="private, paused"), {**held(), "name": "a b"}):
            with self.subTest(bad=bad):
                code, writes, _ = self.run_it(doc([bad]), [held_issue(4)])
                self.assertEqual((code, writes), (2, []))


class WorkflowTests(unittest.TestCase):

    def test_the_job_reads_the_built_document_and_holds_issues_write(self):
        wf = yaml.safe_load((ROOT / ".github/workflows/explorer-data.yml").read_text())
        job = wf["jobs"]["copy-alerts"]
        self.assertEqual(job["needs"], "build")
        self.assertEqual(job["permissions"], {"contents": "read", "issues": "write"})
        self.assertNotIn("concurrency", job)
        checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
        self.assertIs(checkout["with"]["persist-credentials"], False)
        download = next(s for s in job["steps"]
                        if s.get("uses", "").startswith("actions/download-artifact@"))
        self.assertEqual(download["with"]["name"], "explorer-data")
        run = next(s for s in job["steps"] if "copy_alert_issues.py" in s.get("run", ""))
        self.assertNotRegex(run["run"], r"\$\{\{")
        self.assertEqual(run["env"]["GH_TOKEN"], "${{ github.token }}")

    def test_the_workflow_table_names_the_job(self):
        row = next(line for line in (ROOT / "docs/workflows.md").read_text().splitlines()
                   if line.startswith("| `explorer-data.yml`"))
        for text in ("copy-alerts", "copy_alert_issues.py", "loaded-copy"):
            self.assertIn(text, row)


if __name__ == "__main__":
    unittest.main()
