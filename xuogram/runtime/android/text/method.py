"""Desktop compatibility shim for ``android.text.method``.

A ``MovementMethod`` is what turns a static styled text into a live one: it
decides that a tapped URL should be followed.  Plugins set one on a text view
(``view.setMovementMethod(LinkMovementMethod.getInstance())``) and never call it
themselves - the Android widget does, when the user touches the text.

xuogram has no Android widget and therefore nothing that could ever deliver
that touch.  :meth:`LinkMovementMethod.getInstance` still returns the real
singleton, because ``getInstance()`` returning ``None`` is the kind of stub that
fails silently three lines later; the refusal, if anything ever does try to move
the selection, happens where the capability is actually used.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "LinkMovementMethod",
    "ArrowKeyMovementMethod",
    "ScrollingMovementMethod",
    "MovementMethod",
    "UnsupportedOperation",
]

_HINT = "moving a text selection needs the Android text widget"


class MovementMethod(_Unsupported):
    """``android.text.method.MovementMethod`` - base of the movement methods."""

    _hint = _HINT

    def onTouchEvent(self, widget=None, buffer=None, event=None):  # noqa: N802, ARG002
        raise UnsupportedOperation(
            "MovementMethod.onTouchEvent needs the Android text widget, which "
            "xuogram does not host"
        )


class LinkMovementMethod(MovementMethod):
    """``android.text.method.LinkMovementMethod`` - makes tapped URLs open.

    The singleton identity is real and stable, which is the only part plugin
    code can observe; opening the link is Telegram Desktop's job, so a plugin
    that wants a tapped URL followed must hand it to ``AndroidUtilities.openUrl``.
    """

    _instance = None

    _hint = _HINT

    @classmethod
    def getInstance(cls):  # noqa: N802 - Java method name
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):  # noqa: D107 - Android's constructor is private
        raise UnsupportedOperation(
            "LinkMovementMethod is a singleton obtained from getInstance(); "
            "constructing one directly is not the Android API"
        )

    def __repr__(self):
        return "LinkMovementMethod()"


class ArrowKeyMovementMethod(MovementMethod):
    """``android.text.method.ArrowKeyMovementMethod`` - hardware-key selection."""

    _instance = None
    _hint = _HINT

    @classmethod
    def getInstance(cls):  # noqa: N802 - Java method name
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        raise UnsupportedOperation(
            "ArrowKeyMovementMethod is a singleton obtained from getInstance()"
        )

    def __repr__(self):
        return "ArrowKeyMovementMethod()"


class ScrollingMovementMethod(MovementMethod):
    """``android.text.method.ScrollingMovementMethod`` - draggable text area."""

    _instance = None
    _hint = _HINT

    @classmethod
    def getInstance(cls):  # noqa: N802 - Java method name
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        raise UnsupportedOperation(
            "ScrollingMovementMethod is a singleton obtained from getInstance()"
        )

    def __repr__(self):
        return "ScrollingMovementMethod()"


def __getattr__(name):
    """Unknown ``android.text.method`` classes resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_Unsupported,),
        {
            "__doc__": (
                "Android stand-in: android.text.method.%s is not available in xuogram." % name
            ),
            "_hint": "this android.text.method class needs the Android text framework",
        },
    )