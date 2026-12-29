"""The estimator's shared test vectors (skills-evals#1265, section 4.2), run
through this repo's adapters, and the one `delta_bounds` call behind every
meter-range reader.

`vendor/usage_weights/data/vectors/v1.json` and `v2.json` ship inside the pinned
package (`evals/usage-weights.lock`). `reading_bounds` and `delta_bounds` go
through the adapters in `harness/allowance_points.py` (`reading_range`,
`delta_range`), and v2's `table_for` through `allowance_points.charged_table`
over the index document each case carries;
the functions this repo has no adapter for (`tokens_from_usage`,
`resolve_model`, `estimate`, `api_usd`) go to the vendored package itself,
because `role_records` and `estimate_blocks` take run summaries, not the
vectors' records. A mismatch fails with the vector id.

The second half holds the three run readers (`eval_facts.meter_range`,
`run_costs._meter_range`, `ingest_routine_results._week_range`), which now
share `allowance_points.week_range`, to the figures their own copies of the
arithmetic gave before. Invented data only."""

from __future__ import annotations

import dataclasses
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "harness"))

import allowance_points as ap  # noqa: E402
import eval_facts  # noqa: E402
import ingest_routine_results as ingest  # noqa: E402
import run_costs  # noqa: E402

VECTORS_DIR = ROOT / "vendor" / "usage_weights" / "data" / "vectors"
VECTORS = VECTORS_DIR / "v1.json"
VECTORS_V2 = VECTORS_DIR / "v2.json"
REL_TOL = 1e-9
ABS_TOL = 1e-12


def _jsonable(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def same(a, b) -> bool:
    """Numbers to a relative 1e-9, everything else exactly (the vector file's rule)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def adapters() -> dict:
    """Each vector fn, as this repo calls it."""
    package = ap._package()
    return {
        "reading_bounds": lambda i: ap.reading_range(i["percent"], i["reader"]),
        "delta_bounds": lambda i: ap.delta_range(i["before"], i["after"], i["reader"]),
        "tokens_from_usage": lambda i: package.tokens_from_usage(i["usage"]),
        "resolve_model": lambda i: package.records.resolve_model(i["model"], i["models"]),
        "estimate": lambda i: package.estimate(
            i["records"], package.load_table(i["table"]), i.get("meter", "all_models"),
            i.get("on_unknown", "error")),
        "api_usd": lambda i: package.api_usd(
            i["records"], package.table.load_prices(i["prices"]), i.get("on_unknown", "error")),
        "table_for": lambda i: ap.charged_table(i["instant"], index=i["index"]),
    }


def mismatch(case: dict, functions: dict) -> str | None:
    """None when the adapter gives what the vector expects, else why not."""
    expect = case["expect"]
    refused = isinstance(expect, dict) and "error" in expect
    try:
        got = _jsonable(functions[case["fn"]](case["input"]))
    except Exception as error:  # compared with the expected error below
        name = type(error).__name__
        if not refused:
            return f"raised {name}: {error}"
        return None if expect["error"] == name else f"raised {name}, expected {expect['error']}"
    if refused:
        return f"expected {expect['error']}, got {json.dumps(got)}"
    return None if same(got, expect) else f"expected {json.dumps(expect)}, got {json.dumps(got)}"


class VectorTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        ap.read_lock()  # the vendored file is the locked one
        cls.doc = json.loads(VECTORS.read_text(encoding="utf-8"))
        cls.functions = adapters()

    def test_the_vector_file_is_the_shape_this_test_reads(self):
        self.assertEqual(self.doc["schema"], 1)
        self.assertGreaterEqual(len(self.doc["cases"]), 30)
        ids = [case["id"] for case in self.doc["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        for case in self.doc["cases"]:
            self.assertEqual(set(case), {"id", "fn", "input", "expect"}, case["id"])
            self.assertIn(case["fn"], self.functions, case["id"])

    def test_every_vector_matches_this_repos_adapters(self):
        for case in self.doc["cases"]:
            with self.subTest(vector=case["id"]):
                self.assertIsNone(mismatch(case, self.functions), case["id"])

    def test_a_wrong_expectation_fails_naming_the_vector(self):
        case = next(c for c in self.doc["cases"] if c["fn"] == "delta_bounds")
        wrong = {**case, "expect": [case["expect"][0] + 1, case["expect"][1]]}
        self.assertIn("expected", mismatch(wrong, self.functions))
        with self.assertRaises(AssertionError) as raised:
            self.assertIsNone(mismatch(wrong, self.functions), wrong["id"])
        self.assertIn(wrong["id"], str(raised.exception))

    def test_an_error_that_does_not_happen_fails(self):
        case = {"id": "reading_bounds.x", "fn": "reading_bounds",
                "input": {"percent": 1, "reader": "cli"},
                "expect": {"error": "ValueError"}}
        self.assertIn("expected ValueError", mismatch(case, self.functions))

    def test_the_vectors_cover_both_readers_through_the_adapters(self):
        for fn in ("reading_bounds", "delta_bounds"):
            readers = {c["input"]["reader"] for c in self.doc["cases"] if c["fn"] == fn}
            self.assertTrue({ap.CLI, ap.USAGE_ENDPOINT} <= readers, fn)


class TableForVectorTests(unittest.TestCase):
    """v2: `table_for`, through this repo's adapter."""

    @classmethod
    def setUpClass(cls):
        ap.read_lock()
        cls.doc = json.loads(VECTORS_V2.read_text(encoding="utf-8"))
        cls.functions = adapters()

    def test_the_vector_file_is_the_shape_this_test_reads(self):
        self.assertEqual(self.doc["schema"], 1)
        self.assertEqual(self.doc["version"], 2)
        ids = [case["id"] for case in self.doc["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 20)
        for case in self.doc["cases"]:
            self.assertEqual(set(case), {"id", "fn", "input", "expect"}, case["id"])
            self.assertEqual(case["fn"], "table_for", case["id"])

    def test_every_vector_matches_this_repos_adapter(self):
        for case in self.doc["cases"]:
            with self.subTest(vector=case["id"]):
                self.assertIsNone(mismatch(case, self.functions), case["id"])

    def test_the_committed_index_answers_every_instant_on_record_with_its_table(self):
        for instant in ("2025-01-01T00:00:00Z", "2026-10-19T17:00:00Z", "2026-12-09T12:00:00Z",
                        "2026-12-09T07:00:00-05:00"):
            self.assertEqual(ap.charged_table(instant), "2026-11-20", instant)
            self.assertEqual(ap.current_table(instant), "2026-11-20", instant)
        self.assertEqual(ap.charged_table("2040-01-01T00:00:00Z"), "2026-12-27")

    def test_a_wrong_expectation_fails_naming_the_vector(self):
        case = next(c for c in self.doc["cases"] if c["expect"] == "t2")
        wrong = {**case, "expect": "t1"}
        self.assertIn("expected", mismatch(wrong, self.functions))
        with self.assertRaises(AssertionError) as raised:
            self.assertIsNone(mismatch(wrong, self.functions), wrong["id"])
        self.assertIn(wrong["id"], str(raised.exception))


class DeltaRangeUnchangedTests(unittest.TestCase):
    """`delta_range` now asks the package's `delta_bounds`; no figure moves."""

    @staticmethod
    def before_the_change(before, after, reader):
        b_low, b_high = ap.reading_range(before, reader)
        a_low, a_high = ap.reading_range(after, reader)
        return a_low - b_high, a_high - b_low

    def test_the_same_figures_over_a_grid_of_readings_for_both_readers(self):
        readings = [0, 1, 2, 7, 49, 50, 63, 64, 99, 100, 101, 130, 12.5, 63.25]
        checked = 0
        for reader in (ap.CLI, ap.USAGE_ENDPOINT):
            for before in readings:
                for after in readings:
                    with self.subTest(reader=reader, before=before, after=after):
                        self.assertEqual(ap.delta_range(before, after, reader),
                                         self.before_the_change(before, after, reader))
                    checked += 1
        self.assertEqual(checked, 2 * len(readings) ** 2)

    def test_every_whole_percent_pair_gives_floats_equal_to_before(self):
        for reader in (ap.CLI, ap.USAGE_ENDPOINT):
            for before in range(0, 131):
                for after in range(0, 131):
                    got = ap.delta_range(before, after, reader)
                    self.assertEqual(got, self.before_the_change(before, after, reader))
                    self.assertTrue(all(isinstance(x, float) for x in got))

    def test_an_unknown_reader_is_still_refused(self):
        with self.assertRaises(ValueError):
            ap.delta_range(1, 2, "guess")


class RunReadersUnchangedTests(unittest.TestCase):
    """The three run readers give what each gave from its own copy of the
    fraction-to-points arithmetic."""

    FRACTIONS = [0.0, 0.01, 0.07, 0.29, 0.5, 0.63, 0.64, 0.99, 1.0, 1.01, 1.5]

    @staticmethod
    def old_arithmetic(before, after):
        low, high = ap.delta_range(float(before) * 100, float(after) * 100, ap.CLI)
        return max(0.0, low), max(0.0, high)

    @staticmethod
    def old_arithmetic_unscaled_floats(before, after):
        # eval_facts and run_costs passed `week["from"] * 100` without float().
        low, high = ap.delta_range(before * 100, after * 100, ap.CLI)
        return max(0.0, low), max(0.0, high)

    def test_all_three_readers_over_a_grid_of_fractions(self):
        checked = 0
        for before in self.FRACTIONS:
            for after in self.FRACTIONS:
                week = {"from": before, "to": after, "delta": after - before,
                        "window_reset": False}
                usage = {"meter_delta": {"windows": {"seven_day": week}}}
                want = self.old_arithmetic_unscaled_floats(before, after)
                with self.subTest(before=before, after=after):
                    self.assertEqual(eval_facts.meter_range(week), want)
                    self.assertEqual(run_costs._meter_range(week), want)
                    self.assertEqual(ingest._week_range(usage), want)
                    self.assertEqual(ap.week_range(before, after), want)
                    self.assertEqual(want, self.old_arithmetic(before, after))
                checked += 1
        self.assertEqual(checked, len(self.FRACTIONS) ** 2)

    def test_whole_number_fractions_give_the_same_floats(self):
        for before, after in ((0, 1), (1, 1), (2, 1)):
            week = {"from": before, "to": after, "delta": after - before,
                    "window_reset": False}
            self.assertEqual(eval_facts.meter_range(week),
                             self.old_arithmetic_unscaled_floats(before, after))

    def test_the_low_end_is_held_at_zero_and_a_reset_has_no_range(self):
        week = {"from": 0.63, "to": 0.63, "delta": 0, "window_reset": False}
        self.assertEqual(ap.week_range(0.63, 0.63), (0.0, 1.0))
        self.assertEqual(eval_facts.meter_range(week), (0.0, 1.0))
        self.assertEqual(eval_facts.meter_range({**week, "window_reset": True}), (None, None))
        self.assertIsNone(run_costs._meter_range({**week, "window_reset": True}))

    def test_a_missing_reading_keeps_the_measured_delta_as_both_ends(self):
        usage = {"meter_delta": {"windows": {"seven_day": {
            "from": None, "to": 0.5, "delta": 0.02, "window_reset": False}}}}
        self.assertEqual(ingest._week_range(usage), (0.02, 0.02))

    def test_the_readers_hold_no_copy_of_the_arithmetic(self):
        for module in (eval_facts, run_costs, ingest):
            text = Path(module.__file__).read_text(encoding="utf-8")
            self.assertNotIn("delta_range", text, module.__name__)


if __name__ == "__main__":
    unittest.main()
