#!/usr/bin/env python3
"""the owner, 2026-11-12: a skill nobody uses is removed once the context its
description cost passes the value of one use (evals/removal-policy.yml,
harness/removal_policy.py), by scripts/retire_skill.py with reason `unused`.

  * the policy file: its validation and the committed numbers;
  * the threshold and the decision (`unused_removal`): a worked number, the
    floor and coverage requirement, exemptions, local-only skills, any use,
    truncated listings and basename normalization;
  * the removal pull request: the same flow as a `retire` verdict, a body
    that states the figures and the restore command, one removal per run,
    and the `retire` verdict's priority;
  * `--withdraw-stale`: an unused removal is kept while the skill stays
    unused, withdrawn once it is used or exempt, and kept when the census is
    unknown.

Hermetic: hand-written census documents, registries in a temporary directory,
a fake `gh`; no network, no clock.
"""

from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "harness"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "test"))

import removal_policy  # noqa: E402
import retire_skill  # noqa: E402
import skill_usage  # noqa: E402
import test_issue_70_retire as t70  # noqa: E402
import test_issue_removal_withdrawal as tw  # noqa: E402

AS_OF = "20261025T120000Z"  # a Sunday in ISO week 2026-W43
NOW = datetime(2026, 10, 25, 12, tzinfo=timezone.utc)
WEEK = "2026-W43"
#: The Monday that starts the 8-week floor window W36 to W43.
FLOOR_START = "2026-08-31"
POLICY = removal_policy.load()
CLOUD, LOCAL = skill_usage.SURFACE_CLOUD, skill_usage.SURFACE_LOCAL
BOTH = (LOCAL, CLOUD)
SKILL = t70.SKILL
KEPT = t70.KEPT


def body_for(d: int) -> str:
    """A SKILL.md whose name and description are exactly 4 * d bytes."""
    name = "example-skill"
    return f"---\nname: {name}\ndescription: {'x' * (4 * d - len(name))}\n---\nBody.\n"


def census(*, cloud=0, local=0, truncated=0, uses=(), cloud_from=None, generated=NOW,
           cloud_source=True, recorded=True, keys=(SKILL, KEPT)):
    """A usage document whose 8-week window holds `local` full local listings,
    `truncated` cut ones and `cloud` cloud sessions, plus a `skill` row per
    (name, count) in `uses`, each use its own session. Both surfaces are counted from long before the
    window unless `cloud_from` says otherwise. `recorded` says the cloud records
    carried the install and listing fields (else cloud exposure is unknown);
    `keys` are the skill names the census tracks."""
    floor = NOW - timedelta(weeks=20)
    rows = [skill_usage.row(WEEK, "skill", name, count, count) for name, count in uses]
    if local:
        rows.append(skill_usage.listing_row(WEEK, "full", local))
    if truncated:
        rows.append(skill_usage.listing_row(WEEK, "truncated", truncated))
    if cloud:
        rows.append(skill_usage.listing_row(WEEK, "full", cloud, CLOUD))
    doc = skill_usage.document(
        rows, generated, floor, sessions_scanned=1,
        cloud_guidance={"from": floor, "records_scanned": 1, "listing_recorded": recorded},
        skill_keys=list(keys))
    if cloud_source:
        skill_usage.add_rows(doc, [], skill_usage.digest_source(
            cloud_from or floor, generated, 0, surface=CLOUD))
    return doc


def decide(doc, *, d=100, surfaces=BOTH, exempt=(), policy=None, skill=SKILL):
    return removal_policy.unused_removal(policy or POLICY, doc, skill, surfaces, d, NOW,
                                         set(exempt))


class PolicyFileTests(unittest.TestCase):
    GOOD = ("value_per_use_usd: 10\nprefix_tokens: 119000\nreread_usd_per_session:\n"
            "  cloud: 3.50\n  local: 0.81\nfloor_weeks: 8\nlocal_removal: false\n"
            "first_use_weeks: 8\n")

    def test_the_committed_numbers(self):
        self.assertEqual(POLICY, {
            "value_per_use_usd": 10, "prefix_tokens": 119000,
            "reread_usd_per_session": {"cloud": 3.50, "local": 0.81},
            "floor_weeks": 8, "local_removal": False, "first_use_weeks": 8})

    def test_a_missing_negative_or_wrong_typed_key_is_refused(self):
        bad = [self.GOOD.replace("value_per_use_usd: 10\n", ""),
               self.GOOD.replace("prefix_tokens: 119000\n", ""),
               self.GOOD.replace("floor_weeks: 8\n", ""),
               self.GOOD.replace("local_removal: false\n", ""),
               self.GOOD.replace("value_per_use_usd: 10", "value_per_use_usd: -1"),
               self.GOOD.replace("value_per_use_usd: 10", "value_per_use_usd: 0"),
               self.GOOD.replace("value_per_use_usd: 10", "value_per_use_usd: ten"),
               self.GOOD.replace("value_per_use_usd: 10", "value_per_use_usd: true"),
               self.GOOD.replace("prefix_tokens: 119000", "prefix_tokens: 1.5"),
               self.GOOD.replace("prefix_tokens: 119000", "prefix_tokens: -5"),
               self.GOOD.replace("cloud: 3.50", "cloud: -3.5"),
               self.GOOD.replace("cloud: 3.50", "cloud: 0"),
               self.GOOD.replace("  cloud: 3.50\n", ""),
               self.GOOD.replace("floor_weeks: 8", "floor_weeks: 0"),
               self.GOOD.replace("floor_weeks: 8", "floor_weeks: 8.5"),
               self.GOOD.replace("local_removal: false", "local_removal: no-way"),
               self.GOOD.replace("first_use_weeks: 8\n", ""),
               self.GOOD.replace("first_use_weeks: 8", "first_use_weeks: 0"),
               self.GOOD + "surprise: 1\n",
               "- a list\n", ""]
        for text in bad:
            with self.subTest(text=text):
                with self.assertRaises(removal_policy.PolicyError):
                    removal_policy.parse(text)
        self.assertEqual(removal_policy.parse(self.GOOD), POLICY)

    def test_an_unreadable_file_is_refused(self):
        with self.assertRaises(removal_policy.PolicyError):
            removal_policy.load(ROOT / "evals" / "no-such-policy.yml")


class DescriptionTokensTests(unittest.TestCase):
    def test_ceil_of_a_quarter_of_the_name_and_description_bytes(self):
        self.assertEqual(removal_policy.description_tokens(body_for(100)), 100)
        text = "---\nname: abc\ndescription: defgh\n---\nbody\n"
        self.assertEqual(removal_policy.description_tokens(text), 2)  # 8 bytes
        text = "---\nname: abc\ndescription: defghi\n---\nbody\n"
        self.assertEqual(removal_policy.description_tokens(text), 3)  # 9 bytes

    def test_the_frontmatter_is_parsed_not_scanned(self):
        text = ("---\nname: abcd\ndescription: >\n  folded text\n  over lines\nother: ignored "
                "because it is long\n---\nname: not this\ndescription: nor this\n")
        # "abcd" (4) + "folded text over lines\n" (23): 27 bytes -> 7 tokens.
        self.assertEqual(removal_policy.description_tokens(text), 7)

    def test_multibyte_text_counts_bytes(self):
        text = "---\nname: ab\ndescription: \"éééé\"\n---\n"  # 2 + 8 bytes
        self.assertEqual(removal_policy.description_tokens(text), 3)

    def test_a_skill_without_a_readable_frontmatter_is_refused(self):
        for text in ("no frontmatter", "---\nname: a\n---\n", "---\nname: [\n---\n",
                     "---\nname: a\ndescription: b\n", "---\n- list\n---\n", ""):
            with self.subTest(text=text):
                with self.assertRaises(removal_policy.PolicyError):
                    removal_policy.description_tokens(text)


class ThresholdTests(unittest.TestCase):
    def test_the_worked_number(self):
        # d = 100 on cloud: 10 * 119000 / (100 * 3.5) = 3400.
        self.assertEqual(removal_policy.threshold(POLICY, 100, CLOUD), 3400)
        self.assertAlmostEqual(removal_policy.threshold(POLICY, 100, LOCAL),
                               10 * 119000 / (100 * 0.81))

    def test_a_longer_description_reaches_the_value_sooner(self):
        self.assertEqual(removal_policy.threshold(POLICY, 200, CLOUD), 1700)

    def test_bad_arguments_are_refused(self):
        for d, surface in ((0, CLOUD), (-1, CLOUD), (1.5, CLOUD), (100, "web")):
            with self.assertRaises(removal_policy.PolicyError):
                removal_policy.threshold(POLICY, d, surface)


class UnusedRemovalTests(unittest.TestCase):
    def test_removed_at_the_threshold_and_not_one_session_before(self):
        at = decide(census(cloud=3400))
        self.assertTrue(at["remove"], at["why"])
        self.assertEqual((at["uses"], at["exposure"], at["d"]),
                         (0, {"local": 0, "cloud": 3400}, 100))
        self.assertEqual(at["threshold"]["cloud"], 3400)
        self.assertAlmostEqual(at["accrued_usd"], 10.0)
        self.assertFalse(decide(census(cloud=3399))["remove"])

    def test_removal_keeps_its_exposure_rule_though_the_eval_pause_has_none(self):
        """2026-11-13: evals wait for a first use with no exposure minimum
        (`has_recorded_use`), but the irreversible removal still needs the
        accrued-cost evidence of `removal_policy.unused_removal`."""
        few = census(cloud=100, local=100)
        self.assertIs(skill_usage.has_recorded_use(few, SKILL, NOW), False)
        self.assertFalse(decide(few)["remove"])

    def test_the_cost_adds_up_across_surfaces(self):
        # 1800 cloud sessions cost 5.29 and 7000 local ones 4.76: together over 10.
        both = decide(census(cloud=1800, local=7000))
        self.assertTrue(both["remove"], both["why"])
        self.assertFalse(decide(census(cloud=1800, local=6000))["remove"])
        self.assertFalse(decide(census(cloud=1800))["remove"])

    def test_any_use_blocks_whatever_the_exposure(self):
        got = decide(census(cloud=10 ** 6, uses=[(SKILL, 1)]))
        self.assertFalse(got["remove"])
        self.assertEqual(got["uses"], 1)

    def test_a_use_under_a_plugin_prefix_blocks(self):
        got = decide(census(cloud=10 ** 6, uses=[(f"acsi-coding-anywhere:{SKILL}", 2)]))
        self.assertEqual((got["remove"], got["uses"]), (False, 2))

    def test_a_use_outside_the_floor_window_does_not_block(self):
        doc = census(cloud=3400)
        doc["rows"].append(skill_usage.row("2026-W30", "skill", SKILL, 5, 1))
        self.assertTrue(decide(doc)["remove"])

    def test_truncated_listings_are_not_exposure(self):
        got = decide(census(local=100, truncated=10 ** 6, cloud=0),
                     policy={**POLICY, "local_removal": True}, surfaces=(LOCAL,))
        self.assertEqual(got["exposure"], {"local": 100})
        self.assertFalse(got["remove"])

    def test_unknown_cloud_exposure_blocks_removal_but_not_a_pause(self):
        """Records without the install and listing fields: cloud exposure is
        unknown, so a cloud-reaching skill is not removed however many sessions
        there were; the reversible pause still rests on local exposure."""
        doc = census(cloud=10 ** 6, local=10 ** 7, recorded=False)
        self.assertIsNone(skill_usage.exposure_by_surface(doc, NOW)["cloud"])
        got = decide(doc)
        self.assertFalse(got["remove"])
        self.assertIn("cloud surface is unknown", got["why"])
        # Local-only with local removal on never looks at cloud exposure.
        self.assertTrue(decide(doc, surfaces=(LOCAL,),
                               policy={**POLICY, "local_removal": True})["remove"])

    def test_a_census_that_stops_before_the_window_ends_removes_nothing(self):
        old = (NOW - timedelta(days=1, minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertTrue(decide(census(cloud=10 ** 6))["remove"])
        for index in range(len(census(cloud=1)["sources"])):
            doc = census(cloud=10 ** 6)
            scope = doc["sources"][index]["scope"]
            doc["sources"][index]["to"] = old
            with self.subTest(source=scope):
                got = decide(doc)
                self.assertFalse(got["remove"])
                self.assertIn("within 1 day", got["why"])
        # generated_at is one of the dates the census must end near.
        got = decide(census(cloud=10 ** 6, generated=NOW - timedelta(days=2)))
        self.assertFalse(got["remove"])
        self.assertIn("within 1 day", got["why"])

    def test_a_skill_the_census_does_not_track_is_not_removable(self):
        doc = census(cloud=10 ** 6, local=600, keys=(KEPT,))
        got = decide(doc)
        self.assertFalse(got["remove"])
        self.assertIn("does not track it by name", got["why"])
        # An older document with no list cannot say either.
        del doc["sources"][0]["skill_keys"]
        self.assertFalse(decide(doc)["remove"])

    def test_the_census_must_cover_the_floor_on_every_surface(self):
        # Cloud counts from the week after its `from`: 2026-08-31 + 7 days is
        # after the window's first Monday, 2026-08-31.
        late = census(cloud=10 ** 6, cloud_from=datetime(2026, 8, 31, tzinfo=timezone.utc))
        got = decide(late)
        self.assertFalse(got["remove"])
        self.assertIn(FLOOR_START, got["why"])
        # One week earlier it covers the floor exactly.
        early = census(cloud=10 ** 6, cloud_from=datetime(2026, 8, 24, tzinfo=timezone.utc))
        self.assertTrue(decide(early)["remove"])
        self.assertFalse(decide(census(cloud=10 ** 6, cloud_source=False))["remove"])

    def test_the_floor_window_comes_from_the_policy(self):
        late = census(cloud=10 ** 6, cloud_from=datetime(2026, 8, 31, tzinfo=timezone.utc))
        self.assertTrue(decide(late, policy={**POLICY, "floor_weeks": 6})["remove"])

    def test_an_exempt_skill_is_never_removed(self):
        got = decide(census(cloud=10 ** 6), exempt={SKILL})
        self.assertFalse(got["remove"])
        self.assertTrue(got["exempt"])

    def test_a_local_only_skill_is_never_removed(self):
        doc = census(local=10 ** 7)
        got = decide(doc, surfaces=(LOCAL,))
        self.assertFalse(got["remove"])
        self.assertIn("local removal is off", got["why"])
        self.assertTrue(decide(doc, surfaces=(LOCAL,),
                               policy={**POLICY, "local_removal": True})["remove"])

    def test_no_census_or_a_stale_one_is_unknown_and_removes_nothing(self):
        for doc in (None, census(cloud=10 ** 6, generated=NOW - timedelta(days=15))):
            got = decide(doc)
            self.assertEqual((got["remove"], got["known"], got["uses"]), (False, False, None))

    def test_full_precision_is_kept(self):
        got = decide(census(cloud=3400, local=1))
        self.assertEqual(got["accrued_usd"],
                         3400 * 100 * 3.5 / 119000 + 1 * 100 * 0.81 / 119000)


def paced(listings=(), uses=(), *, local=(), cloud_from=None, generated=NOW, recorded=True,
          cloud_source=True, keys=(SKILL, KEPT)):
    """A fresh census with full cloud listings per week (`listings`: (ISO week
    label, sessions)), local ones (`local`), and `uses` (ISO week label,
    count) of SKILL. Counted from long before the window unless `cloud_from`
    (the Monday the cloud records start; counted a week later) says otherwise."""
    floor = NOW - timedelta(weeks=20)
    rows = [skill_usage.listing_row(week, "full", n, CLOUD) for week, n in listings]
    rows += [skill_usage.listing_row(week, "full", n) for week, n in local]
    rows += [skill_usage.row(week, "skill", SKILL, n, 1) for week, n in uses]
    doc = skill_usage.document(
        rows, generated, floor, sessions_scanned=1,
        cloud_guidance={"from": floor, "records_scanned": 1, "listing_recorded": recorded},
        skill_keys=list(keys))
    if cloud_source:
        skill_usage.add_rows(doc, [], skill_usage.digest_source(
            cloud_from or floor, generated, 0, surface=CLOUD))
    return doc


def every_week(n, first=35, last=42):
    """`n` cloud sessions in each ISO week from `first` through `last` of 2026."""
    return [(f"2026-W{w}", n) for w in range(first, last + 1)]


def deadline(doc, **kw):
    kw.setdefault("d", 100)
    kw.setdefault("surfaces", BOTH)
    return removal_policy.unused_deadline(
        kw.pop("policy", POLICY), doc, kw.pop("skill", SKILL), kw.pop("surfaces"),
        kw.pop("d"), NOW, set(kw.pop("exempt", ())))


# d = 100 on cloud costs 100 * 3.5 / 119000 USD per session, so the 8-week
# floor window needs 3400 sessions to reach V = 10 (425 a week exactly).
CLOUD_SESSION_USD = 100 * 3.5 / 119000
# NOW is Sunday 2026-10-25, in the week that starts Monday 2026-10-19 (W43).


def use_by(removable_from: str) -> str:
    """The `use_by` for a `removable_from` date: the day before it, less the
    age of census a removal may read (the constant, not a restated 1 day)."""
    day = datetime.fromisoformat(removable_from) - timedelta(days=1) - skill_usage.CENSUS_MAX_AGE
    return day.date().isoformat()


class UnusedDeadlineTests(unittest.TestCase):
    def test_never_used_at_pace_is_removable_this_week(self):
        # 430 a week through W42: window W36-W43 is 7 actual weeks plus W43 at
        # the mean of the 8 complete weeks (430), 8 * 430 sessions = 10.12 USD.
        got = deadline(paced(every_week(430)))
        self.assertEqual(got["state"], "date")
        self.assertEqual((got["use_by"], got["removable_from"]), (use_by("2026-10-19"), "2026-10-19"))
        self.assertIsNone(got["last_use_week"])
        self.assertAlmostEqual(got["projected_usd"], 8 * 430 * CLOUD_SESSION_USD)
        self.assertFalse(decide(paced(every_week(430)))["remove"])  # W43 has no sessions yet

    def test_a_use_pushes_the_deadline_to_the_last_use_plus_the_floor(self):
        # Used in W41 (Monday 2026-10-05): no use may sit in the window, so it
        # starts W42 (2026-10-12) and ends W49 (2026-11-30 = 10-05 + 8 weeks).
        got = deadline(paced(every_week(430), uses=[("2026-W41", 2)]))
        self.assertEqual(got["state"], "date")
        self.assertEqual(got["last_use_week"], "2026-10-05")
        self.assertEqual((got["use_by"], got["removable_from"]), (use_by("2026-11-30"), "2026-11-30"))
        # A use in the current week counts too, and the date follows it.
        got = deadline(paced(every_week(430), uses=[("2026-W43", 1)]))
        self.assertEqual(got["last_use_week"], "2026-10-19")
        self.assertEqual(got["removable_from"], "2026-12-14")  # 10-19 + 8 weeks
        # An old use before the window is no obstacle.
        got = deadline(paced(every_week(430), uses=[("2026-W20", 9)]))
        self.assertEqual((got["last_use_week"], got["removable_from"]), ("2026-05-11", "2026-10-19"))

    def test_a_census_that_starts_late_pushes_the_date_past_its_coverage(self):
        # Cloud records start Monday 2026-10-05, counted from 10-12: the window
        # must start on or after that, so W49 again, even with no use at all.
        got = deadline(paced(every_week(430), cloud_from=datetime(2026, 10, 5, tzinfo=timezone.utc)))
        self.assertEqual(got["state"], "date")
        self.assertIsNone(got["last_use_week"])
        self.assertEqual(got["removable_from"], "2026-11-30")
        self.assertEqual(got["use_by"], use_by("2026-11-30"))

    def test_too_little_exposure_never_reaches_a_date(self):
        # 200 a week costs 0.588 USD; 8 weeks of it is 4.7 USD, under V = 10.
        got = deadline(paced(every_week(200)))
        self.assertEqual(got["state"], "not-at-pace")
        self.assertEqual((got["use_by"], got["removable_from"]), (None, None))
        self.assertAlmostEqual(got["projected_usd"], POLICY["floor_weeks"] * 200 * CLOUD_SESSION_USD)
        # A longer description is dearer per session, so the same traffic is at pace.
        self.assertEqual(deadline(paced(every_week(200)), d=220)["state"], "date")

    def test_due_when_the_rule_holds_now(self):
        got = deadline(paced(every_week(500, 36, 43)))
        self.assertEqual(got["state"], "due")
        self.assertEqual(got["removable_from"], "2026-10-19")
        self.assertIsNone(got["use_by"])
        self.assertAlmostEqual(got["projected_usd"], 4000 * CLOUD_SESSION_USD)
        self.assertEqual(got["projected_usd"], decide(paced(every_week(500, 36, 43)))["accrued_usd"])

    def test_due_exactly_when_unused_removal_removes(self):
        fixtures = [
            dict(doc=paced(every_week(500, 36, 43))),
            dict(doc=paced(every_week(425, 36, 43))),                  # 3400: the threshold
            dict(doc=paced(every_week(424, 36, 43))),                  # 3392: one short
            dict(doc=paced(every_week(430))),
            dict(doc=paced(every_week(500, 36, 43), uses=[("2026-W40", 1)])),
            dict(doc=paced(every_week(500, 36, 43)), exempt={SKILL}),
            dict(doc=paced(every_week(500, 36, 43), recorded=False)),
            dict(doc=paced(every_week(500, 36, 43), keys=(KEPT,))),
            dict(doc=paced(every_week(500, 36, 43), generated=NOW - timedelta(days=15))),
            dict(doc=paced(every_week(500, 36, 43), cloud_from=datetime(2026, 8, 31, tzinfo=timezone.utc))),
            dict(doc=paced(every_week(500, 36, 43)), surfaces=(LOCAL,)),
            dict(doc=paced(local=every_week(10 ** 6, 36, 43)), surfaces=(LOCAL,),
                 policy={**POLICY, "local_removal": True}),
            dict(doc=None),
        ]
        states = set()
        for fixture in fixtures:
            with self.subTest(fixture=fixture):
                args = dict(surfaces=BOTH, exempt=(), policy=POLICY) | {k: v for k, v in fixture.items()
                                                                       if k != "doc"}
                got = deadline(fixture["doc"], **args)
                want = decide(fixture["doc"], surfaces=args["surfaces"], exempt=args["exempt"],
                              policy=args["policy"])["remove"]
                self.assertEqual(got["state"] == "due", want, got)
                states.add(got["state"])
        self.assertIn("due", states)
        self.assertGreater(len(states), 2)

    def test_exempt(self):
        got = deadline(paced(every_week(500, 36, 43)), exempt={SKILL})
        self.assertEqual(got["state"], "exempt")
        self.assertEqual((got["use_by"], got["removable_from"], got["projected_usd"]),
                         (None, None, None))

    def test_local_only(self):
        got = deadline(paced(local=every_week(10 ** 6)), surfaces=(LOCAL,))
        self.assertEqual(got["state"], "local-only")
        self.assertIsNone(got["use_by"])
        # With local removal on, a local-only skill gets a date like any other.
        on = deadline(paced(local=every_week(2000)), surfaces=(LOCAL,),
                      policy={**POLICY, "local_removal": True})
        self.assertEqual(on["state"], "date")

    def test_unknown(self):
        cases = {
            "no census": None,
            "stale census": paced(every_week(500), generated=NOW - timedelta(days=15)),
            "untracked skill": paced(every_week(500), keys=(KEPT,)),
            "cloud listing not recorded": paced(every_week(500), recorded=False),
            "no cloud counted source": paced(every_week(500), cloud_source=False),
        }
        for name, doc in cases.items():
            with self.subTest(case=name):
                got = deadline(doc)
                self.assertEqual(got["state"], "unknown", got)
                self.assertEqual((got["use_by"], got["removable_from"], got["projected_usd"]),
                                 (None, None, None))
                self.assertTrue(got["why"])

    def test_no_complete_counted_week_sets_no_pace(self):
        # Cloud records start on 2026-10-12, counted from 10-19: no complete week.
        got = deadline(paced(cloud_from=datetime(2026, 10, 12, tzinfo=timezone.utc)))
        self.assertEqual(got["state"], "unknown")


def stale_cloud(doc, to: datetime):
    """`doc` with every cloud source's `to` set to `to`: a carried cloud
    source that stopped being read days before the census was generated."""
    for source in doc["sources"]:
        if source.get("surface") == CLOUD:
            source["to"] = to.strftime(skill_usage.STAMP)
    return doc


class UnusedDeadlineProjectionTests(unittest.TestCase):
    """The deadline never errs late: a week not yet fully counted costs at
    least what it has shown, the census's end is the earliest `to`, and
    `use_by` allows for the age of census a removal may read."""

    def test_the_current_week_is_never_costed_below_what_it_has_shown(self):
        # Tuesday of W43. Eight weeks (W35-W42) at 400 cloud listings, d = 100:
        # one cloud session costs 100 * 3.5 / 119000, so the threshold is 3400.
        now = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)

        def run(listings, **kw):
            doc = paced(listings, generated=now, **kw)
            return removal_policy.unused_deadline(POLICY, doc, SKILL, BOTH, 100, now, set())

        # 500 so far in W43, 1.5 days into it: the week is scaled up to a
        # whole one, 500 * 7 / 1.5 sessions, so W36-W43 (2800 + 2333.3) passes
        # 3400 and the date is this week. Costing W43 at the 500 it has shown
        # (3300 sessions) would read not-at-pace: late.
        got = run(every_week(400, 35, 42) + [("2026-W43", 500)])
        self.assertEqual(got["state"], "date")
        self.assertEqual(got["removable_from"], "2026-10-19")
        self.assertAlmostEqual(got["projected_usd"],
                               (7 * 400 + 500 * 7 / 1.5) * CLOUD_SESSION_USD)
        # 600 so far: W36-W43 is 2800 + 600 = 3400 sessions, so due.
        got = run(every_week(400, 35, 42) + [("2026-W43", 600)])
        self.assertEqual(got["state"], "due")
        self.assertEqual(got["removable_from"], "2026-10-19")
        # A slow week stays at the pace: 50 so far scaled up (233.3) is under
        # the 400 pace, so W43 counts 400 and the steady state holds.
        got = run(every_week(400, 35, 42) + [("2026-W43", 50)])
        self.assertEqual(got["state"], "not-at-pace")
        self.assertAlmostEqual(got["projected_usd"], 8 * 400 * CLOUD_SESSION_USD)
        # A burst that the pace alone would miss: W35 is heavy, so the pace is
        # (3000 + 7 * 300) / 8 = 637.5. With 1000 in W43 by Tuesday noon (not
        # due: 3100 sessions), W43 scales to 4666.7 and W36-W43 passes 3400
        # now; costing W43 at the pace alone (3075 for W37-W44) would say W45.
        got = run([("2026-W35", 3000)] + every_week(300, 36, 42) + [("2026-W43", 1000)])
        self.assertEqual(got["state"], "date")
        self.assertEqual(got["removable_from"], "2026-10-19")
        self.assertGreaterEqual(got["projected_usd"], POLICY["value_per_use_usd"])

    def test_data_ending_just_after_monday_is_not_scaled_into_a_burst(self):
        # Monday of W43, 00:30: 30 cloud sessions so far after eight weeks at
        # 400 (threshold 3400 at d = 100). Scaled by 30 minutes' share they
        # would read 10080 a week and a false date this week; the share is
        # held to one day, so W43 reads 210, under the pace, and counts 400:
        # 3200 sessions, never 3400.
        now = datetime(2026, 10, 19, 0, 30, tzinfo=timezone.utc)
        doc = paced(every_week(400, 35, 42) + [("2026-W43", 30)], generated=now)
        got = removal_policy.unused_deadline(POLICY, doc, SKILL, BOTH, 100, now, set())
        self.assertEqual(got["state"], "not-at-pace", got)
        self.assertAlmostEqual(got["projected_usd"], 8 * 400 * CLOUD_SESSION_USD)

    def test_a_stale_carried_cloud_source_makes_its_week_a_projected_one(self):
        # Friday of W43; the cloud source stopped 6 days before (Saturday of
        # W42), so W42 holds only what was seen by then: 60 sessions.
        now = datetime(2026, 10, 23, 12, tzinfo=timezone.utc)
        doc = stale_cloud(paced(every_week(430, 35, 41) + [("2026-W42", 60)], generated=now),
                          now - timedelta(days=6))
        got = removal_policy.unused_deadline(POLICY, doc, SKILL, BOTH, 100, now, set())
        # Pace is the mean of W35-W41 (430). W42 is projected at it, so W36-W43
        # is 8 * 430 minus W42's shortfall made up: 3440 sessions, over 3400.
        self.assertEqual(got["state"], "date", got)
        self.assertEqual(got["removable_from"], "2026-10-19")
        self.assertAlmostEqual(got["projected_usd"], 8 * 430 * CLOUD_SESSION_USD)
        # Not due: the census is not current, so unused_removal refuses.
        self.assertFalse(removal_policy.unused_removal(POLICY, doc, SKILL, BOTH, 100, now,
                                                       set())["remove"])

    def test_use_by_is_the_day_before_less_the_age_of_census_a_removal_reads(self):
        got = deadline(paced(every_week(430)))
        self.assertEqual(got["state"], "date")
        removable = datetime.fromisoformat(got["removable_from"])
        want = removable - timedelta(days=1) - skill_usage.CENSUS_MAX_AGE
        self.assertEqual(got["use_by"], want.date().isoformat())
        # A use on `use_by` is seen by a census generated within CENSUS_MAX_AGE
        # of the removal's Monday.
        self.assertLess(datetime.fromisoformat(got["use_by"]) + skill_usage.CENSUS_MAX_AGE,
                        removable)

    def test_a_row_whose_week_is_not_an_iso_monday_is_skipped_not_raised(self):
        base = paced(every_week(430), uses=[("2026-W41", 1)])
        bad_weeks = ("2026-11-10", "garbage", "2026-W43", "", None, 5, "2026-10-19T00:00")
        bad_rows = []
        for week in bad_weeks:
            for entry in (skill_usage.row("2026-W42", "skill", SKILL, 7, 1),
                          skill_usage.listing_row("2026-W42", "full", 9999, CLOUD),
                          skill_usage.listing_row("2026-W42", "full", 9999, LOCAL)):
                bad_rows.append({**entry, "week": week})
        doc = {**base, "rows": base["rows"] + bad_rows}
        for surface in (LOCAL, CLOUD):
            self.assertEqual(skill_usage.listing_by_week(doc, surface),
                             skill_usage.listing_by_week(base, surface))
        self.assertEqual(skill_usage.uses_by_week(doc, SKILL),
                         skill_usage.uses_by_week(base, SKILL))
        self.assertEqual(skill_usage.weight(doc, SKILL, NOW), skill_usage.weight(base, SKILL, NOW))
        self.assertEqual(skill_usage.exposure_by_surface(doc, NOW, BOTH, 8),
                         skill_usage.exposure_by_surface(base, NOW, BOTH, 8))
        for week in ("2026-11-10", "garbage", None, 5):
            self.assertIsNone(skill_usage.week_key(week))
        self.assertEqual(skill_usage.week_key("2026-11-09"),
                         datetime(2026, 11, 9, tzinfo=timezone.utc))
        self.assertEqual(deadline(doc), deadline(base))
        self.assertEqual(decide(doc), decide(base))

    def test_no_surfaces_is_unknown_even_with_local_removal_off(self):
        for local_removal in (False, True):
            with self.subTest(local_removal=local_removal):
                got = deadline(paced(every_week(430)), surfaces=(),
                               policy={**POLICY, "local_removal": local_removal})
                self.assertEqual(got["state"], "unknown")
                self.assertIn("no surface", got["why"])
                self.assertEqual((got["use_by"], got["removable_from"]), (None, None))


def _label(monday: datetime) -> str:
    year, week, _ = monday.isocalendar()
    return f"{year}-W{week:02d}"


class DeadlineNeverLateProperty(unittest.TestCase):
    """Property: if the pace holds, a skill the deadline says is not removable
    before `removable_from` is never removed before it, and one it calls
    `not-at-pace` is never removed. The future is simulated day by day: each
    later week gets the pace's sessions spread evenly by weekday, and every
    simulated day a fresh census (generated_at and every source `to` that day)
    goes through `unused_removal`."""

    CASES = 200
    SEED = 20261116

    @staticmethod
    def build(rng):
        d = rng.randint(50, 600)
        cur = datetime(2026, 10, 19, tzinfo=timezone.utc) + timedelta(weeks=rng.randint(0, 12))
        day = rng.randint(0, 6)
        now = cur + timedelta(days=day, hours=12)
        start = cur - timedelta(weeks=rng.randint(6, 14))
        counted = {LOCAL: start, CLOUD: start + timedelta(weeks=rng.randint(0, 3))}
        # Steady accrual as a multiple of the value of one use, split across
        # the surfaces; near 1 the case sits on the threshold.
        ratio, share = rng.uniform(0.5, 1.7), rng.choice([0.0, 1.0, rng.random(), rng.random()])
        per_week = {}
        for surface, part in ((CLOUD, share), (LOCAL, 1 - share)):
            full = POLICY["value_per_use_usd"] * POLICY["prefix_tokens"] / (
                d * POLICY["reread_usd_per_session"][surface] * POLICY["floor_weeks"])
            per_week[surface] = ratio * part * full
        series = {s: {} for s in BOTH}
        week = start - timedelta(weeks=1)
        while week < cur - timedelta(weeks=1):
            week += timedelta(weeks=1)
            for surface in BOTH:
                n = 0 if rng.random() < 0.05 else int(per_week[surface] * rng.uniform(0.8, 1.2))
                series[surface][week] = n
        uses = []
        if rng.random() < 0.2:
            uses.append((cur - timedelta(weeks=rng.randint(0, 9)), rng.randint(1, 3)))
        return d, cur, day, now, start, counted, series, uses

    @staticmethod
    def pace(cur, counted, series):
        out = {}
        for surface in BOTH:
            weeks = [cur - timedelta(weeks=k) for k in range(1, POLICY["floor_weeks"] + 1)]
            weeks = [m for m in weeks if counted[surface] <= m]
            out[surface] = sum(series[surface].get(m, 0) for m in weeks) / len(weeks)
        return out

    def run_case(self, rng, tally):
        d, cur, day, now, start, counted, series, uses = self.build(rng)
        pace = self.pace(cur, counted, series)
        # The current week so far: usually the pace's share, sometimes a burst.
        seen = {}
        for surface in BOTH:
            so_far = int(pace[surface] * day / 7 * (rng.uniform(1, 3) if rng.random() < 0.4 else 1))
            seen[surface] = (so_far, max(int(pace[surface]), so_far))

        def current(surface, k):
            so_far, total = seen[surface]
            return so_far + (total - so_far) * (k - day) // (7 - day)

        template = skill_usage.document(
            [], now, start, sessions_scanned=1,
            cloud_guidance={"from": start, "records_scanned": 1, "listing_recorded": True},
            skill_keys=[SKILL])
        skill_usage.add_rows(template, [], skill_usage.digest_source(
            counted[CLOUD] - timedelta(days=7), now, 0, surface=CLOUD))
        base = [skill_usage.row(_label(m), "skill", SKILL, n, 1) for m, n in uses]
        base += [skill_usage.listing_row(_label(m), "full", n, surface)
                 for surface in BOTH for m, n in series[surface].items()]

        def census_on(offset):
            """The census generated `offset` days after `now`."""
            moment = now + timedelta(days=offset)
            week, k = divmod(day + offset, 7)
            rows = list(base)
            for surface in BOTH:
                for j in range(week + 1):
                    if j == 0:
                        n = current(surface, k) if week == 0 else seen[surface][1]
                    elif j < week:
                        n = int(pace[surface])
                    else:
                        n = int(pace[surface]) * k // 7
                    if n:
                        rows.append(skill_usage.listing_row(
                            _label(cur + timedelta(weeks=j)), "full", n, surface))
            stamp = moment.strftime(skill_usage.STAMP)
            return moment, {**template, "generated_at": stamp, "rows": rows,
                            "sources": [{**src, "to": stamp} for src in template["sources"]]}

        def removed(offset):
            moment, doc = census_on(offset)
            return removal_policy.unused_removal(POLICY, doc, SKILL, BOTH, d, moment, set())["remove"]

        got = removal_policy.unused_deadline(POLICY, census_on(0)[1], SKILL, BOTH, d, now, set())
        tally[got["state"]] += 1
        if got["state"] == "due":
            self.assertTrue(removed(0), got)
            return
        if got["state"] == "date":
            horizon = (datetime.fromisoformat(got["removable_from"]).replace(tzinfo=timezone.utc)
                       - now).days + 15
        elif got["state"] == "not-at-pace":
            horizon = 10 * 7
        else:
            return
        for offset in range(horizon + 1):
            if not removed(offset):
                continue
            day_x = now + timedelta(days=offset)
            self.assertEqual(got["state"], "date", (offset, got))
            rf = datetime.fromisoformat(got["removable_from"]).replace(tzinfo=timezone.utc)
            self.assertLessEqual(rf, day_x, (offset, got))
            use_by = datetime.fromisoformat(got["use_by"]).replace(tzinfo=timezone.utc)
            self.assertLess(use_by + skill_usage.CENSUS_MAX_AGE, day_x, (offset, got))
            tally["removed"] += 1
            tally["removed-at-" + ("rf" if day_x - rf < timedelta(days=7) else "later")] += 1
            return

    def test_a_removal_is_never_earlier_than_the_deadline_when_the_pace_holds(self):
        import collections
        rng = random.Random(self.SEED)
        tally = collections.Counter()
        for index in range(self.CASES):
            with self.subTest(case=index):
                self.run_case(rng, tally)
        # Not vacuous: each state and an actual simulated removal occurred.
        self.assertGreaterEqual(tally["due"], 10, tally)
        self.assertGreaterEqual(tally["date"], 30, tally)
        self.assertGreaterEqual(tally["not-at-pace"], 10, tally)
        self.assertGreaterEqual(tally["removed"], 20, tally)


class UsageRefactorRegressionTests(unittest.TestCase):
    """`weight` and `exposure_by_surface` now sum `uses_by_week` and
    `listing_by_week`; their answers did not change."""

    def test_weight_sums_calls_reads_and_cloud_digests_in_the_window(self):
        doc = census(cloud=5, local=3, uses=[(SKILL, 2), (f"acsi-coding-anywhere:{SKILL}", 3),
                                             (KEPT, 100)])
        rows = [skill_usage.row("2026-W30", "skill", SKILL, 90, 50),             # before the window
                skill_usage.row("2026-W42", "skill", SKILL, 8, 4),
                skill_usage.read_row("2026-10-12", SKILL, 7),
                skill_usage.read_row("2026-10-12", KEPT, 700),
                skill_usage.digest_row("2026-10-19", SKILL, None, "a" * 12, 12, 11, CLOUD),
                skill_usage.digest_row("2026-10-19", SKILL, None, "b" * 12, 13, 1, LOCAL)]  # ignored
        skill_usage.add_rows(doc, rows, skill_usage.digest_source(NOW - timedelta(weeks=20), NOW, 0))
        # Sessions 2 + 3 + 4 (not W42's 8 calls), the read 7 and the cloud digest 11; never the local digest.
        self.assertEqual(skill_usage.weight(doc, SKILL, NOW), 27)
        self.assertEqual(skill_usage.weight(doc, SKILL, NOW, weeks=1), 16)   # W43: 2 + 3 + 11
        self.assertEqual(skill_usage.weight(doc, SKILL, NOW, weeks=20), 77)  # adds W30's 50
        self.assertEqual(skill_usage.weight(doc, "nothing", NOW), 0)
        self.assertEqual(skill_usage.weight(doc, "other", NOW), 0)
        self.assertIsNone(skill_usage.weight(None, SKILL, NOW))
        self.assertIsNone(skill_usage.weight(doc, SKILL, NOW + timedelta(days=30)))

    def test_exposure_by_surface_counts_full_listings_from_counted_weeks(self):
        doc = census(cloud=3400, local=7, truncated=5)
        self.assertEqual(skill_usage.exposure_by_surface(doc, NOW), {"local": 7, "cloud": 3400})
        self.assertEqual(skill_usage.exposure_by_surface(doc, NOW, (CLOUD,)), {"cloud": 3400})
        # The cloud counts from a week after its first record: 10-14 is counted from 10-21.
        late = census(cloud=3400, local=7, cloud_from=datetime(2026, 10, 14, tzinfo=timezone.utc))
        self.assertEqual(skill_usage.exposure_by_surface(late, NOW), {"local": 7, "cloud": 0})
        # No cloud source at all counts nothing; unrecorded listings are unknown.
        self.assertEqual(skill_usage.exposure_by_surface(
            census(cloud=3400, cloud_source=False), NOW)["cloud"], 0)
        self.assertIsNone(skill_usage.exposure_by_surface(
            census(cloud=3400, recorded=False), NOW)["cloud"])
        # An older week is inside the default window but not a one-week one.
        old = paced(listings=[("2026-W40", 9), ("2026-W43", 1)], local=[("2026-W40", 4)])
        self.assertEqual(skill_usage.exposure_by_surface(old, NOW), {"local": 4, "cloud": 10})
        self.assertEqual(skill_usage.exposure_by_surface(old, NOW, weeks=1), {"local": 0, "cloud": 1})
        self.assertIsNone(skill_usage.exposure_by_surface(None, NOW))
        self.assertIsNone(skill_usage.exposure_by_surface(
            census(cloud=1, generated=NOW - timedelta(days=15)), NOW))


def unused_inputs(exempt=()):
    return lambda: (POLICY, set(exempt))


class UnusedRemovalFlowTests(t70.Base):
    """The removal pull request, through the same flow as a `retire` verdict."""

    def setUp(self):
        super().setUp()
        self.set_skills({SKILL: 100, KEPT: 100})
        self.usage = self.write_usage(census(cloud=3400, uses=[(KEPT, 1)]))

    def set_skills(self, sizes):
        """Rewrite each skill's SKILL.md to a description of `sizes[skill]`
        tokens, and commit it."""
        for skill, d in sizes.items():
            path = self.registry / "plugins" / t70.PLUGIN / "skills" / skill / "SKILL.md"
            path.write_text(body_for(d).replace("example-skill", skill, 1)
                            if skill != SKILL else body_for(d))
        t70.git(self.registry, "commit", "-qam", "descriptions", "--allow-empty")

    def write_usage(self, doc):
        path = self.tmp / "usage.json"
        path.write_text(json.dumps(doc))
        return path

    def gates(self, mode="auto", **verdicts):
        return t70.gates_doc(mode, {"kept-skill": {"verdict": "keep",
                                                   "reason": "a cell shows benefit",
                                                   "cells": []}, **verdicts})

    def go(self, doc=None, *extra, usage=True, exempt=(), env=t70.AUTO_ENV, **kw):
        argv = list(extra)
        if usage:
            argv += ["--usage", str(self.usage)]
        if "--allow-mode" not in argv:
            argv += ["--allow-mode", "auto"]
        with mock.patch.object(retire_skill, "unused_inputs", unused_inputs(exempt)):
            return t70.Base.run_main(self, doc or self.gates(), *argv, env=env, **kw)

    def test_opens_the_removal_with_the_same_flow_as_a_retire_verdict(self):
        code, out, err, fake = self.go()
        self.assertEqual(code, 0, err)
        branch = f"retire-skill/{SKILL}"
        self.assertEqual(t70.git(self.registry, "branch", "--show-current").strip(), branch)
        self.assertFalse((self.registry / "plugins" / t70.PLUGIN / "skills" / SKILL).exists())
        changed = sorted(t70.git(self.registry, "diff", "--name-only", "main", "HEAD").split())
        self.assertEqual(changed, sorted([
            "docs/skill-impact.md", f"plugins/{t70.PLUGIN}/.claude-plugin/plugin.json",
            f"plugins/{t70.PLUGIN}/plugin.json",
            f"plugins/{t70.PLUGIN}/skills/{SKILL}/SKILL.md",
            "scripts/plugin_layout.json", "README.md", "skills.lock"]))
        self.assertEqual(json.loads((self.registry / "plugins" / t70.PLUGIN /
                                     "plugin.json").read_text())["version"], "2.0.0")
        self.assertEqual(fake.pushes, [(self.registry.resolve(), branch)])
        url = "https://github.com/" + "example-adopter/acsi-agentskills/pull/999"
        writes = [args for args, _ in fake.calls if args[:2] != ["api", "--paginate"]]
        self.assertEqual(writes[0][:2], ["pr", "create"])
        self.assertIn(f"Remove {t70.PLUGIN}/{SKILL}: unused", " ".join(writes[0]))
        self.assertIn("--auto", writes[3])  # armed, after the review passed
        self.assertEqual(writes[3][:3], ["pr", "merge", url])
        self.assertIn("agent-authored", writes[5])
        self.assertEqual(len(writes), 6)
        for message in t70.git(self.registry, "log", "--format=%B%x00", "main..HEAD").split("\0"):
            if message.strip():
                self.assertTrue(message.strip().endswith("Agent: claude-code"), message)
        self.assertIn(f"{t70.PLUGIN}/{SKILL}: unused",
                      t70.git(self.registry, "log", "--format=%s", "main..HEAD"))

    def test_the_skill_impact_entry_says_unused(self):
        self.go()
        text = t70.git(self.registry, "show", "HEAD:docs/skill-impact.md")
        self.assertIn(f"## 2026-10-25 — {t70.PLUGIN}/{SKILL} — remove", text)
        self.assertIn("reason `unused`", text)
        self.assertNotIn("no benefit", text.split("## 2026-10-23")[0])
        self.assertIn("python3 scripts/restore_skill.py example-skill", text)

    def test_the_body_states_the_figures_and_how_to_restore(self):
        _, _, _, fake = self.go()
        body = next(s for a, s in fake.calls if a[:2] == ["pr", "create"])
        first = body.split("\n")[0]
        self.assertTrue(retire_skill.UNUSED_BASIS_RE.match(first), first)
        self.assertEqual(retire_skill.BASIS_RE.match(first).group(1), AS_OF)
        self.assertIsNone(retire_skill.BASIS_RE.match("Removes `x`: it is **keep** as of "
                                                      f"{AS_OF} ("))
        for text in ("cloud: 3400 full-listing session(s)", "local: 0 full-listing",
                     "N* = V x P / (d x R) = 3400 sessions", "Uses in the window: 0",
                     "(description tokens", ": 100.", "$10.00, against V = $10 for one use",
                     f"the 8 ISO weeks from {FLOOR_START}",
                     "`python3 scripts/restore_skill.py example-skill`",
                     "fresh branch from main", "bumps the plugin's MINOR version",
                     "1.2.7 -> 2.0.0", "no human review", "Adversarial-review: pass"):
            self.assertIn(text, body)
        self.assertTrue(body.endswith(retire_skill.AGENT_MARKER + "\n"))
        notice = next(s for a, s in fake.calls if a[:2] == ["issue", "create"])
        self.assertIn("as **unused**", notice)
        self.assertIn("pull/999", notice)
        self.assertIn("restore_skill.py example-skill", notice)

    def test_a_retire_verdict_has_priority_and_only_one_removal_is_opened(self):
        verdict = {"verdict": "retire", "reason": "every cell shows no benefit",
                   "removal": "auto", "removal_reason": "4 cells with headroom",
                   "cells": [t70.cell(f, m) for f in ("basic", "edge") for m in t70.MODELS]}
        # `other-skill` is the retire verdict's; example-skill is the unused one.
        self.usage = self.write_usage(census(cloud=3400))
        code, out, err, fake = self.go(self.gates(**{KEPT: verdict}))
        self.assertEqual(code, 0, err)
        self.assertEqual(t70.git(self.registry, "branch", "--show-current").strip(),
                         f"retire-skill/{KEPT}")
        body = next(s for a, s in fake.calls if a[:2] == ["pr", "create"])
        self.assertIn("is **retire** as of", body.split("\n")[0])
        self.assertEqual(len([a for a, _ in fake.calls if a[:2] == ["pr", "create"]]), 1)
        self.assertTrue((self.registry / "plugins" / t70.PLUGIN / "skills" / SKILL).is_dir())

    def test_the_candidate_with_the_most_accrued_cost_is_picked(self):
        self.set_skills({SKILL: 100, KEPT: 200})
        self.usage = self.write_usage(census(cloud=3400))
        code, out, err, fake = self.go()
        self.assertEqual(code, 0, err)
        self.assertEqual(t70.git(self.registry, "branch", "--show-current").strip(),
                         f"retire-skill/{KEPT}")
        self.assertEqual(len(fake.pushes), 1)

    def test_a_tie_goes_to_the_name(self):
        self.set_skills({SKILL: 100, KEPT: 100})
        self.usage = self.write_usage(census(cloud=3400))
        self.go()
        self.assertEqual(t70.git(self.registry, "branch", "--show-current").strip(),
                         f"retire-skill/{SKILL}")  # example-skill < other-skill

    def test_a_candidate_decided_by_a_closed_pr_gives_way_to_the_next(self):
        self.usage = self.write_usage(census(cloud=3400))
        fake = t70.FakeGitHub(closed=[{
            "number": 8, "head": f"retire-skill/{SKILL}",
            "url": "https://github.com/Adam-S-Daniel/adam-agentskills/pull/8"}])
        code, out, err, fake = self.go(fake=fake)
        self.assertEqual(code, 0, err)
        self.assertEqual(t70.git(self.registry, "branch", "--show-current").strip(),
                         f"retire-skill/{KEPT}")

    def test_every_candidate_decided_opens_nothing(self):
        self.usage = self.write_usage(census(cloud=3400))
        fake = t70.FakeGitHub(closed=[{
            "number": n, "head": f"retire-skill/{s}",
            "url": f"https://github.com/example-adopter/acsi-agentskills/pull/{n}"}
            for n, s in ((8, SKILL), (9, KEPT))])
        code, out, err, fake = self.go(fake=fake)
        self.assertEqual(code, 0, err)
        self.assertIn("none removable now", out)
        self.assertEqual(fake.pushes, [])
        self.assertUntouched()

    def test_a_used_skill_is_not_removed(self):
        self.usage = self.write_usage(census(cloud=3400, uses=[(SKILL, 1), (KEPT, 1)]))
        code, out, err, fake = self.go()
        self.assertEqual(code, 0, err)
        self.assertIn("none is unused enough", out)
        self.assertEqual((fake.pushes, fake.writes()), ([], []))
        self.assertUntouched()

    def test_a_use_under_a_plugin_prefix_blocks_the_removal(self):
        self.usage = self.write_usage(census(cloud=3400, uses=[
            (f"acsi-coding-anywhere:{SKILL}", 1), (f"acsi:{KEPT}", 1)]))
        self.assertEqual(self.go()[3].pushes, [])

    def test_an_exempt_skill_is_not_removed(self):
        code, out, err, fake = self.go(exempt={SKILL, KEPT})
        self.assertEqual((code, fake.pushes), (0, []))
        self.assertUntouched()

    def test_too_little_exposure_removes_nothing(self):
        self.usage = self.write_usage(census(cloud=3399))
        self.assertEqual(self.go()[3].pushes, [])

    def registry_with(self, name, plugin):
        """A registry holding SKILL under `plugin` and KEPT (which has a use)
        under acsi-coding-anywhere, each with a 100-token description."""
        root = t70.make_registry(self.tmp / name, skills=(
            (plugin, SKILL), (plugin, "third"), (t70.PLUGIN, KEPT)))
        for p in root.glob("plugins/*/skills/*"):
            (p / "SKILL.md").write_text(body_for(100).replace("example-skill", p.name, 1))
        t70.git(root, "commit", "-qam", "descriptions")
        return root

    def test_a_local_only_plugin_skill_is_never_removed(self):
        # 10 million full local listings and no cloud session: far past any
        # threshold, but a skill that reaches only the local surface is paused.
        self.usage = self.write_usage(census(local=10 ** 7, cloud=0, cloud_source=False,
                                             uses=[(KEPT, 1), ("third", 1)]))
        local = self.registry_with("local-only", "acsi-coding-local")
        code, out, err, fake = self.go(registries=[f"acsi-agentskills={local}"])
        self.assertEqual((code, fake.pushes), (0, []), err)
        self.assertIn("none is unused enough", out)
        # The control: the same census removes it once its plugin reaches cloud
        # (a cloud source is then needed too, so the cloud surface is counted).
        self.usage = self.write_usage(census(local=10 ** 7, cloud=0,
                                             uses=[(KEPT, 1), ("third", 1)]))
        anywhere = self.registry_with("anywhere", t70.PLUGIN)
        code, out, err, fake = self.go(registries=[f"acsi-agentskills={anywhere}"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(fake.pushes), 1)
        self.assertEqual(t70.git(anywhere, "branch", "--show-current").strip(),
                         f"retire-skill/{SKILL}")

    def test_proposal_mode_or_no_auto_credential_opens_nothing(self):
        code, out, err, fake = self.go(self.gates("proposal"))
        self.assertEqual((code, fake.pushes, fake.writes()), (0, [], []))
        code, out, err, fake = self.go(self.gates(), "--allow-mode", "proposal")
        self.assertEqual((code, fake.pushes, fake.writes()), (0, [], []))
        code, out, err, fake = self.go(self.gates(), "--fallback-to-proposal",
                                       "--allow-mode", "proposal")
        self.assertEqual((code, fake.pushes, fake.writes()), (0, [], []))

    def test_no_usage_file_opens_nothing(self):
        code, out, err, fake = self.go(usage=False)
        self.assertEqual((code, fake.pushes), (0, []))
        self.assertIn("no skill has a retire verdict", out)

    def test_an_open_loop_pull_request_holds_the_slot(self):
        fake = t70.FakeGitHub(prs=[{"number": 3, "head": "eval-improve/x", "url":
                                    "https://github.com/Adam-S-Daniel/adam-agentskills/pull/3"}])
        code, out, err, fake = self.go(fake=fake)
        self.assertEqual((code, fake.pushes, fake.writes()), (0, [], []))
        self.assertIn("already open", out)

    def test_a_blocked_review_leaves_it_unarmed_like_any_removal(self):
        def blocked(subject, checkout, base, verdict, dirs):
            self.assertTrue(verdict.startswith("unused as of"), verdict)
            return {"outcome": "block", "rounds": [], "findings": [], "why": "a blocker"}
        code, out, err, fake = self.go(review=blocked)
        self.assertEqual(code, 0, err)
        self.assertEqual(fake.pushes, [])
        self.assertIn("held the removal", out)
        self.assertTrue(any(a[:2] == ["issue", "create"] for a, _ in fake.calls))

    def test_the_dry_run_prints_the_plan_and_writes_nothing(self):
        code, out, err, fake = self.go(None, "--dry-run", env=t70.SCHEDULE)
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertEqual((plan["action"], plan["removal_reason"], plan["skill"]),
                         ("removal", "unused", SKILL))
        self.assertEqual(plan["unused"]["threshold"]["cloud"], 3400)
        self.assertEqual(fake.pushes, [])
        self.assertUntouched()

    def test_the_committed_policy_and_exemptions_are_what_main_reads(self):
        policy, exempt = retire_skill.unused_inputs()
        self.assertEqual(policy, POLICY)
        self.assertIn("finding-unknowns", exempt)
        self.assertIn("preview-environments", exempt)


UNUSED_BODY = (f"Removes `plugins/{t70.PLUGIN}/skills/{SKILL}`: it is **unused** as of "
               f"{AS_OF} (no use in 8 weeks).\n\nFigures.\n")


def unused_pr(**kw):
    return {**tw.pr(created_at="2026-10-24T00:00:00Z", **kw), "body": UNUSED_BODY}


def verdicts_doc(mode="auto"):
    return tw.doc({"kept-skill": tw.VERDICTS["keep"]}, as_of=AS_OF, mode=mode)


class WithdrawUnusedTests(unittest.TestCase):
    """An unused removal has no `retire` verdict: it is kept while the skill
    stays unused and withdrawn once it is used or exempt."""

    def decide(self, check, mode="auto", **kw):
        return retire_skill.withdrawal_decision(unused_pr(**kw), verdicts_doc(mode),
                                                "skill", check)

    def test_kept_while_the_skill_stays_unused(self):
        got = self.decide(lambda s: ("supported", "still unused"))
        self.assertEqual((got["action"], got["subject"]), ("keep", SKILL))

    def test_withdrawn_when_the_skill_was_used_since(self):
        got = self.decide(lambda s: ("stale", "the skill has been used (2 use(s))"))
        self.assertEqual((got["action"], got["subject"]), ("withdraw", SKILL))
        self.assertTrue(got["unused"])
        self.assertIn("has been used", got["why"])

    def test_unknown_keeps_it(self):
        self.assertEqual(self.decide(lambda s: ("unknown", "no census"))["action"], "keep")
        self.assertEqual(self.decide(None)["action"], "keep")

    def test_the_proposal_switch_still_disarms_it(self):
        got = self.decide(lambda s: ("supported", "still unused"), mode="proposal")
        self.assertEqual(got["action"], "disarm")

    def test_a_removal_opened_on_newer_results_than_the_verdicts_is_kept(self):
        body = UNUSED_BODY.replace(AS_OF, "20261101T000000Z")
        pr = {**unused_pr(), "body": body, "created_at": "2026-11-01T01:00:00Z"}
        got = retire_skill.withdrawal_decision(pr, verdicts_doc(), "skill",
                                               lambda s: ("stale", "used"))
        self.assertEqual(got["action"], "keep")
        self.assertIn("newer results", got["why"])

    def test_a_retire_removal_is_still_judged_by_its_verdict(self):
        pr = {**tw.pr(), "body": "Removes `x`: its retirement verdict in y is **retire** "
                                 "as of 20261024T000000Z (z)."}
        check = mock.Mock(return_value=("supported", "still unused"))
        gates = tw.doc({SKILL: tw.VERDICTS["keep"]}, as_of=AS_OF)
        got = retire_skill.withdrawal_decision(pr, gates, "skill", check)
        self.assertEqual(got["action"], "withdraw")  # its verdict is keep
        check.assert_not_called()

    def test_the_withdrawal_calls_and_texts_say_the_skill_is_used(self):
        gh = tw.FakeGh()
        lines = retire_skill.withdraw_stale(
            verdicts_doc(), [unused_pr()], "skill", gh, None,
            delete=lambda *a: None,
            items=retire_skill.withdraw_plan(verdicts_doc(), [unused_pr()], "skill", None,
                                             lambda s: ("stale", "the skill has been used")))
        self.assertTrue(lines[0].startswith("withdrew #41: the skill has been used"), lines)
        comment = next(s for a, s in gh.calls if a[:2] == ["pr", "comment"])
        self.assertIn("opened because the skill was unused, and it no longer is", comment)
        issue = next(s for a, s in gh.calls if a[:2] == ["issue", "create"])
        self.assertIn("the skill is no longer unused", issue)
        self.assertIn("if the skill is unused again", issue)

    def test_a_kept_unused_removal_makes_no_write(self):
        gh = tw.FakeGh()
        lines = retire_skill.withdraw_stale(
            verdicts_doc(), [unused_pr()], "skill", gh,
            items=retire_skill.withdraw_plan(verdicts_doc(), [unused_pr()], "skill", None,
                                             lambda s: ("supported", "still unused")))
        self.assertTrue(lines[0].startswith("kept #41"), lines)
        self.assertEqual(gh.writes(), [])


class UnusedCheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def usage(self, doc):
        path = self.tmp / "usage.json"
        path.write_text(json.dumps(doc))
        return path

    def check(self, doc, exempt=(), policy_ok=True):
        path = self.usage(doc) if doc is not None else self.tmp / "missing.json"
        inputs = (unused_inputs(exempt) if policy_ok else mock.Mock(
            side_effect=retire_skill.RetireError("bad")))
        with mock.patch.object(retire_skill, "unused_inputs", inputs):
            return retire_skill.unused_checker(verdicts_doc(), path)(SKILL)

    def test_still_unused_is_supported(self):
        self.assertEqual(self.check(census(cloud=100))[0], "supported")

    def test_a_use_in_the_floor_window_is_stale(self):
        state, why = self.check(census(cloud=100, uses=[(f"acsi:{SKILL}", 3)]))
        self.assertEqual(state, "stale")
        self.assertIn("3 use(s) in the last 8 weeks", why)

    def test_becoming_exempt_is_stale(self):
        self.assertEqual(self.check(census(cloud=100), exempt={SKILL})[0], "stale")

    def test_a_missing_or_stale_census_or_policy_is_unknown(self):
        self.assertEqual(self.check(None)[0], "unknown")
        old = census(cloud=100, generated=NOW - timedelta(days=15))
        self.assertEqual(self.check(old)[0], "unknown")
        self.assertEqual(self.check(census(cloud=100), policy_ok=False)[0], "unknown")
        no_path = retire_skill.unused_checker(verdicts_doc(), None)
        with mock.patch.object(retire_skill, "unused_inputs", unused_inputs()):
            self.assertEqual(no_path(SKILL)[0], "unknown")


class WorkflowWiringTests(unittest.TestCase):
    """The workflows hand the usage census to every skill pass."""

    def test_each_skill_pass_gets_the_usage_file(self):
        for name in ("skill-coverage.yml", "loop-pr-refresh.yml"):
            text = (ROOT / ".github" / "workflows" / name).read_text()
            for marker in ("scripts/retire_skill.py --withdraw-stale \\\n"
                           "            --gates",):
                start = text.index(marker)
                step = text[start:text.index("\n\n", start)]
                self.assertIn("--usage", step, name)
        text = (ROOT / ".github" / "workflows" / "skill-coverage.yml").read_text()
        act = text[text.index("python3 scripts/retire_skill.py \\\n"):]
        self.assertIn("--usage", act.split("\n\n")[0])
        self.assertIn("registry-agentskills", act.split("\n\n")[0])


if __name__ == "__main__":
    unittest.main()
