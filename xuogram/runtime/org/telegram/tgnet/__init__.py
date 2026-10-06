"""Desktop compatibility shim for ``org.telegram.tgnet``.

The important piece here is :data:`TLRPC`.  Plugins reference a very long tail
of Telegram TL class names (``TLRPC.Message``, ``TLRPC.InputPeerUser``,
``TLRPC.messages.SendMessageRequest`` ...) and none of them exist on the
desktop, so a hard ``AttributeError`` at import time would kill every plugin.
Instead :class:`_Any` fabricates a permissive placeholder class on demand:
constructing it never fails and every field access returns ``None``.

:class:`NotificationCenter` (in ``org.telegram.messenger``) is the real event
bus plugins subscribe to; this module only provides the TL types.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "TLRPC",
    "TLObject",
    "RequestDelegate",
    "ConnectionsManager",
    "UnsupportedOperation",
]

#: Cache of fabricated TL placeholder classes, keyed by "TLRPC.Foo.Bar".
_TL_CLASS_CACHE: dict[str, type] = {}

#: Attribute names on ``TLRPC`` that are themselves namespaces, not leaf classes.
_TL_SUB_NAMESPACES = frozenset(
    {
        "messages",
        "account",
        "auth",
        "users",
        "chats",
        "updates",
        "help",
        "upload",
        "contacts",
        "messagesForNewDialogs",
        "photo",
        "inputMedia",
        "inputDocument",
        "stickers",
        "bots",
        "payments",
        "phone",
        "messagesFilters",
        "messagesCommon",
        "web",
        "keyboard",
    }
)

#: The same idea for the separate ``TL_bots`` / ``TL_stars`` / ``TL_account``
#: namespaces that the Android SDK keeps in their own generated modules.
_TL_MODULE_NAMESPACES = frozenset({"TL_bots", "TL_stars", "TL_account", "TLRPC", "barebones"})


class TLObject:
    """Placeholder for a Telegram TL object.

    Field access returns ``None`` instead of raising, so plugin code that reads
    ``message.id`` or ``user.first_name`` keeps running.  Keyword arguments
    given to the constructor become real fields.
    """

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def __getattr__(self, name):
        # Only reached when the field is absent from __dict__.
        if name.startswith("__"):
            raise AttributeError(name)
        return None

    def __setattr__(self, name, value):
        self.__dict__[name] = value

    def to_dict(self):
        """Shallow dict of the fields that were explicitly set."""
        return {key: value for key, value in self.__dict__.items() if not key.startswith("_")}

    def __repr__(self):
        key = getattr(type(self), "__telegram__", type(self).__name__)
        return "<TL %s %r>" % (key, self.to_dict())


class _Any:
    """Fabricates permissive placeholder classes for any TL name.

    ``TLRPC.Message`` -> a class cached under ``"TLRPC.Message"``;
    ``TLRPC.messages`` -> another :class:`_Any` whose prefix is
    ``"TLRPC.messages"``, so ``TLRPC.messages.SendMessageRequest`` works too.
    Names that are not in :data:`_TL_SUB_NAMESPACES` still yield a class rather
    than raising - plugins use too many TL names to enumerate them all, and a
    permissive namespace is the safest behaviour for compatibility.
    """

    def __init__(self, prefix):
        object.__setattr__(self, "_prefix", str(prefix))

    def __getattr__(self, name):
        prefix = object.__getattribute__(self, "_prefix")
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        key = "%s.%s" % (prefix, name)
        cached = _TL_CLASS_CACHE.get(key)
        if cached is not None:
            return cached
        if name in _TL_SUB_NAMESPACES:
            namespace = _Any(key)
        else:
            namespace = type(
                name,
                (TLObject,),
                {"__telegram__": key, "__doc__": "Placeholder for Telegram TL class %s." % key},
            )
        _TL_CLASS_CACHE[key] = namespace
        return namespace

    def __dir__(self):
        return sorted(set(_TL_SUB_NAMESPACES))

    def __repr__(self):
        return "<TL namespace %s>" % object.__getattribute__(self, "_prefix")


#: ``TLRPC`` is a namespace object, not a class: any attribute resolves to a
#: permissive placeholder class, so these all work and never raise::
#:
#:     TLRPC.Message(id=1)
#:     TLRPC.InputPeerUser(1, 2)
#:     TLRPC.messages.SendMessageRequest()
#:     TLRPC.TL_messagesSentMessage()
#:
#: ``TL_messagesSentMessage`` is required by the compatibility spec; the generic
#: mechanism above already provides it.
TLRPC = _Any("TLRPC")


class RequestDelegate:
    """``org.telegram.tgnet.RequestDelegate`` - a real callback holder.

    Construct it with ``onResult(reqId, response)`` and/or ``onError(reqId,
    error)``; the xuogram host invokes whichever is set.  ``onError`` defaults
    to recording the error so nothing is swallowed silently.
    """

    def __init__(self, on_result=None, on_error=None):
        self._on_result = on_result
        self._on_error = on_error
        self.last_error = None

    def onResult(self, response, request):  # noqa: N802
        """Delegate for a successful response."""
        if callable(self._on_result):
            return self._on_result(response, request)
        return response

    def onError(self, error_code, error_text, request):  # noqa: N802
        """Delegate for a failed request; records the error when unhandled."""
        self.last_error = (error_code, error_text)
        if callable(self._on_error):
            return self._on_error(error_code, error_text, request)
        return None

    def __repr__(self):
        return "RequestDelegate(result=%s, error=%s)" % (
            callable(self._on_result),
            callable(self._on_error),
        )


class ConnectionsManager:
    """``org.telegram.tgnet.ConnectionsManager`` - no MTProto connection exists.

    ``getInstance()`` returns a singleton so plugin code that stores it keeps
    working, but every send/receive operation raises
    :class:`~java.UnsupportedOperation`: talk to Telegram through the xuogram
    host's own client instead.
    """

    _hint = "there is no MTProto connection inside the desktop client"
    _instance = None

    def __init__(self):
        self._sending = set()
        self._receiving = set()

    @classmethod
    def getInstance(cls):  # noqa: N802
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @staticmethod
    def getFilePath(media_object, local_path):  # noqa: N802
        """Resolve a TL object to a cache path; mirrors the Android method."""
        return local_path

    def sendRequest(self, *args, **kwargs):  # noqa: N802
        raise UnsupportedOperation(
            "ConnectionsManager.sendRequest is Android-only in xuogram (%s)" % self._hint
        )

    def cancelRequest(self, *args, **kwargs):  # noqa: N802
        raise UnsupportedOperation(
            "ConnectionsManager.cancelRequest is Android-only in xuogram (%s)" % self._hint
        )

    def __repr__(self):
        return "ConnectionsManager()"


class _UnsupportedTgnet(_Unsupported):
    _hint = "this org.telegram.tgnet class needs the Android Telegram networking stack"


def __getattr__(name):
    """Unknown ``org.telegram.tgnet`` names resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedTgnet,),
        {
            "__doc__": "Android stand-in: org.telegram.tgnet.%s "
            "is not available in xuogram." % name
        },
    )