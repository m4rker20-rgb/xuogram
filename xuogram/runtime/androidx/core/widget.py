"""Desktop compatibility shim for ``androidx.core.widget``.

A scroll view is just a scroll view - the padding is data - so
:class:`NestedScrollView` is a real record.  It is never on screen: xuogram
gives plugins no view hierarchy, which is why the widget bases raise.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["NestedScrollView", "RecyclerView", "UnsupportedOperation"]


class NestedScrollView:
    """``androidx.core.widget.NestedScrollView`` - a scrollable container."""

    def __init__(self, context=None):
        self._context = context
        self._children = []
        self._padding_top = 0
        self._padding_bottom = 0
        self._fill_viewport = False
        self._clip_to_padding = True

    # -- hierarchy --------------------------------------------------------- #

    def addView(self, child, *args, **kwargs):  # noqa: ARG002
        self._children.append(child)
        return self

    def removeAllViews(self):  # noqa: N802
        self._children = []

    def getChildCount(self):  # noqa: N802
        return len(self._children)

    def getChildAt(self, index):  # noqa: N802
        try:
            return self._children[index]
        except IndexError:
            return None

    def getChildViewCount(self, *args):  # noqa: N802, ARG002
        return len(self._children)

    # -- properties -------------------------------------------------------- #

    def setFillViewport(self, value):  # noqa: N802
        self._fill_viewport = bool(value)

    def isFillViewport(self):  # noqa: N802
        return self._fill_viewport

    def setClipToPadding(self, value):  # noqa: N802
        self._clip_to_padding = bool(value)

    def setPadding(self, left, top, right, bottom):  # noqa: N802, ARG002
        self._padding_top = top
        self._padding_bottom = bottom

    def setNestedScrollingEnabled(self, value):  # noqa: N802, ARG002
        """Accepted and ignored - there is no scroll host to nest into."""

    def requestLayout(self):  # noqa: N802
        """No-op: a plugin view is never laid out by the desktop client."""

    def __repr__(self):
        return "NestedScrollView(children=%d)" % (len(self._children),)


class RecyclerView(_Unsupported):
    """``androidx.core.widget.RecyclerView`` (the AndroidX alias)."""

    _hint = "androidx RecyclerView needs an Android view tree"


class _UnsupportedWidget(_Unsupported):
    _hint = "this androidx.core.widget class needs the AndroidX widget runtime"


def __getattr__(name):
    """Unknown ``androidx.core.widget`` names resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedWidget,),
        {
            "__doc__": "Android stand-in: androidx.core.widget.%s is not available in xuogram."
            % name
        },
    )