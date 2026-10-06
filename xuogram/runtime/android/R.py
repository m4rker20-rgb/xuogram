"""Desktop compatibility shim for ``android.R``.

Some plugins (notably the kangel plugin manager) do ``from android import R``
rather than importing the app's own ``org.telegram.messenger.R``.  This module
is the resource-id namespace they get: ``R.id``, ``R.drawable``, ``R.string``
and every other sub-namespace resolve, unknown sub-namespaces are invented on
demand, and every member is a stable int so it can be stored, compared and
passed to a settings API.

``android/__init__.py`` exposes this namespace as the attribute ``android.R``.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

__all__ = ["R", "RBase", "ResourceNS"]


class ResourceNS:
    """One resource sub-namespace (``R.drawable``) with stable int members.

    Any attribute name is accepted and memoised, so a plugin built against a
    newer resource table still resolves ``R.drawable.some_new_icon``.
    """

    __slots__ = ("_key", "_members")

    def __init__(self, key):
        self._key = key
        self._members: dict = {}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        members = object.__getattribute__(self, "_members")
        value = members.get(name)
        if value is None:
            # A stable, process-independent id: the same name always yields the
            # same int, so a plugin can persist it.
            value = 0x7F000000 | (abs(hash("%s.%s" % (self._key, name))) & 0xFFFFFF)
            members[name] = value
        return value

    def __getitem__(self, name):
        return getattr(self, name)

    def __contains__(self, name):
        return not name.startswith("_")

    def __dir__(self):
        return sorted(self._members)

    def __repr__(self):
        return "R.%s(%d members)" % (self._key, len(self._members))


class RBase:
    """``android.R`` - the resource-id namespace.

    ``R.id``, ``R.drawable``, ``R.string`` and friends are :class:`ResourceNS`
    instances; so is any unrecognised name, which is what Android's generated
    ``R`` class looks like to a plugin.
    """

    #: Namespace name -> namespace, created on first use.
    _namespaces: dict = {}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        namespaces = type(self)._namespaces
        namespace = namespaces.get(name)
        if namespace is None:
            namespace = ResourceNS(name)
            namespaces[name] = namespace
        return namespace

    def __getitem__(self, name):
        return getattr(self, name)

    def __dir__(self):
        return sorted(set(type(self)._namespaces) | set(super().__dir__()))

    def __repr__(self):
        return "R(namespaces=%d)" % len(type(self)._namespaces)


#: The single shared resource namespace every plugin sees.
R = RBase()
