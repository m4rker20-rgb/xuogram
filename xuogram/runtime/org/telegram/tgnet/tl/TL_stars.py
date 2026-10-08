"""Desktop compatibility shim for ``org.telegram.tgnet.tl.TL_stars``.

Placeholder module for the Telegram Stars (paid media / gifts) generated TL
classes.  Any attribute resolves to a constructible
:class:`~org.telegram.tgnet.TLObject` subclass, so plugin code that annotates
types or builds requests keeps importing cleanly.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from org.telegram.tgnet import TLObject, UnsupportedOperation
from org.telegram.tgnet.tl import namespace

#: The permissive namespace used by this module's module-level ``__getattr__``.
_namespace = namespace("TL_stars")

__all__ = ["TLObject", "UnsupportedOperation"]


def __getattr__(name):
    """Return a placeholder TL class for any non-private attribute."""
    if name.startswith("_"):
        raise AttributeError(name)
    return getattr(_namespace, name)


def __dir__():
    return sorted(
        {
            "StarTransaction",
            "StarTransactions",
            "StarAmount",
            "StarGift",
            "StarRating",
            "StarTransactionResult",
        }
    )