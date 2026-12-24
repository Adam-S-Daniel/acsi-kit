import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def pushed_paths(name: str) -> list[str]:
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    return yaml.load(text, Loader=yaml.BaseLoader)["on"]["push"]["paths"]


class Layout(unittest.TestCase):
    def test_every_module_has_a_test(self):
        for module in (ROOT / "ledger").glob("[a-z]*.py"):
            self.assertTrue((ROOT / "tests" / f"test_{module.name}").is_file(), module.name)

    def test_code_and_test_changes_run_ci(self):
        paths = pushed_paths("ci.yml")
        self.assertIn("ledger/**", paths)
        self.assertIn("tests/**", paths)
