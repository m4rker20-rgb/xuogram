"""Desktop compatibility shim for ``androidx.core``.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["UnsupportedOperation"]


def __getattr__(name):
    """Unknown ``androidx.core`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_Unsupported,),
        {
            "__doc__": "Android stand-in: androidx.core.%s is not available in xuogram." % name,
            "_hint": "this androidx.core class needs the AndroidX runtime",
        },
    )