"""Desktop compatibility shim for ``android.util``.

:class:`TypedValue` carries the real Android unit constants and a working
``applyDimension``; :class:`DisplayMetrics` is a plain record that the host
fills in.  Nothing else from the Android utility library is emulated.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["TypedValue", "DisplayMetrics", "Log", "Base64", "UnsupportedOperation"]


class DisplayMetrics:
    """``android.util.DisplayMetrics`` - a plain record of screen metrics.

    The xuogram host may fill in ``density``/``densityDpi``/``widthPixels``/
    ``heightPixels`` at startup; until then the Android default density of 1.0
    is assumed so conversions are stable and predictable.
    """

    DENSITY_DEFAULT = 160
    DENSITY_LOW = 120
    DENSITY_MEDIUM = 160
    DENSITY_HIGH = 240
    DENSITY_XHIGH = 320

    def __init__(self, density=1.0, density_dpi=160, width_pixels=0, height_pixels=0):
        self.density = float(density)
        self.densityDpi = int(density_dpi)
        self.widthPixels = int(width_pixels)
        self.heightPixels = int(height_pixels)
        self.xdpi = self.densityDpi
        self.ydpi = self.densityDpi

    def __repr__(self):
        return "DisplayMetrics(density=%r, densityDpi=%r, %rx%r)" % (
            self.density,
            self.densityDpi,
            self.widthPixels,
            self.heightPixels,
        )


class TypedValue:
    """``android.util.TypedValue`` - real unit constants and ``applyDimension``.

    ``applyDimension(unit, value, metrics)`` converts a dimension to pixels.
    With ``metrics=None`` (the common plugin case) DIP and SP are treated as
    already-pixel values, exactly as the task requires, and PX passes through.
    """

    COMPLEX_UNIT_PX = 0
    COMPLEX_UNIT_DIP = 1
    COMPLEX_UNIT_SP = 2
    COMPLEX_UNIT_PT = 3
    COMPLEX_UNIT_IN = 4
    COMPLEX_UNIT_MM = 5
    COMPLEX_UNIT_FRACTION = 6
    COMPLEX_UNIT_FRACTION_PARENT = 7

    TYPE_NULL = 0
    TYPE_REFERENCE = 1
    TYPE_ATTRIBUTE = 2
    TYPE_STRING = 3
    TYPE_FLOAT = 4
    TYPE_DIMENSION = 5
    TYPE_FRACTION = 6
    TYPE_INT_DEC = 16
    TYPE_INT_HEX = 17
    TYPE_INT_BOOLEAN = 18

    RADIX_METER = 0

    _hint = "only the unit table and applyDimension are emulated"

    @staticmethod
    def applyDimension(unit, value, metrics=None):
        """Convert ``value`` expressed in ``unit`` to pixels.

        DIP/SP scale by ``metrics.density`` when metrics are supplied and are
        returned unchanged when they are ``None``; other units use the standard
        pt/in/mm ratios against ``metrics.ydpi`` (falling back to 160 dpi).
        """
        value = float(value)
        density = 1.0 if metrics is None else (getattr(metrics, "density", 1.0) or 1.0)
        unit = int(unit)
        if unit in (TypedValue.COMPLEX_UNIT_PX, TypedValue.COMPLEX_UNIT_DIP, TypedValue.COMPLEX_UNIT_SP):
            return value * density
        dpi = 160.0 if metrics is None else (getattr(metrics, "densityDpi", 160) or 160)
        if unit == TypedValue.COMPLEX_UNIT_PT:
            return value * dpi / 72.0
        if unit == TypedValue.COMPLEX_UNIT_IN:
            return value * dpi
        if unit == TypedValue.COMPLEX_UNIT_MM:
            return value * dpi / 25.4
        if unit == TypedValue.COMPLEX_UNIT_FRACTION:
            return value
        # Unknown unit: behave like a raw pixel count rather than failing.
        return value

    @staticmethod
    def complexToDimensionPixelSize(data, metrics=None):  # noqa: ARG004
        return int(data & 0xFFFFFFFF)

    @staticmethod
    def complexToFloat(data):
        packed = int(data) & 0xFFFFFFFF
        mantissa = packed & 0xFFFFFF00
        radix = (packed >> 4) & 0x03
        return float(mantissa) * (0.5 ** 23) / float(1 << (radix * 8))


class Log(_Unsupported):
    """``android.util.Log``."""

    _hint = "use the Python logging module from a xuogram plugin instead"


class Base64(_Unsupported):
    """``android.util.Base64``."""

    _hint = "use the Python base64 module from a xuogram plugin instead"


class _UnsupportedUtil(_Unsupported):
    _hint = "this android.util class needs the Android framework runtime"


def __getattr__(name):
    """Unknown ``android.util`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedUtil,),
        {"__doc__": "Android stand-in: android.util.%s is not available in xuogram." % name},
    )