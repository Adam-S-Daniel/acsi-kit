# badge-palette

Picks colours for status badges, so that the text stays readable on any
background colour.

- `pick_ink(background)` returns the text colour for a badge.
- `blend(start, end, t)` mixes two colours; see `docs/gradients.md`.

Run the tests with `python3 -m unittest discover -s tests`.
