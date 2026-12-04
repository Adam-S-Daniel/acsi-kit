import unittest

from src.billing import cents, line_tax, line_total


class BillingTest(unittest.TestCase):
    def test_cents_rounds_to_the_cent(self):
        self.assertEqual(cents(2.3449), 2.34)

    def test_line_total(self):
        self.assertEqual(line_total(2.5, 3), 7.5)

    def test_line_tax(self):
        self.assertEqual(line_tax(10.0, 2, 0.05), 1.0)


if __name__ == "__main__":
    unittest.main()
