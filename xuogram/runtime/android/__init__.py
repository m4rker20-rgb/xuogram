"""Desktop compatibility shim for the Android ``android.*`` namespace.

Importing anything under ``android.*`` always succeeds; calling into the
Android framework raises :class:`java.UnsupportedOperation` with a message that
says what is missing, instead of crashing the host with an ``ImportError``.

The package itself also exposes the resource namespace as ``android.R`` (some
plugins write ``from android import R``); the object is ``android.R.py``'s
:class:`~android.R.RBase` instance, not the module.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

__all__ = ["R"]


def __getattr__(name):
    """Resolve ``android.R`` to the namespace, never to the submodule.

    ``from android import R`` must hand back the resource *namespace*; letting
    Python import the ``R`` submodule instead would give the plugin a module
    and turn ``R.drawable.x`` into an ``AttributeError``.
    """
    if name == "R":
        from java import _Unsupported  # noqa: PLC0415 - lazy on purpose

        from .R import R as _namespace  # noqa: PLC0415 - lazy on purpose

        # Importing the submodule binds ``android.R`` to the *module*; rebind the
        # package attribute to the namespace so ``R.drawable.x`` keeps working.
        globals()["R"] = _namespace
        return _namespace
    if name.startswith("_"):
        raise AttributeError(name)
    from java import _Unsupported  # noqa: PLC0415 - lazy on purpose

    return type(
        name,
        (_Unsupported,),
        {
            "__doc__": "Android stand-in: android.%s is not available in xuogram; "
            "rewrite this part for the desktop client." % name
        },
    )