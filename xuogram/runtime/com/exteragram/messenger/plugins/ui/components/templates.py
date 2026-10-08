"""Desktop compatibility shim for
``com.exteragram.messenger.plugins.ui.components.templates``.

ExteraGram ships ready-made list screens ("templates") that a plugin fills with
its own rows.  :class:`UniversalFragment` is the generic one: the desktop
client has no fragment stack, so constructing it records the delegate and
``present``/``onCreate`` raise with the reason instead of silently showing
nothing.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["UniversalFragment", "UnsupportedOperation"]


class UniversalFragment:
    """``...plugins.ui.components.templates.UniversalFragment``."""

    class UniversalFragmentDelegate:
        """``UniversalFragment.UniversalFragmentDelegate`` - the row callbacks.

        Plugins subclass it through ``dynamic_proxy``; every callback is a plain
        method here so the proxy can override it.
        """

        def onItemClick(self, view, position, item, ident):  # noqa: N802, ARG002
            """Called when a row is tapped."""

        def onItemsRowClick(self, view, identifiers):  # noqa: N802, ARG002
            """Called when a header row is tapped."""

        def createItemView(self, parent, view_type, item):  # noqa: N802, ARG002
            """Builds one row view - not available on the desktop."""
            raise UnsupportedOperation(
                "createItemView needs an Android view tree; "
                "xuogram renders no plugin list screens"
            )

    class UniversalFragmentCallback(UniversalFragmentDelegate):
        """Compatibility alias used by older ExteraGram plugin SDKs."""

    def __init__(self, delegate=None, *args, **kwargs):
        self._delegate = delegate
        self._args = args
        self._kwargs = dict(kwargs)
        self._items = []

    def getDelegate(self):  # noqa: N802
        return self._delegate

    def setItems(self, items):  # noqa: N802
        self._items = list(items or ())

    def getItems(self):  # noqa: N802
        return list(self._items)

    def presentFragment(self, parent=None):  # noqa: ARG002
        """Refuses: there is no fragment stack in the desktop client."""
        raise UnsupportedOperation(
            "presentFragment is Android-only in xuogram; "
            "use a host dialog or message action instead"
        )

    def onCreate(self, *args, **kwargs):  # noqa: ARG002
        """Refuses: a plugin screen is never created by the desktop client."""
        raise UnsupportedOperation(
            "UniversalFragment.onCreate is Android-only in xuogram; "
            "use a host dialog or message action instead"
        )

    def __repr__(self):
        return "UniversalFragment(delegate=%r)" % (self._delegate,)


class _UnsupportedTemplate(_Unsupported):
    _hint = "this plugin-UI template renders an Android screen"


def __getattr__(name):
    """Unknown template names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedTemplate,),
        {
            "__doc__": "Android stand-in: ...plugins.ui.components.templates.%s "
            "is not available in xuogram." % name
        },
    )