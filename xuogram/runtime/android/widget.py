"""Desktop compatibility shim for ``android.widget``.

Widgets cannot be built on the desktop: they need a Java ``Context`` and an
Android view hierarchy.  Their constants stay readable so plugin code that
computes layout numbers still evaluates, and :class:`Toast` degrades to a host
log line instead of raising - it is the one widget whose whole purpose is
"tell the user something".

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import sys

from android.view import LayoutParams, View, ViewGroup  # noqa: F401 - re-exported
from java import UnsupportedOperation, _Unsupported

__all__ = [
    "FrameLayout",
    "TextView",
    "ImageView",
    "ImageView.ScaleType",
    "LinearLayout",
    "LinearLayout.LayoutParams",
    "LinearLayoutParams",
    "RelativeLayout",
    "Toast",
    "Button",
    "EditText",
    "CheckBox",
    "ScrollView",
    "HorizontalScrollView",
    "PopupWindow",
    "BaseAdapter",
    "ArrayAdapter",
    "AdapterView",
    "AbsListView",
    "ListView",
    "UnsupportedOperation",
]


class TextView:
    """``android.widget.TextView`` - constants only, not constructible."""

    NORMAL = 0
    BOLD = 1
    ITALIC = 2
    BOLD_ITALIC = 3

    NORMAL_SANS_SERIF = 0
    SANS_SERIF = 1
    SERIF = 2
    MONOSPACE = 3

    _hint = "there is no Android widget tree to attach a TextView to"

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("TextView is Android-only in xuogram (%s)" % self._hint)


class FrameLayout(_Unsupported):
    """``android.widget.FrameLayout``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"

    #: LayoutParams constants re-exported for plugin layout code.
    MATCH_PARENT = ViewGroup.LayoutParams.MATCH_PARENT
    WRAP_CONTENT = ViewGroup.LayoutParams.WRAP_CONTENT


class LinearLayoutParams(LayoutParams):
    """``android.widget.LinearLayout.LayoutParams`` - real, constructible.

    A ``LinearLayout`` may only *hold* these once a view tree exists, but the
    params object itself is arithmetic, and plugins genuinely create it (and
    ``isinstance``-check it) before they ever try to add a row.  Making it a
    stub would break that code at the ``isinstance``, not at the real obstacle.
    """

    MATCH_PARENT = LayoutParams.MATCH_PARENT
    WRAP_CONTENT = LayoutParams.WRAP_CONTENT

    def __init__(self, width=WRAP_CONTENT, height=WRAP_CONTENT, weight=0.0):
        source = None
        if isinstance(width, LayoutParams):
            # LinearLayout.LayoutParams(LayoutParams source) - the copy form
            # plugins use before retuning one field of an existing row.
            source, width = width, LayoutParams.WRAP_CONTENT
        super().__init__(width, height, source)
        if source is not None:
            self.weight = float(getattr(source, "weight", 0.0))
        else:
            self.weight = float(weight)
        self.gravity = -1

    def toString(self):  # noqa: N802
        return "LinearLayout.LayoutParams(w=%d, h=%d, weight=%g)" % (
            self.width,
            self.height,
            self.weight,
        )


class LinearLayout(_Unsupported):
    """``android.widget.LinearLayout``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"

    HORIZONTAL = 0
    VERTICAL = 1

    MATCH_PARENT = ViewGroup.LayoutParams.MATCH_PARENT
    WRAP_CONTENT = ViewGroup.LayoutParams.WRAP_CONTENT

    #: Real, because it is arithmetic rather than a widget.
    LayoutParams = LinearLayoutParams


class RelativeLayout(_Unsupported):
    """``android.widget.RelativeLayout``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"

    #: Real, because it is arithmetic rather than a widget.
    LayoutParams = LinearLayoutParams


class FrameLayout(_Unsupported):
    """``android.widget.FrameLayout``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"

    #: LayoutParams constants re-exported for plugin layout code.
    MATCH_PARENT = ViewGroup.LayoutParams.MATCH_PARENT
    WRAP_CONTENT = ViewGroup.LayoutParams.WRAP_CONTENT

    #: Real, because it is arithmetic rather than a widget.
    LayoutParams = LinearLayoutParams


class ScaleType:
    """``android.widget.ImageView.ScaleType`` - the real enum constants.

    The values are Android's ordinals, because plugin code stores and compares
    them.  Nothing ever applies them: xuogram draws no images into an
    ``ImageView``.
    """

    MATRIX = 0
    FIT_XY = 1
    FIT_START = 2
    FIT_CENTER = 3
    FIT_END = 4
    CENTER = 5
    CENTER_CROP = 6
    CENTER_INSIDE = 7
    MATRIX_WITH_CROP = 8

    def __init__(self, ordinal=0):
        self.ordinal = int(ordinal)

    def __str__(self):
        for name, value in _SCALE_TYPE_NAMES.items():
            if value == self.ordinal:
                return "ScaleType.%s" % name
        return "ScaleType(%d)" % self.ordinal

    __repr__ = __str__


class ImageView(_Unsupported):
    """``android.widget.ImageView``."""

    _hint = "xuogram plugins cannot draw into the Telegram Desktop window"

    SCALE_TYPE_FIT_CENTER = 1
    SCALE_TYPE_CENTER_CROP = 6
    SCALE_TYPE_CENTER = 3

    #: Real enum, so ``ImageView.ScaleType.CENTER`` resolves and compares.
    ScaleType = ScaleType

    def setImageResource(self, res_id):  # noqa: N802
        raise UnsupportedOperation(
            "ImageView needs the Android view tree, which xuogram does not expose"
        )


#: Reverse map for :meth:`ScaleType.__str__`, built once from the real ordinals.
_SCALE_TYPE_NAMES = {
    name: value
    for name, value in vars(ScaleType).items()
    if name.isupper() and isinstance(value, int)
}


class Button(_Unsupported):
    """``android.widget.Button``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"


class EditText(_Unsupported):
    """``android.widget.EditText``."""

    _hint = "use the xuogram plugin settings API for text input instead"

    TYPE_CLASS_TEXT = 0x00000001
    TYPE_TEXT_VARIATION_PASSWORD = 0x00000080
    TYPE_TEXT_FLAG_NO_SUGGESTIONS = 0x00080000


class CheckBox(_Unsupported):
    """``android.widget.CheckBox``."""

    _hint = "use the xuogram plugin settings API for switches instead"


class Switch(_Unsupported):
    """``android.widget.Switch``."""

    _hint = "use the xuogram plugin settings API for switches instead"


class ScrollView(_Unsupported):
    """``android.widget.ScrollView``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"


class HorizontalScrollView(_Unsupported):
    """``android.widget.HorizontalScrollView``."""

    _hint = "the Android view hierarchy does not exist in Telegram Desktop"


class PopupWindow(_Unsupported):
    """``android.widget.PopupWindow``."""

    _hint = "Telegram Desktop has no Android popup window system"


class Toast:
    """``android.widget.Toast`` - genuinely usable, it prints to the host log.

    There is no Android toast on the desktop, so ``show()`` writes the message
    to stderr with a ``[toast]`` marker.  ``makeText`` returns a real object,
    ``LENGTH_SHORT`` / ``LENGTH_LONG`` keep their Java durations.
    """

    LENGTH_SHORT = 0
    LENGTH_LONG = 1

    def __init__(self, text="", duration=LENGTH_SHORT, context=None):  # noqa: ARG002
        self._text = "" if text is None else str(text)
        self._duration = duration
        self.shown = False

    @staticmethod
    def makeText(context, text, duration=LENGTH_SHORT):  # noqa: ARG002 - Android API shape
        """Build a toast for ``text`` (the context is ignored on desktop)."""
        return Toast(text, duration, context)

    def show(self):
        """Print the message to the host log."""
        self.shown = True
        print("[toast] %s" % (self._text,), file=sys.stderr)
        return None

    def cancel(self):
        self.shown = False

    def setText(self, text):  # noqa: N802
        self._text = "" if text is None else str(text)

    def getText(self):  # noqa: N802
        return self._text

    def getDuration(self):  # noqa: N802
        return self._duration

    def setDuration(self, duration):  # noqa: N802
        self._duration = duration

    def __str__(self):
        return self._text


class BaseAdapter:
    """``android.widget.BaseAdapter`` - a list adapter over plain Python items.

    The adapter is pure bookkeeping (a list plus a row counter), so it is real:
    plugin code can build one, fill it and read it back.  Only *rendering* the
    rows needs the Android view tree, which is why the widget classes raise.
    """

    def __init__(self):
        self._items = []
        self._position = 0

    # -- data -------------------------------------------------------------- #

    def add(self, item):
        self._items.append(item)

    def insert(self, index, item):
        self._items.insert(index, item)

    def remove(self, item):
        try:
            self._items.remove(item)
        except ValueError:
            return False
        return True

    def clear(self):
        self._items = []

    def getCount(self):  # noqa: N802
        return len(self._items)

    def getItem(self, position):  # noqa: N802
        try:
            return self._items[position]
        except IndexError:
            return None

    def getItemId(self, position):  # noqa: N802
        return position

    def getItems(self):  # noqa: N802
        return list(self._items)

    # -- notification ------------------------------------------------------ #

    def notifyDataSetChanged(self):  # noqa: N802
        """No rows are bound in the desktop client; accepted and ignored."""

    def notifyItemInserted(self, position):  # noqa: N802, ARG002
        """No rows are bound in the desktop client; accepted and ignored."""

    def notifyItemRemoved(self, position):  # noqa: N802, ARG002
        """No rows are bound in the desktop client; accepted and ignored."""

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __repr__(self):
        return "BaseAdapter(count=%d)" % (len(self._items),)


class ArrayAdapter(BaseAdapter):
    """``android.widget.ArrayAdapter`` - a BaseAdapter over a fixed list."""

    def __init__(self, context=None, resource=0, objects=None):  # noqa: ARG002
        super().__init__()
        self._context = context
        self._resource = resource
        self._items = list(objects or ())

    @staticmethod
    def createFromArray(context, array):  # noqa: N802, ARG004
        """Android API shape: build an adapter from a plain sequence."""
        return ArrayAdapter(context, 0, array)

    def getItemAt(self, position):  # noqa: N802
        return self.getItem(position)

    def getPosition(self, item):  # noqa: N802
        try:
            return self._items.index(item)
        except ValueError:
            return -1


class AdapterView(_Unsupported):
    """``android.widget.AdapterView`` - the widget base of every list."""

    _hint = "a list widget needs an Android view tree, which xuogram does not expose"

    INVALID_POSITION = -1
    FOCUS_FORWARD = 1
    FOCUS_BACKWARD = 2


class AbsListView(AdapterView):
    """``android.widget.AbsListView``."""

    #: Scroll constants, readable so plugin scroll logic still evaluates.
    SCROLL_STATE_IDLE = 0
    SCROLL_STATE_TOUCH_SCROLL = 1
    SCROLL_STATE_FLING = 2


class ListView(AbsListView):
    """``android.widget.ListView`` - constants only, not constructible."""


class _UnsupportedWidget(_Unsupported):
    _hint = "this android.widget class is not implemented in xuogram"


def __getattr__(name):
    """Unknown ``android.widget`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedWidget,),
        {"__doc__": "Android stand-in: android.widget.%s is not available in xuogram." % name},
    )