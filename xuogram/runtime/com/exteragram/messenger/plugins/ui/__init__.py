"""Desktop compatibility shim for ``com.exteragram.messenger.plugins.ui``.

``PluginSettingsActivity`` is the screen ExteraGram shows for a plugin's
preferences.  On the desktop that screen does not exist, so the class is a
record that remembers its arguments and raises with a clear message on
``show``/``onCreate``, pointing the plugin author at the xuogram settings API.

The submodules ``components`` (cell delegates) and ``components.templates``
(reusable row templates) are packages of their own, exactly as in the ExteraGram
plugin SDK.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["PluginSettingsActivity", "UnsupportedOperation"]


class PluginSettingsActivity(_Unsupported):
    """``com.exteragram.messenger.plugins.ui.PluginSettingsActivity``."""

    _hint = "xuogram has no Android activity stack for a settings screen"

    def __init__(self, *args, **kwargs):
        # The arguments are remembered so a plugin can still introspect what it
        # tried to build; only presenting the screen fails.
        self._args = args
        self._kwargs = dict(kwargs)

    def __repr__(self):
        return "PluginSettingsActivity(%d args)" % (len(self._args),)


class _UnsupportedPluginsUi(_Unsupported):
    _hint = "this com.exteragram.messenger.plugins.ui class renders an Android screen"


def __getattr__(name):
    """Unknown plugin-UI names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedPluginsUi,),
        {
            "__doc__": "Android stand-in: com.exteragram.messenger.plugins.ui.%s "
            "is not available in xuogram." % name
        },
    )