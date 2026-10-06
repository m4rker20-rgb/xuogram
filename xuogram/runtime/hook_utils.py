"""``hook_utils`` — class lookup and reflective field access for xuogram.

On Android these helpers reach into the Telegram app's DEX classes through
Xposed.  In xuogram there is no DEX, so :func:`find_class` consults the host
registry that the C++ side fills with the real Telegram classes it hooks, and
returns ``None`` for anything it does not expose.  Returning ``None`` is
deliberate: the reference plugins all check for it and log instead of crashing.
"""

from __future__ import annotations

import threading

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover
    _native = None

__all__ = [
    "find_class",
    "find_classes",
    "class_exists",
    "get_private_field",
    "set_private_field",
    "get_static_private_field",
    "set_static_private_field",
    "call_method",
    "HookUnavailable",
]

_lock = threading.RLock()
_cache = {}

#: class name -> None (a miss is cached too, so a missing class is cheap)
_registry = {}


class HookUnavailable(RuntimeError):
    """The requested Telegram class or method is not exposed by xuogram."""


def _host_lookup(name: str):
    if _native is None:
        return None
    finder = getattr(_native, "find_class", None)
    if finder is None:
        return None
    try:
        return finder(name)
    except Exception:
        return None


def find_class(name: str):
    """Resolve a fully qualified Telegram class name, or return ``None``.

    >>> find_class("org.telegram.ui.ChatActivity")  # doctest: +SKIP
    """
    if not name:
        return None
    with _lock:
        if name in _cache:
            return _cache[name]
    resolved = _host_lookup(name)
    with _lock:
        _cache[name] = resolved
        _registry[name] = resolved
    return resolved


def find_classes(prefix: str = "org.telegram."):
    """Every registered class whose name starts with ``prefix``."""
    with _lock:
        names = list(_registry.keys())
    result = []
    for name in names:
        if name.startswith(prefix):
            resolved = find_class(name)
            if resolved is not None:
                result.append(resolved)
    return result


def class_exists(name: str) -> bool:
    return find_class(name) is not None


# --------------------------------------------------------------------------- #
# Reflection
# --------------------------------------------------------------------------- #

def get_private_field(obj, field_name: str, default=None):
    """Read ``obj.<field_name>``.

    Real Java field access is not available; this is an attribute lookup with a
    dict fallback, which covers every case the reference plugins use.
    """
    if obj is None:
        return default
    try:
        if isinstance(obj, dict):
            return obj.get(field_name, default)
        value = getattr(obj, field_name, None)
        if value is not None:
            return value
    except Exception:
        pass
    if isinstance(obj, dict):
        return obj.get(field_name, default)
    return default


def set_private_field(obj, field_name: str, value) -> bool:
    """Assign ``obj.<field_name>``.  Returns ``False`` when it is read-only."""
    if obj is None:
        return False
    try:
        if isinstance(obj, dict):
            obj[field_name] = value
            return True
        setattr(obj, field_name, value)
        return True
    except (AttributeError, TypeError):
        pass
    if isinstance(obj, dict):
        obj[field_name] = value
        return True
    return False


def get_static_private_field(clazz, field_name: str, default=None):
    """Static counterpart of :func:`get_private_field`."""
    if clazz is None:
        return default
    if isinstance(clazz, str):
        clazz = find_class(clazz)
    return get_private_field(clazz, field_name, default)


def set_static_private_field(clazz, field_name: str, value) -> bool:
    if isinstance(clazz, str):
        clazz = find_class(clazz)
    return set_private_field(clazz, field_name, value)


def call_method(obj, method_name: str, *args, **kwargs):
    """Call ``obj.method_name(*args)`` if it exists, else raise."""
    if obj is None:
        raise HookUnavailable("call_method on None")
    method = getattr(obj, method_name, None)
    if method is None:
        raise HookUnavailable("%r has no method %r" % (obj, method_name))
    if not callable(method):
        raise HookUnavailable("%r.%s is not callable" % (obj, method_name))
    return method(*args, **kwargs)
