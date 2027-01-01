#!/usr/bin/env python3
"""Per-surface guidance versions (skills-evals#1223).

The census publishes a `guidance-version` row per week, surface and entrypoint
(read from the hook's local sessions.jsonl and the cloud-guidance.jsonl
records), saying only whether a full session's base.md was the current one;
the explorer raises an alert when a surface's newest session still loads an
older one two days after base.md changed, and copy_alert_issues files one
issue for it.

Hermetic: synthetic records, invented ids, `now` passed in, `gh` not called.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))

import copy_alert_issues as cai  # noqa: E402
import explorer_data  # noqa: E402
import model_usage_census as census  # noqa: E402
import skill_usage  # noqa: E402

NOW = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
CURRENT, OLD = "0123abcd", "89abcdef"


def at(days_ago: float) -> datetime:
    return NOW - timedelta(days=days_ago)


def stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def local_line(session, when, surface="cli", version=CURRENT, state="full", remote=False):
    return {"v": 1, "ts": stamp(when), "kind": "guidance-load", "session": session,
            "surface": surface, "remote": remote, "state": state,
            "guidance_version": version}


def seen(when, surface, name, version, rules=None):
    return {"when": when, "surface": surface, "name": name, "version": version,
            "reply_rules": rules}


class LocalRecordTests(unittest.TestCase):

    def read(self, lines):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.jsonl"
            path.write_text("".join((l if isinstance(l, str) else json.dumps(l)) + "\n"
                                    for l in lines), encoding="utf-8")
            return census.local_version_records([path], NOW, 4)

    def test_only_full_local_sessions_with_a_well_formed_version_count(self):
        got = self.read([
            local_line("a1", at(1)),
            local_line("a2", at(1), state="stub-only"),
            local_line("a3", at(1), version="NOT-HEX!"),
            local_line("a4", at(1), remote=True),
            local_line("a5", at(60)),                      # outside the window
            "not json",
            local_line("a6", at(1), surface=None),
            local_line("a7", at(1), surface="made-up-entrypoint"),
        ])
        self.assertEqual(sorted((r["name"], r["version"]) for r in got),
                         [("cli", CURRENT), ("other", CURRENT), ("unknown", CURRENT)])
        self.assertEqual({r["surface"] for r in got}, {"local"})

    def test_a_session_counts_once_at_its_earliest_line(self):
        got = self.read([local_line("a1", at(1), version=CURRENT),
                         local_line("a1", at(3), version=OLD)])
        self.assertEqual([(r["version"], r["when"]) for r in got], [(OLD, at(3))])

    def test_a_missing_file_is_empty(self):
        self.assertEqual(census.local_version_records([Path("/nonexistent/x.jsonl")], NOW), [])

    def write(self, path, lines):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(l) + "\n" for l in lines), encoding="utf-8")
        return path

    def test_several_files_are_read_and_a_session_counts_once_across_them(self):
        """WSL's and the Windows side's records (#1223): both are read, a
        missing one is skipped, and a session seen in two files is one
        session at its earliest line."""
        with tempfile.TemporaryDirectory() as tmp:
            wsl = self.write(Path(tmp) / "wsl" / "sessions.jsonl",
                             [local_line("w1", at(1), surface="cli"),
                              local_line("both", at(1), surface="cli", version=CURRENT)])
            win = self.write(Path(tmp) / "win" / "sessions.jsonl",
                             [local_line("d1", at(2), surface="claude-desktop", version=OLD),
                              local_line("both", at(3), surface="cli", version=OLD)])
            got = census.local_version_records([wsl, Path(tmp) / "gone.jsonl", win], NOW, 4)
        self.assertEqual(sorted((r["name"], r["version"], r["when"]) for r in got),
                         [("claude-desktop", OLD, at(2)), ("cli", CURRENT, at(1)),
                          ("cli", OLD, at(3))])

    def test_the_cli_takes_repeated_and_separated_guidance_records(self):
        """--guidance-records repeats like --projects, and each value may hold
        several paths split by the OS path separator; every file is read."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [self.write(root / f"{n}.jsonl",
                                [local_line(n, at(1), surface=surface)])
                     for n, surface in (("one", "cli"), ("two", "claude-desktop"),
                                        ("three", "sdk-cli"))]
            cloud = root / "private" / "events" / "2026-12" / "cloud-guidance.jsonl"
            cloud.parent.mkdir(parents=True)
            cloud.write_text(json.dumps({"ts": stamp(at(0.5)), "session": "c1",
                                         "state": "full", "surface": "remote_projects",
                                         "guidance_version": CURRENT}) + "\n",
                             encoding="utf-8")
            (root / "projects").mkdir()
            out, weekly = root / "out.json", root / "weekly.json"
            argv = ["model_usage_census.py", "--projects", str(root / "projects"),
                    "--out", str(out), "--weekly-out", str(weekly),
                    "--hook-logs", "", "--now", stamp(NOW),
                    "--cloud-guidance", str(root / "private"),
                    "--guidance-records", str(files[0]),
                    "--guidance-records", f"{files[1]}{os.pathsep}{files[2]}"]
            with mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(census.main(), 0)
            doc = json.loads(weekly.read_text(encoding="utf-8"))
        self.assertEqual(sorted((r["surface"], r["name"], r["outcome"]) for r in doc["rows"]
                                if r["kind"] == "guidance-version"),
                         [("cloud", "remote_projects", "current"),
                          ("local", "claude-desktop", "current"),
                          ("local", "cli", "current"), ("local", "sdk-cli", "current")])

    def test_the_cloud_tally_carries_version_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events" / "2026-12" / "cloud-guidance.jsonl"
            path.parent.mkdir(parents=True)
            record = {"ts": stamp(at(1)), "session": "cse-one", "state": "full",
                      "check_reported": "match", "surface": "remote_projects",
                      "guidance_version": CURRENT}
            path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            tally = census.cloud_guidance_tally(Path(tmp), NOW, 4)
        self.assertEqual([(r["surface"], r["name"], r["version"]) for r in tally["versions"]],
                         [("cloud", "remote_projects", CURRENT)])


class ReportTests(unittest.TestCase):

    def test_current_is_the_newest_cloud_sessions_version_and_rows_count_outcomes(self):
        records = [seen(at(5), "cloud", "remote_projects", OLD),
                   seen(at(0.4), "cloud", "remote_projects", CURRENT),
                   seen(at(0.3), "local", "cli", CURRENT),
                   seen(at(0.2), "local", "cli", OLD),
                   seen(at(0.1), "local", "claude-desktop", OLD)]
        report = census.version_report(records, NOW)
        self.assertEqual(report["rows"], {
            ("2026-W49", "cloud", "remote_projects", "older"): 1,
            ("2026-W50", "cloud", "remote_projects", "current"): 1,
            ("2026-W50", "local", "cli", "current"): 1,
            ("2026-W50", "local", "cli", "older"): 1,
            ("2026-W50", "local", "claude-desktop", "older"): 1})
        self.assertEqual(report["changed_at"], at(0.4))
        self.assertEqual(report["surfaces"], [
            {"surface": "cloud", "name": "remote_projects", "newest": "current"},
            {"surface": "local", "name": "claude-desktop", "newest": "older"},
            {"surface": "local", "name": "cli", "newest": "older"}])

    def test_a_surface_idle_since_before_the_change_is_not_stale(self):
        # The local cli's newest session predates the change (the cloud first
        # loaded CURRENT at(1)): it had nothing newer to load, so it is not read.
        records = [seen(at(5), "cloud", "remote_projects", OLD),
                   seen(at(1), "cloud", "remote_projects", CURRENT),
                   seen(at(3), "local", "cli", OLD),
                   seen(at(0.5), "local", "claude-desktop", OLD)]
        report = census.version_report(records, NOW)
        self.assertEqual([(s["name"], s["newest"]) for s in report["surfaces"]],
                         [("remote_projects", "current"), ("claude-desktop", "older")])
        # Its session still counts in the weekly rows.
        self.assertEqual(report["rows"][("2026-W49", "local", "cli", "older")], 1)

    def test_one_fallback_cloud_session_does_not_flip_every_surface(self):
        fallback = "ffffffff"
        records = [seen(at(1.5), "cloud", "remote_projects", OLD),
                   seen(at(1.2), "cloud", "remote_projects", OLD),
                   seen(at(1.0), "cloud", "remote_projects", OLD),
                   seen(at(0.1), "cloud", "remote_projects", fallback),
                   seen(at(0.5), "local", "cli", OLD)]
        report = census.version_report(records, NOW)
        self.assertEqual(report["changed_at"], at(1.5))
        outcomes = {k[3] for k in report["rows"]}
        self.assertEqual(outcomes, {"current"})

    def test_a_surface_ahead_of_the_cloud_is_not_older(self):
        ahead = "eeeeeeee"
        records = [seen(at(2), "cloud", "remote_projects", CURRENT),
                   seen(at(1), "cloud", "remote_projects", CURRENT),
                   seen(at(0.5), "local", "cli", ahead)]
        report = census.version_report(records, NOW)
        self.assertEqual([k for k in report["rows"] if k[1] == "local"], [])
        self.assertEqual([s["surface"] for s in report["surfaces"]], ["cloud"])

    def test_an_override_names_the_current_version_and_none_means_unknown(self):
        records = [seen(at(1), "local", "cli", OLD)]
        self.assertIsNone(census.version_report(records, NOW))
        report = census.version_report(records, NOW, OLD)
        self.assertEqual(report["surfaces"][0]["newest"], "current")

    def newest_local(self, *local, cloud=("aaaaaaaa", "aaaaaaaa")):
        """{entrypoint: newest} for local sessions (name, days ago, rules) on
        the current base.md, beside a cloud on `cloud` rules since at(3)."""
        records = [seen(at(3 - n), "cloud", "remote_trigger", CURRENT, rules)
                   for n, rules in enumerate(cloud)]
        records += [seen(at(days), "local", name, CURRENT, rules) for name, days, rules in local]
        report = census.version_report(records, NOW)
        return {s["name"]: s["newest"] for s in report["surfaces"] if s["surface"] == "local"}

    def test_reply_rules_a_stuck_plugin_prints_or_lacks_read_older(self):
        """2026-12-29: Windows had the current base.md and a plugin three
        releases behind, which printed no reply rules."""
        self.assertEqual(self.newest_local(("cli", 0.5, "aaaaaaaa"), ("claude-desktop", 0.5, "none"),
                                           ("sdk-cli", 6, "bbbbbbbb"), ("sdk-cli", 0.5, "bbbbbbbb")),
                         {"cli": "current", "claude-desktop": "older", "sdk-cli": "older"})

    def test_a_record_that_cannot_say_or_a_cloud_without_rules_is_no_alert(self):
        self.assertEqual(self.newest_local(("cli", 0.5, None)), {})
        self.assertEqual(self.newest_local(("cli", 0.5, "none"), cloud=(None, None)), {})
        self.assertEqual(self.newest_local(("cli", 0.5, "aaaaaaaa"),
                                           cloud=("aaaaaaaa", "none", "none")), {"cli": "current"})

    def test_a_local_surface_whose_records_stay_silent_has_an_old_recorder(self):
        """2026-12-30: Windows' private plugin, which holds the recorder, had
        not updated, so its records could not say anything about the rules."""
        self.assertEqual(self.newest_local(("cli", 1, None), ("cli", 0.5, None)), {"cli": "older"})
        for rules in ("aaaaaaaa", "none"):                   # one of the last two can say
            self.assertEqual(self.newest_local(("cli", 1, rules), ("cli", 0.5, None)).get("cli"),
                             "current" if rules == "aaaaaaaa" else "older")
        self.assertEqual(self.newest_local(("cli", 5, None), ("cli", 4, None)), {})  # before the change
        self.assertEqual(self.newest_local(("cli", 1, None), ("cli", 0.5, None), cloud=(None, None)),
                         {"cli": "current"})

    def test_an_override_compares_base_md_alone(self):
        report = census.version_report([seen(at(1), "local", "cli", CURRENT, "none")], NOW, CURRENT)
        self.assertEqual(report["surfaces"][0]["newest"], "current")

    def test_a_session_older_than_a_week_does_not_set_newest(self):
        report = census.version_report([seen(at(1), "cloud", "cli", CURRENT),
                                        seen(at(9), "local", "cli", OLD)], NOW)
        self.assertEqual([s["surface"] for s in report["surfaces"]], ["cloud"])

    def test_the_published_document_holds_no_version_id(self):
        report = census.version_report([seen(at(6), "cloud", "cli", OLD),
                                        seen(at(1), "cloud", "cli", CURRENT),
                                        seen(at(1), "local", "cli", OLD)], NOW)
        doc = census.build_weekly_document(
            {"invocations": {}, "sessions": {}, "sessions_scanned": 0}, NOW, 4,
            versions=report)
        kinds = [r for r in doc["rows"] if r["kind"] == "guidance-version"]
        self.assertEqual(sorted((r["surface"], r["name"], r["outcome"], r["sessions"],
                                 r["invocations"]) for r in kinds),
                         [("cloud", "cli", "current", 1, None),
                          ("cloud", "cli", "older", 1, None),
                          ("local", "cli", "older", 1, None)])
        text = json.dumps(doc)
        self.assertNotIn(CURRENT, text)
        self.assertNotIn(OLD, text)
        source = next(s for s in doc["sources"] if s["scope"] == skill_usage.VERSION_SCOPE)
        self.assertEqual(source["changed_at"], stamp(at(1)))


def weekly_tree(tmp: str, changed_at, surfaces, read=NOW) -> Path:
    tree = Path(tmp)
    (tree / "usage").mkdir()
    doc = skill_usage.document(
        [], read, read - timedelta(days=28), 0, None, None, None, None,
        {"changed_at": changed_at, "surfaces": surfaces})
    (tree / "usage" / "weekly-local.json").write_text(json.dumps(doc), encoding="utf-8")
    return tree


STALE = [{"surface": "local", "name": "cli", "newest": "older"},
         {"surface": "cloud", "name": "remote_projects", "newest": "current"}]


class ExplorerAlertTests(unittest.TestCase):

    def run_it(self, changed_days_ago, surfaces=STALE, read=NOW):
        with tempfile.TemporaryDirectory() as tmp:
            tree = weekly_tree(tmp, at(changed_days_ago) if changed_days_ago is not None
                               else None, surfaces, read)
            return explorer_data.guidance_versions(tree, NOW)

    def test_an_older_surface_alerts_two_days_after_the_change(self):
        summary, alerts = self.run_it(2)
        self.assertEqual([(a["surface"], a["entrypoint"]) for a in alerts], [("local", "cli")])
        self.assertEqual(alerts[0]["finding_id"], "skills-evals/guidance-version")
        self.assertEqual(summary["surfaces"], STALE)

    def test_a_change_less_than_two_days_old_alerts_nobody(self):
        summary, alerts = self.run_it(1.9)
        self.assertEqual(alerts, [])
        self.assertEqual(summary["alert_after_days"], 2)

    def test_a_current_surface_never_alerts(self):
        self.assertEqual(self.run_it(5, [STALE[1]])[1], [])

    def test_an_unknown_reading_is_none_not_clean(self):
        self.assertEqual(self.run_it(None), (None, []))
        self.assertEqual(self.run_it(5, read=NOW - timedelta(days=30)), (None, []))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(explorer_data.guidance_versions(Path(tmp), NOW), (None, []))

    def test_guidance_version_rows_are_not_carried_with_the_cloud_rows(self):
        # Their source is `guidance-versions`, which is never carried, so a
        # carried row would be published with no source.
        previous = skill_usage.document(
            [skill_usage.guidance_version_row("2026-W50", "cloud", "cli", "current", 1),
             {**skill_usage.guidance_row("2026-W50", "full", 1), "surface": "cloud"}],
            NOW - timedelta(days=1), NOW - timedelta(days=28), 0,
            None, {"from": NOW - timedelta(days=28), "records_scanned": 1})
        new = skill_usage.document([], NOW, NOW - timedelta(days=28), 0)
        carried = skill_usage.carry(previous, new)
        self.assertEqual(carried["cloud"], 1)
        self.assertEqual([r["kind"] for r in new["rows"]], ["guidance"])

    def test_a_bad_entrypoint_or_outcome_is_dropped(self):
        summary, alerts = self.run_it(5, [{"surface": "local", "name": "../x", "newest": "older"},
                                          {"surface": "local", "name": "cli", "newest": "maybe"}])
        self.assertEqual((summary["surfaces"], alerts), ([], []))


def version_alert(surface="local", entrypoint="cli", changed="2026-12-05T12:00:00Z"):
    return {"kind": "guidance-version", "subject": "guidance", "surface": surface,
            "entrypoint": entrypoint, "changed_at": changed}


def version_doc(alerts=(), summary="clean"):
    if summary == "clean":
        summary = {"changed_at": "2026-12-05T12:00:00Z", "alert_after_days": 2,
                   "surfaces": [{"surface": "local", "name": "cli", "newest": "current"}]}
    return {"generated_at": "2026-12-07T12:00:00Z", "alerts": list(alerts), "skills": [],
            "guidance_versions": summary}


def version_issue(number, state="open", labels=(), surfaces=("local", "cli")):
    listed = f"- `{surfaces[0]}` sessions started from `{surfaces[1]}`\n"
    return {"number": number, "state": state, "labels": list(labels),
            "body": f"Kind: broken\n{cai._VERSION_MARKER}\n\n{listed}text\n"}


class IssueTests(unittest.TestCase):

    def test_alerts_open_one_issue_naming_every_surface(self):
        actions = cai.plan_version(
            version_doc([version_alert(), version_alert("cloud", "remote_projects")], None),
            [], "https://example.com/run/1")
        self.assertEqual([a["action"] for a in actions], ["create-issue"])
        body = actions[0]["body"]
        lines = body.splitlines()
        self.assertEqual(lines[:4], ["Kind: broken", "Severity: medium",
                                     "Finding-ID: skills-evals/guidance-version",
                                     cai._VERSION_MARKER])
        for text in ("`local` sessions started from `cli`",
                     "`cloud` sessions started from `remote_projects`",
                     "Recommendation: fix", "https://example.com/run/1"):
            self.assertIn(text, body)

    def test_an_open_issue_stands_and_a_closed_one_reopens(self):
        doc = version_doc([version_alert()], None)
        self.assertEqual(cai.plan_version(doc, [version_issue(7)], None)[0]["action"], "none")
        self.assertEqual(cai.plan_version(doc, [version_issue(7, "closed")], None)[0]["action"],
                         "reopen-issue")

    def test_a_reopened_issue_lists_the_current_surfaces(self):
        doc = version_doc([version_alert("cloud", "remote_projects")], None)
        action = cai.plan_version(doc, [version_issue(7, "closed")], None)[0]
        self.assertEqual(action["action"], "reopen-issue")
        self.assertIn("`cloud` sessions started from `remote_projects`", action["body"])
        self.assertNotIn("`local` sessions started from `cli`", action["body"])
        kinds = [c[1:3] for c in cai.commands(action)]
        self.assertEqual(kinds, [["issue", "reopen"], ["issue", "edit"], ["issue", "comment"]])
        # Each command reads its own text: the edit the body, the comment the comment.
        reads = [cai.stdin_for(c, action) for c in cai.commands(action) if "--body-file" in c]
        self.assertEqual(reads, [action["body"], action["comment"]])

    def test_an_open_issue_is_updated_when_its_surface_list_changes(self):
        doc = version_doc([version_alert("cloud", "remote_projects")], None)
        action = cai.plan_version(doc, [version_issue(7)], None)[0]
        self.assertEqual(action["action"], "update-issue")
        self.assertEqual(cai.commands(action)[0][1:3], ["issue", "edit"])
        same = version_doc([version_alert()], None)
        self.assertEqual(cai.plan_version(same, [version_issue(7)], None)[0]["action"], "none")

    def test_an_older_surface_inside_the_grace_period_keeps_the_issue_open_truthfully(self):
        grace = version_doc(summary={"changed_at": "2026-12-07T00:00:00Z", "alert_after_days": 2,
                                     "surfaces": [{"surface": "local", "name": "cli",
                                                   "newest": "older"}]})
        action = cai.plan_version(grace, [version_issue(7)], None)[0]
        self.assertEqual(action["action"], "none")
        self.assertNotIn("unknown", action["reason"])
        self.assertIn("grace", action["reason"])

    def test_a_clean_reading_closes_and_an_unknown_one_does_not(self):
        issues = [version_issue(7)]
        self.assertEqual(cai.plan_version(version_doc(), issues, None)[0]["action"],
                         "close-issue")
        unknown = cai.plan_version(version_doc(summary=None), issues, None)
        self.assertEqual(unknown[0]["action"], "none")
        self.assertIn("unknown", unknown[0]["reason"])

    def test_the_owners_hold_is_kept_and_no_issue_means_no_action(self):
        held = cai.plan_version(version_doc(), [version_issue(7, labels=["on-hold"])], None)
        self.assertEqual(held[0]["action"], "none")
        self.assertEqual(cai.plan_version(version_doc(), [], None), [])

    def test_a_field_that_is_not_valid_is_refused(self):
        with self.assertRaises(cai.AlertError):
            cai.plan_version(version_doc([version_alert(entrypoint="a b\n")], None), [], None)


if __name__ == "__main__":
    unittest.main()
