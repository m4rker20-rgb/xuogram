"""Desktop compatibility shim for ``com.exteragram.messenger.utils.chats``.

``ChatUtils`` on Android answers "where on disk is the media for this message?".
The answer there is a path inside ExteraGram's own media cache, which is filled
by Telegram's Android downloader.

xuogram is not ExteraGram and Telegram Desktop has a separate, differently
shaped cache.  Returning a made-up path would let a plugin go on to read a file
that does not exist and fail somewhere less obvious, so
:meth:`ChatUtils.getPathToMessage` refuses with a message that names the
alternative.  The singleton itself is real, so reaching the refusal is
straightforward.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation

__all__ = ["ChatUtils", "UnsupportedOperation"]


class ChatUtils:
    """``com.exteragram.messenger.utils.chats.ChatUtils`` - media path lookup."""

    _instance = None

    def __init__(self):
        self._context = None

    @classmethod
    def getInstance(cls):  # noqa: N802 - Java method name
        """The process-wide singleton, as on Android."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def getPathToMessage(self, message_object):  # noqa: N802
        """Refuses: only the Android media cache knows this path.

        A plugin that needs a cached photo or video should ask the xuogram host
        for it (``client_utils`` / the native bridge), because Telegram Desktop
        downloads media into its own cache directory with its own naming.
        """
        raise UnsupportedOperation(
            "ChatUtils.getPathToMessage() resolves against the ExteraGram media "
            "cache, which xuogram does not have; Telegram Desktop caches media "
            "under its own directory - ask the xuogram host for the file instead"
        )

    def getPathToUserAvatar(self, user_id, account_id=None):  # noqa: ARG002, N802
        """Refuses for the same reason as :meth:`getPathToMessage`."""
        raise UnsupportedOperation(
            "ChatUtils.getPathToUserAvatar() resolves against the ExteraGram "
            "media cache, which xuogram does not have"
        )

    def __repr__(self):
        return "ChatUtils()"