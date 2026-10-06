"""Desktop compatibility shim for the ``androidx`` namespace.

Only the few AndroidX widgets that plugin SDKs import at module level exist
here.  Everything unknown resolves to a labelled stub rather than an
``ImportError``, so a plugin can still be *loaded* and the author can see what
xuogram lacks.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["UnsupportedOperation"]


def __getattr__(name):
    """Unknown ``androidx`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_Unsupported,),
        {
            "__doc__": "Android stand-in: androidx.%s is not available in xuogram." % name,
            "_hint": "this androidx class needs the AndroidX widget runtime",
        },
    )