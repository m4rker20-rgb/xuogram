"""Desktop compatibility shim for ``com.exteragram.messenger.plugins``.

ExteraGram plugins call :class:`PluginsController` to talk to the plugin host:
``getInstance().isEnabled(...)``, ``setEnabled(...)``, and the observers that
announce a plugin being loaded.  xuogram owns its own plugin host, so the
controller here is a small in-memory registry that works for reading and
raising clearly when a plugin tries to drive the Android settings UI.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["PluginsController", "UnsupportedOperation"]


class PluginsController:
    """``com.exteragram.messenger.plugins.PluginsController`` - plugin registry.

    A real, working in-memory registry: plugins can be enabled/disabled and
    queried by identifier, which is the read path most plugin logic needs.
    ``getPluginSettings`` and the Android UI entry points raise, because xuogram
    stores plugin settings elsewhere.
    """

    _instance = None
    #: identifier -> enabled flag, mirroring what the host would report.
    _enabled: dict = {}
    _observers: list = []

    def __init__(self):
        self._context = None

    @classmethod
    def getInstance(cls):  # noqa: N802
        """The process-wide controller singleton."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # -- queries ----------------------------------------------------------
    def isEnabled(self, plugin_id):  # noqa: N802
        """Whether ``plugin_id`` is enabled - ``True`` when unknown, as on Android."""
        return bool(self._enabled.get(str(plugin_id), True))

    def getPlugins(self):  # noqa: N802
        """Enabled plugin identifiers currently known to this registry."""
        return [key for key, value in self._enabled.items() if value]

    def getPluginSettings(self, plugin_id):  # noqa: N802
        raise UnsupportedOperation(
            "getPluginSettings needs the ExteraGram settings store; "
            "read the plugin's own xuogram settings instead"
        )

    def openPluginSettings(self, plugin_id):  # noqa: N802
        raise UnsupportedOperation(
            "openPluginSettings needs the Telegram Desktop settings window"
        )

    # -- mutation ---------------------------------------------------------
    def setEnabled(self, plugin_id, enabled):  # noqa: N802
        self._enabled[str(plugin_id)] = bool(enabled)
        self._notify(plugin_id)
        return bool(enabled)

    def loadPlugins(self):  # noqa: N802
        """Plugins are loaded by the xuogram host before a plugin body runs."""
        return None

    # -- observers --------------------------------------------------------
    def addObserver(self, observer):  # noqa: N802
        if observer not in self._observers:
            self._observers.append(observer)

    def removeObserver(self, observer):  # noqa: N802
        if observer in self._observers:
            self._observers.remove(observer)

    def _notify(self, plugin_id):
        for observer in list(self._observers):
            callback = getattr(observer, "onPluginStateChanged", None)
            if callback is None:
                continue
            try:
                callback(plugin_id, self.isEnabled(plugin_id))
            except Exception:  # pragma: no cover - observer is plugin code
                pass

    def __repr__(self):
        return "PluginsController(enabled=%d)" % len(self.getPlugins())


class _UnsupportedPlugins(_Unsupported):
    _hint = "this com.exteragram.messenger.plugins class needs the ExteraGram app"


def __getattr__(name):
    """Unknown plugin-host names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedPlugins,),
        {
            "__doc__": "Android stand-in: com.exteragram.messenger.plugins.%s "
            "is not available in xuogram." % name
        },
    )