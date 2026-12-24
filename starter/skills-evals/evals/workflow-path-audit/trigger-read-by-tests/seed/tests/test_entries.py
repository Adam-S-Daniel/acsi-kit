import unittest
from pathlib import Path

import yaml

from ledger import entries

CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


class Entries(unittest.TestCase):
    def test_total(self):
        self.assertEqual(entries.total([{"amount": 2}, {"amount": 3}]), 5)

    def test_an_entry_needs_every_required_field(self):
        self.assertTrue(entries.is_valid({"account": "a", "amount": 1}))
        self.assertFalse(entries.is_valid({"account": "a"}))

    def test_a_schema_change_runs_ci(self):
        workflow = yaml.safe_load(CI.read_text(encoding="utf-8"))
        self.assertIn("schema.json", workflow[True]["push"]["paths"])
