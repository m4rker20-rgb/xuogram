"""Desktop compatibility shim for ``org.telegram.messenger``.

This is the module plugins touch most.  Two things here are genuinely
functional and must keep working:

* :class:`NotificationCenter` - a real, thread-safe event bus with the exact
  Xposed ``addObserver(observer, event, callback)`` signature.  Plugins
  subscribe to it on load and unsubscribe on unload; :meth:`NotificationCenter.post`
  never lets a broken callback escape.
* :data:`R` - a permissive resource namespace whose ids are stable ints, so
  ``R.drawable.msg_delete`` is a usable value instead of an ``AttributeError``.

Everything that needs the Android application object (real messages, real
accounts, real HTTP) raises :class:`~java.UnsupportedOperation` with a message
that says what to do instead.  ``TLRPC`` is re-exported from
``org.telegram.tgnet`` so plugins can keep importing it from either place.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import re
import threading
import time

from java import UnsupportedOperation, _JavaClassMeta, _Unsupported
from org.telegram.tgnet import ConnectionsManager, RequestDelegate, TLObject, TLRPC

__all__ = [
    "NotificationCenter",
    "MessagesController",
    "Utilities",
    "SendMessagesHelper",
    "UserObject",
    "MessageObject",
    "MessagesStorage",
    "UserConfig",
    "AndroidUtilities",
    "ApplicationLoader",
    "MediaDataController",
    "ImageLocation",
    "SendMessageActivity",
    "DialogObject",
    "ChatObject",
    "LocaleController",
    "R",
    "R_tg",
    "TLRPC",
    "TLObject",
    "ConnectionsManager",
    "RequestDelegate",
    "UnsupportedOperation",
]

#: Documentation pointer shared by every module in the compatibility layer.
README_PATH = "E:\\moeGram\\xuogram\\runtime\\README.md"


#: Every messenger singleton is reflectively resolvable.  Android plugins reach
#: for these classes the Java way -
#: ``AndroidUtilities.getClass().getDeclaredMethod("openForView", ...)`` - to hook
#: a method before calling it.  With this metaclass those calls answer instead
#: of failing with ``AttributeError`` and taking the whole plugin load down.
_MessengerMeta = _JavaClassMeta


# ---------------------------------------------------------------------------
# NotificationCenter - the real event bus
# ---------------------------------------------------------------------------

#: ``camelCase`` event names are the Java field names plugins actually use
#: (``NotificationCenter.didReceiveNewMessages``); the constants above use
#: ``UPPER_SNAKE``.  This maps the first spelling onto the second so a plugin
#: and xuogram agree on one integer event id.
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _event_constant_name(name):
    """``didReceiveNewMessages`` -> ``DID_RECEIVE_NEW_MESSAGES``."""
    return _CAMEL_BOUNDARY.sub("_", name).upper()


#: Java method names on the class.  Anything else that a plugin reads off
#: ``NotificationCenter`` is treated as an event id, because getting an int is
#: always safe (the plugin only passes it back to ``postNotificationName``)
#: while a stub that raises would abort the plugin at load time.
_CLASS_METHOD_VERBS = (
    "get", "set", "is", "has", "add", "remove", "post", "do", "on", "cancel",
    "run", "send", "load", "save", "update", "find", "create", "delete",
    "register", "unregister", "instantiate", "did", "will", "can", "should",
)


class _NotificationCenterMeta(_JavaClassMeta):
    """Constant lookup that never fails.

    Telegram keeps adding event ids.  A plugin written against a newer build
    must not die with ``AttributeError`` the moment it mentions one we do not
    have: a fresh constant is better than a failed ``load()``.  That includes
    ids that exist only in the plugin's future - ``starsBalanceDidLoad`` and
    ``starsBalanceUpdated`` are read purely through ``getattr`` by
    ``RichNft.plugin:2641-2643``, so a literal grep for ``NotificationCenter.x``
    never reveals them.
    """

    def __getattr__(cls, name):
        if name.startswith("_"):
            raise AttributeError(name)
        # The Java field spelling wins: ``NotificationCenter.didReceiveNewMessages``
        # must be the very same integer as ``DID_RECEIVE_NEW_MESSAGES``.
        for key in (name, _event_constant_name(name)):
            value = cls._by_name.get(key)
            if value is not None:
                setattr(cls, name, value)
                return value
        if name[:1].isupper() or not name.startswith(_CLASS_METHOD_VERBS):
            # Unknown event constant: give it a stable private id.
            value = cls._auto_id = getattr(cls, "_auto_id", 100000) + 1
            setattr(cls, name, value)
            return value
        # Unknown method-looking name: cache the stub so a later post() with the
        # same attribute still addresses the same subscription.
        stub = _UnsupportedMessenger(
            "NotificationCenter.%s() has no desktop equivalent" % name)
        setattr(cls, name, stub)
        return stub


class NotificationCenter(metaclass=_NotificationCenterMeta):
    """A pure-Python event bus with the Android Xposed subscription signature.

    Plugins use it like this::

        NotificationCenter.addObserver(self, NotificationCenter.messageReceived, cb)
        NotificationCenter.post(NotificationCenter.messageReceived, 0, message=msg)
        NotificationCenter.removeObservers(self)

    ``post`` accepts either an integer constant or its name as a string, and
    every callback is invoked defensively: an exception in plugin code is
    printed and swallowed, never propagated to the poster (which is usually
    the Telegram client itself, and must not crash because a plugin misbehaved).
    """

    POST_MESSAGE_RECEIVED = 0
    MESSAGE_RECEIVED = 1
    DID_RECEIVE_NEW_MESSAGES = 2
    DIALOGS_NEED_RELOAD = 3
    MESSAGE_DELETED = 4
    MESSAGES_DELETED = 5
    USER_INFO_DID_LOAD = 6
    USER_UPDATED = 7
    CHAT_UPDATED = 8
    DIALOG_UPDATED = 9
    MESSAGE_EDITED = 10
    MESSAGE_SENT = 11
    DID_LOAD_MESSAGES = 12
    DID_LOAD_HISTORY = 13
    LOADING_MESSAGES_PROGRESS = 14
    USER_TYPING = 15
    CHAT_PARTICIPANT_UPDATED = 16
    DIALOGS_FILTER_UPDATED = 17
    PINNED_DIALOGS_UPDATED = 18
    APPOINTED_PINNED_MESSAGES_UPDATED = 19
    STAR_USER_GIFTS_LOADED = 20
    #: Read only through ``getattr(NotificationCenter, name)`` by
    #: ``RichNft.plugin:2641-2643`` - no literal ``NotificationCenter.x`` exists
    #: in any of the 16 plugins, so these two are easy to miss in a grep.
    STARS_BALANCE_DID_LOAD = 36
    STARS_BALANCE_UPDATED = 37
    DID_SET_NEWWALLPAPER = 21
    #: Telegram's own historical spelling kept for compatibility, plus the typo
    #: used by at least one reference plugin.
    DID_SET_NEW_WALLPAPER = 21
    DID_SET_NEW_WALLPAPPER = 21
    AVATAR_UPDATED = 22
    BOT_COMMANDS_UPDATED = 23
    CONTACT_REGISTERED = 24
    THEME_UPDATED = 25
    WALLPAPER_UPDATED = 26
    MESSAGES_NEED_LOAD = 27
    NEED_RESEND_MESSAGES = 28
    CLOSE_CONVERSATION = 29
    CONVERSATION_BOT_START = 30
    WEB_PAGE_UPDATED = 31
    REACTION_UPDATED = 32
    INLINE_QUERY_RESULTS_UPDATED = 33
    QUALITY_LIMIT_REACHED = 34
    #: Raised after a plugin is installed, removed or reloaded.  The Java field
    #: spelling plugins use is ``NotificationCenter.pluginsUpdated``; the metaclass
    #: maps that name onto this value, so both spellings are the same event id.
    PLUGINS_UPDATED = 35

    #: Name -> constant map so ``post("messageReceived")`` works.
    _by_name = {
        name: value
        for name, value in list(vars().items())
        if isinstance(value, int) and name.isupper()
    }

    #: event id -> list of ``(callback, observer)`` pairs.
    _subs: dict[object, list] = {}
    _lock = threading.RLock()

    # -- subscription -----------------------------------------------------
    @classmethod
    def resolve(cls, event):
        """Normalise an event argument (int constant or its name) to a key."""
        if isinstance(event, str):
            return cls._by_name.get(
                event, cls._by_name.get(_event_constant_name(event), event)
            )
        if isinstance(event, (list, tuple, set, frozenset)):
            return cls.resolve(next(iter(event))) if event else event
        return event

    @classmethod
    def addObserver(cls, observer, event, callback=None):  # noqa: N802
        """Subscribe ``callback`` to ``event``.

        The argument order is the Xposed/hooking order used by every plugin:
        the subscriber object first, then the event, then the callback.  A
        duplicate (callback, event) pair is not added twice.

        The two-argument Android spelling ``addObserver(observer, event)`` is
        supported too: the callback is then the observer's own method named
        after the event (``observer.didReceiveNewMessages``), which is how
        ``NotificationCenterDelegate`` subscribers register.
        """
        if callback is None:
            callback = cls._callback_for(observer, event)
        if not callable(callback):
            return
        key = cls.resolve(event)
        with cls._lock:
            entries = cls._subs.setdefault(key, [])
            if any(_same_callback(entry[0], callback) for entry in entries):
                return
            entries.append((callback, observer))

    #: Telegram Android delivers every event through ONE delegate method, so a
    #: subscriber that implements it is subscribed to whatever events it asked
    #: for.  Plugins built against the Android SDK rely on exactly this:
    #: ``class L(dynamic_proxy(NotificationCenter.NotificationCenterDelegate))``
    #: with a single ``didReceivedNotification(self, id, account, args)``.
    _GENERIC_DELEGATES = (
        "didReceivedNotification",
        "didReceivedNotification2",
    )

    @classmethod
    def _callback_for(cls, observer, event):
        """Find the observer's own handler method for ``event``."""
        if observer is None:
            return None
        key = cls.resolve(event)
        names = []
        if isinstance(event, str):
            names.append(event)
        else:
            names.extend(name for name, value in cls._by_name.items() if value == key)
        for name in names:
            member = getattr(observer, name, None)
            if callable(member):
                return member
        wanted = {name.lower().replace("_", "") for name in names}
        if wanted:
            for attr in dir(observer):
                if attr.startswith("_"):
                    continue
                if attr.lower().replace("_", "") not in wanted:
                    continue
                try:
                    member = getattr(observer, attr)
                except Exception:  # pragma: no cover - a property may raise
                    continue
                if callable(member):
                    return member
        # Android's own convention: no per-event method, just the one generic
        # delegate.  Falling through to None here used to make addObserver()
        # a silent no-op, and the plugin's own "observer OK" line never
        # appeared even though the client had an account and was online.
        for name in cls._GENERIC_DELEGATES:
            member = getattr(observer, name, None)
            if callable(member):
                return member
        return None

    @classmethod
    def removeObserver(cls, observer, event):  # noqa: N802
        """Remove every subscription of ``observer`` for one ``event``."""
        key = cls.resolve(event)
        with cls._lock:
            entries = cls._subs.get(key)
            if not entries:
                return
            cls._subs[key] = [item for item in entries if item[1] is not observer]

    @classmethod
    def removeObservers(cls, observer):  # noqa: N802
        """Remove every subscription belonging to ``observer`` (unload path)."""
        with cls._lock:
            for key, entries in list(cls._subs.items()):
                remaining = [item for item in entries if item[1] is not observer]
                if remaining:
                    cls._subs[key] = remaining
                else:
                    cls._subs.pop(key, None)

    @classmethod
    def removeObserversByClassName(cls, class_name):  # noqa: N802
        """Remove subscriptions whose observer is an instance of ``class_name``."""
        with cls._lock:
            for key, entries in list(cls._subs.items()):
                remaining = [item for item in entries if not _observer_matches(item[1], class_name)]
                if remaining:
                    cls._subs[key] = remaining
                else:
                    cls._subs.pop(key, None)

    @classmethod
    def hasObservers(cls, event=None):
        """True when anything is subscribed (optionally to one event)."""
        with cls._lock:
            if event is None:
                return any(cls._subs.values())
            return bool(cls._subs.get(cls.resolve(event)))

    @classmethod
    def getObserverCount(cls, event=None):  # noqa: N802
        with cls._lock:
            if event is None:
                return sum(len(entries) for entries in cls._subs.values())
            return len(cls._subs.get(cls.resolve(event), ()))

    # -- posting ----------------------------------------------------------
    @classmethod
    def post(cls, name_or_event, event=0, account=0, **kwargs):
        """Deliver ``name_or_event`` to its subscribers; never raises.

        ``name_or_event`` may be an integer constant or its name; ``event``,
        ``account`` and any keyword arguments are forwarded to the callbacks,
        matching the Android ``postNotification(int name, int account,
        Object... args)`` shape.
        """
        key = cls.resolve(name_or_event)
        # didReceiveNewMessages is the one event whose payload the host builds
        # as plain dicts (the C++ bridge can only read a handful of cheap
        # values off a HistoryItem).  Wrap them here, once, so every plugin -
        # whatever subscription route it took - sees MessageObject-shaped
        # objects instead of bare dicts.
        if "messages" in kwargs:
            kwargs = dict(kwargs)
            kwargs["messages"] = _as_message_list(kwargs["messages"])
        with cls._lock:
            entries = list(cls._subs.get(key, ()))
        for callback, _observer in entries:
            try:
                _invoke_callback(callback, event, kwargs, key=key, account=account)
            except Exception as exc:  # a plugin must never break the poster
                _report_callback_error(callback, exc)
        return None

    #: Android also has a delayed variant; the desktop client fires immediately.
    postDelayed = post  # noqa: N815

    @classmethod
    def cancelPostNotifications(cls):  # noqa: N802
        """No-op: notifications are delivered synchronously in xuogram."""

    # -- per-account views -------------------------------------------------
    @classmethod
    def getInstance(cls, account=0):  # noqa: N802
        """Android's per-account singleton; the returned object is the center.

        ``FakeMessage.plugin:116`` calls it and then ``postNotificationName``
        straight away, so the return value has to answer the full instance API
        on its own - there is no second object in between.
        """
        return _CenterView(int(account or 0))

    @classmethod
    def getGlobalInstance(cls):  # noqa: N802
        """App-wide center, used by ``animated_chat_wallpaper.plugin:896``."""
        return _CenterView(0)


class _CenterView:
    """One account's view of the shared :class:`NotificationCenter` bus.

    Plugins never touch the bus directly when they came in through Android's
    singletons: they do ``NotificationCenter.getInstance(account)
    .postNotificationName(id, ...)`` or ``get_account_instance()
    .getNotificationCenter().addObserver(delegate, id)``.  Both paths end here,
    which is why this object exposes ``addObserver``/``removeObserver`` as well
    as ``postNotificationName``.
    """

    #: Android has no separate class here; plugins introspect the type name.
    __slots__ = ("account",)

    def __init__(self, account=0):
        self.account = int(account or 0)

    # --- observers -------------------------------------------------------
    def addObserver(self, delegate, notificationId):  # noqa: N802
        NotificationCenter.addObserver(delegate, notificationId)

    def removeObserver(self, delegate, notificationId):  # noqa: N802
        NotificationCenter.removeObserver(delegate, notificationId)

    def removeObservers(self, delegate):  # noqa: N802
        NotificationCenter.removeObservers(delegate)

    def hasObservers(self, notificationId):  # noqa: N802
        return NotificationCenter.hasObservers(notificationId)

    # --- posting ---------------------------------------------------------
    def postNotificationName(self, notification, *args):  # noqa: N802
        """``postNotification(int name, Object... args)``.

        Plugins pass plain Python ints and expect them to autobox
        (``RichNft:5355`` falls back to an explicit ``java.lang.Long`` only if
        this raises), so ints are accepted as-is and the Java-ish extra
        arguments keep their order.
        """
        payload = {}
        if args:
            payload["args"] = list(args)
        NotificationCenter.post(notification, 0, self.account, **payload)

    def postDelayedNotificationName(self, notification, *args):  # noqa: N802
        self.postNotificationName(notification, *args)

    def cancelPostNotifications(self):  # noqa: N802
        NotificationCenter.cancelPostNotifications()

    def __int__(self):
        # ``RichNft:3948`` wraps what it got from getInstance() in int();
        # an object cannot be a meaningful id, so hand back the account slot.
        return self.account

    def __bool__(self):
        return True

    def __repr__(self):
        return "_CenterView(account=%d)" % self.account


#: ``NotificationCenter.NotificationCenterDelegate`` is a *nested interface*
#: on Android, and ``AutoOtVet.plugin:63`` hands it to ``dynamic_proxy`` as a
#: class object.  A plain class is exactly the right Python stand-in: it has a
#: no-arg constructor (the subclass ``__init__`` chains to ``super().__init__()``
#: with no arguments) and it carries the interface name for diagnostics.
class NotificationCenterDelegate:
    """The Android delegate interface; subclasses implement one method."""

    def didReceivedNotification(self, id, account, args):  # noqa: A002, N802
        raise NotImplementedError

    def __repr__(self):
        return "<NotificationCenterDelegate>"


NotificationCenter.NotificationCenterDelegate = NotificationCenterDelegate
NotificationCenter._by_name.pop("NotificationCenterDelegate", None)


def _same_callback(left, right):
    """True when two stored callbacks are the same subscription slot.

    A bound method is a *fresh* object every time it is looked up, so
    ``observer.didReceivedNotification is observer.didReceivedNotification``
    is False in CPython.  Deduplicating on ``is`` therefore let a second
    ``addObserver`` for the same observer and event through, and the delegate
    then fired once per registration - a plugin would see every new message N
    times.  Compare the underlying function and its instance instead.
    """
    if left is right:
        return True
    left_func = getattr(left, "__func__", left)
    right_func = getattr(right, "__func__", right)
    if left_func is not right_func:
        return False
    left_self = getattr(left, "__self__", None)
    right_self = getattr(right, "__self__", None)
    if left_self is None or right_self is None:
        return True
    return left_self is right_self


def _observer_matches(observer, class_name):
    if isinstance(observer, str):
        return observer == class_name
    return type(observer).__name__ == class_name


def _report_callback_error(callback, exc):
    import sys
    import traceback

    name = getattr(callback, "__name__", None) or repr(callback)
    print(
        "[xuogram] NotificationCenter subscriber %s raised %s: %s"
        % (name, type(exc).__name__, exc),
        file=sys.stderr,
    )
    traceback.print_exception(type(exc), exc, exc.__traceback__, file=sys.stderr)


def _invoke_callback(callback, event, kwargs, key=None, account=0):
    """Call a plugin callback with whatever arguments its signature accepts.

    Plugins are written against four different conventions, so the bus adapts:
    ``didReceivedNotification(id, account, args)`` (the Android delegate, three
    positional arguments), ``cb(event)``, ``cb(**kwargs)`` and ``cb()``.  The
    signature is inspected once per call so no form ever dies with a
    ``TypeError`` - a mis-call here would otherwise look like "the plugin
    never fires" rather than like a signature mismatch.
    """
    import inspect

    try:
        signature = inspect.signature(callback)
    except (TypeError, ValueError):  # builtins and C proxies have no signature
        return callback(event, **kwargs)
    positional = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind
        in (parameter.POSITIONAL_ONLY, parameter.POSITIONAL_OR_KEYWORD)
    ]
    variadic = any(
        parameter.kind is parameter.VAR_POSITIONAL
        for parameter in signature.parameters.values()
    )
    if variadic or len(positional) >= 3:
        # Android's NotificationCenterDelegate.didReceivedNotification.
        # Android hands the payload as a positional Object[], and
        # AutoOtVet.plugin:569-605 reads args[0] as the dialog id and args[1]
        # as the message ArrayList, so the dialog id has to lead.  An event
        # with no payload at all arrives as a null array, not an empty one,
        # and the plugin checks for that - hence the None.
        lead = (event,) if event else ()
        body = tuple(kwargs.values())
        bag = _Args(kwargs, event, positional=lead + body) if (lead or body) else None
        return callback(key, account, bag)
    if len(positional) == 2:
        return callback(event, _Args(kwargs, key))
    if len(positional) == 1:
        return callback(event, **kwargs)
    if any(
        parameter.kind is parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    ):
        return callback(**kwargs)
    return callback()


class _JavaList(list):
    """A ``list`` that also answers ``java.util.List``'s two methods.

    Android hands plugins an ``ArrayList`` in ``args``; ``AutoOtVet.plugin``
    calls ``.size()`` and ``.get(i)`` on it.  Our host speaks plain Python
    lists, so every list that goes into a notification payload is wrapped in
    this subclass: ``isinstance(x, list)`` still holds for plugin code that
    expects a Python sequence, and the Java spellings work unchanged.
    """

    def size(self):
        """``java.util.List.size()``."""
        return len(self)

    def get(self, index, default=None):
        """``java.util.List.get(int)``; out of range yields ``default``."""
        try:
            return list.__getitem__(self, index)
        except IndexError:
            return default


def _as_java_list(value):
    if isinstance(value, _JavaList):
        return value
    if isinstance(value, list):
        return _JavaList(value)
    if isinstance(value, tuple):
        return _JavaList(value)
    return value


class _MessageOwner(dict):
    """``MessageObject.messageOwner``: the peer a message belongs to.

    ``AutoOtVet.plugin`` reads ``message.messageOwner.out`` and
    ``message.messageOwner.id``; a dict cannot answer that, so the payload the
    host builds is wrapped into this view.  It stays a ``dict``, because other
    plugins index the same bag by key.
    """

    __slots__ = ()

    @property
    def out(self):
        return bool(self.get("out", False))

    @property
    def id(self):
        return int(self.get("id", 0))

    @property
    def peer_id(self):
        return int(self.get("peer_id", 0))

    def __int__(self):
        return int(self.get("peer_id", 0))


class _Message(dict):
    """One element of ``didReceiveNewMessages``'s message list.

    tdesktop gives the C++ bridge only what it can read cheaply, and that is a
    handful of plain values, so the host posts them as a dict.  Android
    plugins, however, expect a ``MessageObject`` and reach for attributes:
    ``msg.out``, ``msg.messageOwner.out``, ``msg.id``, ``msg.peerId()``.
    Wrapping the dict keeps every attribute spelling working without inventing
    an object hierarchy the plugins would then have to guess at.
    """

    __slots__ = ()

    @property
    def out(self):
        return bool(self.get("out", False))

    @property
    def id(self):
        return int(self.get("id", 0))

    @property
    def messageOwner(self):
        return _MessageOwner(self)

    def peerId(self):
        return int(self.get("peer_id", 0))

    def is_out(self):
        return bool(self.get("out", False))

    def __int__(self):
        return int(self.get("id", 0))


def _as_message(value):
    """Wrap one payload dict into a _Message, leaving anything else alone."""
    if type(value) is dict:
        return _Message(value)
    return value


def _as_message_list(value):
    """``args[1]`` of didReceiveNewMessages: a Java list of MessageObject."""
    if isinstance(value, _JavaList):
        return _JavaList(_as_message(item) for item in value)
    if isinstance(value, (list, tuple)):
        return _JavaList(_as_message(item) for item in value)
    return value


class _Args(dict):
    """Android's ``Object... args`` bag: a dict that also behaves like Java.

    A plugin reads the very same bag in three different ways depending on which
    Android source it was written against, so all three have to work:

    * ``args[0]`` / ``args[1]`` - positional, as in a Java ``Object[]``;
    * ``args["peer"]`` - by name, which our host adds;
    * ``args.size()`` / ``args.get(0)`` - the ``java.util.List`` spelling that
      ``AutoOtVet.plugin:569-605`` uses on the message list.

    An ``args`` with nothing in it arrives as ``None`` on Android, so ``post``
    may legitimately pass ``None`` instead of an empty bag.
    """

    __slots__ = ("_ordered", "_event")

    def __init__(self, mapping, event=None, positional=()):
        super().__init__(mapping or {})
        #: Lists become _JavaList so a plugin written against Android's
        #: ArrayList can call .size()/.get(i) on a payload our host built as a
        #: plain Python list - that is exactly what didReceiveNewMessages
        #: delivers (AutoOtVet.plugin:569-605).
        #
        #: positional is the caller-built Object[] order (for the 3-argument
        #: delegate it already leads with the dialog id and then repeats the
        #: payload values).  Appending self.values() on top of it would double
        #: them and make len(args) wrong, so: use positional when given, fall
        #: back to insertion order otherwise.
        items = tuple(positional) if positional else tuple(self.values())
        self._ordered = tuple(_as_java_list(_as_message(item))
                              for item in items)
        self._event = event

    # --- positional / Java array access ---------------------------------
    def __getitem__(self, key):
        if isinstance(key, int) and key not in self:
            return self._ordered[key]
        return super().__getitem__(key)

    def __len__(self):
        # Именно dict.__len__(self), а не len(self): переопределение __len__
        # у подкласса dict делает len(self) рекурсивным и кончает дело
        # RecursionError на первом же args.size() из плагина.
        return max(dict.__len__(self), len(self._ordered))

    def __iter__(self):
        return iter(self._ordered) if self._ordered else iter(dict.keys(self))

    def size(self):
        """``java.util.List.size()`` - plugins call this more than ``len()``."""
        return len(self._ordered)

    def get(self, index, default=None):
        """``java.util.List.get(int)`` - positional, never raises IndexError."""
        try:
            return self._ordered[index]
        except IndexError:
            if default is None and isinstance(index, str):
                return dict.get(self, index, default)
            return default

    @property
    def event(self):
        """The Android ``int event`` argument of ``postNotification``."""
        return self._event


# ---------------------------------------------------------------------------
# R - permissive resource namespace with stable int ids
# ---------------------------------------------------------------------------
class _ResourceNS:
    """A resource sub-namespace (``R.drawable``) whose members are stable ints."""

    def __init__(self, prefix):
        object.__setattr__(self, "_prefix", prefix)
        object.__setattr__(self, "_ids", {})

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        prefix = object.__getattribute__(self, "_prefix")
        ids = object.__getattribute__(self, "_ids")
        key = "%s.%s" % (prefix, name)
        value = ids.get(key)
        if value is None:
            # Deterministic, stable, non-zero so callers can compare ids.
            value = 0x7F000000 | (abs(hash(key)) & 0xFFFFFF)
            ids[key] = value
        return value

    def __dir__(self):
        prefix = object.__getattribute__(self, "_prefix") + "."
        return sorted(
            key[len(prefix):] for key in object.__getattribute__(self, "_ids")
        )

    def __repr__(self):
        return "<R.%s namespace>" % object.__getattribute__(self, "_prefix")


class _RBase:
    """``org.telegram.messenger.R`` - any resource group resolves to an id."""

    vibrate = 0x0F
    ringtone = 0x08
    silent = 0x09
    vibrate_short = 0x0A
    vibrate_long = 0x0B

    def __init__(self, prefix="R"):
        object.__setattr__(self, "_prefix", prefix)
        object.__setattr__(self, "_namespaces", {})

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        prefix = object.__getattribute__(self, "_prefix")
        namespaces = object.__getattribute__(self, "_namespaces")
        key = "%s.%s" % (prefix, name)
        value = namespaces.get(key)
        if value is None:
            value = _ResourceNS(key)
            namespaces[key] = value
        return value

    def __dir__(self):
        return sorted(object.__getattribute__(self, "_namespaces"))

    def __repr__(self):
        return "<%s resources>" % object.__getattribute__(self, "_prefix")


#: The resource table plugins import as ``from org.telegram.messenger import R``.
R = _RBase("R")

#: ``R_tg`` is the official-client resource table some plugins import separately.
R_tg = _RBase("R_tg")


# ---------------------------------------------------------------------------
# Small value objects
# ---------------------------------------------------------------------------
class _StyledText(str):
    """A string that also carries a typeface name, mirroring Android's CharSequence."""

    def __new__(cls, value, typeface=None):
        obj = super().__new__(cls, "" if value is None else str(value))
        obj.typeface = typeface
        return obj

    def __repr__(self):
        return "%s(%r, typeface=%r)" % (type(self).__name__, str(self), self.typeface)


class UserConfig(metaclass=_MessengerMeta):
    """``org.telegram.messenger.UserConfig`` - an in-memory account record."""

    _instance = None

    def __init__(self):
        self.configVersion = 1
        self.prefsVersion = 1
        self.selectedAccount = -1
        self.login_email = ""
        self.login_phone = ""
        self.app_id = 0
        self.app_hash = ""
        self.fakeId = 0
        self.allowRegistration = False
        self.lastName = ""
        self.lastUsername = ""
        self.lastUpdateTime = int(time.time())

    @classmethod
    def getInstance(cls):  # noqa: N802
        """The single desktop account record."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def getLoginEmail(self):  # noqa: N802
        return self.login_email

    def getLoginPhone(self):  # noqa: N802
        return self.login_phone

    def setCurrentUser(self, user):  # noqa: N802
        self._current_user = user

    def getCurrentUser(self):  # noqa: N802
        return getattr(self, "_current_user", None)

    def isLoggedIn(self):  # noqa: N802
        return bool(getattr(self, "_current_user", None))

    def __repr__(self):
        return "UserConfig(account=%r, logged_in=%r)" % (
            self.selectedAccount,
            self.isLoggedIn(),
        )


class DialogObject:
    """``org.telegram.messenger.DialogObject`` - a dialog record, no dialogs here."""

    def __init__(self, peer=None, unread_count=0, pinned=False):
        self.peer = peer
        self.unread_count = unread_count
        self.pinned = pinned
        self.topMessage = None

    @staticmethod
    def getDialogs(*args, **kwargs):  # noqa: ARG004
        """The desktop client owns the dialog list; this stays empty."""
        return []

    @staticmethod
    def getMessagesFlags(dialog):  # noqa: ARG001
        return 0

    def setUnreadCount(self, count):  # noqa: N802
        self.unread_count = int(count)

    def setPinned(self, pinned):  # noqa: N802
        self.pinned = bool(pinned)

    def __repr__(self):
        return "DialogObject(peer=%r, unread=%r)" % (self.peer, self.unread_count)


class ChatObject:
    """``org.telegram.messenger.ChatObject`` - tolerant name helpers."""

    def __init__(self, title=""):
        self.title = title

    @staticmethod
    def getChatName(chat):  # noqa: N802
        """Title of a chat; ``None`` when the chat has no title."""
        if chat is None:
            return None
        return getattr(chat, "title", None)

    @staticmethod
    def getChatUsername(chat):  # noqa: N802
        if chat is None:
            return None
        return getattr(chat, "username", None)

    @staticmethod
    def getUserName(user):  # noqa: N802
        return UserObject.getUserName(user)

    @staticmethod
    def getTitle(chat):  # noqa: N802
        """Display title: chat title, else the peer user's display name."""
        title = ChatObject.getChatName(chat)
        if title:
            return title
        peer_user = getattr(chat, "user", None)
        name = UserObject.getUserName(peer_user)
        return name if name else "Telegram"

    def __repr__(self):
        return "ChatObject(title=%r)" % (self.title,)


class UserObject:
    """``org.telegram.messenger.UserObject`` - tolerant user field helpers."""

    @staticmethod
    def getUserName(user):  # noqa: N802
        """Best-effort display name; returns ``None`` for an unknown user."""
        if user is None:
            return None
        for attribute in ("first_name", "last_name", "username", "name"):
            value = getattr(user, attribute, None)
            if value:
                return value
        return None

    @staticmethod
    def isBot(user):  # noqa: N802
        return bool(getattr(user, "bot", False))

    @staticmethod
    def isContact(user):  # noqa: N802
        return bool(getattr(user, "contact", False))

    @staticmethod
    def isReplyUser(current_user, other_user):  # noqa: N802
        """True when a message from ``other_user`` should show a reply header."""
        if other_user is None:
            return False
        return bool(
            getattr(other_user, "reply_to_top_id", None)
            or getattr(other_user, "reply_to_message_id", None)
        )

    @staticmethod
    def isUserSelf(user):  # noqa: N802
        """True when ``user`` is the logged-in account itself."""
        if user is None:
            return False
        current = UserConfig.getInstance().getCurrentUser()
        if current is not None:
            current_id = getattr(current, "id", None)
            if current_id is not None and current_id == getattr(user, "id", object()):
                return True
        return bool(getattr(user, "self", False))

    @staticmethod
    def getUsername(user):  # noqa: N802
        return getattr(user, "username", None)

    def __repr__(self):
        return "UserObject()"


class MessageObject:
    """``org.telegram.messenger.MessageObject`` - a permissive message record.

    Plugins can construct one, set fields and read fields; unknown fields are
    simply stored, so a plugin can round-trip whatever it cares about.
    """

    def __init__(self, **kwargs):
        self.extra: dict = {}
        self.id = kwargs.pop("id", None)
        self.message = kwargs.pop("message", "")
        self.date = kwargs.pop("date", int(time.time()))
        self.from_id = kwargs.pop("from_id", None)
        self.to_id = kwargs.pop("to_id", None)
        self.reply_to_msg_id = kwargs.pop("reply_to_msg_id", None)
        self.out = kwargs.pop("out", False)
        self.photo = kwargs.pop("photo", None)
        self.media = kwargs.pop("media", None)
        self.entities = kwargs.pop("entities", None)
        self.extra.update(kwargs)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self.extra.get(name)

    def getMessageText(self):  # noqa: N802
        """Message text as stored - empty string when there is none."""
        return self.message or ""

    def isOutgoing(self):  # noqa: N802
        return bool(self.out)

    def copy(self, **overrides):
        """Shallow copy with field overrides, as TGN's ``copy()`` does."""
        clone = MessageObject()
        clone.__dict__.update(self.__dict__)
        clone.extra = dict(self.extra)
        clone.__dict__.update(overrides)
        return clone

    def __repr__(self):
        return "MessageObject(id=%r, message=%r)" % (self.id, self.message)


class MessagesStorage:
    """``org.telegram.messenger.MessagesStorage`` - an in-memory message cache.

    The desktop client owns the real database; plugins that store messages here
    get a working per-run cache, which is what the Android plugins use it for.
    """

    _instance = None

    def __init__(self):
        self._by_id: dict[object, object] = {}
        self._unread: dict[object, int] = {}

    @classmethod
    def getInstance(cls):  # noqa: N802
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def putMessages(self, messages):  # noqa: N802
        """Store a list of messages by ``id``."""
        for message in messages or ():
            key = getattr(message, "id", None)
            if key is None:
                key = message
            self._by_id[key] = message
        return messages

    def getMessages(self, ids=None):  # noqa: N802
        """Fetch stored messages for ``ids``, or every stored message."""
        if ids is None:
            return list(self._by_id.values())
        return [self._by_id[key] for key in ids if key in self._by_id]

    def deleteMessages(self, ids):  # noqa: N802
        """Remove stored messages; returns the ids actually removed."""
        removed = [key for key in ids if self._by_id.pop(key, None) is not None]
        return removed

    def updateDialogUnreadCount(self, peer, count):  # noqa: N802
        self._unread[peer] = int(count)

    def getDialogUnreadCount(self, peer):  # noqa: N802
        return self._unread.get(peer, 0)

    def clearAll(self):  # noqa: N802
        self._by_id.clear()
        self._unread.clear()

    def __repr__(self):
        return "MessagesStorage(%d messages)" % len(self._by_id)


class MediaDataController(metaclass=_MessengerMeta):
    """``org.telegram.messenger.MediaDataController`` - singleton with no cache."""

    _instance = None

    @classmethod
    def getInstance(cls):  # noqa: N802
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def getInstanceFast(cls):  # noqa: N802
        return cls.getInstance()

    @staticmethod
    def getCachedGif():  # noqa: N802
        """No GIF cache on the desktop - returns ``None``."""
        return None

    def __repr__(self):
        return "MediaDataController()"


class ImageLocation(metaclass=_MessengerMeta):
    """``org.telegram.messenger.ImageLocation`` - a location descriptor record."""

    def __init__(self, location=None):
        self._location = location

    @staticmethod
    def getForDocument(location, thumb_size=None):  # noqa: ARG001
        """Descriptor for a document image; the host resolves the real file."""
        return ImageLocation(("document", location, thumb_size))

    @staticmethod
    def getForUser(location, thumb_size=None, dialog_avatar=None):  # noqa: ARG001
        return ImageLocation(("user", location, thumb_size))

    @staticmethod
    def getForPhoto(location, thumb_size=None):  # noqa: ARG001
        return ImageLocation(("photo", location, thumb_size))

    @staticmethod
    def getForPeer(peer_id, location=None, thumb_size=None):  # noqa: ARG001
        return ImageLocation(("peer", peer_id, location, thumb_size))

    @staticmethod
    def getForChat(chat_id, location=None, thumb_size=None):  # noqa: ARG001
        return ImageLocation(("chat", chat_id, location, thumb_size))

    @staticmethod
    def isSame(first, second):  # noqa: N802
        return first is not None and first == second

    @property
    def location(self):
        return self._location

    def __eq__(self, other):
        return isinstance(other, ImageLocation) and self._location == other._location

    def __hash__(self):
        return hash(repr(self._location))

    def __repr__(self):
        return "ImageLocation(%r)" % (self._location,)


# ---------------------------------------------------------------------------
# Utilities - the callback interfaces plugins proxy
# ---------------------------------------------------------------------------
class _CallbackInterface:
    """Base for Telegram's ``Utilities.Callback*`` single-method interfaces.

    A plugin writes ``class Listener(dynamic_proxy(Utilities.Callback2))`` and
    overrides ``run``.  The interface therefore has to exist *as a class* at
    import time, but nothing may be executed then: the base only declares the
    method.  The default :meth:`run` exists so that a proxy which forgets to
    override it fails with an explanation rather than an ``AttributeError``
    thrown from deep inside a Telegram call site.
    """

    __slots__ = ()

    #: How many arguments this interface's ``run`` takes.
    _arity = 0

    def run(self, *args):
        raise UnsupportedOperation(
            "%s.run() is an Android callback that xuogram cannot deliver: the "
            "desktop client has no %s producer to call it.  Override run() in "
            "your dynamic_proxy subclass."
            % (type(self).__name__, type(self).__name__)
        )


class Utilities(metaclass=_MessengerMeta):
    """``org.telegram.messenger.Utilities`` - the desktop-safe half of the class.

    Telegram's ``Utilities`` is a grab-bag of static helpers plus the callback
    interfaces every other class hands out.  The interfaces are reproduced
    faithfully, because plugins subclass them through
    :func:`java.dynamic_proxy` and that happens at import time.

    The static helpers that need a real Android service (thread pools, path
    lookups, the Java-side string cache) are deliberately absent: a name that
    resolves to nothing is a clearer failure than one that quietly returns a
    plausible wrong answer.  What is here works.
    """

    class Callback(_CallbackInterface):
        """``run()`` - no arguments."""

        _arity = 0

        def run(self):
            raise UnsupportedOperation("Utilities.Callback.run() was not implemented")

    class CallbackWithObject(_CallbackInterface):
        """``run(arg)`` - one argument of the caller's choosing."""

        _arity = 1

        def run(self, arg):
            raise UnsupportedOperation(
                "Utilities.CallbackWithObject.run() was not implemented")

    class Callback2(_CallbackInterface):
        """``run(arg1, arg2)`` - two arguments."""

        _arity = 2

        def run(self, arg1, arg2):
            raise UnsupportedOperation("Utilities.Callback2.run() was not implemented")

    class Callback3(_CallbackInterface):
        """``run(arg1, arg2, arg3)``."""

        _arity = 3

        def run(self, arg1, arg2, arg3):
            raise UnsupportedOperation("Utilities.Callback3.run() was not implemented")

    class Callback5(_CallbackInterface):
        """``run(arg1, arg2, arg3, arg4, arg5)``."""

        _arity = 5

        def run(self, arg1, arg2, arg3, arg4, arg5):
            raise UnsupportedOperation("Utilities.Callback5.run() was not implemented")

    class Callback5Return(_CallbackInterface):
        """``run(arg1, ..., arg5)`` returning a value."""

        _arity = 5

        def run(self, arg1, arg2, arg3, arg4, arg5):
            raise UnsupportedOperation(
                "Utilities.Callback5Return.run() was not implemented")

    class CallbackWithObjectAndReturn(_CallbackInterface):
        """``run(arg)`` returning a value."""

        _arity = 1

        def run(self, arg):
            raise UnsupportedOperation(
                "Utilities.CallbackWithObjectAndReturn.run() was not implemented")

    @staticmethod
    def getShardCount():
        """xuogram has a single account slot, so one shard."""
        return 1

    @staticmethod
    def getJavaHash():
        """A stable non-negative hash, so plugin caches do not collide."""
        return 0

    @staticmethod
    def isMainProcess():
        """There is only one process in the desktop client."""
        return True

    @staticmethod
    def getAppContext():
        """The application context, the same object plugins already use."""
        return ApplicationLoader.applicationContext

    @staticmethod
    def closeSubclassLoader(subclass_loader=None, *args, **kwargs):  # noqa: ARG001
        """Dex class loaders do not exist here; closing one is a no-op."""
        return None


class SendMessagesHelper(metaclass=_MessengerMeta):
    """``org.telegram.messenger.SendMessagesHelper`` - upload entry points.

    Everything this class does is a real MTProto upload: it hashes the file,
    splits it into 512 KiB parts and drives the upload over a live connection.
    xuogram's document path is the host's own, not this API's, so the upload
    entry points refuse **when called** and say where to go instead.  They never
    refuse at import time - a plugin that only mentions the class loads fine.
    """

    @staticmethod
    def _refuse(what):
        raise UnsupportedOperation(
            "SendMessagesHelper.%s needs the Android MTProto upload path, which "
            "xuogram does not emulate; send files through client_utils.send_document() "
            "or the host API instead" % what
        )

    @classmethod
    def prepareSendingDocument(cls, *args, **kwargs):
        """Uploads ``args[1]``; see the class docstring for the replacement."""
        cls._refuse("prepareSendingDocument")

    @classmethod
    def sendFile(cls, *args, **kwargs):
        cls._refuse("sendFile")

    @classmethod
    def sendMedia(cls, *args, **kwargs):
        cls._refuse("sendMedia")

    @classmethod
    def sendText(cls, *args, **kwargs):
        cls._refuse("sendText")

    @staticmethod
    def getSendMessageParams():
        """No connection, so there is nothing to configure; returns ``None``."""
        return None


# ---------------------------------------------------------------------------
# AndroidUtilities - the helpers plugins actually call
# ---------------------------------------------------------------------------
class AndroidUtilities(metaclass=_MessengerMeta):
    """``org.telegram.messenger.AndroidUtilities`` - the desktop-safe helpers.

    Density maths, text styling and UI-thread dispatch genuinely work.  Anything
    that would need the Android window or the Telegram application raises
    :class:`~java.UnsupportedOperation` with a message naming the replacement.
    """

    #: Screen density; the host may set this to the real monitor scale.
    density = 1.0
    densityDpi = 160

    TYPEFACE_ROBOTO_REGULAR = _StyledText("", "roboto_regular")
    TYPEFACE_ROBOTO_MEDIUM = _StyledText("", "roboto_medium")
    TYPEFACE_ROBOTO_BOLD = _StyledText("", "roboto_bold")
    TYPEFACE_SANS_SERIF = _StyledText("", "sans_serif")
    TYPEFACE_SERIF = _StyledText("", "serif")
    TYPEFACE_MONOSPACE = _StyledText("", "monospace")

    #: Set by the xuogram host to a ``callable(url: str) -> None`` to let plugins
    #: open links; when unset :meth:`openUrl` raises with an explanatory message.
    url_handler = None

    @staticmethod
    def dp(value):
        """Density-independent pixels -> pixels (rounded, like Android)."""
        return int(round(float(value) * AndroidUtilities.density))

    @staticmethod
    def dp2(value):
        """dp without rounding, for code that needs a float."""
        return float(value) * AndroidUtilities.density

    @staticmethod
    def sp(value):
        """Scaled pixels -> pixels."""
        return int(round(float(value) * AndroidUtilities.density))

    @staticmethod
    def px(value):
        """Pass pixels through untouched."""
        return float(value)

    @staticmethod
    def getDisplaySize(value):  # noqa: N802
        """Android's square-ish display size formula, returned as a pair."""
        width = float(value)
        return (int(width), int(width * width / (AndroidUtilities.density or 1.0)))

    #: TGN spelling of :meth:`getDisplaySize`.
    displaySize = getDisplaySize  # noqa: N815

    @staticmethod
    def bold(text):
        """Mark ``text`` as bold, returning a :class:`_StyledText` value."""
        return _StyledText(text, "bold")

    @staticmethod
    def italic(text):
        """Mark ``text`` as italic."""
        return _StyledText(text, "italic")

    @staticmethod
    def getTypeface(name):  # noqa: N802
        """Resolve a typeface constant/name to a styled-text descriptor."""
        if isinstance(name, _StyledText):
            return name
        return _StyledText("", str(name).lower() if name else "")

    @staticmethod
    def runOnUIThread(action, delay=0):  # noqa: N802
        """Run ``action`` on the host's UI thread, optionally ``delay`` ms later.

        There is no Android UI thread in xuogram, so this dispatches through the
        desktop :class:`~android.os.Handler` when the host installed one and
        otherwise runs the call inline.  A delay is honoured either way - the
        handler gets ``postDelayed`` and the inline path waits - because plugins
        rely on the ordering, not just on the call happening.
        """
        from android.os import Handler

        handler = getattr(AndroidUtilities, "ui_handler", None)
        if handler is None:
            try:
                handler = Handler()
            except Exception:  # pragma: no cover - handler construction is trivial
                handler = None
        if handler is not None:
            if delay:
                handler.postDelayed(action, delay)
            else:
                handler.post(action)
            return None
        if delay:
            import time as _time

            _time.sleep(float(delay) / 1000.0)
        return action() if callable(action) else None

    @staticmethod
    def openUrl(url, *args, **kwargs):  # noqa: ARG001
        """Open a link - requires the host to install :attr:`url_handler`."""
        if AndroidUtilities.url_handler is not None:
            return AndroidUtilities.url_handler(str(url))
        raise UnsupportedOperation(
            "AndroidUtilities.openUrl is Android-only in xuogram; the xuogram host "
            "must set AndroidUtilities.url_handler to open links from plugins"
        )

    @staticmethod
    def showSimpleToast(text, duration=2000, *args, **kwargs):  # noqa: ARG001
        """Print a toast to stderr - the desktop equivalent of a toast."""
        import sys

        print("[toast] %s" % (text,), file=sys.stderr)

    @staticmethod
    def addToClipboard(text, label=None):  # noqa: N802
        """Put ``text`` on the clipboard.

        Android's clipboard is process-wide and xuogram can model that exactly:
        the text goes to the real :class:`android.content.ClipboardManager` of
        the application context, so a later ``getPrimaryClip()`` - by this
        plugin or any other - returns it.  It is also echoed to stderr, because
        a desktop user has no other way to notice that a plugin copied
        something on their behalf.
        """
        import sys

        from android.content import ClipData, ClipboardManager

        text = "" if text is None else str(text)
        context = ApplicationLoader.applicationContext
        try:
            manager = ClipboardManager(context)
            manager.setPrimaryClip(ClipData.newPlainText(label, text))
        except Exception:  # pragma: no cover - a clipboard must never crash a plugin
            pass
        print("[clipboard] %s" % (text,), file=sys.stderr)
        return text

    @staticmethod
    def vibrate(pattern=None):  # noqa: ARG001
        """No vibration hardware on the desktop; silently does nothing."""
        return None

    @staticmethod
    def shakeView(view, amplitude=10, duration=500):  # noqa: ARG001
        """There is no Android window to shake - the call is refused."""
        raise UnsupportedOperation(
            "AndroidUtilities.shakeView is Android-only in xuogram; the desktop "
            "window cannot be animated by a plugin"
        )

    @staticmethod
    def getAppName():
        return "xuogram"

    @staticmethod
    def getVersionName():
        return "1.0"

    @staticmethod
    def getLanguage():
        return "en"


class ApplicationLoader(metaclass=_MessengerMeta):
    """``org.telegram.messenger.ApplicationLoader`` - the desktop app context."""

    #: Plugins access ``ApplicationLoader.applicationContext`` directly.
    applicationContext = None  # replaced just below with a real Context

    _hint = "the Android Application object does not exist in xuogram"

    @staticmethod
    def getApplicationId():  # noqa: N802
        """Package name plugins expect: ``org.telegram.messenger``."""
        return "org.telegram.messenger"

    @staticmethod
    def getFilesDirFixed():  # noqa: N802
        """A real :class:`java.io.File` for the plugin files directory."""
        return ApplicationLoader.applicationContext.getFilesDir()

    @staticmethod
    def getCacheDir():  # noqa: N802
        return ApplicationLoader.applicationContext.getCacheDir()

    @staticmethod
    def getVersionCode():  # noqa: N802
        return 1

    @staticmethod
    def isAppInstalled(app_id):  # noqa: ARG001, N802
        return False


def _install_application_context():
    """Create the real desktop :class:`android.content.Context` for plugins."""
    from android.content import Context

    context = Context()
    ApplicationLoader.applicationContext = context
    return context


_install_application_context()


# ---------------------------------------------------------------------------
# Objects that genuinely cannot exist on the desktop
# ---------------------------------------------------------------------------
class MessagesController(metaclass=_MessengerMeta):
    """``org.telegram.messenger.MessagesController`` - singleton, no network.

    ``getInstance()`` works so plugin load/unload code runs unchanged.  Message
    operations require the Telegram client, so they raise with a message that
    names the supported replacement.
    """

    _instance = None

    _hint = "the desktop client owns the Telegram session; go through the xuogram host bridge"

    class DialogFilter:
        """``MessagesController.DialogFilter`` - a folder record."""

        def __init__(self, id_=0, title="", pinned=False):  # noqa: A002
            self.id = id_
            self.title = title
            self.pinned = pinned

        def __repr__(self):
            return "DialogFilter(id=%r, title=%r)" % (self.id, self.title)

    def __init__(self):
        self.dialogs: list = []
        self.filters: list = []
        self._blocked_users: set = set()
        self._pinned: set = set()

    @classmethod
    def getInstance(cls):  # noqa: N802
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # -- local state that genuinely works ----------------------------------
    def setDialogs(self, dialogs):
        """Seed the local dialog list a plugin wants to inspect."""
        self.dialogs = list(dialogs or ())

    def getDialogs(self):  # noqa: N802
        return list(self.dialogs)

    def getUser(self, user_id):  # noqa: N802
        """Look up a user in the locally seeded state; ``None`` when unknown."""
        return getattr(self, "_users", {}).get(user_id)

    def getChat(self, chat_id):  # noqa: N802
        """Look up a chat in the locally seeded state; ``None`` when unknown."""
        return getattr(self, "_chats", {}).get(chat_id)

    def setUsers(self, users):
        """Seed the local user table used by :meth:`getUser`."""
        self._users = {getattr(user, "id", None): user for user in users or ()}

    def setChats(self, chats):
        """Seed the local chat table used by :meth:`getChat`."""
        self._chats = {getattr(chat, "id", None): chat for chat in chats or ()}

    def getLoginSettings(self):  # noqa: N802
        return UserConfig.getInstance()

    # -- network operations (refused) --------------------------------------
    def _refuse(self, what):
        raise UnsupportedOperation(
            "MessagesController.%s is Android-only in xuogram (%s)" % (what, self._hint)
        )

    def sendMessage(self, *args, **kwargs):  # noqa: N802
        self._refuse("sendMessage")

    def deleteMessages(self, *args, **kwargs):  # noqa: N802
        self._refuse("deleteMessages")

    def loadMessages(self, *args, **kwargs):  # noqa: N802
        self._refuse("loadMessages")

    def loadDialogs(self, *args, **kwargs):  # noqa: N802
        self._refuse("loadDialogs")

    def markDialogAsRead(self, *args, **kwargs):  # noqa: N802
        self._refuse("markDialogAsRead")

    def pinMessage(self, *args, **kwargs):  # noqa: N802
        self._refuse("pinMessage")

    def editMessage(self, *args, **kwargs):  # noqa: N802
        self._refuse("editMessage")

    def blockUser(self, *args, **kwargs):  # noqa: N802
        self._refuse("blockUser")

    def __repr__(self):
        return "MessagesController()"


class LocaleController(metaclass=_MessengerMeta):
    """``org.telegram.messenger.LocaleController`` - returns untranslated keys.

    There is no localisation database in the shim, so ``getString("key")``
    returns ``"key"`` - which is exactly the Android fallback and keeps plugins
    readable instead of crashing on a missing resource.
    """

    _instance = None

    def __init__(self, language=None):
        self.language = language or _default_language()

    @classmethod
    def getInstance(cls, language=None):  # noqa: N802
        if cls._instance is None:
            cls._instance = cls(language)
        return cls._instance

    @staticmethod
    def getString(key, *args, **kwargs):  # noqa: N802
        """Return the raw key (Android's fallback for a missing resource)."""
        if args:
            try:
                return str(key).format(*args)
            except (IndexError, KeyError):
                return str(key)
        return str(key)

    @staticmethod
    def getPluralString(key, count, *args):  # noqa: N802
        try:
            return str(key).format(count, *args)
        except (IndexError, KeyError):
            return str(key)

    @staticmethod
    def getLocaleStringIso639(language=None):  # noqa: N802
        """ISO-639 code of the given language, or the host's current one."""
        if isinstance(language, str) and "-" in language:
            return language.split("-", 1)[0]
        if language:
            return str(language)
        return _default_language().split("-", 1)[0]

    def getString(self, key, *args, **kwargs):  # noqa: N802
        return LocaleController.getString(key, *args, **kwargs)

    @classmethod
    def getCurrentLocale(cls):  # noqa: N802
        """The host's current ``java.util.Locale``.

        ``LocaleController.getInstance().getCurrentLocale().getLanguage()`` is
        the idiomatic Android way to ask "which language is the UI in?", and
        plugins use it to localise their own strings.  It is a classmethod so
        both ``LocaleController.getCurrentLocale()`` and
        ``getInstance().getCurrentLocale()`` work.
        """
        from java.util import Locale as _JavaLocale
        language = cls._instance.language if cls._instance is not None \
            else _default_language()
        return _JavaLocale.forLanguageTag(
            str(language or "").replace("_", "-"))

    def __repr__(self):
        return "LocaleController(%r)" % (self.language,)


def _default_language():
    import locale as _locale
    import os

    value = os.environ.get("LANG") or os.environ.get("LC_ALL") or ""
    if not value:
        try:
            value = _locale.getlocale()[0] or ""
        except (ValueError, TypeError):  # pragma: no cover - platform dependent
            value = ""
    return value or "en"


class SendMessageActivity(_Unsupported):
    """``org.telegram.messenger.SendMessageActivity``."""

    _hint = "there is no Android Activity to launch in the desktop client"


class _UnsupportedMessenger(_Unsupported):
    _hint = "this org.telegram.messenger class needs the Android Telegram app"


# ---------------------------------------------------------------------------
# Delegate interfaces
# ---------------------------------------------------------------------------

def _make_unsupported(message):
    def _raise(*_args, **_kwargs):
        raise UnsupportedOperation(message)

    return _raise


class NotificationCenterDelegate:
    """Android's Xposed delegate interface.

    Plugins subclass it to receive notifications::

        class Watcher(NotificationCenterDelegate):
            def did_receive_messages(self, account, args):
                ...

    The callbacks xuogram can actually deliver are real; any other method
    resolves to a stub that raises a clear :class:`UnsupportedOperation` the
    moment Telegram calls it, instead of failing at import time.
    """

    __slots__ = ()

    def did_receive_messages(self, account, args):
        return None

    def did_send_messages(self, account, args):
        return None

    def did_receive_notification(self, notification, account):
        return None

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return _make_unsupported(
            "NotificationCenterDelegate.%s() is an Android callback that "
            "xuogram does not emulate" % name)


#: Telegram's own internal spelling of the same interface.
INotificationCenterDelegate = NotificationCenterDelegate


class INotificationCenterPosting:
    """``posting`` - the receiver side of the notification bus."""

    __slots__ = ()


class INotificationCenter:
    """``INotificationCenter`` - the subscriber side of the same bus."""

    __slots__ = ()

    def did_receive_notification(self, notification, account):
        return None


def __getattr__(name):
    """Unknown ``org.telegram.messenger`` names resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedMessenger,),
        {
            "__doc__": "Android stand-in: org.telegram.messenger.%s "
            "is not available in xuogram." % name
        },
    )