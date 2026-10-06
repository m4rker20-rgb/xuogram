"""Desktop compatibility shim: ``org.telegram.tgnet.tl`` package marker.

The Android SDK keeps its generated TL classes in submodules
(``tl.TL_bots``, ``tl.TL_stars``, ``tl.TL_account``).  xuogram provides those
as permissive placeholder modules; the shared namespace object itself lives in
``org.telegram.tgnet`` as ``TLRPC``.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

__all__ = ["TL_bots", "TL_stars", "TL_account"]

#: The submodules are intentionally not imported here: ``from ... import
#: TL_bots`` must work, and Python resolves submodules on demand anyway.
_TL_SUBMODULES = ("TL_bots", "TL_stars", "TL_account")


def __getattr__(name):
    """Resolve ``tl.TL_*`` submodules lazily, mirroring the Android package."""
    if name in _TL_SUBMODULES:
        from importlib import import_module

        return import_module(__name__ + "." + name)
    raise AttributeError(name)


def __dir__():
    return sorted(__all__)


def namespace(prefix):
    """Return the permissive TL namespace object for ``prefix``.

    Used by the ``TL_*`` placeholder submodules so ``TL_bots.BotCommand``
    fabricates a constructible placeholder class instead of raising.
    """
    from org.telegram.tgnet import _Any

    return _Any(prefix)