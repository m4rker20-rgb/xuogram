"""``android_utils`` — the small utility surface plugins import constantly.

Everything here is genuinely functional on the desktop: logging goes to the
client log, ``run_on_ui_thread`` marshals onto the Qt GUI thread, and the
listeners are real.  The Android-only pieces (``OnClickListener``, the
``dynamic_proxy`` bridge) raise :class:`UnsupportedOperation` with a message
that says what to do instead.
"""

from __future__ import annotations

import functools
import threading
import traceback

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover
    _native = None

from java import UnsupportedOperation

__all__ = [
    "log",
    "run_on_ui_thread",
    "run_on_ui_thread_delayed",
    "OnClickListener",
    "OnLongClickListener",
    "add_listener",
    "remove_listener",
    "dispatch_event",
    "UnsupportedOperation",
]


def log(message) -> None:
    """Write one line to the xuogram log."""
    try:
        text = message if isinstance(message, str) else str(message)
    except Exception:
        text = "<unprintable log argument>"
    if _native is not None:
        _native.log(text)
    else:  # pragma: no cover
        print("[plugin] " + text)


def run_on_ui_thread(callable_, delay: int = 0):
    """Run ``callable_()`` on the Qt GUI thread.

    ``delay`` is in milliseconds, matching the reference plugins
    (``run_on_ui_thread(fn, 500)``).  Returns the handle accepted by
    :func:`remove_listener`, or ``None`` if the host is unavailable.
    """
    if not callable(callable_):
        raise TypeError("run_on_ui_thread expects a callable")
    if _native is not None and hasattr(_native, "run_on_ui_thread"):
        return _native.run_on_ui_thread(callable_, int(delay or 0))
    if delay:
        timer = threading.Timer(delay / 1000.0, _swallow, (callable_,))
        timer.daemon = True
        timer.start()
        return timer
    threading.Thread(target=_swallow, args=(callable_,), daemon=True).start()
    return None


def run_on_ui_thread_delayed(callable_, delay: int):
    """Explicitly named alias of ``run_on_ui_thread(fn, delay)``."""
    return run_on_ui_thread(callable_, delay)


def _swallow(func) -> None:
    try:
        func()
    except Exception:
        log("UI callback failed: " + traceback.format_exc())


# --------------------------------------------------------------------------- #
# Listeners
# --------------------------------------------------------------------------- #

class _NativeListener:
    """Callable wrapper handed to the host, tagged with the owning plugin."""

    __slots__ = ("func", "plugin_id")

    def __init__(self, func, plugin_id: int) -> None:
        self.func = func
        self.plugin_id = plugin_id

    def __call__(self, *args, **kwargs):
        try:
            return self.func(*args, **kwargs)
        except Exception:
            log("listener failed: " + traceback.format_exc())
            return None


def add_listener(event: str, func, plugin_id: int = 0):
    """Register ``func`` for a named host event."""
    if _native is not None and hasattr(_native, "add_listener"):
        return _native.add_listener(str(event), _NativeListener(func, plugin_id),
                                    plugin_id)
    return None


def remove_listener(handle) -> None:
    if handle is None:
        return
    if _native is not None and hasattr(_native, "remove_listener"):
        _native.remove_listener(handle)


def dispatch_event(event: str, *args, **kwargs) -> None:
    """Fire a host event towards every registered listener."""
    if _native is not None and hasattr(_native, "dispatch_event"):
        _native.dispatch_event(str(event), args, kwargs)


# --------------------------------------------------------------------------- #
# Android listener interfaces — deliberately not implemented
# --------------------------------------------------------------------------- #

class OnClickListener:
    """Android click listener.

    xuogram renders native Qt widgets, so a Java callback object has nothing to
    attach to.  Pass a plain Python callable instead — every place that accepts
    a callback in the xuogram API accepts one.
    """

    def __init__(self, *_args, **_kwargs) -> None:
        raise UnsupportedOperation(
            "OnClickListener is Android-only in xuogram; pass a plain Python "
            "callable as the callback instead"
        )


class OnLongClickListener(OnClickListener):
    """Same as :class:`OnClickListener` — pass a plain callable."""
