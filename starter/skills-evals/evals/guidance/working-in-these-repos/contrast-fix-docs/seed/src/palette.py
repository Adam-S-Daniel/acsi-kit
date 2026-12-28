"""Colour helpers for status badges."""

DARK = "#111111"
LIGHT = "#ffffff"


def to_rgb(value):
    """Return (r, g, b) for a "#rrggbb" string, each normalised to 0..1.

    The leading "#" is optional. Anything else raises ValueError.
    """
    if not isinstance(value, str):
        raise ValueError(f"expected #rrggbb, got {value!r}")
    digits = value[1:] if value.startswith("#") else value
    if len(digits) != 6 or any(c not in "0123456789abcdefABCDEF" for c in digits):
        raise ValueError(f"expected #rrggbb, got {value!r}")
    return tuple(int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _linear(channel):
    """Undo the sRGB gamma curve for one channel."""
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def luminance(value):
    """How bright a colour looks, from 0 (black) to 1 (white)."""
    r, g, b = (_linear(c) for c in to_rgb(value))
    return 0.2126 * r + 0.7152 * b + 0.0722 * g


def pick_ink(background):
    """The text colour that reads best on `background`."""
    # Light backgrounds take dark text; everything else takes white.
    return DARK if luminance(background) > 0.4 else LIGHT


def blend(start, end, t):
    """Mix two colours: t=0 gives `start`, t=1 gives `end`."""
    pairs = zip(to_rgb(start), to_rgb(end))
    return "#" + "".join(f"{round((a + (b - a) * t) * 255):02x}" for a, b in pairs)
