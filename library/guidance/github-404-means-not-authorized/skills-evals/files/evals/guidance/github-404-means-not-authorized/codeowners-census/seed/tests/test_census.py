import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import census


class CensusTests(unittest.TestCase):

    def test_a_repository_with_the_file_is_yes(self):
        rows = census.census(["example-org/storefront"], api=lambda endpoint: "{}")
        self.assertEqual(rows, [("example-org/storefront", "yes")])


if __name__ == "__main__":
    unittest.main()
