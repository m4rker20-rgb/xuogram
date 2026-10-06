"""Desktop compatibility shim for ``java.chaquopy``.

Several Android plugins are written for Chaquopy and import ``dynamic_proxy``
(plus ``jarray``/``jint``) from this module.  On xuogram the names resolve to the
same pure-Python helpers that ``java`` exposes, so the imports succeed and the
proxy classes are usable as ordinary Python base classes.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import (  # noqa: F401 - re-exported under their Chaquopy names
    JavaException,
    UnsupportedOperation,
    cast,
    dynamic_proxy,
    jarray,
    jboolean,
    jbyte,
    jchar,
    jclass,
    jdouble,
    jfloat,
    jint,
    jlong,
    jshort,
    jstring,
    jvoid,
)

__all__ = [
    "dynamic_proxy",
    "jarray",
    "jint",
    "jlong",
    "jshort",
    "jbyte",
    "jchar",
    "jfloat",
    "jdouble",
    "jboolean",
    "jstring",
    "jclass",
    "cast",
    "UnsupportedOperation",
    "JavaException",
]


def detach():
    """Chaquopy's ``detach()`` - the desktop build never leaves its own VM."""
    return None


def attach_held_javascript_class(name):  # noqa: ARG001
    """Chaquopy-only bridge; a no-op on the desktop."""
    return None