"""Desktop compatibility shim for ``android.graphics.drawable``.

The drawable classes here are *configuration records*: constructing one stores
the colour / radius / stroke parameters a plugin sets, and the getters return
them again.  Nothing is drawn - there is no Android canvas - but plugin code
that builds a background and then reads it back keeps working, which is the
only thing plugins actually do with these objects.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "Drawable",
    "BitmapDrawable",
    "ColorDrawable",
    "GradientDrawable",
    "InsetDrawable",
    "LayerDrawable",
    "ShapeDrawable",
    "StateListDrawable",
    "AnimatedImageDrawable",
    "UnsupportedOperation",
]


class Drawable:
    """``android.graphics.drawable.Drawable`` - base record, not drawable.

    Android's drawable constants are preserved; ``draw()`` and friends have no
    desktop meaning and are inherited from :class:`_Unsupported`.
    """

    _hint = "xuogram plugins cannot draw into the Telegram Desktop window"

    #: Bounds/intents constants that plugins copy verbatim.
    WRAP_CONTENT = -2
    MATCH_PARENT = -1
    FILL = -3
    CENTER = 17
    LEFT = 3
    RIGHT = 5
    TOP = 48
    BOTTOM = 80

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("Drawable is Android-only in xuogram (%s)" % self._hint)

    def getIntrinsicWidth(self):  # noqa: N802
        return -1

    def getIntrinsicHeight(self):  # noqa: N802
        return -1

    @staticmethod
    def createFromPath(path):  # noqa: ARG004
        raise UnsupportedOperation(
            "Drawable.createFromPath needs the Android rendering stack in xuogram"
        )


class ColorDrawable:
    """``android.graphics.drawable.ColorDrawable`` - stores one ARGB colour.

    ``ColorDrawable(Color.RED)`` keeps the value; ``getColor()`` returns it.
    """

    def __init__(self, color=0):
        self._color = int(color) & 0xFFFFFFFF if color is not None else 0
        self._state = None

    def getColor(self):  # noqa: N802
        """The packed ARGB colour this drawable was built with."""
        return self._color

    def setColor(self, color):  # noqa: N802
        self._color = int(color) & 0xFFFFFFFF

    def setAlpha(self, alpha):  # noqa: N802
        from android.graphics import Color as _Color

        self._color = _Color.argb(alpha, _Color.red(self._color), _Color.green(self._color), _Color.blue(self._color))

    def getAlpha(self):  # noqa: N802
        from android.graphics import Color as _Color

        return _Color.alpha(self._color)

    def setState(self, state):  # noqa: N802
        self._state = list(state or [])
        return True

    def setVisible(self, visible, restart):  # noqa: N802, ARG002
        self._visible = bool(visible)
        return self._visible

    def __int__(self):
        return self._color

    def __eq__(self, other):
        if isinstance(other, ColorDrawable):
            return self._color == other._color
        if isinstance(other, int):
            return self._color == other
        return NotImplemented

    def __hash__(self):
        return hash(self._color)

    def __str__(self):
        return "ColorDrawable(0x%08X)" % self._color

    __repr__ = __str__


class BitmapDrawable:
    """``android.graphics.drawable.BitmapDrawable`` - remembers the source.

    A file path, bytes or ``None`` may be passed; the value is stored so
    plugin code can still ask "what did I load?" but no bitmap is decoded.
    """

    def __init__(self, resources=None, bitmap=None, path=None):  # noqa: ARG002
        source = bitmap if bitmap is not None else path
        if isinstance(source, str):
            source = source
        self._source = source
        self._density = None

    def getBitmap(self):  # noqa: N802
        """The stored source object (path/bytes) - never a real bitmap."""
        return self._source

    def getIntrinsicWidth(self):  # noqa: N802
        return -1

    def getIntrinsicHeight(self):  # noqa: N802
        return -1

    def getPath(self):  # noqa: N802
        return self._source if isinstance(self._source, str) else None

    def setDensity(self, density):  # noqa: N802
        self._density = int(density)

    def __str__(self):
        return "BitmapDrawable(%r)" % (self._source,)

    __repr__ = __str__


class GradientDrawable:
    """``android.graphics.drawable.GradientDrawable`` - records shape parameters.

    ``GradientDrawable()`` plus ``setColor`` / ``setCornerRadius`` /
    ``setStroke`` / ``setOrientation`` is a real configuration API here; the
    getters echo back what the plugin asked for.  Nothing is rendered.
    """

    ORIENTATION_TOP_BOTTOM = 0
    ORIENTATION_LEFT_RIGHT = 1
    ORIENTATION_TL_BR = 2
    ORIENTATION_BL_TR = 3
    ORIENTATION_BR_TL = 4
    ORIENTATION_TR_BL = 5
    ORIENTATION_RADIAL = 6
    ORIENTATION_SWEEP = 7

    RECTANGLE = 0
    ROUNDED_RECT = 1
    OVAL = 2
    RING = 3
    LINE = 4

    _hint = "the parameters are recorded but never rendered on the desktop"

    def __init__(self, shape=None, color=None, direction=None):
        self._shape = GradientDrawable.RECTANGLE if shape is None else int(shape)
        self._colors = []
        if color is not None:
            self._colors = [int(color) & 0xFFFFFFFF]
        self._corner_radius = 0
        self._corner_radii = None
        self._stroke_width = 0
        self._stroke_color = None
        self._orientation = direction
        self._gradient = None

    # -- colours ----------------------------------------------------------
    def setColor(self, color):  # noqa: N802
        """Set the single fill colour (or the first of two for a gradient)."""
        self._colors = [int(color) & 0xFFFFFFFF]
        return None

    def setColors(self, colors):  # noqa: N802
        self._colors = [int(value) & 0xFFFFFFFF for value in colors]
        return None

    def getColors(self):  # noqa: N802
        return list(self._colors)

    def getColor(self):  # noqa: N802
        return _default(self._colors, 0)

    # -- corners ----------------------------------------------------------
    def setCornerRadius(self, radius):  # noqa: N802
        self._corner_radius = float(radius)
        self._corner_radii = None
        return None

    def setCornerRadii(self, radii):  # noqa: N802
        self._corner_radii = [float(value) for value in radii]
        return None

    def getCornerRadius(self):  # noqa: N802
        return self._corner_radius

    def getCornerRadii(self):  # noqa: N802
        return list(self._corner_radii) if self._corner_radii is not None else None

    # -- stroke -----------------------------------------------------------
    def setStroke(self, width, color=None):  # noqa: N802
        self._stroke_width = int(width)
        self._stroke_color = None if color is None else int(color) & 0xFFFFFFFF
        return None

    def getStrokeWidth(self):  # noqa: N802
        return self._stroke_width

    def getStrokeColor(self):  # noqa: N802
        return self._stroke_color

    # -- shape ------------------------------------------------------------
    def setShape(self, shape):  # noqa: N802
        self._shape = int(shape)
        return None

    def getShape(self):  # noqa: N802
        return self._shape

    def setOrientation(self, orientation):  # noqa: N802
        self._orientation = orientation
        return None

    def getOrientation(self):  # noqa: N802
        return self._orientation

    def setGradientType(self, gradient_type):  # noqa: N802
        self._gradient = int(gradient_type)
        return None

    def setSize(self, width, height):  # noqa: N802
        self._size = (int(width), int(height))
        return None

    def __str__(self):
        return "GradientDrawable(shape=%d, colors=%r, radius=%s)" % (
            self._shape,
            self._colors,
            self._corner_radius,
        )

    __repr__ = __str__


def _default(values, fallback):
    return values[0] if values else fallback


class InsetDrawable:
    """``android.graphics.drawable.InsetDrawable`` - records the inset."""

    def __init__(self, drawable=None, inset_left=0, inset_top=0, inset_right=0, inset_bottom=0):
        self._drawable = drawable
        self.insets = (
            int(inset_left),
            int(inset_top),
            int(inset_right),
            int(inset_bottom),
        )

    def getDrawable(self):  # noqa: N802
        return self._drawable

    def setInset(self, left, top, right, bottom):  # noqa: N802
        self.insets = (int(left), int(top), int(right), int(bottom))

    def __repr__(self):
        return "InsetDrawable(%r, %r)" % (self._drawable, self.insets)


class LayerDrawable:
    """``android.graphics.drawable.LayerDrawable`` - records the layer list."""

    def __init__(self, layers=None):
        self._layers = list(layers or [])
        self._index = 0

    def addLayer(self, drawable):  # noqa: N802
        self._layers.append(drawable)
        return len(self._layers) - 1

    def getNumberOfLayers(self):  # noqa: N802
        return len(self._layers)

    def getDrawable(self, index):  # noqa: N802
        try:
            return self._layers[index]
        except IndexError:
            return None

    def setDrawable(self, index, drawable):  # noqa: N802
        self._layers[index] = drawable

    def __len__(self):
        return len(self._layers)

    def __iter__(self):
        return iter(self._layers)

    def __repr__(self):
        return "LayerDrawable(%r)" % (self._layers,)


class ShapeDrawable:
    """``android.graphics.drawable.ShapeDrawable`` - wraps a shape drawable."""

    def __init__(self, drawable=None):
        self._drawable = drawable

    def getShape(self):  # noqa: N802
        return self._drawable


class StateListDrawable:
    """``android.graphics.drawable.StateListDrawable`` - records state -> drawable."""

    def __init__(self):
        self._states = {}

    def addState(self, state, drawable):  # noqa: N802
        self._states[tuple(state or ())] = drawable
        return None

    def getStateCount(self):  # noqa: N802
        return len(self._states)

    def __repr__(self):
        return "StateListDrawable(%r)" % (self._states,)


class _UnsupportedDrawable(_Unsupported):
    _hint = "this android.graphics.drawable class needs the Android rendering stack"


def __getattr__(name):
    """Unknown drawable classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedDrawable,),
        {
            "__doc__": "Android stand-in: android.graphics.drawable.%s "
            "is not available in xuogram." % name
        },
    )