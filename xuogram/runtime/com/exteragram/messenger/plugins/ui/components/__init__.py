"""Desktop compatibility shim for ``com.exteragram.messenger.plugins.ui.components``.

Cell delegates are the seam between the plugin settings list and a plugin's own
row.  In xuogram there is no such list to render into, but :class:`PluginCell`'s
row factory and the delegate objects are harmless data, so they are real records
- a plugin that builds one keeps running until it tries to present the screen.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _JavaObject, _Unsupported

__all__ = ["PluginCell", "PluginCellDelegate", "UnsupportedOperation"]


class PluginCell(_JavaObject):
    """``...plugins.ui.components.PluginCell`` - one plugin row of the list.

    Constructing a cell needs a bound Android view, so that refuses.  What
    plugin code genuinely uses is :class:`PluginCell.Factory`, which builds the
    *row item* for a plugin without touching a view at all - that is real here
    and returns a ``UItem``, so the primary code path works rather than falling
    through to the plugin's own fallback.
    """

    _hint = "a plugin list row needs the ExteraGram settings list to exist"

    class Factory:
        """``PluginCell.Factory`` - builds list rows for a plugin."""

        @staticmethod
        def asPlugin(plugin_icon=None, delegate=None, *args):  # noqa: N802, ARG001
            """A list row representing one plugin.

            ``plugin_icon`` is a ``Plugin`` record and ``delegate`` the row's
            ``PluginCellDelegate``; both are recorded on the returned
            ``UItem`` so list-building code keeps working end to end.
            """
            from org.telegram.ui.Components import UItem

            return UItem.asPlugin(plugin_icon, delegate, args=args or None)

    @staticmethod
    def createViewHolder(parent=None):  # noqa: N802, ARG004
        raise UnsupportedOperation(
            "PluginCell view holders need the ExteraGram settings list, which "
            "xuogram does not host; use PluginCell.Factory.asPlugin() instead"
        )

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("PluginCell is Android-only in xuogram (%s)" % self._hint)


class PluginCellDelegate(_JavaObject):
    """``...plugins.ui.components.PluginCellDelegate`` - one row of the list.

    Used as a proxy base (``dynamic_proxy(PluginCellDelegate)``) and called as
    ``PluginCellDelegate(plugin_id, plugin)``, so both are supported.
    """

    def __init__(self, plugin_id=None, plugin=None, *args, **kwargs):
        self._plugin_id = plugin_id
        self._plugin = plugin
        self._args = args
        self._kwargs = dict(kwargs)

    # -- identity ---------------------------------------------------------- #

    def getPluginId(self):  # noqa: N802
        return self._plugin_id

    def getPlugin(self):  # noqa: N802
        return self._plugin

    def getParentPlugin(self):  # noqa: N802
        return self._plugin

    # -- editing actions --------------------------------------------------- #

    def onClick(self, view=None):  # noqa: N802, ARG002
        """No row to click in the desktop client."""

    def onEdit(self, view=None):  # noqa: N802, ARG002
        """No row to edit in the desktop client."""

    def onRemove(self, view=None):  # noqa: N802, ARG002
        """No row to remove in the desktop client."""

    def onToggle(self, view=None, enabled=None):  # noqa: N802, ARG002
        """Toggling a plugin is a host operation; the host exposes it as an API."""

    def __repr__(self):
        return "PluginCellDelegate(plugin_id=%r)" % (self._plugin_id,)


class _UnsupportedComponentsUi(_Unsupported):
    _hint = "this com.exteragram.messenger.plugins.ui.components class renders an Android cell"


def __getattr__(name):
    """Unknown components-ui names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedComponentsUi,),
        {
            "__doc__": "Android stand-in: com.exteragram.messenger.plugins.ui.components.%s "
            "is not available in xuogram." % name
        },
    )