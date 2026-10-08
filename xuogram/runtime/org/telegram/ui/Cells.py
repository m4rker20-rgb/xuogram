"""Desktop compatibility shim for ``org.telegram.ui.Cells``.

Cells are view objects: a plugin builds one, fills it in and hands it to a
list.  These classes are records - they accept the constructor arguments a
plugin passes (context, the message/user object) and expose the data again -
so plugin code that inspects a cell keeps working.  Nothing is drawn.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "ChatMessageCell",
    "UserCell",
    "ChatCell",
    "DialogsCell",
    "TextCell",
    "UnsupportedOperation",
]


class _CellBase:
    """Shared behaviour: store the constructor arguments, expose getters."""

    def __init__(self, context=None, *args, **kwargs):  # noqa: ARG002
        self._context = context
        self._data = args[0] if args else kwargs.get("message") or kwargs.get("user")
        self._views = []

    def getMessageObject(self):  # noqa: N802
        """The message/user record this cell was constructed with."""
        return self._data

    def getParentView(self):  # noqa: N802
        """Always ``None``: plugin cells are not attached to a view tree."""
        return None

    def getText(self):  # noqa: N802
        text = getattr(self._data, "message", None) or getattr(self._data, "first_name", None)
        return "" if text is None else str(text)

    def setOnClickListener(self, listener):  # noqa: N802
        self._on_click = listener
        return self

    def getOnClickListener(self):  # noqa: N802
        return getattr(self, "_on_click", None)

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, self._data)


class ChatMessageCell(_CellBase):
    """``org.telegram.ui.Cells.ChatMessageCell`` - one message row.

    ``ChatMessageCell(context, message_object)`` keeps the message and offers
    the flags plugins check (``isCheckable``, ``isOut`` when the message object
    says so, ``getRealText``).
    """

    TYPE_TEXT = 0
    TYPE_IMAGE = 1
    TYPE_VIDEO = 2
    TYPE_LOCATION = 3
    TYPE_AUDIO = 4

    def __init__(self, context=None, message=None, *args, **kwargs):  # noqa: ARG002
        super().__init__(context, message, *args, **kwargs)
        self._checkable = True
        self._checked = False
        self._avatar = None

    def isCheckable(self):  # noqa: N802
        return self._checkable

    def setCheckable(self, checkable):  # noqa: N802
        self._checkable = bool(checkable)
        return self

    def isChecked(self):  # noqa: N802
        return self._checked

    def setChecked(self, checked, animate=False):  # noqa: N802, ARG002
        self._checked = bool(checked)
        return self

    def isOut(self):  # noqa: N802
        """Whether the message is outgoing - taken from the message record."""
        return bool(getattr(self._data, "out", False))

    def getRealText(self):  # noqa: N802
        text = getattr(self._data, "message", "")
        return "" if text is None else str(text)

    def getTime(self):  # noqa: N802
        return getattr(self._data, "date", None)

    def getAvatarImageView(self):  # noqa: N802
        """Avatar views belong to the client window; always ``None`` here."""
        return self._avatar

    def onCheckClick(self):  # noqa: N802
        self._checked = not self._checked
        return self._checked

    def updateMessage(self, message):  # noqa: N802
        self._data = message
        return self


class UserCell(_CellBase):
    """``org.telegram.ui.Cells.UserCell`` - one user row."""

    def __init__(self, context=None, user=None, *args, **kwargs):  # noqa: ARG002
        super().__init__(context, user, *args, **kwargs)
        self._verified = False
        self._online = False

    def isOnline(self):  # noqa: N802
        return self._online

    def setOnline(self, online):  # noqa: N802
        self._online = bool(online)
        return self

    def getName(self):  # noqa: N802
        from org.telegram.messenger import UserObject

        if self._data is None:
            return ""
        try:
            return UserObject.getUserName(self._data)
        except Exception:  # pragma: no cover - defensive, plugin data may be odd
            return ""

    def getAvatarDrawable(self):  # noqa: N802
        from org.telegram.ui.Components import AvatarDrawable

        if self._data is None:
            return None
        try:
            return AvatarDrawable(self._get_avatar_size())
        except Exception:  # pragma: no cover - defensive
            return None

    @staticmethod
    def _get_avatar_size():
        from org.telegram.messenger import AndroidUtilities

        try:
            return int(AndroidUtilities.dp(50))
        except Exception:  # pragma: no cover - defensive
            return 50

    def updateName(self, name=None):  # noqa: N802
        self._name_override = name
        return self


class ChatCell(_CellBase):
    """``org.telegram.ui.Cells.ChatCell`` - one chat row."""


class DialogsCell(_CellBase):
    """``org.telegram.ui.Cells.DialogsCell`` - the legacy dialog row."""


class TextCell(_CellBase):
    """``org.telegram.ui.Cells.TextCell`` - a settings row."""

    def __init__(self, context=None, text=""):  # noqa: ARG002
        super().__init__(context)
        self._text = text

    def getText(self):  # noqa: N802
        return self._text

    def setText(self, text):  # noqa: N802
        self._text = text
        return self


class _UnsupportedCells(_Unsupported):
    _hint = "this org.telegram.ui.Cells class renders a view the desktop client does not have"


def __getattr__(name):
    """Unknown ``org.telegram.ui.Cells`` classes resolve to an unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedCells,),
        {
            "__doc__": "Android stand-in: org.telegram.ui.Cells.%s "
            "is not available in xuogram." % name
        },
    )