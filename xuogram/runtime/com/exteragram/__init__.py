"""Desktop compatibility shim for ``com.exteragram``.

Marker package so ``com.exteragram.messenger.plugins`` resolves.  ExteraGram
plugin code is written against this namespace, so xuogram mirrors it even
though no ExteraGram app is running.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

__all__: list = []