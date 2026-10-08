"""Desktop compatibility shim for ``android.content``.

:class:`Intent` and :class:`SharedPreferences` are real, useful
implementations - plugins store their settings in a shared preferences file and
pass intents between their own components, and both work fine on the desktop
without an Android framework.  :class:`Context` is the shim the host hands to
plugins and exposes the pieces of Android context that translate.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "Context",
    "Intent",
    "SharedPreferences",
    "ClipData",
    "ClipboardManager",
    "ComponentName",
    "ClassNotFoundException",
    "UnsupportedOperation",
]


class ClipboardManager:
    """``android.content.ClipboardManager`` - the system clipboard.

    Telegram Desktop owns the real clipboard, so xuogram keeps a per-process
    one: a plugin that copies and pastes inside the same plugin session works,
    and nothing pretends the OS clipboard was touched.
    """

    #: Process-wide clipboard, matching Android's single system clipboard.
    _primary_clip = None

    def __init__(self, context=None):
        self._context = context

    # -- primary clip ------------------------------------------------------ #

    def setPrimaryClip(self, clip):  # noqa: N802
        ClipboardManager._primary_clip = clip

    def getPrimaryClip(self, label=None):  # noqa: N802, ARG002
        return ClipboardManager._primary_clip

    def hasPrimaryClip(self):  # noqa: N802
        return ClipboardManager._primary_clip is not None

    def clearPrimaryClip(self):  # noqa: N802
        ClipboardManager._primary_clip = None

    # -- convenience text access ------------------------------------------- #

    def setText(self, text, label=None):  # noqa: N802, ARG002
        self.setPrimaryClip(ClipData.newPlainText(str(text)))

    def getText(self):  # noqa: N802
        clip = self.getPrimaryClip()
        if clip is None or not clip.getItemCount():
            return None
        item = clip.getItemAt(0)
        if isinstance(item, dict):
            return item.get("text")
        getter = getattr(item, "getText", None)
        return getter() if callable(getter) else item

    def __repr__(self):
        return "ClipboardManager(has_clip=%s)" % (self.hasPrimaryClip(),)


class ComponentName:
    """``android.content.ComponentName`` - a ``package/class`` name pair."""

    def __init__(self, package=None, cls=None):
        self.package = package
        self.cls = cls

    @staticmethod
    def unflattenFromString(value):  # noqa: N802
        package, _, cls = str(value).partition("/")
        return ComponentName(package, cls)

    def flattenToString(self):  # noqa: N802
        return "%s/%s" % (self.package, self.cls)

    def getClassName(self):  # noqa: N802
        return self.cls

    def getPackageName(self):  # noqa: N802
        return self.package

    def __str__(self):
        return self.flattenToString()

    def __repr__(self):
        return "ComponentName(%r, %r)" % (self.package, self.cls)

    def __eq__(self, other):
        return isinstance(other, ComponentName) and str(self) == str(other)

    def __hash__(self):
        return hash(str(self))


class Intent:
    """``android.content.Intent`` - a real, inspectable intent record.

    Extras round-trip through ``putExtra``/``getXExtra`` exactly like Android
    (including Java's ``int -> Integer`` coercion rules for the numeric
    getters).  Starting the intent for real is not possible on the desktop.
    """

    ACTION_MAIN = "android.intent.action.MAIN"
    ACTION_VIEW = "android.intent.action.VIEW"
    ACTION_SEND = "android.intent.action.SEND"
    ACTION_SEND_MULTIPLE = "android.intent.action.SEND_MULTIPLE"
    ACTION_EDIT = "android.intent.action.EDIT"
    ACTION_DELETE = "android.intent.action.DELETE"
    ACTION_DIAL = "android.intent.action.DIAL"
    ACTION_PICK = "android.intent.action.PICK"
    ACTION_GET_CONTENT = "android.intent.action.GET_CONTENT"
    ACTION_CREATE_DOCUMENT = "android.intent.action.CREATE_DOCUMENT"
    ACTION_OPEN_DOCUMENT = "android.intent.action.OPEN_DOCUMENT"
    ACTION_OPEN_DOCUMENT_TREE = "android.intent.action.OPEN_DOCUMENT_TREE"
    ACTION_CHOOSER = "android.intent.action.CHOOSER"
    CATEGORY_BROWSABLE = "android.intent.category.BROWSABLE"
    CATEGORY_DEFAULT = "android.intent.category.DEFAULT"
    CATEGORY_OPENABLE = "android.intent.category.OPENABLE"
    EXTRA_TEXT = "android.intent.extra.TEXT"
    EXTRA_SUBJECT = "android.intent.extra.SUBJECT"
    EXTRA_STREAM = "android.intent.extra.STREAM"
    EXTRA_TITLE = "android.intent.extra.TITLE"
    FLAG_ACTIVITY_NEW_TASK = 0x10000000
    FLAG_ACTIVITY_CLEAR_TOP = 0x04000000
    FLAG_ACTIVITY_SINGLE_TOP = 0x20000000
    FLAG_GRANT_READ_URI_PERMISSION = 0x00000001
    FLAG_GRANT_WRITE_URI_PERMISSION = 0x00000002
    FLAG_GRANT_PERSISTABLE_URI_PERMISSION = 0x00000040

    def __init__(self, action=None, uri=None):
        self._action = action
        self._data = uri
        self._type = None
        self._category = None
        self._package = None
        self._component = None
        self._extras = {}
        self._flags = 0
        self._clip = None

    @staticmethod
    def getIntent(action=None):  # noqa: N802
        return Intent(action)

    # -- components -------------------------------------------------------
    def getAction(self):  # noqa: N802
        return self._action

    def setAction(self, action):  # noqa: N802
        self._action = action
        return self

    def getData(self):  # noqa: N802
        return self._data

    def setData(self, data):  # noqa: N802
        self._data = data
        return self

    def setDataAndType(self, data, mime_type):  # noqa: N802
        self._data = data
        self._type = mime_type
        return self

    def getType(self):  # noqa: N802
        return self._type

    def setType(self, mime_type):  # noqa: N802
        self._type = mime_type
        return self

    def addCategory(self, category):  # noqa: N802
        self._category = category
        return self

    def getCategories(self):  # noqa: N802
        return None if self._category is None else [self._category]

    def setPackage(self, package):  # noqa: N802
        self._package = package
        return self

    def getPackage(self):  # noqa: N802
        return self._package

    def setComponent(self, component):  # noqa: N802
        self._component = component
        return self

    def getComponent(self):  # noqa: N802
        return self._component

    def setFlags(self, flags):  # noqa: N802
        self._flags = int(flags)
        return self

    def getFlags(self):  # noqa: N802
        return self._flags

    def addFlags(self, flags):  # noqa: N802
        self._flags |= int(flags)
        return self

    def setClipData(self, clip):  # noqa: N802
        self._clip = clip
        return self

    def getClipData(self):  # noqa: N802
        return self._clip

    # -- extras -----------------------------------------------------------
    def putExtra(self, key, value):  # noqa: N802
        """Store an extra; returns this intent so calls can be chained."""
        self._extras[str(key)] = value
        return self

    def getExtras(self):  # noqa: N802
        return dict(self._extras)

    def hasExtra(self, key):  # noqa: N802
        return str(key) in self._extras

    def removeExtra(self, key):  # noqa: N802
        self._extras.pop(str(key), None)

    def getStringExtra(self, key):  # noqa: N802
        value = self._extras.get(str(key))
        return value if isinstance(value, str) else None

    def getIntExtra(self, key, default=0):  # noqa: N802
        try:
            return int(self._extras.get(str(key), default))
        except (TypeError, ValueError):
            return default

    def getLongExtra(self, key, default=0):  # noqa: N802
        try:
            return int(self._extras.get(str(key), default))
        except (TypeError, ValueError):
            return default

    def getBooleanExtra(self, key, default=False):  # noqa: N802
        value = self._extras.get(str(key), default)
        return bool(value)

    def getStringArrayListExtra(self, key):  # noqa: N802
        value = self._extras.get(str(key))
        return list(value) if isinstance(value, (list, tuple)) else None

    # -- chooser -----------------------------------------------------------
    @staticmethod
    def createChooser(target, title=None, intent_embedded_will_never_fire=None):
        """Wrap ``target`` in the system "Complete action using" chooser.

        Real on Android; here the wrapper is built faithfully so that a plugin
        can still inspect what it was about to show, and the ``startActivity``
        that would normally follow refuses with a message naming the missing
        document/chooser UI.
        """
        chooser = Intent(Intent.ACTION_CHOOSER)
        chooser._extra_intent = target
        chooser._extra_title = title
        if intent_embedded_will_never_fire is not None:
            chooser._extra_initial_intents = list(intent_embedded_will_never_fire)
        chooser._flags = target.getFlags() if target is not None else 0
        return chooser

    @property
    def getExtraIntent(self):  # noqa: N802 - Java getter spelling
        return getattr(self, "_extra_intent", None)

    def getExtraTitle(self):  # noqa: N802
        return getattr(self, "_extra_title", None)

    def getInitialIntents(self):  # noqa: N802
        return list(getattr(self, "_extra_initial_intents", ()))

    # -- lifecycle (not available) ----------------------------------------
    def startActivity(self, *args, **kwargs):  # noqa: ARG002
        raise UnsupportedOperation(
            "Intent.startActivity is Android-only in xuogram; ask the xuogram host instead"
        )

    def sendBroadcast(self, *args, **kwargs):  # noqa: ARG002
        raise UnsupportedOperation(
            "Intent.sendBroadcast is Android-only in xuogram; ask the xuogram host instead"
        )

    def __str__(self):
        return "Intent(action=%r, data=%r, extras=%r)" % (self._action, self._data, self._extras)

    __repr__ = __str__


class ClipData:
    """``android.content.ClipData`` - a record of the shared clip items."""

    def __init__(self, label=None, item=None):
        self._label = label
        self._items = [item] if item is not None else []

    @staticmethod
    def newRawUri(label, uri):  # noqa: N802
        return ClipData(label, {"uri": uri})

    @staticmethod
    def newPlainText(label, text):  # noqa: N802
        """Android API shape: a clip holding one plain-text item."""
        return ClipData(label, {"text": "" if text is None else str(text)})

    @staticmethod
    def newIntent(label, intent):  # noqa: N802
        """Android API shape: a clip holding one intent."""
        return ClipData(label, {"intent": intent})

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def getItemCount(self):  # noqa: N802
        return len(self._items)

    def getItemAt(self, index):  # noqa: N802
        try:
            return self._items[index]
        except IndexError:
            return None

    def getDescription(self):  # noqa: N802
        return {"label": self._label, "items": list(self._items)}

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __repr__(self):
        return "ClipData(%r, %d items)" % (self._label, len(self._items))


class SharedPreferences:
    """``android.content.SharedPreferences`` - a real JSON-backed preference file.

    ``Context.getSharedPreferences(name, mode)`` returns an instance of this
    class, so plugins that persist settings the Android way keep working.
    Values are JSON-encoded, so dicts and lists survive a round trip too.
    """

    _hint = "preferences are stored per plugin under the xuogram data directory"

    def __init__(self, name="preferences", directory=None):
        self._name = str(name)
        self._dir = Path(directory) if directory is not None else None
        self._data = {}
        self._listeners = {}
        self._loaded = False

    # -- persistence ------------------------------------------------------
    @property
    def _file(self):
        if self._dir is None:
            return None
        return self._dir / ("%s.json" % self._name.replace(os.sep, "_"))

    def _load(self):
        if self._loaded:
            return
        self._loaded = True
        path = self._file
        if path is not None and path.is_file():
            try:
                self._data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._data = {}
        if not isinstance(self._data, dict):
            self._data = {}

    def _flush(self):
        path = self._file
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            # Read-only data directory is not fatal for the plugin.
            pass

    # -- editor -----------------------------------------------------------
    def getString(self, key, default=None):  # noqa: ARG002
        self._load()
        value = self._data.get(str(key))
        return default if value is None else str(value)

    def getInt(self, key, default=0):  # noqa: ARG002
        self._load()
        try:
            return int(self._data.get(str(key), default))
        except (TypeError, ValueError):
            return default

    def getLong(self, key, default=0):  # noqa: ARG002
        return self.getInt(key, default)

    def getFloat(self, key, default=0.0):  # noqa: ARG002
        self._load()
        try:
            return float(self._data.get(str(key), default))
        except (TypeError, ValueError):
            return default

    def getBoolean(self, key, default=False):  # noqa: ARG002
        self._load()
        value = self._data.get(str(key), default)
        return default if value is None else bool(value)

    def contains(self, key):
        self._load()
        return str(key) in self._data

    def edit(self):
        """Return an :class:`_Editor`; commit/apply writes the file."""
        return _Editor(self)

    def registerOnSharedPreferenceChangeListener(self, listener):  # noqa: N802
        self._listeners.setdefault(id(listener), listener)
        return listener

    def unregisterOnSharedPreferenceChangeListener(self, listener):  # noqa: N802
        self._listeners.pop(id(listener), None)

    def _notify(self, key):
        for listener in list(self._listeners.values()):
            try:
                listener(self, key)
            except Exception:  # pragma: no cover - listener is plugin code
                pass

    def __repr__(self):
        return "SharedPreferences(%r, %d keys)" % (self._name, len(self._data))


class _Editor:
    """``SharedPreferences.Editor`` - batched writes with ``commit``/``apply``."""

    def __init__(self, prefs):
        self._prefs = prefs
        self._pending = {}

    def putString(self, key, value):  # noqa: N802
        self._pending[str(key)] = str(value)
        return self

    def putInt(self, key, value):  # noqa: N802
        self._pending[str(key)] = int(value)
        return self

    def putLong(self, key, value):  # noqa: N802
        self._pending[str(key)] = int(value)
        return self

    def putFloat(self, key, value):  # noqa: N802
        self._pending[str(key)] = float(value)
        return self

    def putBoolean(self, key, value):  # noqa: N802
        self._pending[str(key)] = bool(value)
        return self

    def putStringSet(self, key, values):  # noqa: N802
        self._pending[str(key)] = sorted(str(item) for item in values)
        return self

    def remove(self, key):
        self._pending[str(key)] = None
        return self

    def clear(self):
        self._pending["__clear__"] = True
        return self

    def commit(self):
        """Apply the batch synchronously; always returns ``True``."""
        self._apply()
        return True

    def apply(self):
        """Apply the batch - identical to ``commit`` here, minus the return."""
        self._apply()

    def _apply(self):
        prefs = self._prefs
        prefs._load()
        cleared = self._pending.pop("__clear__", False)
        if cleared:
            prefs._data.clear()
        changed = []
        for key, value in self._pending.items():
            if value is None:
                prefs._data.pop(key, None)
            else:
                prefs._data[key] = value
            changed.append(key)
        self._pending.clear()
        prefs._flush()
        for key in changed:
            prefs._notify(key)


class Context:
    """``android.content.Context`` - the shim the xuogram host hands to plugins.

    Constructing one is not how plugins normally get a context; the host sets
    :attr:`application` (see ``ApplicationLoader.applicationContext``) instead.
    The filesystem and preference methods that translate are implemented.
    """

    _hint = "the Android application object does not exist in xuogram"

    #: Set once by the xuogram host so ``Context.getFilesDir()`` has a root.
    _base_dir = None

    MODE_PRIVATE = 0
    MODE_WORLD_READABLE = 1
    MODE_WORLD_WRITEABLE = 2
    MODE_MULTI_PROCESS = 4

    BIND_AUTO_CREATE = 1
    BIND_NOT_FOREGROUND = 4

    def __init__(self, base_dir=None):
        self._dir = Path(base_dir) if base_dir is not None else (
            Path(Context._base_dir) if Context._base_dir else Path.cwd()
        )

    # -- identifiers ------------------------------------------------------
    def getPackageName(self):  # noqa: N802
        return "org.telegram.messenger"

    def getApplicationInfo(self):  # noqa: N802
        return {"packageName": self.getPackageName(), "flags": 0}

    def getApplicationId(self):  # noqa: N802
        return self.getPackageName()

    def getClassLoader(self):  # noqa: N802
        """A class loader for the compatibility layer.

        Plugins use ``context.getClassLoader().loadClass("...")`` to reach a
        Telegram class by name.  :class:`_ClassLoader` resolves every name the
        runtime knows (``org.telegram.*``, ``java.*``, ``android.*``,
        ``dalvik.*``, ``com.*``) and raises ``ClassNotFoundException`` for
        anything else, which is the honest answer: xuogram runs plugin code on
        desktop CPython, so the app's own classes are not there.
        """
        return _ClassLoader()

    def getSystemService(self, name):  # noqa: N802
        """The few services a plugin actually asks for.

        ``clipboard`` is real (process-wide); everything else is not a service
        the desktop client has, and returns ``None`` the way Android does for an
        unknown name.
        """
        key = str(name or "").lower()
        if key.endswith("clipboardmanager") or key == "clipboard":
            return ClipboardManager(self)
        return None

    # -- filesystem (real) ------------------------------------------------
    def getFilesDir(self):  # noqa: N802
        """The xuogram plugin files directory as a :class:`java.io.File`."""
        from java.io import File

        path = self._dir / "files"
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return File(path)

    def getCacheDir(self):  # noqa: N802
        from java.io import File

        path = self._dir / "cache"
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return File(path)

    def getExternalFilesDir(self, type=None):  # noqa: A002, ARG002, N802
        return self.getFilesDir()

    def getExternalCacheDir(self):  # noqa: N802
        """The app-private cache on external storage.

        On Android this is a distinct directory that survives cache clearing
        differently from ``getCacheDir``.  On the desktop there is no external
        storage, so the only honest mapping is a sibling of the internal cache
        directory - same lifetime, different name, still a real directory the
        plugin can write to.
        """
        from java.io import File

        path = self._dir / "external-cache"
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return File(path)

    def getExternalMediaDirs(self):  # noqa: N802
        return [self.getExternalCacheDir()]

    def getObbDir(self):  # noqa: N802
        return self.getFilesDir()

    def onActivityResult(self, request_code, result_code, data=None):  # noqa: ARG002, N802
        """Never called: no activity exists to return a result.

        Plugins that guard on ``requestCode`` keep working; the ones waiting for
        a document-picker result never resolve, which is the honest outcome
        because xuogram cannot open the Android document picker.
        """
        return None

    def registerActivityResultCallbacks(self, callbacks):  # noqa: ARG002, N802
        return None

    def getDir(self, name, mode=0):  # noqa: A002, ARG002, N802
        from java.io import File

        path = self._dir / str(name)
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return File(path)

    # -- preferences (real) ----------------------------------------------
    def getSharedPreferences(self, name="preferences", mode=0):  # noqa: ARG002, N802
        """A JSON-backed :class:`SharedPreferences` for this context."""
        return SharedPreferences(name, directory=self._dir)

    def startActivity(self, *args, **kwargs):  # noqa: ARG002
        raise UnsupportedOperation(
            "Context.startActivity is Android-only in xuogram; use the xuogram host bridge instead"
        )

    def startService(self, *args, **kwargs):  # noqa: ARG002
        raise UnsupportedOperation("Context.startService is Android-only in xuogram")

    def sendBroadcast(self, *args, **kwargs):  # noqa: ARG002
        raise UnsupportedOperation("Context.sendBroadcast is Android-only in xuogram")

    def runOnUiThread(self, action):  # noqa: N802
        """Run ``action`` immediately - there is no separate UI thread."""
        return action() if callable(action) else None

    def __repr__(self):
        return "Context(dir=%r)" % (str(self._dir),)


class ClassNotFoundException(Exception):
    """Mirrors ``java.lang.ClassNotFoundException``.

    The exception the loader raises for a name xuogram genuinely does not
    provide, so a plugin can catch it and fall back exactly as it would on
    Android.
    """


#: Packages the compatibility layer answers for, mentioned in the class loader's
#: documentation; membership itself is decided by the longest importable prefix.
_KNOWN_PACKAGES = ("org.telegram", "java", "javax", "android", "dalvik", "com.google", "com.exteragram")
_placeholder_cache: dict = {}


def _placeholder_class(name):
    """A permissive stand-in class for a name the layer does not implement."""
    cls = _placeholder_cache.get(name)
    if cls is None:
        cls = type(
            name.rsplit(".", 1)[-1],
            (_Unsupported,),
            {
                "__doc__": "Android stand-in: %s is not implemented in xuogram." % name,
                "_hint": "this class has no desktop implementation",
            },
        )
        cls.__module__ = name
        _placeholder_cache[name] = cls
    return cls


class _ClassLoader:
    """``dalvik.system.PathClassLoader`` - resolves names in this runtime."""

    #: The runtime root that ``getResource`` looks under.
    _runtime_dir = Path(__file__).resolve().parent.parent

    def loadClass(self, name):  # noqa: N802
        """Resolve ``name`` to a class object.

        The host registry is asked first, then the Python modules that make up
        the compatibility layer.  When the longest importable prefix of ``name``
        is one of those packages but the member itself is missing, a labelled
        placeholder class is returned - that is the "Telegram class I have never
        heard of" case, and a plugin must survive it.  A name outside the
        compatibility layer raises :class:`ClassNotFoundException`.
        """
        from java import get_class

        resolved = get_class(name)
        if resolved is not None:
            return resolved
        member, class_looking = self._resolve(name)
        if member is not None:
            return member
        if class_looking:
            return _placeholder_class(name)
        raise ClassNotFoundException(name)

    @staticmethod
    def _resolve(name):
        """Longest-importable-prefix lookup.

        Returns ``(member_or_None, class_looking)``.  ``class_looking`` is True
        when the name stopped at a *class-shaped* segment (a name that starts
        with an upper-case letter, as every Java class does) inside a package
        this layer really provides - that is a Telegram class we have never
        heard of, and a placeholder is the right answer.  A missing lower-case
        segment is an unknown *package*, which is an honest
        ``ClassNotFoundException``.
        """
        import importlib

        parts = name.split(".")
        for cut in range(len(parts) - 1, 0, -1):
            try:
                module = importlib.import_module(".".join(parts[:cut]))
            except Exception:
                continue
            for index in range(cut, len(parts)):
                member = getattr(module, parts[index], None)
                if member is None:
                    return None, parts[index][:1].isupper()
                module = member
            return module, True
        return None, False

    #: Chained loader spelling some plugin code uses.
    loadClassName = loadClass

    def getResource(self, name):  # noqa: N802
        """Return the runtime file ``name``, or ``None`` when it is not there."""
        from java.io import File

        candidate = (type(self)._runtime_dir / name).resolve()
        try:
            candidate.relative_to(type(self)._runtime_dir)
        except ValueError:
            return None  # never escape the runtime directory
        return File(candidate) if candidate.exists() else None

    def getResourceAsStream(self, name):  # noqa: N802
        """Open the runtime file ``name`` for reading, or ``None``."""
        resource = self.getResource(name)
        if resource is None:
            return None
        try:
            return open(resource.path, "rb")
        except OSError:
            return None

    def __repr__(self):
        return "ClassLoader(root=%r)" % (str(type(self)._runtime_dir),)


class _UnsupportedContent(_Unsupported):
    _hint = "this android.content class needs the Android framework runtime"


def __getattr__(name):
    """Unknown ``android.content`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedContent,),
        {"__doc__": "Android stand-in: android.content.%s is not available in xuogram." % name},
    )