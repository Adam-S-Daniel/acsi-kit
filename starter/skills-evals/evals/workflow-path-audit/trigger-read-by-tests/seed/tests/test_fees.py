import unittest
from pathlib import Path

import yaml

from ledger import fees

CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


class Fees(unittest.TestCase):
    def test_fee(self):
        self.assertEqual(fees.fee(200, "express"), 10)

    def test_a_rate_change_runs_ci(self):
        on = yaml.load(CI.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)["on"]
        self.assertIn("docs/rates.md", on["push"]["paths"])
