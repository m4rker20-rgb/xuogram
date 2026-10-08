"""Desktop compatibility shim for ``dalvik.lang``.

``dalvik.lang.*`` mirrors ``java.lang.*`` inside the VM.  xuogram already
provides working Python equivalents under the :mod:`java` package, so these
names simply re-export them: code that says ``dalvik.lang.String`` keeps
working, and it gets the desktop implementation instead of an error.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java.lang import (  # noqa: F401 - deliberate re-export
    Boolean,
    Byte,
    Character,
    Class,
    Double,
    Float,
    Integer,
    Long,
    Object,
    Runnable,
    Short,
    String,
    System,
    Thread,
)

__all__ = [
    "Boolean",
    "Byte",
    "Character",
    "Class",
    "Double",
    "Float",
    "Integer",
    "Long",
    "Object",
    "Runnable",
    "Short",
    "String",
    "System",
    "Thread",
    "Exception",
    "Throwable",
    "UnsupportedOperation",
]

from java import UnsupportedOperation  # noqa: E402,F401 - kept last for __all__ order
from java.lang import Exception, Throwable  # noqa: E402,F401


def __getattr__(name):
    """Unknown ``dalvik.lang`` names fall back to the android.util stubs."""
    if name.startswith("_"):
        raise AttributeError(name)
    from java import _Unsupported

    return type(
        name,
        (_Unsupported,),
        {"__doc__": "Android stand-in: dalvik.lang.%s is not available in xuogram." % name},
    )