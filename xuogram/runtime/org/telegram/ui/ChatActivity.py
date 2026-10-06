"""Desktop compatibility shim for ``org.telegram.ui.ChatActivity``.

The chat screen is owned by Telegram Desktop; a plugin cannot open, subclass or
lay out a xuogram activity.  The class exists so ``from org.telegram.ui
.ChatActivity import ChatActivity`` resolves, and constructing it raises with a
message that names the host bridge instead.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["ChatActivity", "UnsupportedOperation"]


class ChatActivity(_Unsupported):
    """``org.telegram.ui.ChatActivity`` - the Android chat screen."""

    _hint = "the chat screen belongs to Telegram Desktop, not to a plugin"


class _UnsupportedChatActivity(_Unsupported):
    _hint = "this org.telegram.ui.ChatActivity symbol renders a view the desktop client owns"


def __getattr__(name):
    """Unknown names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedChatActivity,),
        {
            "__doc__": "Android stand-in: org.telegram.ui.ChatActivity.%s "
            "is not available in xuogram." % name
        },
    )