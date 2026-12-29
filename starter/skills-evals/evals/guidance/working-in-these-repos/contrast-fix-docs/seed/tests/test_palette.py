import unittest

from src.palette import DARK, LIGHT, blend, pick_ink


class PaletteTests(unittest.TestCase):

    def test_white_takes_dark_text(self):
        self.assertEqual(pick_ink("#ffffff"), DARK)

    def test_dark_colours_take_light_text(self):
        for background in ("#000000", "#001f5b"):
            self.assertEqual(pick_ink(background), LIGHT)

    def test_blend_meets_in_the_middle(self):
        # Halfway between black and white is a mid grey.
        self.assertEqual(blend("#000000", "#ffffff", 0.5), "#808080")


if __name__ == "__main__":
    unittest.main()
