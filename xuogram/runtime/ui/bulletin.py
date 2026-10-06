"""``ui.bulletin`` — short toast-like notifications.

Android calls these bulletins; on the desktop they are shown as the client's
own small popup next to the tray icon, or as a standard Qt message box when the
plugin is running headless (tests, no window).
"""

from __future__ import annotations

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover
    _native = None

__all__ = ["Bulletin", "BulletinHelper", "show_info", "show_success",
           "show_error", "show_waiting"]

#: What a bulletin is doing right now — useful while debugging a plugin.
_STATE = {"text": "", "kind": ""}


def _show(text: str, kind: str = "info", timeout_ms: int = 3000) -> bool:
    """Send one bulletin to the host."""
    text = "" if text is None else str(text)
    _STATE["text"] = text
    _STATE["kind"] = kind
    if _native is not None and hasattr(_native, "show_bulletin"):
        return bool(_native.show_bulletin(text, kind, int(timeout_ms)))
    # No client attached: still give the plugin something observable.
    print("[bulletin:%s] %s" % (kind, text))
    return True


class Bulletin:
    """State holder mirroring Android's Bulletin class."""

    def __init__(self, text="", kind="info") -> None:
        self.text = text
        self.kind = kind

    @property
    def shown_text(self) -> str:
        return _STATE["text"]

    @property
    def current_kind(self) -> str:
        return _STATE["kind"]

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return "<Bulletin %r>" % (self.text,)


class BulletinHelper:
    """Static facade — this is what plugins call.

    Every method accepts ``fragment`` for Android source compatibility; the
    desktop has no fragments, so the argument is accepted and ignored.
    """

    @staticmethod
    def show_info(text, fragment=None, timeout_ms: int = 3000) -> bool:
        return _show(text, "info", timeout_ms)

    @staticmethod
    def show_success(text, fragment=None, timeout_ms: int = 3000) -> bool:
        return _show(text, "success", timeout_ms)

    @staticmethod
    def show_error(text, fragment=None, timeout_ms: int = 5000) -> bool:
        return _show(text, "error", timeout_ms)

    @staticmethod
    def show_waiting(text, fragment=None, timeout_ms: int = 10000) -> bool:
        return _show(text, "waiting", timeout_ms)


def show_info(text, fragment=None) -> bool:
    return BulletinHelper.show_info(text, fragment)


def show_success(text, fragment=None) -> bool:
    return BulletinHelper.show_success(text, fragment)


def show_error(text, fragment=None) -> bool:
    return BulletinHelper.show_error(text, fragment)


def show_waiting(text, fragment=None) -> bool:
    return BulletinHelper.show_waiting(text, fragment)
