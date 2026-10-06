"""Desktop compatibility shim for ``dalvik.system``.

``DexFile``/``VMRuntime`` only mean anything inside an Android VM.  They exist
so plugin imports resolve, and every operation raises
:class:`~java.UnsupportedOperation` with a clear "rewrite this for the desktop
client" message.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["DexFile", "VMRuntime", "PathClassLoader", "InMemoryDexClassLoader", "UnsupportedOperation"]


class DexFile(_Unsupported):
    """``dalvik.system.DexFile`` - reading a classes.dex from an APK."""

    _hint = "there is no DEX file loader inside the desktop client"

    @staticmethod
    def loadDex(source, output_name, flags):  # noqa: ARG004
        raise UnsupportedOperation("DexFile.loadDex is Android-only in xuogram")


class VMRuntime(_Unsupported):
    """``dalvik.system.VMRuntime`` - the Android VM itself."""

    _hint = "there is no Dalvik VM inside the desktop client"


class PathClassLoader(_Unsupported):
    """``dalvik.system.PathClassLoader``."""

    _hint = "class loading belongs to the xuogram host"


class InMemoryDexClassLoader:
    """``dalvik.system.InMemoryDexClassLoader`` - loads classes from a DEX buffer.

    Constructing it is allowed (a DEX bridge plugin does this on its way to
    loading a Java payload) and records what it was given.  ``loadClass`` is
    where the desktop client has to stop: xuogram cannot execute Dalvik
    bytecode, so the plugin is told to rewrite itself in Python instead of
    being silently registered and doing nothing.
    """

    def __init__(self, dex_buffer=None, parent=None, library_search_path=None):  # noqa: ARG002
        self._dex_buffer = dex_buffer
        self._parent = parent
        self._library_search_path = library_search_path

    @property
    def dex_buffer(self):
        return self._dex_buffer

    @property
    def parent(self):
        return self._parent

    def getParent(self):  # noqa: N802
        return self._parent

    def toString(self):  # noqa: N802
        return "InMemoryDexClassLoader(buffer=%d bytes)" % (
            len(self._dex_buffer) if self._dex_buffer is not None else 0,
        )

    def __repr__(self):
        return self.toString()

    def loadClass(self, class_name):  # noqa: N802
        """Always raises - xuogram has no DEX loader."""
        raise UnsupportedOperation(
            "xuogram cannot execute a DEX payload, so %s could not be loaded; "
            "rewrite this plugin in Python" % (class_name,)
        )

    def loadClassName(self, class_name):  # noqa: N802
        return self.loadClass(class_name)

    def findClass(self, class_name):  # noqa: N802
        return self.loadClass(class_name)


class _UnsupportedDalvikSystem(_Unsupported):
    _hint = "this dalvik.system class needs an Android runtime"


def __getattr__(name):
    """Unknown ``dalvik.system`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedDalvikSystem,),
        {"__doc__": "Android stand-in: dalvik.system.%s is not available in xuogram." % name},
    )