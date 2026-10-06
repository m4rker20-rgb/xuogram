"""Desktop compatibility shim for the ``com`` package root.

Only a marker: it exists so ``com.google.gson`` and
``com.exteragram.messenger.plugins`` resolve as ordinary packages inside the
xuogram runtime.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

__all__: list = []