"""Desktop compatibility shim for ``android.view``.

The view hierarchy is the least portable part of the Android SDK: widgets are
created by Java code and driven by a touch pipeline that xuogram does not have.
Classes here therefore keep their constants (so layout maths in a plugin still
evaluates) but refuse to be constructed with
:class:`java.UnsupportedOperation`.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _JavaObject, _Unsupported

__all__ = [
    "View",
    "ViewGroup",
    "ViewGroup.LayoutParams",
    "Gravity",
    "MotionEvent",
    "LayoutParams",
    "Window",
    "WindowManager",
    "Display",
    "SurfaceView",
    "UnsupportedOperation",
]


class LayoutParams:
    """``android.view.ViewGroup.LayoutParams`` - plain width/height holder.

    Pure arithmetic, so it is real rather than a stub: plugin code that builds
    a row, mutates the weight or reads the margins back gets the same answers
    Android would give.  Nothing ever measures these - there is no view tree.
    """

    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    def __init__(self, width=WRAP_CONTENT, height=WRAP_CONTENT, source=None):
        if isinstance(width, LayoutParams) and source is None:
            # Android's LayoutParams(LayoutParams source) copy constructor:
            # plugins copy an existing row's params before retuning one field.
            source, width = width, WRAP_CONTENT
        if source is not None:
            width, height = source.width, source.height
            self.left, self.top = source.left, source.top
            self.right, self.bottom = source.right, source.bottom
        else:
            self.left = 0
            self.top = 0
            self.right = 0
            self.bottom = 0
        self.width = int(width)
        self.height = int(height)

    def copy(self):
        """``new LayoutParams(existing)`` in statement form."""
        return type(self)(self)

    def setMargins(self, left=0, top=0, right=0, bottom=0):  # noqa: N802
        self.left, self.top, self.right, self.bottom = (
            int(left),
            int(top),
            int(right),
            int(bottom),
        )
        return None

    def setMarginStart(self, start):  # noqa: N802
        self.left = int(start)
        return None

    def setMarginEnd(self, end):  # noqa: N802
        self.right = int(end)
        return None

    @property
    def margins(self):
        return (self.left, self.top, self.right, self.bottom)

    def toString(self):  # noqa: N802
        return "LayoutParams(w=%d, h=%d)" % (self.width, self.height)

    def __repr__(self):
        return self.toString()


class Gravity:
    """``android.view.Gravity`` - real bit-flag constants."""

    NO_GRAVITY = 0x0000
    LEFT = 0x00000003
    RIGHT = 0x00000005
    TOP = 0x00000030
    BOTTOM = 0x00000050
    CENTER = 0x00000011
    CENTER_HORIZONTAL = 0x00000001
    CENTER_VERTICAL = 0x00000010
    START = 0x00800003
    END = 0x00800005
    TOP_BOTTOM = 0x00000070
    FILL = 0x00000070
    FILL_HORIZONTAL = 0x00000007
    FILL_VERTICAL = 0x00000070
    HORIZONTAL_GRAVITY_CENTER = 0x00000001
    VERTICAL_GRAVITY_CENTER = 0x00000010
    HORIZONTAL_GROW = 0x0010
    VERTICAL_GROW = 0x0100
    RELATIVE_LAYOUT = 0x80000000

    @staticmethod
    def apply(flags, width=0, height=0):
        """Compute the two axis values from a combined gravity flag."""
        horizontal = flags & 0x0000000F
        vertical = flags & 0x00000070
        return (horizontal, vertical)


class MotionEvent:
    """``android.view.MotionEvent`` - constants only; there is no touch input."""

    ACTION_DOWN = 0
    ACTION_UP = 1
    ACTION_MOVE = 2
    ACTION_CANCEL = 3
    ACTION_OUTSIDE = 4
    ACTION_POINTER_DOWN = 5
    ACTION_POINTER_UP = 6
    ACTION_SCROLL = 9

    AXIS_X = 0
    AXIS_Y = 1

    _hint = "xuogram plugins receive no touch input from Telegram Desktop"

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation(
            "MotionEvent is Android-only in xuogram (%s)" % self._hint
        )

    @staticmethod
    def obtain(*args, **kwargs):  # noqa: ARG004
        raise UnsupportedOperation(
            "MotionEvent.obtain is Android-only in xuogram (%s)" % MotionEvent._hint
        )


class _ListenerInterface:
    """Base for the ``View.On*Listener`` single-method interfaces.

    A plugin almost never *calls* these; it subclasses one through
    :func:`java.dynamic_proxy` and hands the result to ``setOnClickListener``.
    So the interface has to exist as a class at import time while executing
    nothing.  The default method only raises if the Android side really does
    try to deliver the event, which in xuogram it cannot.
    """

    __slots__ = ()

    def _undeliverable(self, event):
        return UnsupportedOperation(
            "View.%s would be called by the Android view hierarchy, which does "
            "not exist in xuogram; the desktop window has no %s event to deliver"
            % (event, event)
        )


class View(_JavaObject):
    """``android.view.View`` - constants and listener interfaces, no hierarchy.

    Constructing a :class:`View` still refuses, because a real view needs a
    window to draw into.  What *is* reproduced faithfully are the nested
    ``On*Listener`` interfaces: plugins subclass them with
    :func:`java.dynamic_proxy`, and that happens while the plugin module is
    being imported.
    """

    VISIBLE = 0
    INVISIBLE = 4
    GONE = 8

    #: Kept so layout arithmetic in plugin code still evaluates.
    HINT = -2

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"

    class OnClickListener(_ListenerInterface):
        """``onClick(View v)`` - a tap."""

        __slots__ = ()

        def onClick(self, v=None):  # noqa: N803 - Java parameter name
            raise self._undeliverable("onClick")

    class OnLongClickListener(_ListenerInterface):
        """``onLongClick(View v) -> boolean``."""

        __slots__ = ()

        def onLongClick(self, v=None):  # noqa: N803 - Java parameter name
            raise self._undeliverable("onLongClick")

    class OnTouchListener(_ListenerInterface):
        """``onTouch(View v, MotionEvent event) -> boolean``."""

        __slots__ = ()

        def onTouch(self, v=None, event=None):  # noqa: N803 - Java parameter name
            raise self._undeliverable("onTouch")

    class OnScrollChangeListener(_ListenerInterface):
        """``onScrollChange(View v, x, y, oldX, oldY)``."""

        __slots__ = ()

        def onScrollChange(self, v=None, x=0, y=0, old_x=0, old_y=0):  # noqa: N803
            raise self._undeliverable("onScrollChange")

    class OnFocusChangeListener(_ListenerInterface):
        """``onFocusChange(View v, boolean hasFocus)``."""

        __slots__ = ()

        def onFocusChange(self, v=None, has_focus=False):  # noqa: N803
            raise self._undeliverable("onFocusChange")

    class OnKeyListener(_ListenerInterface):
        """``onKey(View v, int keyCode, KeyEvent event) -> boolean``."""

        __slots__ = ()

        def onKey(self, v=None, key_code=0, event=None):  # noqa: N803
            raise self._undeliverable("onKey")

    class OnLayoutChangeListener(_ListenerInterface):
        """``onLayoutChange(view, l, t, r, b, oldL, oldT, oldR, oldB)``."""

        __slots__ = ()

        def onLayoutChange(self, v=None, *args):  # noqa: N803, ARG002
            raise self._undeliverable("onLayoutChange")

    class OnAttachStateChangeListener(_ListenerInterface):
        """``onViewAttachedToWindow`` / ``onViewDetachedFromWindow``."""

        __slots__ = ()

        def onViewAttachedToWindow(self, v=None):  # noqa: N802, N803
            raise self._undeliverable("onViewAttachedToWindow")

        def onViewDetachedFromWindow(self, v=None):  # noqa: N802, N803
            raise self._undeliverable("onViewDetachedFromWindow")

    class OnApplyWindowInsetsListener(_ListenerInterface):
        """``onApplyWindowInsets(View v, WindowInsets insets)``."""

        __slots__ = ()

        def onApplyWindowInsets(self, v=None, insets=None):  # noqa: N802, N803
            raise self._undeliverable("onApplyWindowInsets")

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("View is Android-only in xuogram (%s)" % self._hint)


class ViewGroup(_Unsupported):
    """``android.view.ViewGroup`` - a :class:`View` that cannot be built."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"

    #: ``ViewGroup.LayoutParams`` is reachable as ``ViewGroup.LayoutParams``.
    LayoutParams = LayoutParams

    @staticmethod
    def onMeasure(width, height):  # noqa: N802
        return None

    @staticmethod
    def generateDefaultLayoutParams():  # noqa: N802
        return LayoutParams()


class SurfaceView(_Unsupported):
    """``android.view.SurfaceView``."""

    _hint = "Telegram Desktop renders through Qt, not an Android surface"


class Display(_Unsupported):
    """``android.view.Display``."""

    _hint = "use the host window metrics instead of an Android Display"


class Window(_Unsupported):
    """``android.view.Window``."""

    _hint = "Telegram Desktop has no Android window to attach to"


class WindowManager(_Unsupported):
    """``android.view.WindowManager``."""

    _hint = "Telegram Desktop has no Android window manager"


class _UnsupportedView(_Unsupported):
    _hint = "this android.view class is not implemented in xuogram"


def __getattr__(name):
    """Unknown ``android.view`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedView,),
        {"__doc__": "Android stand-in: android.view.%s is not available in xuogram." % name},
    )