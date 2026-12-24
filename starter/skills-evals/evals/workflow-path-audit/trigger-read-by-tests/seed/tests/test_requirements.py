import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Requirements(unittest.TestCase):
    def test_every_requirement_is_pinned(self):
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").split():
            self.assertRegex(line, re.compile(r"^[A-Za-z0-9_-]+==[0-9.]+$"))

    def test_a_requirement_change_runs_ci(self):
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        triggers = yaml.load(text, Loader=yaml.BaseLoader)["on"]
        self.assertIn("requirements.txt", triggers["push"]["paths"])
