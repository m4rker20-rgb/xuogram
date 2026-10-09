"""Desktop compatibility shim for the Android ``java.*`` namespace.

This package exists so that plugins written for the Android Telegram app
(AyuGram / ExteraGram plugin SDK 12.5.1) can at least be *imported* by xuogram,
a C++/Qt Telegram Desktop build that embeds Python.  Nothing here needs a JVM.

Two kinds of members live in this package:

* Things that genuinely work on the desktop: the ``jclass`` registry lookup,
  ``cast``, ``dynamic_proxy`` and the ``jarray``/``jint`` helpers.
* Things that cannot work.  They are represented by classes that raise
  :class:`UnsupportedOperation` with an actionable message instead of failing
  later with a confusing ``AttributeError`` deep inside Telegram Desktop.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the full compatibility
policy of the xuogram Python runtime.
"""

from __future__ import annotations

import importlib
import sys
import threading

__all__ = [
    "UnsupportedOperation",
    "JavaException",
    "jclass",
    "get_class",
    "register_class",
    "unregister_class",
    "cast",
    "dynamic_proxy",
    "jarray",
    "jstring",
    "jint",
    "jlong",
    "jshort",
    "jbyte",
    "jchar",
    "jfloat",
    "jdouble",
    "jboolean",
    "jvoid",
    "registry",
]

#: Documentation pointer (maintained by the runtime README writer).
README_PATH = r"E:\xuogram\xuogram\runtime\README.md"


class UnsupportedOperation(RuntimeError):
    """Raised when a plugin touches an Android API that xuogram does not implement."""


class JavaException(Exception):
    """Stand-in for ``java.lang.Throwable`` thrown from Java code.

    Plugin code frequently writes ``except JavaException as e`` around Android
    calls, so this gives that pattern something real to catch.
    """

    def __init__(self, message="", cause=None):
        super().__init__(message)
        self.message = message
        self.cause = cause

    def getMessage(self):  # noqa: N802 - Java naming on purpose
        return self.message

    def getCause(self):  # noqa: N802
        return self.cause

    def toString(self):  # noqa: N802
        return "%s: %s" % (type(self).__name__, self.message)


class _JavaClassMeta(type):
    """Metaclass giving a shim *class* the ``Object`` methods Java has.

    Java lets you write ``SomeView.getClass()`` on a class literal, and plugin
    code does exactly that before hooking a method reflectively
    (``PluginCell.getClass().getDeclaredMethod("set", ...)``).  In Python the
    class object itself already *is* its class, so the honest answer to
    ``SomeShimClass.getClass()`` is the class - which is what this returns.
    """

    def getClass(self):  # noqa: N802 - Java naming on purpose
        """``SomeShimClass.getClass()`` -> the class itself."""
        return self

    def getClassName(self):  # noqa: N802 - Java naming on purpose
        """``getClass().getName()`` without the detour."""
        return self.__name__

    def getName(self):  # noqa: N802 - Java naming on purpose
        return self.__name__

    def asInterface(self, *args):  # noqa: N802, ARG001 - Java naming
        """Chaquopy's interface coercion; a Python class already is one."""
        return self

    def getMethod(self, name, *types):  # noqa: N802 - Java naming on purpose
        """Look ``name`` up on this class; see ``java.lang.Class``."""
        from java.lang import Class

        return Class(self).getMethod(name, *types)

    def getDeclaredMethod(self, name, *types):  # noqa: N802 - Java naming
        """Look ``name`` up on this class only; see ``java.lang.Class``."""
        from java.lang import Class

        return Class(self).getDeclaredMethod(name, *types)

    def getMethods(self):  # noqa: N802
        """Public callables on this class and its bases; see ``Class``."""
        from java.lang import Class

        return Class(self).getMethods()

    def getDeclaredMethods(self):  # noqa: N802
        """Public callables declared on this class only; see ``Class``.

        Plugins scan hook targets with exactly this call, often on the class
        literal rather than on an instance - ``PluginSettingsActivity
        .getDeclaredMethods()`` - so it has to answer on the metaclass too,
        not only on a ``Class`` handle.
        """
        from java.lang import Class

        return Class(self).getDeclaredMethods()

    def getDeclaredFields(self):  # noqa: N802
        """Non-callable attributes declared on this class; see ``Class``."""
        from java.lang import Class

        return Class(self).getDeclaredFields()


class _JavaObject(metaclass=_JavaClassMeta):
    """Mixin for any shim object a plugin holds as a *Java reference*.

    Java code routinely asks an object for its own class -
    ``SomeClass.getClass()``, ``view.getClass().getDeclaredMethod(...)`` - to
    look a method up reflectively before hooking it.  On desktop the object
    genuinely is its own class, so answering honestly is both correct and the
    only thing that lets ``getDeclaredMethod``-style plugin code run.

    Every shim class derives from this, so ``getClass()`` never turns into the
    ``AttributeError`` that used to abort a plugin at import time.
    """

    __slots__ = ()

    #: The ``Object`` methods a shim class also answers, via the metaclass.
    #: Kept out of this body on purpose: defining ``getClass`` here would shadow
    #: the metaclass version when a plugin calls it on the *class* literal
    #: (``PluginCell.getClass()``), and then it would want an instance.
    _CLASS_LEVEL = ("getClass", "getClassName", "asInterface")

    def __getattr__(self, name):
        """Answer the class-level Java methods on an *instance* too.

        Only the names in ``_CLASS_LEVEL`` are forwarded, so this never masks a
        genuine ``AttributeError`` for anything else.
        """
        if name in _JavaObject._CLASS_LEVEL:
            return getattr(type(self), name)
        raise AttributeError(
            "%r object has no attribute %r" % (type(self).__name__, name)
        )

    def equals(self, other):  # noqa: N802 - Java naming
        return self is other

    def hashCode(self):  # noqa: N802 - Java naming
        return id(self)

    def toString(self):  # noqa: N802 - Java naming
        return "%s@%x" % (type(self).__name__, id(self))


class _Unsupported(_JavaObject):
    """Android stand-in: the Android behaviour is not available in xuogram.

    Subclasses override ``_hint`` with something specific to the class so the
    plugin author gets a message that says *what* is missing on desktop.
    """

    _hint = "rewrite this part for the desktop client"

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation(
            "%s is Android-only in xuogram (%s)" % (type(self).__name__, self._hint)
        )


# --------------------------------------------------------------------------
# Class registry
# --------------------------------------------------------------------------

#: name -> object, filled in by the stub modules below and by the host.
registry = {}

#: Short-name aliases, e.g. ``jclass("Runnable")``.
_aliases = {}

_lock = threading.RLock()


def register_class(name, obj, alias=None):
    """Publish ``obj`` so :func:`jclass` can resolve ``name``."""
    with _lock:
        registry[name] = obj
        if alias:
            _aliases[alias] = obj
    return obj


def unregister_class(name):
    """Remove a previously published name from the registry (host teardown)."""
    with _lock:
        registry.pop(name, None)
        for key in [k for k, v in _aliases.items() if v is name]:
            _aliases.pop(key, None)


def get_class(name):
    """Resolve an Android class name to a Python object, or ``None``.

    Lookup order: explicit registry, the native host registry
    (``xuogram_native.find_class``), then the stub modules of this runtime.
    Never raises.
    """
    if not name:
        return None
    name = str(name)

    with _lock:
        if name in registry:
            return registry[name]
        if name in _aliases:
            return _aliases[name]

    # 1) our own stub modules win: "android.os.Build" -> android.os.Build.
    # They must come before the native registry, because a plugin that does
    # ``from org.telegram.messenger import NotificationCenter`` and another
    # that does ``jclass("org.telegram.messenger.NotificationCenter")`` have
    # to end up with the very same object - otherwise each gets its own bus
    # and observers registered one way are invisible to the other.
    module_path, _, attr = name.rpartition(".")
    if module_path:
        try:
            module = importlib.import_module(module_path)
        except Exception:
            pass
        else:
            found = getattr(module, attr, None)
            if found is not None:
                return found

    # 2) otherwise ask the native host; it bridges the classes that only exist
    # in C++ (ChatActivity and friends, used by hook_utils.find_class).
    native = _native_find_class(name)
    if native is not None:
        return native
    return None


def _native_find_class(name):
    """Ask the optional native bridge (``xuogram_native``) for a class."""
    module = sys.modules.get("xuogram_native")
    if module is None:
        try:
            module = importlib.import_module("xuogram_native")
        except Exception:
            return None
    finder = getattr(module, "find_class", None)
    if finder is None:
        return None
    try:
        return finder(name)
    except Exception:
        return None


def jclass(name):
    """Look ``name`` up in the host class registry; return the object or ``None``.

    This is the one entry point that may legitimately hand back ``None``: a
    plugin usually writes ``jclass("x")(...)`` behind a presence check, so
    returning ``None`` degrades that into an ordinary Python ``TypeError`` on
    the desktop rather than an ImportError while the plugin is still loading.
    """
    return get_class(name)


# --------------------------------------------------------------------------
# Casting / proxies / arrays
# --------------------------------------------------------------------------


def cast(obj, cls=None):
    """``java``/Xposed ``cast`` - a desktop build is already untyped.

    Returns ``obj`` unchanged.  ``cls`` is accepted and ignored: Java would
    raise ``ClassCastException`` here, which would be pure noise on desktop.
    """
    return obj


class _JavaProxyBase:
    """Base class produced by :func:`dynamic_proxy`.

    Unknown attribute *reads* return ``None`` instead of raising, and attribute
    writes are stored locally, so plugin code such as ``self.plugin = plugin``
    keeps working exactly as it does against the Android proxy.
    """

    __jinterface__ = None

    def __init__(self, *args, **kwargs):
        self.__dict__["_proxy_args"] = args
        self.__dict__["_proxy_kwargs"] = kwargs

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return None

    def asInterface(self, *args):  # noqa: N802 - Java naming
        return self

    def equals(self, other):  # noqa: N802
        return self is other

    def hashCode(self):  # noqa: N802
        return id(self)

    def toString(self):  # noqa: N802
        return "<xuogram proxy for %r>" % (self.__jinterface__,)


def dynamic_proxy(interface=None, _implementor=None):
    """Create an Android dynamic-proxy base class bound to ``interface``.

    Plugins subclass the result::

        class Listener(dynamic_proxy(NotificationCenter.NotificationCenterDelegate)):
            def didReceivedNotification(self, id, account, args):
                ...

    When ``_implementor`` is given (Chaquopy's ``Proxy`` flavour) that class's
    methods are copied onto the generated proxy class instead.
    """
    if isinstance(interface, str):
        interface = get_class(interface) or interface
    if _implementor is None and isinstance(interface, type) and issubclass(
        interface, _JavaProxyBase
    ):
        # dynamic_proxy(existing_proxy_class): keep the interface, allow as a base.
        _implementor = interface
        interface = getattr(interface, "__jinterface__", interface)

    namespace = {
        "__jinterface__": interface,
        "__doc__": "Android dynamic proxy for %r (desktop shim)." % (interface,),
    }
    # When the interface is a real Python class, actually inherit it.  A Java
    # dynamic proxy *implements* its interface, so a plugin that keeps the
    # delegate in a typed collection - or checks isinstance before casting -
    # must see it.  NotificationCenterDelegate and the View listeners are
    # ordinary classes in this runtime, so this costs nothing and makes the
    # proxy pass those checks.
    base = interface if isinstance(interface, type) and _is_shim_base(interface) else _JavaProxyBase
    if _implementor is not None:
        for key, value in vars(_implementor).items():
            if key.startswith("__"):
                continue
            namespace.setdefault(key, value)
    return type("JavaProxy", (base,), namespace)


def _is_shim_base(candidate):
    """True when ``candidate`` is a plain shim class, safe to inherit from."""
    if not isinstance(candidate, type) or candidate is object:
        return False
    # Inheriting a built-in (jclass may hand back int/str/None) would fail.
    if issubclass(candidate, (int, float, str, bytes, tuple, list, dict)):
        return False
    return True


def jarray(array_class=None, *values):
    """Build a Java array-like ``list``.

    Chaquopy accepts ``jarray(Foo, a, b, c)``, ``jarray(Foo, [a, b, c])`` and
    ``jarray([a, b, c])``; all three collapse to a plain Python list here.
    """
    if isinstance(array_class, (list, tuple)):
        return list(array_class)
    if len(values) == 1 and isinstance(values[0], (list, tuple)):
        return list(values[0])
    return list(values)


def jstring(value):
    """``java.lang.String`` - a Python ``str`` already carries the text."""
    return "" if value is None else str(value)


def jint(value):
    """Coerce to a Java ``int`` (32-bit signed); non-numeric input becomes 0."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return 0
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


jlong = jint
jshort = jint
jbyte = jint
jchar = jint


def jfloat(value):
    """Coerce to a Java ``float``/``double``; non-numeric input becomes 0.0."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


jdouble = jfloat


def jboolean(value):
    """Coerce to a Java ``boolean``."""
    return bool(value)


def jvoid(value=None):  # noqa: ARG001 - mirrors the Java no-op
    """``void`` returns nothing."""
    return None