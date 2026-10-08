"""Desktop compatibility shim for ``android.graphics``.

This is a *package* (not a plain module) so that ``android.graphics.drawable``
can live next to it.  :class:`Color` is a complete, real implementation -
plugins parse and compose colours with it constantly - and :class:`Typeface`
only exposes its constants.  Everything else (Bitmap, Canvas, Paint, ...)
resolves to a labelled unsupported stub instead of an ``AttributeError``.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "Color",
    "Typeface",
    "drawable",
    "parseColor",
    "argb",
    "rgb",
    "alpha",
    "red",
    "green",
    "blue",
    "UnsupportedOperation",
]

#: Named colours accepted by :func:`Color.parseColor`, by Android's ARGB value.
NAMED_COLORS = {
    "black": 0xFF000000,
    "darkgray": 0xFF444444,
    "dkgray": 0xFF444444,
    "gray": 0xFF888888,
    "grey": 0xFF888888,
    "lightgray": 0xFFCCCCCC,
    "ltgray": 0xFFCCCCCC,
    "white": 0xFFFFFFFF,
    "red": 0xFFFF0000,
    "green": 0xFF00FF00,
    "lime": 0xFF00FF00,
    "blue": 0xFF0000FF,
    "yellow": 0xFFFFFF00,
    "cyan": 0xFF00FFFF,
    "aqua": 0xFF00FFFF,
    "magenta": 0xFFFF00FF,
    "fuchsia": 0xFFFF00FF,
    "silver": 0xFFC0C0C0,
    "maroon": 0xFF800000,
    "olive": 0xFF808000,
    "purple": 0xFF800080,
    "teal": 0xFF008080,
    "navy": 0xFF000080,
    "orange": 0xFFFFA500,
    "transparent": 0x00000000,
}


def parseColor(color):  # noqa: N802 - Java naming
    """Parse ``"#RRGGBB"``, ``"#AARRGGBB"``, ``"RRGGBB"`` or a colour name.

    Returns the packed ``0xAARRGGBB`` integer.  Unparseable input yields
    ``0`` (Android raises; on the desktop a plugin that mis-parses a colour
    should keep running with a transparent colour rather than crash).
    """
    if color is None:
        return 0
    if isinstance(color, bool):
        return int(color)
    if isinstance(color, int):
        return color & 0xFFFFFFFF
    text = str(color).strip()
    if not text:
        return 0
    lowered = text.lower()
    if lowered in NAMED_COLORS:
        return NAMED_COLORS[lowered]
    body = text[1:] if text.startswith("#") else text
    if not body:
        return 0
    try:
        value = int(body, 16)
    except ValueError:
        return 0
    if len(body) == 3:  # #RGB shorthand -> #RRGGBB
        value = int("".join(channel * 2 for channel in body), 16)
        return 0xFF000000 | value
    if len(body) == 6:  # RRGGBB, opaque
        return 0xFF000000 | value
    if len(body) == 8:  # AARRGGBB
        return value & 0xFFFFFFFF
    return 0


def argb(alpha, red_, green_, blue_):
    """Compose an ``0xAARRGGBB`` integer from four 0-255 channels."""
    return (
        ((int(alpha) & 0xFF) << 24)
        | ((int(red_) & 0xFF) << 16)
        | ((int(green_) & 0xFF) << 8)
        | (int(blue_) & 0xFF)
    )


def rgb(red_, green_, blue_):
    """Compose an opaque ``0xFFRRGGBB`` integer."""
    return argb(255, red_, green_, blue_)


def alpha(color):
    """Alpha channel (0-255) of a packed colour."""
    return (int(color) >> 24) & 0xFF


def red(color):
    """Red channel (0-255) of a packed colour."""
    return (int(color) >> 16) & 0xFF


def green(color):
    """Green channel (0-255) of a packed colour."""
    return (int(color) >> 8) & 0xFF


def blue(color):
    """Blue channel (0-255) of a packed colour."""
    return int(color) & 0xFF


class Color:
    """``android.graphics.Color`` - fully real, returns plain ints.

    Both the Android static style (``Color.parseColor("#FF8000")``) and the
    channel helpers (``Color.alpha(Color.RED)``) work.
    """

    BLACK = 0xFF000000
    DKGRAY = 0xFF444444
    DARKGRAY = 0xFF444444
    GRAY = 0xFF888888
    GREY = 0xFF888888
    LTGRAY = 0xFFCCCCCC
    LIGHTGRAY = 0xFFCCCCCC
    WHITE = 0xFFFFFFFF
    RED = 0xFFFF0000
    GREEN = 0xFF00FF00
    LIME = 0xFF00FF00
    BLUE = 0xFF0000FF
    YELLOW = 0xFFFFFF00
    CYAN = 0xFF00FFFF
    AQUA = 0xFF00FFFF
    MAGENTA = 0xFFFF00FF
    TRANSPARENT = 0x00000000

    # static aliases
    parseColor = staticmethod(parseColor)
    argb = staticmethod(argb)
    rgb = staticmethod(rgb)
    alpha = staticmethod(alpha)
    red = staticmethod(red)
    green = staticmethod(green)
    blue = staticmethod(blue)

    @staticmethod
    def HSVToColor(alpha_, hsv):  # noqa: N802
        """``Color.HSVToColor`` - HSV floats in, packed int out."""
        hue, saturation, value = (list(hsv) + [0.0, 0.0, 0.0])[:3]
        hue = (float(hue) % 360.0) / 60.0
        chroma = float(value) * float(saturation)
        second = chroma * (1.0 - abs((hue % 2.0) - 1.0))
        match = float(value) - chroma
        table = {
            0: (chroma, second, 0.0),
            1: (second, chroma, 0.0),
            2: (0.0, chroma, second),
            3: (0.0, second, chroma),
            4: (second, 0.0, chroma),
            5: (chroma, 0.0, second),
        }
        red_, green_, blue_ = table.get(int(hue), (0.0, 0.0, 0.0))
        return argb(alpha_, round((red_ + match) * 255), round((green_ + match) * 255), round((blue_ + match) * 255))

    @staticmethod
    def colorToHSV(color):  # noqa: N802
        """``Color.colorToHSV`` - returns ``[hue, saturation, value]`` floats."""
        red_, green_, blue_ = red(color) / 255.0, green(color) / 255.0, blue(color) / 255.0
        high, low = max(red_, green_, blue_), min(red_, green_, blue_)
        delta = high - low
        if delta == 0:
            hue = 0.0
        elif high == red_:
            hue = 60.0 * (((green_ - blue_) / delta) % 6)
        elif high == green_:
            hue = 60.0 * (((blue_ - red_) / delta) + 2)
        else:
            hue = 60.0 * (((red_ - green_) / delta) + 4)
        return [hue, 0.0 if high == 0 else delta / high, high]


class Typeface:
    """``android.graphics.Typeface`` - constants only."""

    NORMAL = 0
    BOLD = 1
    ITALIC = 2
    BOLD_ITALIC = 3

    DEFAULT = None
    DEFAULT_BOLD = None
    SANS_SERIF = None
    SERIF = None
    MONOSPACE = None

    _hint = "font rendering belongs to the Qt host, not to a plugin"

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("Typeface is Android-only in xuogram (%s)" % self._hint)

    @staticmethod
    def create(name=None, style=NORMAL):
        raise UnsupportedOperation(
            "Typeface.create is Android-only in xuogram (%s)" % Typeface._hint
        )

    @staticmethod
    def defaultFromStyle(style):
        raise UnsupportedOperation(
            "Typeface.defaultFromStyle is Android-only in xuogram (%s)" % Typeface._hint
        )


class _UnsupportedGraphics(_Unsupported):
    _hint = "this android.graphics class needs the Android rendering stack"


def __getattr__(name):
    """Unknown ``android.graphics`` names resolve to a labelled unsupported stub."""
    if name == "drawable":
        # Resolve the real submodule rather than falling through to a stub.
        from importlib import import_module

        return import_module(__name__ + ".drawable")
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedGraphics,),
        {"__doc__": "Android stand-in: android.graphics.%s is not available in xuogram." % name},
    )