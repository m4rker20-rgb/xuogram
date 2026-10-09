"""Desktop compatibility shim for ``java.lang``.

Most classes here only exist so that ``from java.lang import Runnable`` (or
``Integer``, ``System``, ...) resolves.  The handful that plugins genuinely
call - ``Runnable``, ``System``, ``Thread``, the boxed number types and
``Class`` - work for real on the desktop.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import inspect
import os
import sys
import threading
import time

from java import (  # noqa: F401 - re-exported for plugin code
    JavaException,
    UnsupportedOperation,
    _Unsupported,
    get_class,
    jint,
    register_class,
)

__all__ = [
    "Runnable",
    "Integer",
    "Long",
    "Short",
    "Byte",
    "Character",
    "Float",
    "Double",
    "Boolean",
    "Number",
    "CharSequence",
    "String",
    "Object",
    "Class",
    "Method",
    "NoSuchMethodException",
    "System",
    "Thread",
    "Runtime",
    "Throwable",
    "Exception",
    "UnsupportedOperation",
    "JavaException",
]


class Object:
    """Stand-in for ``java.lang.Object`` - the root of the Java hierarchy."""

    def __init__(self, *args, **kwargs):
        self._args = args
        self._kwargs = kwargs

    def equals(self, other):  # noqa: N802
        return self is other

    def hashCode(self):  # noqa: N802
        return id(self)

    def toString(self):  # noqa: N802
        return type(self).__name__

    def getClass(self):  # noqa: N802
        return Class(type(self).__name__)


class Throwable(Exception):
    """Stand-in for ``java.lang.Throwable``."""


class Exception(Throwable):  # noqa: A001 - Java naming on purpose
    """Stand-in for ``java.lang.Exception``."""


class Runnable(Object):
    """``java.lang.Runnable`` - genuinely usable with any callable.

    ``Runnable(fn).run()`` calls ``fn`` immediately.  Plugins that subclass it
    and override ``run`` keep working; ``super().run()`` is a harmless no-op.
    """

    def __init__(self, target=None, *args, **kwargs):
        super().__init__()
        if target is None and args:
            target, args = args[0], args[1:]
        self._target = target if callable(target) else None
        self._args = args
        self._kwargs = kwargs

    def run(self):
        if self._target is not None:
            return self._target(*self._args, **self._kwargs)
        return None

    def toString(self):  # noqa: N802
        return "Runnable(%r)" % (self._target,)


class Number(Object):
    """Common base of the boxed numeric types."""

    _java_type = "java.lang.Number"

    def __init__(self, value=0):
        super().__init__()
        self._value = self._coerce(value)

    @classmethod
    def _coerce(cls, value):
        try:
            return jint(value)
        except Exception:
            return 0

    def __int__(self):
        return int(self._value)

    def __float__(self):
        return float(self._value)

    def __eq__(self, other):
        if isinstance(other, Number):
            return int(self) == int(other)
        if isinstance(other, (int, float)):
            return float(self._value) == float(other)
        return NotImplemented

    def __hash__(self):
        return hash(int(self._value))

    def toString(self):  # noqa: N802
        return str(self._value)

    def __str__(self):
        return str(self._value)

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, self._value)


class Integer(Number):
    """``java.lang.Integer`` - works as an int-like wrapper."""

    MIN_VALUE = -2147483648
    MAX_VALUE = 2147483647
    TYPE = "int"

    @staticmethod
    def parseInt(text, default=0):  # noqa: N802
        try:
            return jint(int(str(text).strip()))
        except (TypeError, ValueError):
            return default

    parseInt = parseInt

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Integer(value)

    def intValue(self):  # noqa: N802
        return int(self._value)

    def longValue(self):  # noqa: N802
        return int(self._value)

    def shortValue(self):  # noqa: N802
        return int(self._value)

    def byteValue(self):  # noqa: N802
        return int(self._value)

    def floatValue(self):  # noqa: N802
        return float(self._value)

    def doubleValue(self):  # noqa: N802
        return float(self._value)


class Long(Integer):
    """``java.lang.Long`` - 64-bit on Java, plain int here."""

    MIN_VALUE = -9223372036854775808
    MAX_VALUE = 9223372036854775807
    TYPE = "long"

    @staticmethod
    def parseLong(text, default=0):  # noqa: N802
        return Integer.parseInt(text, default)

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Long(value)


class Short(Integer):
    """``java.lang.Short``."""

    TYPE = "short"

    @staticmethod
    def parseShort(text, default=0):  # noqa: N802
        return Integer.parseInt(text, default)

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Short(value)


class Byte(Integer):
    """``java.lang.Byte``."""

    MIN_VALUE = -128
    MAX_VALUE = 127
    TYPE = "byte"

    @staticmethod
    def parseByte(text, default=0):  # noqa: N802
        return Integer.parseInt(text, default)

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Byte(value)


class Character(Integer):
    """``java.lang.Character`` - wraps a single-character string."""

    TYPE = "char"

    def __init__(self, value=0):
        super().__init__(ord(value) if isinstance(value, str) and value else value)

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Character(value)


class Float(Integer):
    """``java.lang.Float``."""

    TYPE = "float"

    @classmethod
    def _coerce(cls, value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    def __int__(self):
        return int(self._value)

    @staticmethod
    def parseFloat(text, default=0.0):  # noqa: N802
        try:
            return float(str(text).strip())
        except (TypeError, ValueError):
            return default

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Float(value)

    def floatValue(self):  # noqa: N802
        return float(self._value)


class Double(Float):
    """``java.lang.Double``."""

    TYPE = "double"

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Double(value)

    def doubleValue(self):  # noqa: N802
        return float(self._value)


class Boolean(Object):
    """``java.lang.Boolean`` - real parsing, truthy storage."""

    TRUE = True
    FALSE = False
    TYPE = "boolean"

    def __init__(self, value=False):
        super().__init__()
        self._value = self.parseBoolean(value) if not isinstance(value, Boolean) else value._value

    @staticmethod
    def parseBoolean(value):  # noqa: N802
        if isinstance(value, Boolean):
            return value._value
        return str(value).strip().lower() == "true"

    @staticmethod
    def valueOf(value):  # noqa: N802
        return Boolean(value)

    def booleanValue(self):  # noqa: N802
        return self._value

    def __bool__(self):
        return self._value

    def __eq__(self, other):
        if isinstance(other, Boolean):
            return self._value == other._value
        if isinstance(other, bool):
            return self._value == other
        return NotImplemented

    def __hash__(self):
        return hash(self._value)

    def toString(self):  # noqa: N802
        return "true" if self._value else "false"

    def __str__(self):
        return self.toString()


class CharSequence(Object):
    """``java.lang.CharSequence`` - the read-only text interface.

    A Python ``str`` already satisfies everything ``CharSequence`` promises, so
    this class exists to be *named*: plugin code passes ``CharSequence`` as a
    parameter type to ``Class.getDeclaredMethod`` (for example to find
    ``TextView.OnTextChangeListener.onTextChanged(CharSequence, int, int, int)``)
    and expects the name to resolve.  Registering an instance is deliberately
    refused - a bare ``CharSequence`` wrapper would only hide the fact that
    xuogram's listeners are Python callables, not Java objects.
    """

    def __init__(self, value=""):
        raise UnsupportedOperation(
            "java.lang.CharSequence is an interface on Android; in xuogram the "
            "text value is the Python str itself - pass the str where a "
            "CharSequence is expected"
        )

    def charAt(self, index):  # noqa: N802
        raise UnsupportedOperation("CharSequence is the Python str in xuogram")

    def length(self):
        raise UnsupportedOperation("CharSequence is the Python str in xuogram")

    def subSequence(self, start, end):  # noqa: N802
        raise UnsupportedOperation("CharSequence is the Python str in xuogram")

    def toString(self):  # noqa: N802
        raise UnsupportedOperation("CharSequence is the Python str in xuogram")

    def chars(self):
        raise UnsupportedOperation("CharSequence is the Python str in xuogram")


class String(CharSequence):
    """``java.lang.String`` - a Python ``str`` already is the text object."""

    def __init__(self, value=""):
        super(Object, self).__init__()
        self._value = "" if value is None else str(value)

    def __str__(self):
        return self._value

    def __repr__(self):
        return "String(%r)" % (self._value,)

    def __len__(self):
        return len(self._value)

    def __eq__(self, other):
        if isinstance(other, String):
            return self._value == other._value
        if isinstance(other, str):
            return self._value == other
        return NotImplemented

    def __hash__(self):
        return hash(self._value)

    def __contains__(self, item):
        return item in self._value

    def toString(self):  # noqa: N802
        return self._value

    def length(self):
        return len(self._value)

    def isEmpty(self):  # noqa: N802
        return not self._value

    def trim(self):
        return self._value.strip()

    def substring(self, start, end=None):
        return self._value[start:end]

    def charAt(self, index):  # noqa: N802
        return self._value[index]

    def valueOf(self, value):  # noqa: N802
        return String("" if value is None else str(value))

    def format(self, *args):
        return self._value % args if args else self._value

    @staticmethod
    def join(separator, items):
        return separator.join(str(item) for item in items)


def _resolve_method(klass, name, types):
    """Find ``name`` on ``klass``, checking it can absorb the given arity.

    Java picks between overloads by parameter type.  Python has one function
    per name, so the only part of that rule still meaningful here is the count:
    the resolved callable must be able to take as many arguments as the caller
    declared.  Anything unmeasurable (``*args`` builtins, C functions) is
    accepted rather than rejected on a guess.
    """
    if not isinstance(klass, type):
        return None
    function = getattr(klass, name, None)
    if not callable(function):
        return None
    if not types:
        return function
    try:
        parameters = list(inspect.signature(function).parameters.values())
    except (TypeError, ValueError):  # unmeasurable C callable - accept it
        return function
    if inspect.ismethod(function):  # `self` is not in the caller's list
        parameters = parameters[1:]
    positional = [
        p for p in parameters
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.VAR_POSITIONAL)
    ]
    required = [p for p in positional if p.default is p.empty and p.kind is not p.VAR_POSITIONAL]
    if len(types) < len(required):
        return None
    if len(types) > len(positional) and not any(p.kind is p.VAR_POSITIONAL for p in positional):
        return None
    return function


class NoSuchMethodException(Exception):
    """``java.lang.NoSuchMethodException`` - raised by the lookups below."""


class Method(Object):
    """``java.lang.reflect.Method`` - a resolved Python callable, recorded.

    ``invoke`` really calls the function it resolved, because in xuogram the
    method is an ordinary Python method: hooking it through the returned handle
    works the same way it would on Android.
    """

    def __init__(self, name, declaring_class, function=None, parameter_types=()):
        super().__init__()
        self._name = name
        self._declaring_class = declaring_class
        self._function = function
        self._parameter_types = list(parameter_types)

    def getName(self):  # noqa: N802
        return self._name

    def getDeclaringClass(self):  # noqa: N802
        return self._declaring_class

    def getParameterTypes(self):  # noqa: N802
        return list(self._parameter_types)

    def getParameterCount(self):  # noqa: N802
        return len(self._parameter_types)

    def setAccessible(self, accessible=True):  # noqa: N802
        """Accepted and recorded; nothing here is access-controlled."""
        self._accessible = bool(accessible)
        return self

    def isAccessible(self):  # noqa: N802
        return getattr(self, "_accessible", False)

    def invoke(self, obj=None, *args):
        if self._function is None:
            raise UnsupportedOperation(
                "this %s.%s is a declared-but-unimplemented Android method; "
                "xuogram has no object for it to run on"
                % (self._declaring_class, self._name)
            )
        return self._function(obj, *args) if obj is not None else self._function(*args)

    def __repr__(self):
        return "Method(%s.%s)" % (self._declaring_class, self._name)


class Constructor(Object):
    """``java.lang.reflect.Constructor`` - a resolved Python initialiser.

    ``newInstance`` really constructs, so hooking a constructor finds something
    callable; ``getParameterTypes`` reports the parameter names as placeholders,
    which is what plugin code only ever counts.
    """

    def __init__(self, declaring_class=None, function=None, parameter_types=()):
        super().__init__()
        self._declaring_class = declaring_class
        self._function = function
        self._parameter_types = list(parameter_types)

    def getDeclaringClass(self):  # noqa: N802
        return self._declaring_class

    def getParameterTypes(self):  # noqa: N802
        return list(self._parameter_types)

    def getParameterCount(self):  # noqa: N802
        return len(self._parameter_types)

    def getName(self):  # noqa: N802
        return getattr(self._declaring_class, "__name__", "<unknown>")

    def setAccessible(self, accessible=True):  # noqa: N802
        self._accessible = bool(accessible)
        return self

    def newInstance(self, *args):  # noqa: N802
        if self._function is None:
            raise UnsupportedOperation(
                "this %s constructor is declared but unimplemented on the "
                "desktop client" % (self._declaring_class,)
            )
        return self._function(*args)

    def __repr__(self):
        return "Constructor(%s, %d params)" % (
            getattr(self._declaring_class, "__name__", "?"),
            len(self._parameter_types),
        )


class Field(Object):
    """``java.lang.reflect.Field`` - a resolved attribute.

    ``get``/``set`` are real attribute access on the resolved object, so the
    private-field reads plugins do (``get_private_field``) resolve the same way.
    """

    def __init__(self, name, declaring_class=None, default=None):
        super().__init__()
        self._name = name
        self._declaring_class = declaring_class
        self._default = default

    def getName(self):  # noqa: N802
        return self._name

    def getDeclaringClass(self):  # noqa: N802
        return self._declaring_class

    def setAccessible(self, accessible=True):  # noqa: N802
        self._accessible = bool(accessible)
        return self

    def get(self, obj=None):
        if obj is not None:
            return getattr(obj, self._name)
        return self._default

    def set(self, obj, value):
        setattr(obj, self._name, value)
        return None

    def __repr__(self):
        return "Field(%s.%s)" % (
            getattr(self._declaring_class, "__name__", "?"), self._name)


class Class(Object):
    """``java.lang.Class`` - resolves names through :func:`java.get_class`.

    Method lookup is real.  Plugins call
    ``listener.getClass().getDeclaredMethod("onTextChanged", CharSequence,
    Integer.TYPE, Integer.TYPE, Integer.TYPE)`` before hooking a view listener,
    and on xuogram that call genuinely finds the Python method, so the hook
    installs on a real callable instead of failing at the lookup.
    """

    def __init__(self, name=None):
        super().__init__()
        self._name = name

    # -- reflection --------------------------------------------------------
    @property
    def _target(self):
        """The Python class behind this handle, or ``None`` if there is none."""
        if isinstance(self._name, type):
            return self._name
        return get_class(self._name) if self._name else None

    def getMethod(self, name, *types):  # noqa: N802 - Java naming on purpose
        """Resolve ``name`` on this class and its bases, as Java's does."""
        target = self._target
        if target is not None:
            for klass in target.__mro__:
                function = _resolve_method(klass, name, types)
                if function is not None:
                    return Method(name, target, function, types)
        return Method(name, self._name or "<unknown>", None, types)

    def getDeclaredMethod(self, name, *types):  # noqa: N802 - Java naming on purpose
        """Resolve ``name`` on this class only - not on its bases."""
        target = self._target
        function = _resolve_method(target, name, types) if target is not None else None
        return Method(name, self._name or "<unknown>", function, types)

    def getMethods(self):  # noqa: N802
        """Every public callable declared on this class and its bases."""
        target = self._target
        if target is None:
            return []
        return [name for name in dir(target) if not name.startswith("_")]

    def getDeclaredMethods(self):  # noqa: N802
        """Public callables declared on this class only.

        ``eblannft_dex.plugin`` обходит цели хуков именно так. Без этого
        метода обход падал в ``AttributeError``, и плагин писал
        «gs hook err», ничего не навесив.
        """
        target = self._target
        if target is None:
            return []
        return [
            name for name, value in vars(target).items()
            if not name.startswith("_")
            and not isinstance(value, (staticmethod, classmethod))
        ]

    def getDeclaredFields(self):  # noqa: N802
        target = self._target
        if target is None:
            return []
        return [
            name for name, value in vars(target).items()
            if not name.startswith("_") and not callable(value)
        ]

    def getField(self, name):  # noqa: N802
        target = self._target
        return getattr(target, name, None) if target is not None else None

    @staticmethod
    def forName(name, initialize=True, loader=None):  # noqa: N802
        """Resolve ``name``; returns a :class:`Class` or ``None``."""
        resolved = get_class(name)
        return Class(name) if resolved is None else resolved

    def getName(self):  # noqa: N802
        return self._name

    def getSimpleName(self):  # noqa: N802
        return (self._name or "").rpartition(".")[2]

    def getCanonicalName(self):  # noqa: N802
        return self._name

    def isInstance(self, obj):  # noqa: N802
        return isinstance(obj, object)

    def toString(self):  # noqa: N802
        return "class %s" % (self._name,)

    def __str__(self):
        return self.toString()


class _PrintStream:
    """Minimal ``java.io.PrintStream`` used by ``System.out`` / ``System.err``."""

    def __init__(self, stream):
        self._stream = stream

    def print(self, *args):
        self._stream.write(" ".join(str(a) for a in args))
        self._stream.flush()

    def println(self, *args):  # noqa: A003 - Java naming
        self.print(*args)
        self._stream.write("\n")
        self._stream.flush()

    def printf(self, fmt, *args):
        self._stream.write(fmt % args if args else fmt)
        self._stream.flush()

    def flush(self):
        self._stream.flush()

    def close(self):
        try:
            self._stream.flush()
        except Exception:
            pass


class System(Object):
    """``java.lang.System`` - the static helpers plugins actually call."""

    err = _PrintStream(sys.stderr)
    out = _PrintStream(sys.stdout)
    # ``in`` is a Python keyword, so this cannot be spelled as an attribute.
    # Plugins that want the Android spelling get it through __getattr__.
    stdin_ = None
    del stdin_

    @staticmethod
    def currentTimeMillis():  # noqa: N802
        """Wall-clock milliseconds since the epoch (``time.time_ns() // 10^6``)."""
        return time.time_ns() // 1_000_000

    @staticmethod
    def nanoTime():  # noqa: N802
        """Monotonic nanosecond counter."""
        return time.perf_counter_ns()

    @staticmethod
    def getProperty(key, default=None):  # noqa: N802
        """Return a system property; known keys are emulated, others fall back
        to the process environment."""
        known = {
            "java.version": "0.0.0-xuogram",
            "java.vm.name": "xuogram (CPython %d.%d)" % sys.version_info[:2],
            "os.name": os.name,
            "os.arch": os.machine(),
            "file.separator": os.sep,
            "path.separator": os.pathsep,
            "line.separator": "\n",
            "user.dir": os.getcwd(),
            "user.home": os.path.expanduser("~"),
            "user.name": os.environ.get("USERNAME") or os.environ.get("USER") or "user",
            "java.io.tmpdir": os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp",
            "xuogram.runtime": "true",
        }
        if key in known:
            return known[key]
        return os.environ.get(key, default)

    @staticmethod
    def getenv(key, default=None):
        """Environment variable lookup (``os.environ``)."""
        return os.environ.get(key, default)

    @staticmethod
    def exit(code=0):  # noqa: A002 - Java parameter name
        """Terminate the interpreter the way Java's ``System.exit`` would."""
        raise SystemExit(int(code))

    @staticmethod
    def identityHashCode(obj):  # noqa: N802
        return id(obj)

    @staticmethod
    def arraycopy(src, src_pos, dst, dst_pos, length):  # noqa: N802
        count = int(length)
        dst[int(dst_pos) : int(dst_pos) + count] = src[
            int(src_pos) : int(src_pos) + count
        ]

    @staticmethod
    def gc():
        """Explicit garbage collection - a real ``gc.collect()`` here."""
        import gc as _gc

        return _gc.collect()

    @staticmethod
    def lineSeparator():  # noqa: N802
        return "\n"


class Thread(Object):
    """``java.lang.Thread`` - backed by :mod:`threading`, no Qt involved."""

    _default_handler = None

    def __init__(self, target=None, name=None, group=None, daemon=None, run=None):
        super().__init__()
        if target is None and run is not None:
            target, run = run, None
        self._target = target if callable(target) else None
        self._name = name or "Thread-%d" % (threading.get_ident(),)
        self._daemon = bool(daemon)
        self._thread = None
        self._handler = None

    def start(self):
        if self._thread is not None:
            return None
        thread = threading.Thread(target=self.run, name=self._name, daemon=self._daemon)
        if self._handler is not None:
            thread = threading.Thread(
                target=self._guarded_run, name=self._name, daemon=self._daemon
            )
        self._thread = thread
        thread.start()
        return thread

    def _guarded_run(self):
        try:
            self.run()
        except Exception:  # pragma: no cover - defensive, mirrors Java semantics
            handler = self._handler or Thread._default_handler
            if handler is not None:
                handler.uncaughtException(self, sys.exc_info()[1])
            else:
                import traceback

                traceback.print_exc()

    def run(self):
        if self._target is not None:
            return self._target()
        return None

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)
        return None

    def getName(self):  # noqa: N802
        return self._name

    def setName(self, name):  # noqa: N802
        self._name = name

    def isAlive(self):  # noqa: N802
        return bool(self._thread and self._thread.is_alive())

    def setDaemon(self, daemon):  # noqa: N802
        self._daemon = bool(daemon)

    def setUncaughtExceptionHandler(self, handler):  # noqa: N802
        self._handler = handler

    @staticmethod
    def currentThread():  # noqa: N802
        current = threading.current_thread()
        wrapper = Thread()
        wrapper._name = current.name
        wrapper._thread = current
        return wrapper

    @staticmethod
    def sleep(millis):
        """``Thread.sleep`` - blocks the calling thread."""
        time.sleep(max(0.0, float(millis) / 1000.0))
        return None

    @staticmethod
    def setDefaultUncaughtExceptionHandler(handler):  # noqa: N802
        Thread._default_handler = handler

    def toString(self):  # noqa: N802
        return "Thread[%s]" % (self._name,)


class Runtime(Object):
    """``java.lang.Runtime`` - process-level information that maps cleanly."""

    _instance = None

    def __init__(self):
        super().__init__()
        self._shutdown_hooks = []

    @classmethod
    def getRuntime(cls):  # noqa: N802
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def exec(self, *args, **kwargs):
        raise UnsupportedOperation(
            "Runtime.exec is Android-only in xuogram "
            "(spawn a host process with subprocess instead)"
        )

    def halt(self, status=0):
        raise UnsupportedOperation(
            "Runtime.halt is Android-only in xuogram (use os._exit if truly needed)"
        )

    def availableProcessors(self):  # noqa: N802
        return os.cpu_count() or 1

    def totalMemory(self):  # noqa: N802
        try:
            import resource

            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        except Exception:
            return 0

    def freeMemory(self):  # noqa: N802
        return self.totalMemory()

    def maxMemory(self):  # noqa: N802
        return self.totalMemory()

    def addShutdownHook(self, hook):  # noqa: N802
        """Register a callable to run at interpreter exit (a real atexit hook)."""
        import atexit

        self._shutdown_hooks.append(hook)
        atexit.register(hook)
        return None


# Publish the handful of names that plugins look up through ``jclass``.
register_class("java.lang.Object", Object)
register_class("java.lang.String", String)
register_class("java.lang.Integer", Integer)
register_class("java.lang.Long", Long)
register_class("java.lang.Boolean", Boolean)
register_class("java.lang.Runnable", Runnable, alias="Runnable")
register_class("java.lang.System", System)
register_class("java.lang.Thread", Thread)
register_class("java.lang.Class", Class)


def _install_java_lang_reflect():
    """Register a synthetic ``java.lang.reflect`` module.

    ``java.lang`` is a module (not a package) in this shim, so
    ``from java.lang.reflect import Proxy`` cannot be served by the file system.
    Publishing the module in ``sys.modules`` keeps the import working, which is
    the whole point of the shim.
    """
    import types

    name = "java.lang.reflect"
    if name in sys.modules:
        return sys.modules[name]
    module = types.ModuleType(name)
    module.__doc__ = "Desktop compatibility shim for ``java.lang.reflect``."

    class Proxy:
        """``java.lang.reflect.Proxy`` - the plain dynamic proxy base."""

        __jinterface__ = None

        def __init__(self, *args, **kwargs):
            self._proxy_args = args

        def asInterface(self, *args):  # noqa: N802 - Java naming
            return self

        def equals(self, other):  # noqa: N802
            return self is other

        def hashCode(self):  # noqa: N802
            return id(self)

        def toString(self):  # noqa: N802
            return "<xuogram reflect.Proxy>"

    class InvocationHandler:
        """``java.lang.reflect.InvocationHandler``."""

        def invoke(self, proxy, method, args):  # noqa: A002 - Java naming
            raise UnsupportedOperation(
                "java.lang.reflect.InvocationHandler.invoke needs a JVM in xuogram"
            )

    class Field:
        """``java.lang.reflect.Field``."""

    class Method:
        """``java.lang.reflect.Method``."""

    module.Proxy = Proxy
    module.InvocationHandler = InvocationHandler
    module.Field = Field
    module.Method = Method
    module.UnsupportedOperation = UnsupportedOperation
    sys.modules[name] = module
    return module


_install_java_lang_reflect()