"""Desktop compatibility shim for ``android.os``.

``Handler``/``Looper`` are genuinely usable: ``post`` runs the runnable on a
background thread and ``postDelayed`` uses :class:`threading.Timer` (Qt is
never touched).  ``Build``/``Environment`` expose plausible constants, and
``Bundle``/``SystemClock`` are small real implementations.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import os
import threading
import time

from java import UnsupportedOperation, _Unsupported
from java.lang import Runnable

__all__ = [
    "Handler",
    "Looper",
    "Build",
    "Environment",
    "Bundle",
    "SystemClock",
    "Message",
    "Runnable",
    "UnsupportedOperation",
]


def _as_callable(runnable):
    """Accept a ``Runnable``, a plain callable, or a method-style proxy."""
    if callable(runnable):
        return runnable
    run = getattr(runnable, "run", None)
    if callable(run):
        return run
    return None


class Handler:
    """``android.os.Handler`` - posts callables to a background thread.

    ``Handler()`` creates an independent handler; ``Handler(looper)`` is
    accepted and ignored, because there is only one desktop "looper".

    ``post(r)`` returns immediately, ``postDelayed(r, ms)`` returns after
    ``ms`` milliseconds, ``removeCallbacks(r)`` cancels a pending delay.
    """

    _lock = threading.RLock()

    def __init__(self, looper=None):  # noqa: ARG002 - desktop has one looper
        self._pending = {}

    def post(self, runnable):
        """Run ``runnable`` as soon as possible on a worker thread."""
        call = _as_callable(runnable)
        if call is None:
            raise UnsupportedOperation(
                "Handler.post needs a Runnable or a callable in xuogram"
            )
        thread = threading.Thread(target=self._guard(call), daemon=True, name="xuogram-handler")
        thread.start()
        return True

    def postDelayed(self, runnable, delay_ms):  # noqa: N802
        """Run ``runnable`` after ``delay_ms`` milliseconds."""
        call = _as_callable(runnable)
        if call is None:
            raise UnsupportedOperation(
                "Handler.postDelayed needs a Runnable or a callable in xuogram"
            )
        delay_ms = max(0.0, float(delay_ms) / 1000.0)
        if delay_ms <= 0:
            return self.post(runnable)
        timer = threading.Timer(delay_ms, self._guard(call))
        timer.daemon = True
        with Handler._lock:
            self._pending[id(runnable)] = timer
        timer.start()
        return True

    def postAtTime(self, runnable, uptime_millis):  # noqa: N802
        """Schedule relative to now (desktop has no uptime clock)."""
        return self.postDelayed(runnable, max(0, int(uptime_millis)))

    def removeCallbacks(self, runnable):  # noqa: N802
        """Cancel a pending delayed runnable (a no-op once it has started)."""
        with Handler._lock:
            timer = self._pending.pop(id(runnable), None)
        if timer is not None:
            timer.cancel()
        return None

    def removeCallbacksAndMessages(self, token=None):  # noqa: N802, ARG002
        """Cancel every pending runnable on this handler."""
        with Handler._lock:
            timers = list(self._pending.values())
            self._pending.clear()
        for timer in timers:
            timer.cancel()
        return None

    def sendEmptyMessage(self, what):  # noqa: N802
        raise UnsupportedOperation(
            "Handler messages need an Android MessageQueue in xuogram (use post())"
        )

    def sendMessage(self, message):  # noqa: N802
        raise UnsupportedOperation(
            "Handler.sendMessage needs an Android MessageQueue in xuogram (use post())"
        )

    def sendMessageDelayed(self, message, delay_ms):  # noqa: N802
        raise UnsupportedOperation(
            "Handler.sendMessageDelayed needs an Android MessageQueue in xuogram "
            "(use postDelayed())"
        )

    def hasMessages(self, what):  # noqa: N802
        with Handler._lock:
            return bool(self._pending)

    @staticmethod
    def _guard(call):
        """Never let a plugin callback kill the handler thread silently."""

        def runner():
            try:
                call()
            except Exception:  # pragma: no cover - mirrors Android's isolation
                import traceback

                traceback.print_exc()

        return runner

    def toString(self):  # noqa: N802
        return "Handler(%r)" % (id(self),)


class Looper:
    """``android.os.Looper`` - a process-wide singleton around one Handler."""

    _main = None
    _lock = threading.RLock()

    def __init__(self, thread=None):  # noqa: ARG002 - desktop threads share a looper
        self._handler = Handler(self)

    @classmethod
    def getMainLooper(cls):  # noqa: N802
        """The singleton handler for the "main" looper (created on demand)."""
        with cls._lock:
            if cls._main is None:
                cls._main = cls()
            return cls._main._handler

    @classmethod
    def myLooper(cls):  # noqa: N802
        return cls.getMainLooper()

    @classmethod
    def prepare(cls):  # noqa: N802
        with cls._lock:
            if cls._main is None:
                cls._main = cls()
        return cls._main

    @classmethod
    def getMainThread(cls):  # noqa: N802
        return threading.main_thread()

    def loop(self):
        raise UnsupportedOperation(
            "Looper.loop() is an Android message pump in xuogram (use post())"
        )

    def quit(self):
        return None

    def quitSafely(self):  # noqa: N802
        return None


class _Version:
    """Nested ``Build.VERSION`` stand-in with real, plausible numbers."""

    SDK_INT = 34
    RELEASE = "14"
    CODENAME = "REL"
    BASE_OS = "REL"
    INCREMENTAL = "xuogram"


class Build:
    """``android.os.Build`` - desktop stand-in values, never the real device."""

    BOARD = "xuogram-desktop"
    BOOTLOADER = "xuogram"
    BRAND = "xuogram"
    DEVICE = "desktop"
    DISPLAY = "xuogram-desktop"
    FINGERPRINT = "xuogram/desktop/desktop:14/xuogram"
    HARDWARE = "desktop"
    HOST = "xuogram"
    ID = "XUOGRAM"
    MANUFACTURER = "xuogram"
    MODEL = "xuogram Desktop"
    PRODUCT = "xuogram"
    SERIAL = "unknown"
    TAGS = "desktop"
    TYPE = "user"
    USER = "user"
    VERSION = _Version()

    @classmethod
    def getRadioVersion(cls):
        return ""


class _VersionCodes:
    """``Build.VERSION_CODES`` - the subset plugins occasionally compare."""

    BASE = 1
    LOLLIPOP = 21
    M = 23
    N = 24
    O = 26
    P = 28
    Q = 29
    R = 30
    S = 31
    S_V2 = 32
    TIRAMISU = 33
    UPSIDE_DOWN_CAKE = 34


Build.VERSION_CODES = _VersionCodes()


class Environment:
    """``android.os.Environment`` - real temp/XDG paths instead of Android ones."""

    MEDIA_MOUNTED = "mounted"
    MEDIA_UNMOUNTED = "unmounted"

    @staticmethod
    def getExternalStorageDirectory():
        """Shared "external" directory - the user's home on the desktop."""
        from java.io import File

        return File(os.path.expanduser("~"))

    @staticmethod
    def getExternalStorageState():
        return Environment.MEDIA_MOUNTED

    @staticmethod
    def getExternalFilesDir(type=None):  # noqa: A002 - Java parameter name
        from java.io import File

        base = os.path.join(os.path.expanduser("~"), ".xuogram", "external")
        return File(os.path.join(base, type) if type else base)

    @staticmethod
    def getDataDirectory():
        from java.io import File

        return File(os.path.join(os.path.expanduser("~"), ".xuogram"))

    @staticmethod
    def isExternalStorageRemovable():
        return False

    @staticmethod
    def isExternalStorageEmulated():
        return True


class Bundle:
    """``android.os.Bundle`` - a real string-keyed bag of values."""

    def __init__(self, initial=None):
        self._values = dict(initial or {})

    def putString(self, key, value):  # noqa: N802
        self._values[str(key)] = value

    def putInt(self, key, value):  # noqa: N802
        self._values[str(key)] = int(value)

    def putLong(self, key, value):  # noqa: N802
        self._values[str(key)] = int(value)

    def putBoolean(self, key, value):  # noqa: N802
        self._values[str(key)] = bool(value)

    def putAll(self, other):  # noqa: N802
        self._values.update(getattr(other, "_values", other))

    def getString(self, key, default=None):  # noqa: N802
        value = self._values.get(str(key), default)
        return default if value is None else str(value)

    def getInt(self, key, default=0):  # noqa: N802
        try:
            return int(self._values.get(str(key), default))
        except (TypeError, ValueError):
            return default

    def getLong(self, key, default=0):  # noqa: N802
        return self.getInt(key, default)

    def getBoolean(self, key, default=False):  # noqa: N802
        return bool(self._values.get(str(key), default))

    def containsKey(self, key):  # noqa: N802
        return str(key) in self._values

    def keySet(self):  # noqa: N802
        return list(self._values)

    def size(self):
        return len(self._values)

    def isEmpty(self):  # noqa: N802
        return not self._values

    def toDict(self):
        return dict(self._values)

    def __contains__(self, key):
        return str(key) in self._values

    def __repr__(self):
        return "Bundle(%r)" % (self._values,)


class SystemClock:
    """``android.os.SystemClock`` - real monotonic/uptime timing."""

    @staticmethod
    def uptimeMillis():  # noqa: N802
        return time.monotonic_ns() // 1_000_000

    @staticmethod
    def elapsedRealtime():  # noqa: N802
        return time.monotonic_ns() // 1_000_000

    @staticmethod
    def elapsedRealtimeNanos():  # noqa: N802
        return time.monotonic_ns()

    @staticmethod
    def currentThreadTimeMillis():  # noqa: N802
        return time.thread_time_ns() // 1_000_000

    @staticmethod
    def sleep(millis):
        time.sleep(max(0.0, float(millis) / 1000.0))


class Message:
    """Android stand-in: ``Message`` objects only exist inside an Android
    ``MessageQueue``, which xuogram does not implement."""

    _hint = "use Handler.post/postDelayed with a callable instead"

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("Message is Android-only in xuogram (%s)" % self._hint)


class _UnsupportedOs(_Unsupported):
    _hint = "this Android OS service is not implemented in xuogram"


def __getattr__(name):
    """Unknown ``android.os`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedOs,),
        {"__doc__": "Android stand-in: android.os.%s is not available in xuogram." % name},
    )