"""Desktop compatibility shim for the ``dalvik`` namespace.

A few plugins import ``dalvik`` to poke at the running app (reading a DEX file,
enumerating loaded classes).  xuogram runs on desktop CPython with no Dalvik VM
at all, so nothing here can be genuine: every class exists so the import
succeeds and raises :class:`~java.UnsupportedOperation` with a message that
says what to rewrite.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["UnsupportedOperation"]


class _UnsupportedDalvik(_Unsupported):
    _hint = "there is no Dalvik VM inside the desktop client"


def __getattr__(name):
    """Unknown ``dalvik`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedDalvik,),
        {"__doc__": "Android stand-in: dalvik.%s is not available in xuogram." % name},
    )