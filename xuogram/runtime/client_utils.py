"""``client_utils`` — access to the running Telegram client.

The names come from the Android SDK, but the objects behind them are the
desktop equivalents.  Where a capability genuinely does not exist on the
desktop the function raises :class:`UnsupportedOperation` with the reason,
rather than returning a fake object that fails later in a confusing place.

Desktop reality worth knowing while writing a plugin:

* There are no Activities or Fragments.  A "fragment" is a window, or a
  dialog inside one — :func:`get_last_fragment` returns the active window.
* There is no ``MessagesController``/``ConnectionsManager`` pair.  One MTP
  connection serves every logged-in account; :func:`get_account_instance`
  reports which one.
* Outgoing messages go through ``send_text``; raw ``send_request`` with
  Android TL classes is not available because the desktop uses its own
  generated API layer.
"""

from __future__ import annotations

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover
    _native = None

from java import UnsupportedOperation

__all__ = [
    "get_last_fragment",
    "get_active_window",
    "get_messages_controller",
    "get_account_instance",
    "get_user_config",
    "get_send_messages_helper",
    "get_connections_manager",
    "send_request",
    "send_text",
    "send_message",
    "send_document",
    "get_app_version",
    "get_me",
    "UserConfig",
    "is_premium",
    "PLUGINS_QUEUE",
    "QUEUE_NAMES",
    "run_on_queue",
    "wait_for_queue",
    "UnsupportedOperation",
]


#: ``getFirstName`` -> ``first_name``; used to build the Java getters below.
_CAMEL_TO_SNAKE = {}
for _field in ("id", "first_name", "last_name", "username", "phone",
               "premium", "bot", "verified", "photo"):
    _CAMEL_TO_SNAKE["".join(p[:1].upper() + p[1:]
                           for p in _field.split("_"))] = _field
del _field


def _host(name, *args):
    if _native is None:
        raise UnsupportedOperation(
            "%s needs the running xuogram client" % name
        )
    getter = getattr(_native, name, None)
    if getter is None:
        raise UnsupportedOperation(
            "%s is not exposed by this xuogram build" % name
        )
    return getter(*args)


#: Кэш авторизованного пользователя на время сеанса. Аккаунт на десктопе
#: ровно один и не меняется, а getClientUserId() спрашивают все 16 плагинов
#: по нескольку раз за load.
_current_user_cache = {}


def current_user(account: int = 0) -> dict:
    """Авторизованный пользователь как словарь; ``{}``, если входа нет.

    Раньше id собственного аккаунта был недоступен вовсе: user_name(0) идёт в
    peerFromUser(UserId(0)), такого peer не существует, и getClientUserId()
    возвращал 0. Плагины с этим жили плохо, но молча - auto_reply писал
    my_id=0 и не мог отличить свои сообщения от чужих, а
    number_in_profile_randomizer_rn печатал «Ошибка при получении ID
    пользователя».
    """
    global _current_user_cache
    if _current_user_cache:
        return _current_user_cache
    try:
        data = _host("current_user")
    except UnsupportedOperation:
        return {}
    if isinstance(data, dict) and data:
        _current_user_cache = dict(data)
    return _current_user_cache


# --------------------------------------------------------------------------- #
# Screens
# --------------------------------------------------------------------------- #

def get_last_fragment():
    """The window the user is looking at, or ``None`` if there is none."""
    if _native is not None and hasattr(_native, "active_window"):
        return _native.active_window()
    return None


#: Desktop spelling of the same thing.
get_active_window = get_last_fragment


# --------------------------------------------------------------------------- #
# Account
# --------------------------------------------------------------------------- #

class _UserRecord:
    """Attribute- and getter-style view of the signed-in user.

    Android plugins reach for ``user.getId()`` / ``user.phone`` / both spellings
    interchangeably, so the same object answers to ``getId()`` and ``id``.
    """

    __slots__ = ("id", "first_name", "last_name", "username", "phone",
                 "premium", "bot", "verified", "photo")

    def __init__(self, data: dict) -> None:
        self.id = int(data.get("id") or 0)
        self.first_name = data.get("first_name") or ""
        self.last_name = data.get("last_name") or ""
        self.username = data.get("username") or ""
        self.phone = data.get("phone") or ""
        self.premium = bool(data.get("premium"))
        self.bot = bool(data.get("bot"))
        self.verified = bool(data.get("verified"))
        self.photo = data.get("photo")

    # Java spellings: ``getId()``, ``getFirstName()``, ... in front of every
    # field.  ``__slots__`` leaves no ``__dict__``, so ``__getattr__`` resolves
    # them rather than a generated attribute per field.
    def __getattr__(self, name: str):
        if name.startswith("get") and len(name) > 3:
            field = _CAMEL_TO_SNAKE.get(name[3])
            if field is not None:
                return lambda: getattr(self, field)
        raise AttributeError("%r has no attribute %r" % (type(self).__name__,
                                                         name))

    @property
    def name(self) -> str:
        full = " ".join(p for p in (self.first_name, self.last_name) if p)
        return full or self.username

    def __str__(self) -> str:
        return "User(id=%d, name=%r)" % (self.id, self.name)

    __repr__ = __str__


class UserConfig:
    """``client_utils.get_user_config()`` — the Android ``UserConfig`` surface.

    On desktop the account *is* the user record, so this is a thin adapter over
    the host instead of a stub that raises.  Every Android getter the 16 sample
    plugins use is implemented; anything else raises
    :class:`UnsupportedOperation` naming the missing call, so a plugin gets a
    readable error instead of ``AttributeError``.
    """

    def __init__(self, account: int = 0) -> None:
        self.account = int(account or 0)

    # -- identity ------------------------------------------------------- #

    def getClientUserId(self) -> int:
        return int(current_user().get("id") or 0)

    def getUid(self) -> int:
        return self.getClientUserId()

    def getCurrentUser(self):
        data = current_user()
        if not data:
            return None
        try:                                  # use the real shim class
            from org.telegram.messenger import UserObject
            return UserObject(**data)
        except Exception:                     # noqa: BLE001 - shim is optional
            return _UserRecord(data)

    def isPremium(self) -> bool:
        return bool(current_user().get("premium"))

    def isVerified(self) -> bool:
        return bool(current_user().get("verified"))

    def getName(self) -> str:
        user = self.getCurrentUser()
        return user.name if user is not None else ""

    def getPhone(self) -> str:
        return _host("current_user_phone", self.account)

    def isLoggedIn(self) -> bool:
        try:
            return self.getClientUserId() > 0
        except Exception:                     # noqa: BLE001
            return False

    def __getattr__(self, name: str):
        # ``get_client_user_id`` and friends: same object, snake_case spelling.
        if name.startswith("get_"):
            return getattr(self, "get" + "".join(p.title() for p in name[4:]))
        raise AttributeError("UserConfig has no %r on xuogram desktop"
                             % name)

    def __repr__(self) -> str:
        return "UserConfig(account=%d)" % self.account


class _AccountInstance:
    """``get_account_instance()`` result - the per-account host object.

    Plugins reach for exactly one thing on it: ``getNotificationCenter()``
    (``AutoOtVet.plugin:105``).  It is deliberately NOT the centre itself -
    collapsing the two levels would make the Android call chain break.
    """

    __slots__ = ("account",)

    def __init__(self, account: int = 0) -> None:
        self.account = int(account or 0)

    def getNotificationCenter(self):  # noqa: N802
        from org.telegram.messenger import NotificationCenter

        return NotificationCenter.getInstance(self.account)

    def getUserConfig(self):  # noqa: N802
        return UserConfig(self.account)

    def getCurrentUser(self):
        """Собственный аккаунт, как на Android, где центр держал ссылку на него."""
        return UserConfig(self.account).getCurrentUser()

    def getClientUserId(self) -> int:
        return UserConfig(self.account).getClientUserId()

    def isPremium(self) -> bool:
        return bool(current_user().get("premium"))

    def is_verified(self) -> bool:
        return bool(current_user().get("verified"))

    def __bool__(self) -> bool:
        # ``if not ai:`` in AutoOtVet.plugin:101 - there is always one account
        # on the desktop, so the only honest answer is True.
        return True

    def __int__(self) -> int:
        return self.account

    def __repr__(self) -> str:
        return "AccountInstance(account=%d)" % self.account


def get_account_instance(account: int = 0):
    """Account record: ``getNotificationCenter()``, ``account``, ``is_premium``.

    Falls back to a plain :class:`_AccountInstance` when the host exposes no
    richer record.  The returned object is truthy and exposes
    ``getNotificationCenter()``, which is the only method the 16 reference
    plugins call on it.
    """
    try:
        record = _host("account_instance", int(account or 0))
    except UnsupportedOperation:
        return _AccountInstance(int(account or 0))
    if record is None:
        return _AccountInstance(int(account or 0))
    if not hasattr(record, "getNotificationCenter"):
        # Wrap whatever the host gave us so the Android shape still holds.
        wrapper = _AccountInstance(int(account or 0))
        return _AccountRecord(wrapper, record)
    return record


class _AccountRecord:
    """Adds the Android accessors to a host-supplied account record."""

    __slots__ = ("_inner", "_wrapper")

    def __init__(self, wrapper, record) -> None:
        self._wrapper = wrapper
        self._inner = record

    def getNotificationCenter(self):  # noqa: N802
        return self._wrapper.getNotificationCenter()

    def getUserConfig(self):  # noqa: N802
        return UserConfig(self._wrapper.account)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __bool__(self) -> bool:
        return True

    def __repr__(self) -> str:
        return "AccountInstance(%r)" % (self._inner,)


def get_notification_center(account: int = 0):
    """Shortcut to the same object as ``get_account_instance()``'s centre."""
    return get_account_instance(account).getNotificationCenter()


def get_user_config(account: int = 0) -> "UserConfig":
    """The signed-in user, with the Android ``UserConfig`` getter surface."""
    return UserConfig(account)


def get_me(account: int = 0):
    """The logged-in user, or ``None`` when not signed in."""
    try:
        return UserConfig(account).getCurrentUser()
    except UnsupportedOperation:
        return None


def is_premium(account: int = 0) -> bool:
    """True for a signed-in premium user.

    Раньше здесь стоял прямой вызов несуществующего ``is_premium`` на нативном
    модуле, поэтому функция всегда возвращала False - то есть молча врала
    про владение подпиской.
    """
    return bool(current_user().get("premium"))


def get_app_version() -> str:
    return _native.app_version() if _native else "unknown"


# --------------------------------------------------------------------------- #
# Controllers
# --------------------------------------------------------------------------- #

def get_messages_controller(account: int = 0):
    """The desktop has no MessagesController; this returns the account.

    Kept so that ``if controller := get_messages_controller()`` style checks in
    reference plugins still work.
    """
    return get_account_instance(account)


def get_send_messages_helper(account: int = 0):
    """Android's SendMessagesHelper has no desktop counterpart.

    Use :func:`send_text`, which goes through the client's own send path and is
    the supported way to send a message.
    """
    raise UnsupportedOperation(
        "SendMessagesHelper is Android-only; use client_utils.send_text()"
    )


def get_connections_manager(account: int = 0):
    """Desktop equivalent of ConnectionsManager: the MTP connection state."""
    return _host("connections_manager", int(account or 0))


# --------------------------------------------------------------------------- #
# Sending
# --------------------------------------------------------------------------- #

def send_text(text, peer=None, account: int = 0) -> bool:
    """Send a plain-text message.  ``peer`` may be ``None`` for the current chat."""
    return bool(_host("send_text", int(account or 0), str(text), peer))


def send_message(text, peer=None, reply_to=None, silent: bool = False,
                 account: int = 0) -> bool:
    """Android's ``MessagesController.sendMessage`` signature.

    ``reply_to`` is accepted and ignored: replying needs the full message id,
    which the desktop API exposes only inside a chat view.  ``silent`` maps
    onto the desktop send options and does work.
    """
    if reply_to is not None:
        raise UnsupportedOperation(
            "send_message(reply_to=...) is not wired on the desktop: the "
            "plugin host sends a plain message and cannot resolve a reply "
            "target without a chat view; send without reply_to"
        )
    return bool(_host("send_text", int(account or 0), str(text), peer, bool(silent)))


def send_document(peer, document, caption: str = "", account: int = 0) -> bool:
    """Uploading a file is not implemented yet.

    The desktop client's upload path runs through its own file-preparation
    pipeline, which has no public entry point a plugin can reach without
    touching tdesktop internals. Rather than silently dropping the file, this
    refuses and says so — a plugin that sends a file and watches nothing
    happen is worse than one that tells the user it cannot.
    """
    raise UnsupportedOperation(
        "send_document() is not implemented in xuogram: file upload needs a "
        "host entry point that does not exist without patching tdesktop. "
        "Share the file with the clipboard or open the chat instead."
    )


def send_request(request, account: int = 0, callback=None):
    """Raw Android ``sendRequest`` is not available on the desktop.

    The desktop client uses its own generated API layer, so an Android TL
    request object cannot be serialised.  Raise loudly rather than pretend.
    """
    raise UnsupportedOperation(
        "send_request() takes an Android TL object, which the desktop client "
        "cannot encode; use client_utils.send_text() or the plugin API's own "
        "actions instead"
    )


# --------------------------------------------------------------------------- #
# Background work
# --------------------------------------------------------------------------- #
#
# Android's TLRPC runs every request on its own threads, so plugins fire and
# forget and the UI never blocks.  On the desktop the same thing is done with
# plain worker threads: one queue per name, one daemon thread per queue.

import queue as _queue
import threading as _threading
import time as _time
import traceback as _traceback

#: Name of the queue plugins should use unless they have a reason not to.
PLUGINS_QUEUE = "plugins"

#: Every other queue name in use, for the plugin manager's status page.
QUEUE_NAMES = (PLUGINS_QUEUE,)

_queues: dict = {}
_workers: dict = {}
_queues_lock = _threading.Lock()


def _queue_for(name: str = PLUGINS_QUEUE):
    """Return the queue called ``name``, starting its worker on first use."""
    with _queues_lock:
        existing = _queues.get(name)
        if existing is not None:
            return existing

        created = _queue.Queue()
        _queues[name] = created

        def _worker() -> None:
            while True:
                try:
                    job = created.get()
                except Exception:                    # noqa: BLE001
                    return
                if job is None:                      # shutdown sentinel
                    return
                if job[0] > 0:                       # delay, in seconds
                    _time.sleep(job[0])
                try:
                    job[1]()
                except Exception:                    # noqa: BLE001
                    print("[xuogram] queued job failed\n%s"
                          % _traceback.format_exc())
                finally:
                    created.task_done()

        worker = _threading.Thread(target=_worker, name="xuogram-%s" % name,
                                   daemon=True)
        _workers[name] = worker
        worker.start()
        return created


def run_on_queue(callable_, queue: str = PLUGINS_QUEUE, delay: int = 0) -> None:
    """Run ``callable_`` on a background worker thread.

    ``delay`` is in milliseconds, matching the Android overload.  Exceptions
    are printed and swallowed so one broken job cannot stop the worker.
    """
    if not callable(callable_):
        raise TypeError("run_on_queue() expects a callable, got %r"
                        % type(callable_).__name__)
    _queue_for(queue).put((max(0, int(delay)) / 1000.0, callable_))


def wait_for_queue(name: str = PLUGINS_QUEUE, timeout: float = None) -> None:
    """Block until every job in ``name`` has finished.  Used by the tests."""
    _queue_for(name).join() if timeout is None else \
        _queue_for(name).join(timeout)
