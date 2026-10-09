"""xuogram plugin API — the desktop counterpart of ``base_plugin`` from the
AyuGram / ExteraGram Plugin SDK (app + plugin API 12.5.1, SDK 1.4.3.3).

A plugin is a plain Python file (``.plugin``) that declares module metadata and
exactly one subclass of :class:`BasePlugin`.  The host imports the file, finds
the subclass, instantiates it and drives its lifecycle.

Only what actually runs on a desktop client lives here.  Anything that is
Android-specific is deliberately absent rather than silently broken — see
``java``/``android``/``org.telegram`` packages for the honest stubs.

README: ``E:\\moeGram\\xuogram\\runtime\\README.md``
"""

from __future__ import annotations

import os
import re
import sys as _sys
import threading
import traceback

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover - only when imported outside xuogram
    _native = None

import file_utils

__all__ = [
    "BasePlugin",
    "MethodHook",
    "MethodReplacement",
    "HookParam",
    "HookResult",
    "HookStrategy",
    "MenuItemData",
    "MenuItemType",
    "list_menu_items",
    "fire_menu_item",
    "PluginError",
    "logger",
]

ANY_ARITY = 0xFFFFFFFF
_DEFAULT_ORDER = 0


class PluginError(RuntimeError):
    """Raised inside the host when a plugin cannot be loaded at all."""


def _require_native():
    if _native is None:  # pragma: no cover
        raise PluginError(
            "xuogram_native is not available — this module can only be used "
            "inside the xuogram client"
        )
    return _native


# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #

def _write(level: str, tag: str, message: str) -> None:
    line = "[%s] %s: %s" % (tag, level, message)
    if _native is not None:
        _native.log(line)
    else:  # pragma: no cover
        print(line)


class _Logger:
    """``logger`` mimics ``android_utils.log`` but keeps the plugin tag."""

    __slots__ = ("_tag",)

    def __init__(self, tag: str = "plugin") -> None:
        self._tag = tag

    def __call__(self, message) -> None:
        _write("I", self._tag, str(message))

    def d(self, message) -> None:
        _write("D", self._tag, str(message))

    def i(self, message) -> None:
        _write("I", self._tag, str(message))

    def w(self, message) -> None:
        _write("W", self._tag, str(message))

    def e(self, message) -> None:
        _write("E", self._tag, str(message))


logger = _Logger()


def logger_for(tag: str) -> _Logger:
    return _Logger(str(tag))


# --------------------------------------------------------------------------- #
# Hook strategies
# --------------------------------------------------------------------------- #

class HookStrategy:
    """What the host must do with a call after a hook returned."""

    CONTINUE = 0   # keep going, run the original method
    CANCEL = 1     # abort the call, the original method is not executed
    MODIFY = 2     # use ``HookResult.params`` as the new arguments
    RETURN = 3     # abort and return ``HookResult.result`` instead

    _NAMES = {
        0: "CONTINUE",
        1: "CANCEL",
        2: "MODIFY",
        3: "RETURN",
    }

    @classmethod
    def name(cls, value) -> str:
        return cls._NAMES.get(value, str(value))


class HookResult:
    """Returned by ``on_send_message_hook`` and by ``replace_hooked_method``.

    ``HookResult(strategy=HookStrategy.CANCEL)`` is the common case: drop the
    outgoing message.  ``MODIFY`` swaps the parameter list, ``RETURN`` provides
    the value the caller sees.
    """

    __slots__ = ("strategy", "params", "result")

    def __init__(self, strategy: int = HookStrategy.CONTINUE,
                 params=None, result=None) -> None:
        self.strategy = strategy
        self.params = params
        self.result = result

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "HookResult(strategy=%s, params=%r, result=%r)" % (
            HookStrategy.name(self.strategy), self.params, self.result,
        )


# --------------------------------------------------------------------------- #
# Menu items
# --------------------------------------------------------------------------- #

class MenuItemType:
    """Where a context-menu entry shows up.  Values are stable ids."""

    MESSAGE_CONTEXT_MENU = 1
    CHAT_ACTION_MENU = 2
    PROFILE_ACTION_MENU = 3
    DIALOGS_ACTION_MENU = 4
    SETTINGS_MENU = 5
    TOP_BAR_MENU = 6
    #: Android's main drawer.  xuogram shows these in the side menu's plugin
    #: section, since a real drawer does not exist here.
    DRAWER_MENU = 7
    #: Profile screen, bottom action row.
    PROFILE_BOTTOM_MENU = 8
    #: Group/chat info screen.
    CHAT_INFO_MENU = 9
    #: Anywhere Telegram offered "share to a chat".
    SEND_ACTION_MENU = 10

    _NAMES = {
        1: "MESSAGE_CONTEXT_MENU",
        2: "CHAT_ACTION_MENU",
        3: "PROFILE_ACTION_MENU",
        4: "DIALOGS_ACTION_MENU",
        5: "SETTINGS_MENU",
        6: "TOP_BAR_MENU",
        7: "DRAWER_MENU",
        8: "PROFILE_BOTTOM_MENU",
        9: "CHAT_INFO_MENU",
        10: "SEND_ACTION_MENU",
    }


class MenuItemData:
    """``self.add_menu_item(MenuItemData(menu_type=..., text=..., ...))``."""

    __slots__ = ("menu_type", "text", "subtext", "on_click", "icon", "priority",
                 "extra")

    #: Keys accepted by the Android SDK.  ``subtext`` is the grey second line
    #: under the title; hook_inspector passes it, so a missing parameter is a
    #: TypeError that kills the whole plugin at load time.
    _KNOWN = ("menu_type", "text", "subtext", "on_click", "icon", "priority")

    def __init__(self, menu_type: int = MenuItemType.MESSAGE_CONTEXT_MENU,
                 text: str = "", on_click=None, icon: str = None,
                 priority: int = 0, subtext: str = "", **extra) -> None:
        self.menu_type = menu_type
        self.text = text
        self.subtext = subtext
        self.on_click = on_click
        self.icon = icon
        self.priority = priority
        self.extra = extra
        if extra:
            # Keep the plugin loadable, but make the gap visible: an unknown
            # key usually means our shim is behind the SDK, and silently
            # dropping it would turn into "the feature just does not work".
            _warn_unknown_menu_key(type(self), extra)


_MENU_KEY_WARNED = set()


def _warn_unknown_menu_key(cls, extra) -> None:
    names = ",".join(sorted(extra))
    if names in _MENU_KEY_WARNED:
        return
    _MENU_KEY_WARNED.add(names)
    _write("W", "menu", "MenuItemData: неизвестные поля %s — шим отстаёт от SDK"
           % names)


# Handle -> MenuItemData for every registered entry, across all plugins.
#
# C++ keeps the item id in its own menu and calls back with that id; the
# on_click callable cannot be marshalled across the C boundary, so it stays
# on this side.  Keeping the registry here (rather than only on the plugin
# instance) is what lets the host fire a click after the owning instance was
# rebuilt by a reload.
_MENU_ITEMS: dict = {}


def list_menu_items() -> list:
    """All live menu entries as ``[{"handle", "menu_type", "text", "plugin_id"}]``."""
    rows = []
    for handle, item in list(_MENU_ITEMS.items()):
        owner = getattr(item, "_xuogram_plugin", None)
        rows.append({
            "handle": int(handle),
            "menu_type": int(getattr(item, "menu_type", 0) or 0),
            "text": str(getattr(item, "text", "")),
            "priority": int(getattr(item, "priority", 0) or 0),
            "plugin_id": str(getattr(owner, "__plugin_id__", "") or ""),
        })
    return rows


def fire_menu_item(handle) -> bool:
    """Run the click handler of a menu entry.  ``False`` if it is gone."""
    item = _MENU_ITEMS.get(handle)
    if item is None:
        return False
    callback = getattr(item, "on_click", None)
    if callback is None:
        return False
    try:
        callback(item)
    except Exception as error:  # noqa: BLE001 - a plugin must not kill the UI
        import traceback as _tb
        try:
            from java import log as _log
        except Exception:  # pragma: no cover - logging is best effort
            _log = None
        detail = "".join(_tb.format_exception_only(type(error), error)).strip()
        if _log is not None:
            _log.w("menu item %s failed: %s" % (handle, detail))
        else:  # pragma: no cover
            print("[xuogram] menu item %s failed: %s" % (handle, detail),
                  file=_sys.stderr)
    return True


# --------------------------------------------------------------------------- #
# Hook parameter object
# --------------------------------------------------------------------------- #

class HookParam:
    """Handed to ``before_/after_/replace_hooked_method``.

    ``thisObject`` is the C++ instance the method was called on, ``args`` is the
    (mutable) argument list and ``returnValue`` holds what the original method
    produced.  Object fields are reachable by plain attribute access.
    """

    __slots__ = ("thisObject", "args", "returnValue", "owner", "method", "arity",
                 "plugin_id", "depth")

    def __init__(self, thisObject=None, args=None, returnValue=None,
                 owner: str = "", method: str = "", arity: int = 0,
                 plugin_id: int = 0, depth: int = 0) -> None:
        self.thisObject = thisObject
        self.args = list(args) if args else []
        self.returnValue = returnValue
        self.owner = owner
        self.method = method
        self.arity = arity
        self.plugin_id = plugin_id
        self.depth = depth

    # PyPlugins/Xposed spell the result field differently depending on version.
    @property
    def result(self):
        return self.returnValue

    @result.setter
    def result(self, value) -> None:
        self.returnValue = value

    @property
    def obj(self):
        return self.thisObject

    # -- Java spellings ---------------------------------------------------- #
    # A fair number of plugins were written against the Java API, where every
    # getter is a method rather than a field.  Support both so the same plugin
    # file works unchanged.

    def getResult(self):  # noqa: N802
        return self.returnValue

    def setResult(self, value) -> None:  # noqa: N802
        self.returnValue = value

    def getThisObject(self):  # noqa: N802
        return self.thisObject

    def getArgs(self):  # noqa: N802
        return self.args

    def setArgs(self, args) -> None:  # noqa: N802
        self.args = list(args) if args else []

    def getOwner(self):  # noqa: N802
        return self.owner

    def getMethod(self):  # noqa: N802
        return self.method

    def getArity(self):  # noqa: N802
        return self.arity

    def getPluginId(self):  # noqa: N802
        return self.plugin_id

    def getDepth(self):  # noqa: N802
        return self.depth

    def __getattr__(self, name):
        """Java getter that is not listed above, e.g. ``getDisplayName()``.

        ``getFoo()`` returns ``param.foo`` when that attribute exists, and a
        callable that raises otherwise, so a plugin never dies on a missing
        convenience accessor.
        """
        if name.startswith("_") or not name.startswith("get"):
            raise AttributeError(name)
        field = name[3].lower() + name[4:]
        if field in self.__slots__:
            return getattr(self, field)
        return self._missing_getter(name)

    def _missing_getter(self, name):
        def _raise(*_args, **_kwargs):
            raise AttributeError(
                "HookParam has no %s() and no %s field"
                % (name, name[3].lower() + name[4:]))

        return _raise

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<HookParam %s.%s arity=%d>" % (self.owner, self.method,
                                               self.arity)


class MethodHook:
    """Base class for a hook object.

    The host instantiates ``type(hook)(before, after)`` for the subclass it was
    given, so subclasses that define their own ``__init__`` receive two
    positional arguments.  Subclasses that instead take a single object (the
    common ``def __init__(self, plugin)`` shape) are detected by arity and are
    called with no extra arguments.
    """

    def __init__(self, before=None, after=None) -> None:
        self.before = before
        self.after = after

    def before_hooked_method(self, param) -> None:
        pass

    def after_hooked_method(self, param) -> None:
        pass

    def replace_hooked_method(self, param):
        return None


class MethodReplacement(MethodHook):
    """A hook whose ``replace_hooked_method`` *is* the implementation."""


# --------------------------------------------------------------------------- #
# Settings storage
# --------------------------------------------------------------------------- #

class _Settings:
    """Tiny JSON-backed store under ``.plugins_xuogram/data_<plugin id>/``."""

    def __init__(self, plugin_id: str, directory: str = "") -> None:
        self._plugin_id = str(plugin_id or "plugin")
        self._directory = directory or ""
        self._values = {}
        self._lock = threading.RLock()
        self._loaded = False

    def _path(self):
        if not self._directory:
            return None
        try:
            os.makedirs(self._directory, exist_ok=True)
        except OSError:
            return None
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", self._plugin_id) or "plugin"
        return os.path.join(self._directory, "%s.json" % safe)

    def load(self) -> dict:
        with self._lock:
            if self._loaded:
                return self._values
            self._loaded = True
            path = self._path()
            if path and os.path.isfile(path):
                try:
                    import json
                    with open(path, "r", encoding="utf-8") as handle:
                        data = json.load(handle)
                    if isinstance(data, dict):
                        self._values = data
                except Exception:
                    self._values = {}
            return self._values

    def get(self, key, default=None):
        values = self.load()
        return values.get(key, default)

    def set(self, key, value) -> None:
        with self._lock:
            self.load()
            self._values[key] = value
            self._flush()

    def _flush(self) -> None:
        path = self._path()
        if not path:
            return
        try:
            import json
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(self._values, handle, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# BasePlugin
# --------------------------------------------------------------------------- #

class _HookAdapter:
    """Turns a ``MethodHook`` object into the callable the registry wants.

    The Android SDK hands the plugin's hook *object* to the host and the host
    calls the object's methods.  Our registry stores plain callables, so this
    adapter sits in between and also keeps the mapping from the handle the
    plugin holds to the several registry ids one hook object expands into.
    """

    __slots__ = ("hook", "before_id", "after_id", "replace_id", "plugin_id",
                 "errors", "guard")

    def __init__(self, hook, plugin_id: str) -> None:
        self.hook = hook
        self.before_id = 0
        self.after_id = 0
        self.replace_id = 0
        self.plugin_id = plugin_id
        self.errors = 0
        # A plugin that re-enters its own hook must not recurse forever.
        self.guard = threading.local()

    # -- phase dispatchers (called by the C++ registry) ------------------- #

    def _enter(self) -> bool:
        if getattr(self.guard, "busy", False):
            return False
        self.guard.busy = True
        return True

    def _leave(self) -> None:
        self.guard.busy = False

    def call_before(self, context) -> None:
        method = getattr(self.hook, "before_hooked_method", None)
        if method is None or not self._enter():
            return
        try:
            self._absorb(context, _to_result(method(context)))
        except Exception:                            # noqa: BLE001
            self._failed("before_hooked_method")
        finally:
            self._leave()

    def call_after(self, context) -> None:
        method = getattr(self.hook, "after_hooked_method", None)
        if method is None or not self._enter():
            return
        try:
            self._absorb(context, _to_result(method(context)))
        except Exception:                            # noqa: BLE001
            self._failed("after_hooked_method")
        finally:
            self._leave()

    def call_replace(self, context):
        method = getattr(self.hook, "replace_hooked_method", None)
        if method is None:
            return getattr(context, "return_value", None)
        if not self._enter():
            return getattr(context, "return_value", None)
        try:
            result = method(context)
            strategy = getattr(result, "strategy", None)
            if strategy == HookStrategy.CANCEL:
                context.cancel()
            elif strategy == HookStrategy.MODIFY:
                _warn_once(self, "MODIFY",
                           "HookStrategy.MODIFY cannot rewrite C++ arguments; "
                           "the original arguments are passed through")
            elif strategy == HookStrategy.RETURN:
                context.skip()
                _warn_once(self, "RETURN",
                           "HookStrategy.RETURN is not supported yet; the "
                           "replacement ran but its value is discarded")
            return result
        except Exception:                            # noqa: BLE001
            self._failed("replace_hooked_method")
            return None
        finally:
            self._leave()

    def _absorb(self, context, result) -> None:
        """Translate a returned :class:`HookResult` into context state."""
        if result is None or not isinstance(result, HookResult):
            return
        strategy = getattr(result, "strategy", HookStrategy.CONTINUE)
        if strategy == HookStrategy.CANCEL:
            context.cancel()
        elif strategy == HookStrategy.MODIFY:
            _warn_once(self, "MODIFY",
                       "HookStrategy.MODIFY cannot rewrite C++ arguments; "
                       "the original arguments are passed through")
        elif strategy == HookStrategy.RETURN:
            _warn_once(self, "RETURN",
                       "HookStrategy.RETURN is not supported yet; the "
                       "original method still runs")

    def _failed(self, where: str) -> None:
        self.errors += 1
        message = traceback.format_exc().strip()
        if self.errors <= 5:
            _write("E", self.plugin_id or "plugin",
                   "%s raised in %s\n%s" % (type(self.hook).__name__, where,
                                            message))
        elif self.errors == 6:
            _write("E", self.plugin_id or "plugin",
                   "%s keeps raising in %s; further reports suppressed"
                   % (type(self.hook).__name__, where))


def _to_result(value):
    """A hook may return a HookResult or plain None; both are fine."""
    return value if isinstance(value, HookResult) else None


_WARNED = set()


def _warn_once(adapter, key: str, message: str) -> None:
    """Report an unsupported feature once per plugin, not once per call."""
    marker = (id(adapter), key)
    if marker in _WARNED:
        return
    _WARNED.add(marker)
    _write("W", adapter.plugin_id or "plugin", message)


class BasePlugin:
    """Inherit from this, implement ``on_plugin_load`` and you have a plugin."""

    #: Filled in by the loader before ``on_plugin_load`` runs.
    __plugin_id__ = ""
    __plugin_name__ = ""
    __plugin_dir__ = ""
    __context__ = None

    def __init__(self) -> None:
        self._hooks = []              # facade handles handed out to the plugin
        self._groups = {}             # facade handle -> [registry ids]
        self._adapters = []           # adapters, kept alive for the registry
        self._menu_items = {}
        self._listeners = []
        self._settings = _Settings(type(self).__plugin_id__,
                                   type(self).__plugin_dir__)
        self._logger = logger_for(type(self).__name__)

    # -- logging ---------------------------------------------------------- #

    def log(self, message) -> None:
        self._logger(message)

    # -- wiring done by plugin_manager ------------------------------------- #

    def attach(self, plugin_id: str, plugin_name: str, context=None) -> None:
        """Called by the loader before ``on_plugin_load``.  Not for plugins."""
        cls = type(self)
        cls.__plugin_id__ = str(plugin_id or "")
        cls.__plugin_name__ = str(plugin_name or "")
        cls.__plugin_dir__ = file_utils.get_files_dir(cls.__plugin_id__)
        cls.__context__ = context
        self._settings = _Settings(cls.__plugin_id__, cls.__plugin_dir__)
        self._logger = logger_for(cls.__plugin_name__ or cls.__plugin_id__
                                  or type(self).__name__)

    def _unbind(self) -> None:
        """Drop everything this plugin registered with the host."""
        self.remove_all_hooks()
        for handle in list(self._menu_items):
            _MENU_ITEMS.pop(handle, None)
        self._menu_items.clear()
        self._listeners = []
        self._adapters = []

    # -- lifecycle -------------------------------------------------------- #

    def on_plugin_load(self) -> None:
        """Called once after the plugin is constructed.  Install hooks here."""

    def on_plugin_unload(self) -> None:
        """Called before the plugin is torn down.  Remove hooks here."""

    def on_plugin_loaded(self) -> None:
        """Optional: runs after ``on_plugin_load`` has completed."""

    def on_plugin_unloaded(self) -> None:
        """Optional: runs after ``on_plugin_unload`` has completed."""

    def on_plugin_enable(self) -> None:
        """Optional: the user re-enabled this plugin."""

    def on_plugin_disable(self) -> None:
        """Optional: the user disabled this plugin; hooks are about to go."""

    def create_settings(self):
        """Return a list of ``ui.settings`` widgets, or ``None``/``[]``."""

    def setup_hooks(self) -> None:
        """Optional: alternative place to install hooks."""

    def on_new_messages(self, account: int, args) -> None:
        """Called for every incoming message batch."""

    def on_send_message_hook(self, account: int, params):
        """Return a :class:`HookResult` to intercept an outgoing message."""

    # -- outgoing / incoming message opt-in --------------------------------- #

    def add_on_send_message_hook(self) -> None:
        """Start receiving :meth:`on_send_message_hook` for outgoing messages.

        The Android client only calls ``on_send_message_hook`` for plugins that
        asked for it, which is what this does.  The host calls
        :func:`dispatch_send_message` when the user presses Send.
        """
        _SEND_HOOKS.append(self)
        self._logger.d("subscribed to outgoing messages")

    def remove_on_send_message_hook(self) -> None:
        """Undo :meth:`add_on_send_message_hook`."""
        try:
            _SEND_HOOKS.remove(self)
        except ValueError:
            pass

    def add_on_new_messages_hook(self) -> None:
        """Start receiving :meth:`on_new_messages`."""
        _NEW_MESSAGE_HOOKS.append(self)

    def remove_on_new_messages_hook(self) -> None:
        try:
            _NEW_MESSAGE_HOOKS.remove(self)
        except ValueError:
            pass

    # -- hooking ---------------------------------------------------------- #

    @staticmethod
    def _owner_of(clazz) -> str:
        if clazz is None:
            return ""
        if isinstance(clazz, str):
            return clazz
        for attr in ("__telegram__", "__class_name__", "__name__"):
            value = getattr(clazz, attr, None)
            if isinstance(value, str) and value:
                return value
        name = getattr(clazz, "__name__", None)
        return name if isinstance(name, str) else str(clazz)

    def _register(self, owner: str, method: str, adapter, phase: str,
                  order: int, arity: int) -> int:
        native = _require_native()
        return int(native.add_hook(
            owner=owner,
            method=str(method),
            arity=int(arity),
            phase=phase,
            order=int(order),
            callable=getattr(adapter, "call_%s" % phase),
            self=self,
        ) or 0)

    def _hook(self, clazz, method_name, hook, order: int, arity: int,
              *, want_before: bool = True, want_after: bool = True,
              want_replace: bool = False) -> int:
        """Register ``hook`` and return one handle covering every phase.

        A plain callable is treated as a before-hook.  A ``MethodHook`` object
        expands into one registry entry per phase it actually implements, and
        the handle returned removes all of them.
        """
        native = _require_native()
        owner = self._owner_of(clazz)
        method = str(method_name)
        if not owner or not method:
            self._logger.w("ignored hook with empty target %r.%r"
                           % (owner, method))
            return 0

        if not hasattr(hook, "before_hooked_method") and \
                not hasattr(hook, "after_hooked_method") and \
                not hasattr(hook, "replace_hooked_method"):
            # A bare callable — the simplest shape a plugin can use.
            ids = []
            handle = int(native.add_hook(owner=owner, method=method,
                                         arity=int(arity), phase="before",
                                         order=int(order), callable=hook,
                                         self=self) or 0)
            if handle:
                ids.append(handle)
            if not ids:
                return 0
            self._hooks.append(ids[0])
            self._groups[ids[0]] = ids
            return ids[0]

        adapter = _HookAdapter(hook, type(self).__plugin_id__)
        self._adapters.append(adapter)
        ids = []
        if want_before and hasattr(hook, "before_hooked_method"):
            handle = self._register(owner, method, adapter, "before", order,
                                    arity)
            if handle:
                ids.append(handle)
                adapter.before_id = handle
        if want_after and hasattr(hook, "after_hooked_method"):
            handle = self._register(owner, method, adapter, "after", order,
                                    arity)
            if handle:
                ids.append(handle)
                adapter.after_id = handle
        if want_replace and hasattr(hook, "replace_hooked_method"):
            handle = self._register(owner, method, adapter, "replace", order,
                                    arity)
            if handle:
                ids.append(handle)
                adapter.replace_id = handle

        if not ids:
            self._logger.w("%s.%s: hook object implements none of the phases"
                           % (owner, method))
            return 0

        facade = ids[0]
        self._hooks.append(facade)
        self._groups[facade] = ids
        return facade

    def hook_method(self, clazz, method_name, hook=None, arity: int = ANY_ARITY,
                    order: int = _DEFAULT_ORDER) -> int:
        """Hook one method.  Returns a handle for :meth:`unhook_method`."""
        return self._hook(clazz, method_name, hook, order, arity,
                          want_after=False)

    def hook_all_methods(self, clazz, method_name, hook=None,
                         order: int = _DEFAULT_ORDER) -> list:
        """Hook every overload of ``method_name``.  Returns a list of handles.

        The desktop client has no overload table, so this is one wildcard
        registration that matches any arity — the honest equivalent of
        "hook them all".
        """
        handle = self._hook(clazz, method_name, hook, order, ANY_ARITY)
        return [handle] if handle else []

    def hook_after(self, clazz, method_name, hook=None, arity: int = ANY_ARITY,
                   order: int = _DEFAULT_ORDER) -> int:
        return self._hook(clazz, method_name, hook, order, arity,
                          want_before=False)

    def hook_replace(self, clazz, method_name, hook=None, arity: int = ANY_ARITY,
                     order: int = _DEFAULT_ORDER) -> int:
        return self._hook(clazz, method_name, hook, order, arity,
                          want_before=False, want_after=False,
                          want_replace=True)

    def unhook_method(self, handle) -> bool:
        """Remove one hook.  Safe to call twice and safe on stale handles."""
        native = _require_native()
        if handle is None:
            return False
        try:
            handle = int(handle)
        except (TypeError, ValueError):
            return False

        ids = self._groups.pop(handle, [handle])
        if handle in self._hooks:
            self._hooks.remove(handle)
        removed = False
        for hook_id in ids:
            try:
                if native.remove_hook(hook_id):
                    removed = True
            except Exception:                        # noqa: BLE001
                self._logger.e("unhook failed: %r"
                               % (traceback.format_exc(),))
        return removed

    def remove_all_hooks(self) -> None:
        for handle in list(self._hooks):
            self.unhook_method(handle)
        self._hooks = []
        self._groups = {}

    # -- menu ------------------------------------------------------------- #

    def add_menu_item(self, item: MenuItemData):
        """Register a context-menu entry.  Returns a handle or ``None``."""
        native = _require_native()
        if native is None or not hasattr(native, "add_menu_item"):
            self._logger.w("context menus are not available in this build")
            return None
        handle = native.add_menu_item(
            menu_type=int(getattr(item, "menu_type", 0)),
            text=str(getattr(item, "text", "")),
            icon=getattr(item, "icon", None),
            plugin_id=self.__class__.__plugin_id__,
        )
        if handle:
            self._menu_items[handle] = item
            _MENU_ITEMS[handle] = item
        return handle

    def remove_menu_item(self, handle) -> bool:
        native = _require_native()
        item = self._menu_items.pop(handle, None)
        _MENU_ITEMS.pop(handle, None)
        if item is None or native is None:
            return False
        if not hasattr(native, "remove_menu_item"):
            return False
        return bool(native.remove_menu_item(handle))

    # -- settings --------------------------------------------------------- #

    def get_setting(self, key, default=None):
        return self._settings.get(key, default)

    def set_setting(self, key, value, reload_settings: bool = False) -> None:
        """Store a setting.

        ``reload_settings`` is the third parameter of the real API and is
        called by nine shipped plugins (AutoOtVet.plugin:159/301/319/325/351/
        385, hook_inspector.plugin:1365/2018, songlinker.plugin:497).  Each of
        them wraps the call in a bare ``except``, so without this parameter the
        TypeError was swallowed and the setting silently stopped saving.
        """
        self._settings.set(key, value)
        if reload_settings and hasattr(self, "reload_settings"):
            self.reload_settings()

    # -- notifications ---------------------------------------------------- #

    def register_listener(self, event=None, callback=None) -> None:
        """Subscribe to a host event.  ``event`` may be a string or an int."""
        native = _require_native()
        if native is None or not hasattr(native, "add_listener"):
            self._logger.w("host listeners are not available in this build")
            return
        self._listeners.append(native.add_listener(
            str(event) if event is not None else "",
            callback,
            self.__class__.__plugin_id__,
        ))

    def unregister_listener(self, handle) -> None:
        native = _require_native()
        if handle in self._listeners:
            self._listeners.remove(handle)
        if native is not None and hasattr(native, "remove_listener"):
            native.remove_listener(handle)

    # -- host helpers ----------------------------------------------------- #

    @property
    def app_version(self) -> str:
        return _native.app_version() if _native else "unknown"

    @property
    def plugin_id(self) -> str:
        return type(self).__plugin_id__

    @property
    def plugin_name(self) -> str:
        return type(self).__plugin_name__

    @property
    def data_path(self) -> str:
        """This plugin's own folder inside ``.plugins_xuogram``."""
        directory = type(self).__plugin_dir__
        if directory:
            return directory
        return file_utils.get_files_dir(type(self).__plugin_id__)

    @property
    def context(self):
        """The :class:`plugin_manager.PluginContext` handed to this plugin."""
        return type(self).__context__

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<%s id=%r>" % (type(self).__name__,
                               type(self).__plugin_id__)


# --------------------------------------------------------------------------- #
# Host -> plugin dispatch for the two opt-in message callbacks
# --------------------------------------------------------------------------- #

#: Plugins that asked for outgoing-message interception.
_SEND_HOOKS: list = []
#: Plugins that asked for incoming messages.
_NEW_MESSAGE_HOOKS: list = []


def dispatch_send_message(account: int, params):
    """Run every subscriber's :meth:`BasePlugin.on_send_message_hook`.

    Returns the first non-``CONTINUE`` :class:`HookResult`, or ``None`` when
    the message may be sent unchanged.  A plugin that raises is reported and
    skipped — one bad plugin must not block a message the user typed.
    """
    for plugin in list(_SEND_HOOKS):
        handler = getattr(plugin, "on_send_message_hook", None)
        if handler is None:
            continue
        try:
            result = handler(account, params)
        except Exception:                            # noqa: BLE001
            plugin._logger.e("on_send_message_hook failed\n%s"
                             % traceback.format_exc())
            continue
        if result is None:
            continue
        strategy = getattr(result, "strategy", HookStrategy.CONTINUE)
        if strategy in (HookStrategy.CANCEL, HookStrategy.RETURN):
            return result
        if strategy == HookStrategy.MODIFY:
            return result
    return None


def dispatch_new_messages(account: int, args) -> None:
    """Notify every subscriber of incoming messages.  Never raises."""
    for plugin in list(_NEW_MESSAGE_HOOKS):
        handler = getattr(plugin, "on_new_messages", None)
        if handler is None:
            continue
        try:
            handler(account, args)
        except Exception:                            # noqa: BLE001
            plugin._logger.e("on_new_messages failed\n%s"
                             % traceback.format_exc())


def _forget(plugin) -> None:
    """Drop ``plugin`` from both callback lists (used when unloading)."""
    for registry in (_SEND_HOOKS, _NEW_MESSAGE_HOOKS):
        try:
            registry.remove(plugin)
        except ValueError:
            pass
