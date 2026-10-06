"""``plugin_manager`` — discovers, loads and unloads ``.plugin`` files.

A ``.plugin`` file is an ordinary Python source file with an unusual extension
that defines a subclass of :class:`base_plugin.BasePlugin` plus a block of
module-level metadata::

    __id__ = "my_plugin"
    __name__ = "My Plugin"

    class MyPlugin(BasePlugin):
        def on_plugin_load(self):
            self.hook_method("ChatPage", "key_action_processed", MyHook())

        def create_settings(self):
            from ui.settings import SimpleSettingFactory as S
            return [S.header("Options"), S.switch("Enabled", "enabled", True)]

The class name is not constrained — anything derived from ``BasePlugin`` and
defined in the file is accepted, which is what the existing plugin ecosystem
expects.

Loading is deliberately forgiving about lifecycle signatures: a plugin may
define ``on_plugin_load(self)`` or ``on_plugin_load(self, context)``, and both
work.  Everything is confined to ``.plugins_xuogram``.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
import traceback

import base_plugin as _base_plugin
import file_utils

__all__ = [
    "PluginInfo",
    "LoadedPlugin",
    "PluginContext",
    "PluginManager",
    "read_metadata",
    "manager",
]

PLUGIN_EXTENSION = ".plugin"

#: Wrappers of sandbox.install() are global to the process; installing them
#: once is enough, a second PluginManager only moves the root.
_sandbox_installed = False

#: Metadata read from a file without executing any of its code.
METADATA_KEYS = ("__id__", "__name__", "__description__", "__author__",
                 "__version__", "__min_version__", "__app_version__",
                 "__icon__", "__requirements__")

_META_RE = re.compile(
    r"^\s*(" + "|".join(re.escape(key) for key in METADATA_KEYS) + r")\s*=\s*"
    r"""(['"])(.*?)\2""",
    re.MULTILINE | re.DOTALL)


# --------------------------------------------------------------------------- #
# Description of a plugin file
# --------------------------------------------------------------------------- #

class PluginInfo:
    """What we know about a plugin *before* running any of its code."""

    __slots__ = ("path", "plugin_id", "name", "description", "author",
                 "version", "min_version", "app_version", "icon",
                 "requirements")

    def __init__(self, path: str) -> None:
        self.path = path
        self.plugin_id = ""
        self.name = ""
        self.description = ""
        self.author = ""
        self.version = ""
        self.min_version = ""
        self.app_version = ""
        self.icon = ""
        self.requirements = ""

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<PluginInfo %r %r>" % (self.plugin_id or "?", self.path)


def read_metadata(path: str) -> PluginInfo:
    """Scan a ``.plugin`` file for its metadata — no code is executed."""
    info = PluginInfo(path)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            source = handle.read()
    except OSError as exc:
        info.description = "cannot read file: %s" % exc
        return info

    found = {}
    for key, _quote, value in _META_RE.findall(source):
        found.setdefault(key, value.strip())

    info.plugin_id = found.get("__id__", "")
    info.name = found.get("__name__", "") or info.plugin_id
    info.description = found.get("__description__", "")
    info.author = found.get("__author__", "")
    info.version = found.get("__version__", "")
    info.min_version = found.get("__min_version__", "")
    info.app_version = found.get("__app_version__", "")
    info.icon = found.get("__icon__", "")
    info.requirements = found.get("__requirements__", "")

    if not info.plugin_id:
        info.plugin_id = os.path.splitext(os.path.basename(path))[0]
    return info


# --------------------------------------------------------------------------- #
# Runtime objects
# --------------------------------------------------------------------------- #

class PluginContext:
    """Passed to ``on_plugin_load(self, context)`` when the plugin wants it.

    The Android signature hands over an ``android.content.Context``.  Here the
    object carries what a desktop plugin actually needs — paths and the client
    version — and mirrors the few Android method names that read naturally.
    """

    __slots__ = ("_plugin", "app_version")

    def __init__(self, plugin: "LoadedPlugin", app_version: str = "") -> None:
        self._plugin = plugin
        self.app_version = app_version

    # Android-shaped helpers ---------------------------------------------- #

    def getCacheDir(self):
        """``java.io.File`` for the plugin's scratch space."""
        from java.io import File
        return File(self.cache_dir())

    def getFilesDir(self):
        from java.io import File
        return File(self.data_dir())

    def getPackageName(self) -> str:
        return "org.telegram.messenger"

    def get_app(self):
        return self

    # xuogram-specific --------------------------------------------------- #

    @property
    def plugin_id(self) -> str:
        return self._plugin.info.plugin_id

    def data_dir(self) -> str:
        return file_utils.get_files_dir(self._plugin.info.plugin_id)

    def cache_dir(self) -> str:
        path = os.path.join(self.data_dir(), "cache")
        file_utils.ensure_dir_exists(path)
        return path


class LoadedPlugin:
    """A plugin that is currently running."""

    __slots__ = ("info", "module", "instance", "enabled", "error",
                 "load_time_ms")

    def __init__(self, info: PluginInfo) -> None:
        self.info = info
        self.module = None
        self.instance = None
        self.enabled = False
        self.error = ""
        self.load_time_ms = 0.0

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<LoadedPlugin %r enabled=%s>" % (self.info.plugin_id,
                                                 self.enabled)


class PluginError(Exception):
    """A plugin could not be loaded or raised while loading."""


# --------------------------------------------------------------------------- #
# The manager
# --------------------------------------------------------------------------- #

class PluginManager:
    """Owns the plugin set: discovery, loading, unloading, toggling."""

    def __init__(self, plugins_dir: str = None) -> None:
        self.plugins_dir = plugins_dir or file_utils.get_plugins_dir()
        self.plugins = {}            # plugin_id -> LoadedPlugin
        self.order = []              # plugin ids, in discovery order
        self.context = None          # set by the host
        #: <plugins>/site-packages - where ``__requirements__`` are installed.
        self.site_packages = os.path.join(self.plugins_dir, "site-packages")
        self._installed_requirements = set()

    # -- third-party requirements ------------------------------------------ #

    def _ensure_site_packages_on_path(self) -> str:
        """Put our own ``site-packages`` first, create it on demand."""
        os.makedirs(self.site_packages, exist_ok=True)
        if self.site_packages not in sys.path:
            sys.path.insert(0, self.site_packages)
        return self.site_packages

    def _install_sandbox(self) -> None:
        """Confine plugin writes to the plugins folder.

        Wrappers are installed once, before the first plugin is imported.
        This is a guard rail against accidents, not a security boundary:
        see the module docstring of :mod:`sandbox`.
        """
        global _sandbox_installed
        if _sandbox_installed:
            return
        try:
            import sandbox
        except ImportError:          # runtime shipped without the guard rail
            return
        try:
            sandbox.install(self.plugins_dir)
            _sandbox_installed = True
        except Exception as exc:     # noqa: BLE001 - never block loading
            print("[xuogram] sandbox disabled: %s" % exc)

    def install_requirements(self, info: "PluginInfo") -> str:
        """Install ``__requirements__`` into the plugins folder.

        Pip is the only supported installer and it writes **only** under
        ``<plugins>/site-packages`` with ``--target``, so a plugin cannot
        install anything into the client or the system Python.  Returns the
        log on success, or ``""`` when there was nothing to do; raises
        :class:`PluginError` when pip fails.
        """
        spec = (info.requirements or "").strip()
        if not spec:
            return ""
        if spec in self._installed_requirements:
            return ""

        self._ensure_site_packages_on_path()
        command = [sys.executable, "-m", "pip", "install",
                   "--target", self.site_packages,
                   "--upgrade", "--disable-pip-version-check", "--no-input"]
        command.extend(spec.split())
        print("[xuogram] %s requirements: %s" % (info.plugin_id, spec))
        try:
            finished = subprocess.run(command, capture_output=True, text=True,
                                      timeout=600)
        except (OSError, subprocess.SubprocessError) as exc:
            raise PluginError("%s: cannot install %r (%s)"
                              % (info.plugin_id, spec, exc)) from exc
        if finished.returncode != 0:
            raise PluginError("%s: pip failed for %r\n%s"
                              % (info.plugin_id, spec,
                                 (finished.stderr or finished.stdout or "")[-800:]))
        self._installed_requirements.add(spec)
        importlib.invalidate_caches()
        return (finished.stdout or "").strip()

    # -- discovery -------------------------------------------------------- #

    def discover(self):
        """Every ``.plugin`` file in the plugins folder, sorted by name."""
        found = []
        try:
            names = sorted(os.listdir(self.plugins_dir))
        except OSError:
            return found
        for name in names:
            if not name.endswith(PLUGIN_EXTENSION):
                continue
            path = os.path.join(self.plugins_dir, name)
            if os.path.isfile(path):
                found.append(read_metadata(path))
        return found

    # -- loading ---------------------------------------------------------- #

    def load(self, info_or_path, app_version: str = ""):
        """Load one plugin.  Raises :class:`PluginError` on failure."""
        info = (info_or_path if isinstance(info_or_path, PluginInfo)
                else read_metadata(str(info_or_path)))

        if info.plugin_id in self.plugins:
            self.unload(info.plugin_id)

        self.install_requirements(info)
        self._ensure_site_packages_on_path()
        self._install_sandbox()

        module, module_name = self._import_file(info)
        klass = self._find_plugin_class(module, module_name, info)

        instance = klass()
        loaded = LoadedPlugin(info)
        loaded.module = module
        loaded.instance = instance

        context = PluginContext(loaded, app_version)
        self.plugins[info.plugin_id] = loaded
        if info.plugin_id not in self.order:
            self.order.append(info.plugin_id)

        try:
            instance.attach(info.plugin_id, info.name, context)
            self._arm_setup_hooks(instance)
            self._call_lifecycle(instance, "on_plugin_load", context)
            self._call_lifecycle(instance, "on_plugin_loaded", context)
            self._disarm_setup_hooks(instance)
        except Exception as exc:                      # noqa: BLE001
            loaded.error = "%s: %s" % (type(exc).__name__, exc)
            self._traceback(loaded)
            self.unload(info.plugin_id)
            raise PluginError("%s failed to load: %s" % (info.plugin_id,
                                                         loaded.error)) from exc

        loaded.enabled = True
        return loaded

    def _import_file(self, info: PluginInfo):
        """Execute a ``.plugin`` file as a module.

        ``SourceFileLoader`` is used directly because the extension is not a
        Python one, so ``spec_from_file_location`` would find no loader.
        """
        module_name = "xuogram_plugin_%s" % re.sub(
            r"\W", "_", info.plugin_id or "unnamed")
        # A reload must not see the previous version of the file.
        for stale in (module_name,):
            sys.modules.pop(stale, None)

        loader = importlib.machinery.SourceFileLoader(module_name, info.path)
        spec = importlib.util.spec_from_loader(module_name, loader)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            loader.exec_module(module)
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
        # The real module name is returned alongside the module: a plugin
        # may reassign ``__name__`` while executing, and once it does,
        # ``module.__name__`` no longer identifies where a class came from.
        return module, module_name

    @staticmethod
    def _find_plugin_class(module, module_name: str, info: PluginInfo):
        # A plugin file usually reassigns ``__name__`` to a human readable
        # title ("AutoOtVet") before it declares its class, and CPython's
        # 3-argument type() copies the creating frame's ``__name__`` into
        # ``__module__``.  So the classes defined here carry the renamed
        # value, not the loader's module name, and both have to be accepted.
        own_names = {module_name, getattr(module, "__name__", None)}
        candidates = [
            value for value in vars(module).values()
            if inspect.isclass(value)
            and issubclass(value, _base_plugin.BasePlugin)
            and value is not _base_plugin.BasePlugin
            and getattr(value, "__module__", None) in own_names
        ]
        if not candidates:
            raise PluginError(
                "%s defines no class inheriting from BasePlugin" % info.path)
        if len(candidates) == 1:
            return candidates[0]

        # A plugin file may import its implementation from a helper
        # package (kangel_plugins_manager pulls kangelpluginsmanager in).
        # Because that package reassigns ``__name__`` to the very same
        # string, its class also passes the filter above -- both were
        # created in a frame whose ``__name__`` was "Kangel Plugins
        # Manager".  Prefer the most derived candidate: the leaf is the
        # class this file defines, the imported one is its base.
        leaves = [
            candidate for candidate in candidates
            if not any(other is not candidate and issubclass(other, candidate)
                       for other in candidates)
        ]
        if len(leaves) == 1:
            return leaves[0]
        candidates = leaves

        # Several classes: prefer one that matches the plugin id or name.
        wanted = {re.sub(r"\W", "", info.plugin_id).lower(),
                  re.sub(r"\W", "", info.name).lower()}
        for candidate in candidates:
            if re.sub(r"\W", "", candidate.__name__).lower() in wanted:
                return candidate
        for candidate in candidates:
            if candidate.__name__.lower() == "plugin":
                return candidate
        raise PluginError(
            "%s defines several plugin classes (%s) and none matches __id__; "
            "name the class after the plugin id or call it Plugin"
            % (info.path, ", ".join(c.__name__ for c in candidates)))

    @staticmethod
    def _arm_setup_hooks(instance) -> None:
        """Wrap ``setup_hooks`` so we can tell whether the plugin called it.

        Half the plugins in the wild install their hooks from
        ``on_plugin_load`` and also define ``setup_hooks``; calling the latter
        a second time double-registers everything.  A few others ``return``
        early from ``on_plugin_load`` and rely on the framework to call
        ``setup_hooks`` for them.  Counting the calls is the only way to
        satisfy both without guessing.
        """
        original = getattr(instance, "setup_hooks", None)
        if not callable(original):
            return

        counter = [0]

        def counted(*args, **kwargs):
            counter[0] += 1
            return original(*args, **kwargs)

        counted.__xuogram_original__ = original
        counted.__xuogram_counter__ = counter
        try:
            instance.setup_hooks = counted
        except AttributeError:                        # __slots__ plugin
            return
        instance.__dict__.setdefault("__xuogram_setup_hooks__", counted)

    @staticmethod
    def _disarm_setup_hooks(instance) -> None:
        """Call ``setup_hooks`` only if the plugin never called it itself."""
        counted = getattr(instance, "setup_hooks", None)
        original = getattr(counted, "__xuogram_original__", None)
        if original is None:
            return
        counter = counted.__xuogram_counter__
        try:
            del instance.__dict__["setup_hooks"]
        except (AttributeError, KeyError):
            pass
        instance.__dict__.pop("__xuogram_setup_hooks__", None)
        if counter[0] == 0:
            PluginManager._call_lifecycle(instance, "setup_hooks", None)

    @staticmethod
    def _call_lifecycle(instance, method_name: str,
                        context: PluginContext = None):
        """Call a lifecycle hook, passing the context only if it is accepted."""
        method = getattr(instance, method_name, None)
        if not callable(method):
            return
        try:
            signature = inspect.signature(method)
            wants_context = context is not None and len(signature.parameters) > 0
        except (TypeError, ValueError):
            wants_context = context is not None
        try:
            method(context) if wants_context else method()
        except TypeError:
            # Signature introspection lied (C function, *args, decorator).
            try:
                method()
            except TypeError:
                method(context)

    @staticmethod
    def _traceback(loaded: LoadedPlugin) -> None:
        message = traceback.format_exc().strip()
        if message:
            print("[xuogram] %s\n%s" % (loaded.info.plugin_id, message))

    # -- unloading -------------------------------------------------------- #

    def unload(self, plugin_id: str) -> bool:
        """Stop a plugin: lifecycle hook first, then hooks, then the module."""
        loaded = self.plugins.get(plugin_id)
        if loaded is None:
            return False

        for name in ("on_plugin_unload", "on_plugin_unloaded"):
            try:
                self._call_lifecycle(loaded.instance, name, None)
            except Exception:                        # noqa: BLE001
                print("[xuogram] %s raised in %s\n%s"
                      % (plugin_id, name, traceback.format_exc()))

        instance = loaded.instance
        if instance is not None:
            try:
                instance._unbind()
            except Exception:                        # noqa: BLE001
                print("[xuogram] %s failed to remove hooks\n%s"
                      % (plugin_id, traceback.format_exc()))
            try:
                _base_plugin._forget(instance)
            except Exception:                        # noqa: BLE001
                pass
        module = loaded.module
        if module is not None:
            sys.modules.pop(getattr(module, "__name__", ""), None)
            # Break instance -> class -> instance cycles so repeated
            # load/unload stays stable.  A class ``__dict__`` is a read-only
            # mappingproxy, so clear the *instances* we can reach, never the
            # class dictionary itself.
            for value in list(vars(module).values()):
                if inspect.isclass(value) and \
                        value.__module__ == module.__name__:
                    for instance in list(value.__dict__.get("_instances", ())):
                        try:
                            instance.__dict__.clear()
                        except Exception:            # noqa: BLE001
                            pass

        self.plugins.pop(plugin_id, None)
        if plugin_id in self.order:
            self.order.remove(plugin_id)
        return True

    def unload_all(self) -> None:
        for plugin_id in list(self.order):
            self.unload(plugin_id)

    # -- toggling --------------------------------------------------------- #

    def set_enabled(self, plugin_id: str, enabled: bool) -> bool:
        """Enable or disable a plugin; enabling reloads it from disk."""
        if enabled:
            if plugin_id in self.plugins:
                self.plugins[plugin_id].enabled = True
                self._call_lifecycle(self.plugins[plugin_id].instance,
                                     "on_plugin_enable", None)
                return True
            for info in self.discover():
                if info.plugin_id == plugin_id:
                    self.load(info)
                    return True
            return False

        loaded = self.plugins.get(plugin_id)
        if loaded is None:
            return False
        loaded.enabled = False
        self._call_lifecycle(loaded.instance, "on_plugin_disable", None)
        self.unload(plugin_id)
        return True

    def is_enabled(self, plugin_id: str) -> bool:
        loaded = self.plugins.get(plugin_id)
        return bool(loaded and loaded.enabled)

    def reload(self, plugin_id: str, app_version: str = "") -> bool:
        """Unload and load one plugin again, picking up the edited file.

        Returns ``True`` when the plugin is loaded and enabled afterwards.
        A plugin that fails to load is left unloaded, and its error is kept
        in :meth:`summary` exactly like a first-time failure.
        """
        info = next((i for i in self.discover() if i.plugin_id == plugin_id),
                    None)
        if info is None:
            return False
        self.unload(plugin_id)
        try:
            self.load(info, app_version)
        except PluginError as exc:
            print("[xuogram] plugin %s reload failed: %s"
                  % (plugin_id, exc))
            return False
        return self.is_enabled(plugin_id)

    # -- bulk ------------------------------------------------------------- #

    def load_all(self, app_version: str = "") -> list:
        """Load every plugin in the folder; failures are logged, not fatal."""
        loaded, failed = [], []
        for info in self.discover():
            try:
                loaded.append(self.load(info, app_version))
            except PluginError as exc:
                failed.append({"id": info.plugin_id, "error": str(exc)})
                print("[xuogram] plugin %s not loaded: %s"
                      % (info.plugin_id, exc))
        return loaded

    def summary(self) -> str:
        return json.dumps({
            "plugins_dir": self.plugins_dir,
            "available": [info.plugin_id for info in self.discover()],
            "loaded": [pid for pid in self.order if self.is_enabled(pid)],
            "failed": {pid: self.plugins[pid].error
                       for pid in self.plugins if self.plugins[pid].error},
        }, ensure_ascii=False, indent=2)

    # -- settings --------------------------------------------------------- #

    def open_settings(self, plugin_id: int) -> bool:
        """Ask a plugin for its settings page and hand it to the host.

        The rows ``create_settings()`` returns carry live Python callbacks, so
        they cannot be serialised.  ``settings_model`` keeps them alive in a
        registry and hands C++ plain scalars instead; this method is the entry
        point the native bridge calls.
        """
        import settings_model

        page = settings_model.build_page(plugin_id)
        if page is None:
            print("[xuogram] %s has no settings page" % plugin_id)
            return False
        if not page["rows"]:
            # An empty list is how a plugin says "nothing to configure here";
            # it is not an error, so the host just does not show a page.
            return False
        try:
            settings_model.publish(page)
        except Exception as exc:                     # noqa: BLE001
            print("[xuogram] settings for %s failed: %s" % (plugin_id, exc))
            return False
        return True


#: Process-wide manager.  The host keeps this same object for the whole run.
manager = PluginManager()
