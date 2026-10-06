"""``ui.settings`` — the plugin settings screen.

xuogram shows native **desktop** widgets, not Android views, so a setting is a
declaration rather than a view object.  ``create_settings()`` returns a list of
the widgets below; the host turns that list into a real Qt page and calls the
Python callbacks when the user changes something.

The constructors mirror the **real** Android/exteraGram plugin API, recovered
from the 16 shipped ``.plugin`` samples plus the SDK reference:

    Header(text="Behaviour")
    Switch(key="collapse", text="Collapse long chats", default=False,
           subtext="…", icon="msg_settings", on_change=self.on_changed,
           link_alias="collapse")
    Selector(key="theme", text="Theme", default=0,
             items=["Light", "Dark", "System"], icon="msg_palette")
    Input("video_url", "RAW video URL", default=url, icon="msg_video",
          subtext="…", on_change=self._on_url_change)
    EditText(key="reply_text", hint="…", default="", multiline=True,
             max_length=4096)
    Divider(text="optional caption")
    Text(text="Send logs", icon="msg_upload", on_click=self._share_logs_click)
    Text(text="Advanced", icon="msg_settings",
         create_sub_fragment=self._create_advanced_subfragment)

Everything is accepted **both positionally and by keyword**: the real rows are
dataclasses, so positional order is the dataclass field order
(``animated_chat_wallpaper.plugin:312`` calls ``Input("video_url", "RAW …")``
— key first, text second).  Tolerant aliases keep the older xuogram spellings
(``title``/``subtext``/``default_value``/``options``/``callback``) working,
because the rest of the runtime reads those names.
"""

from __future__ import annotations

import functools
import inspect
import sys

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover - offline test provides a fake
    _native = None

__all__ = [
    "Setting",
    "Header",
    "Text",
    "Action",
    "Subpage",
    "Divider",
    "Switch",
    "Input",
    "EditText",
    "Selector",
    "Custom",
    "SimpleSettingFactory",
    "build_page",
    "save_values",
    "load_values",
]


# --------------------------------------------------------------------------- #
# Canonical fields
# --------------------------------------------------------------------------- #

#: Every field a row accepts.  Positional arguments are bound against the
#: subclass' ``_POSITIONAL`` prefix, which is the real dataclass field order.
_FIELDS = (
    "text",                 # main label — the real API never calls it "title"
    "subtext",              # second line
    "key",                  # persisted value name
    "default",              # value used when nothing was ever saved
    "icon",                 # Telegram drawable name, e.g. "msg_settings"
    "items",                # Selector options (List[str])
    "link_alias",           # stable, human readable deeplink id for the row
    "depends_on",           # key/alias of the row that must be truthy first
    "on_change",            # value changed -> new value
    "on_click",             # row activated -> the clicked view
    "on_long_click",        # row long pressed
    "create_sub_fragment",  # -> List[row], opens a nested page
    "hint",                 # EditText placeholder
    "multiline",            # EditText
    "max_length",           # EditText
    "mask",                 # EditText input restriction
    "rows",                 # visible line count for a text area
    "accent",               # Text: accent colour
    "red",                  # Text: destructive colour
    "disabled",             # greyed out
    "factory",              # Custom: plugin supplied view factory
    "factory_args",         # Custom: extra arguments for ``factory``
    "item",                 # Custom: prebuilt Telegram UItem
    "view",                 # Custom: a ready Android View
    "bind",                 # Custom: SimpleSettingFactory bind_view callback
    "is_clickable",         # SimpleSettingFactory flag
    "is_shadow",            # SimpleSettingFactory flag
)

#: Spellings the samples and older xuogram runtime code use.
_ALIASES = {
    "title": "text",
    "label": "text",
    "name": "text",
    "subtitle": "subtext",
    "description": "subtext",
    "default_value": "default",
    "value": "default",
    "icon_name": "icon",
    "drawable": "icon",
    "options": "items",
    "alias": "link_alias",
    "dependsOn": "depends_on",
    "require": "depends_on",
    "callback": "on_change",
    "onChange": "on_change",
    "on_value_change": "on_change",
    "on_changed": "on_change",
    "onClick": "on_click",
    "onLongClick": "on_long_click",
    "createSubFragment": "create_sub_fragment",
    "placeholder": "hint",
    "hint_text": "hint",
    "maxLength": "max_length",
    "lines": "rows",
    "factoryArgs": "factory_args",
    "bind_view": "bind",
}

_FIELD_SET = frozenset(_FIELDS)


class UnknownSettingKeyword(TypeError):
    """A keyword the real plugin API does not define was passed to a row."""


def _bind(order, args, kwargs, class_name):
    """Map positional args and keyword aliases onto canonical field names."""
    values = {}
    if len(args) > len(order):
        raise TypeError(
            "%s() takes at most %d positional argument(s), got %d. The real "
            "API declares this row as (%s)." % (
                class_name, len(order), len(args), ", ".join(order)))
    for name, value in zip(order, args):
        values[name] = value

    unknown = []
    for name, value in kwargs.items():
        canonical = _ALIASES.get(name, name)
        if canonical not in _FIELD_SET:
            unknown.append(name)
            continue
        if canonical in values:
            raise TypeError(
                "%s() got %r twice — positionally and as a keyword. "
                "Positional order for this row is (%s)."
                % (class_name, canonical, ", ".join(order)))
        values[canonical] = value

    if unknown:
        raise UnknownSettingKeyword(
            "%s() got unexpected keyword argument(s) %s. This xuogram shim "
            "implements the plugin API fields: %s" % (
                class_name, ", ".join(repr(n) for n in sorted(unknown)),
                ", ".join(sorted(_FIELD_SET))))
    return values


# --------------------------------------------------------------------------- #
# Callback helpers
# --------------------------------------------------------------------------- #

class RowView:
    """Stand-in for the Android ``View`` handed to ``on_click``.

    Plugins written against the Android API expect *a* view.  The desktop host
    has none, so this carries the row that was clicked instead of pretending.
    """

    __slots__ = ("row",)

    def __init__(self, row) -> None:
        self.row = row

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<xuogram row view for %r>" % (getattr(self.row, "text", ""),)


def _accepts_argument(fn) -> bool:
    """True when ``fn`` can be called with one positional argument."""
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):        # builtins, C callables
        return True
    for parameter in signature.parameters.values():
        if parameter.kind in (parameter.POSITIONAL_ONLY,
                              parameter.POSITIONAL_OR_KEYWORD,
                              parameter.VAR_POSITIONAL):
            return True
    return False


def _with_optional_view(fn):
    """Adapt a click callback so it works with or without a view argument.

    The Android host always passes the clicked ``View``; ``settings_model``
    calls action rows with no argument at all.  Both are legitimate, so the
    wrapper supplies a :class:`RowView` only when the callback wants one.
    """
    if not callable(fn):
        return fn
    wants_view = _accepts_argument(fn)
    state = {"row": None}

    def _wrapped(*args, **kwargs):
        if args or kwargs or not wants_view:
            return fn(*args, **kwargs)
        return fn(RowView(state["row"]))

    _wrapped.__name__ = getattr(fn, "__name__", "callback")
    _wrapped.__doc__ = getattr(fn, "__doc__", None)
    _wrapped.view_target = state
    return _wrapped


def _guard_change(fn):
    """Turn one known shim gap into an actionable error message.

    Three shipped plugins call ``self.set_setting(key, value,
    reload_settings=True)`` — the real API's third parameter.  xuogram's
    ``BasePlugin.set_setting`` (base_plugin.py:872) takes only ``(key, value)``,
    so the value is never written and the plugin swallows the ``TypeError`` in a
    bare ``except``.  Re-raising with the fix spelled out keeps that failure
    visible instead of turning it into a setting that silently does nothing.
    """
    if not callable(fn):
        return fn

    @functools.wraps(fn)
    def _wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except TypeError as exc:
            if "reload_settings" not in str(exc):
                raise
            raise TypeError(
                "%s() called set_setting(key, value, reload_settings=True), "
                "but xuogram's BasePlugin.set_setting only accepts (key, "
                "value), so the plugin's own re-save and its live reload "
                "never ran. Give BasePlugin.set_setting a "
                "`reload_settings=False` parameter that calls "
                "self.reload_settings() when it is set."
                % getattr(fn, "__name__", "on_change")) from exc

    return _wrapped


def _owning_plugin(depth=8):
    """Find the plugin instance that is building this row, if there is one.

    ``create_settings()`` and the sub-page builders are ordinary methods, so
    the instance is ``self`` in one of the caller's frames.  We look for an
    object with both halves of the settings API instead of importing
    ``base_plugin`` (which would be a circular import).
    """
    try:
        frame = sys._getframe(2)
    except ValueError:                        # pragma: no cover
        return None
    while frame is not None and depth > 0:
        depth -= 1
        instance = frame.f_locals.get("self")
        if (instance is not None
                and callable(getattr(instance, "get_setting", None))
                and callable(getattr(instance, "set_setting", None))):
            return instance
        frame = frame.f_back
    return None


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #

class Setting:
    """Base class for every settings row.

    ``key`` identifies the persisted value, ``default`` is used when the user
    has never touched the row, and ``on_change`` receives the new value whenever
    the widget changes.  The legacy xuogram names (``title``, ``subtitle``,
    ``default_value``, ``options``, ``callback``) are properties, so existing
    runtime code keeps working unchanged.
    """

    kind = "custom"

    #: Fields bound positionally, in the real dataclass order.
    _POSITIONAL = ("text",)

    def __init__(self, *args, **kwargs) -> None:
        values = _bind(self._POSITIONAL, args, kwargs, type(self).__name__)

        self.text = str(values.get("text") or "")
        self.subtext = str(values.get("subtext") or "")
        self.key = str(values.get("key") or "") or None
        self.default = values.get("default")
        self.icon = str(values.get("icon") or "")
        self.link_alias = str(values.get("link_alias") or "") or None
        self.depends_on = values.get("depends_on")
        self.hint = str(values.get("hint") or "")
        self.rows = int(values.get("rows") or 4)
        self.disabled = bool(values.get("disabled") or False)

        self._items = list(values.get("items") or [])
        self._on_change = _guard_change(values.get("on_change"))
        self._on_click = _with_optional_view(values.get("on_click"))
        self._on_long_click = _with_optional_view(values.get("on_long_click"))
        self._create_sub_fragment = values.get("create_sub_fragment")
        self._plugin = _owning_plugin()

        for callback in (self._on_click, self._on_long_click):
            state = getattr(callback, "view_target", None)
            if state is not None:
                state["row"] = self

    # -- legacy names ------------------------------------------------------ #

    @property
    def title(self):
        """Legacy name for :attr:`text` (the real API uses ``text``)."""
        return self.text

    @title.setter
    def title(self, value):
        self.text = str(value or "")

    @property
    def subtitle(self):
        """Legacy name for :attr:`subtext`."""
        return self.subtext

    @subtitle.setter
    def subtitle(self, value):
        self.subtext = str(value or "")

    @property
    def default_value(self):
        """Legacy name for :attr:`default`."""
        return self.default

    @default_value.setter
    def default_value(self, value):
        self.default = value

    @property
    def value(self):
        """The value the widget starts with."""
        return self.default

    @property
    def options(self):
        """The option list.  ``None`` for rows that are not selectors."""
        return None

    @property
    def on_value_change(self):
        """Alias ``settings_model`` looks for when hunting a callback."""
        return self.callback

    @property
    def on_change(self):
        """The ``on_change=`` the plugin passed, or the effective callback.

        Reading this gives the plugin-facing name; :attr:`callback` stays the
        richer one that falls back to ``on_click`` and to :meth:`_persist`.
        """
        return self._on_change if self._on_change is not None else self.callback

    @on_change.setter
    def on_change(self, value):
        self._on_change = _guard_change(value) if callable(value) else None

    @property
    def callback(self):
        """Legacy name for :attr:`on_change`.

        Falls back to :attr:`on_click` for action rows, and — when the plugin
        supplied no callback but did supply a ``key`` — to writing the value
        through the plugin's own settings store, which is what the Android host
        does for rows declared without ``on_change``.
        """
        if self._on_change is not None:
            if self.key and self._plugin is not None:
                return self._persist_then_change
            return self._on_change
        if self._on_click is not None:
            return self._on_click
        if self.key and self._plugin is not None:
            return self._persist
        return None

    @callback.setter
    def callback(self, value):
        self._on_change = _guard_change(value) if callable(value) else None

    @property
    def subpage(self):
        """Nested page factory, or ``None``."""
        return self._create_sub_fragment

    def _persist(self, new_value=None, *_args, **_kwargs):
        """Write a value for a row the plugin declared without ``on_change``."""
        from java import UnsupportedOperation
        if self._plugin is None or not self.key:
            raise UnsupportedOperation(
                "cannot persist %s: the row declares key=%r but no owning "
                "plugin instance was found, so xuogram has nowhere to write "
                "the value. Build the row inside create_settings(), or give "
                "it an on_change= callback."
                % (type(self).__name__, self.key))
        self._plugin.set_setting(self.key,
                                 self.default if new_value is None
                                 else new_value)
        return True

    def _persist_then_change(self, new_value=None, *_args, **_kwargs):
        """Store the row's own value, then let the plugin react.

        The Android host writes ``key``/``value`` into the plugin's settings
        store itself and *then* calls ``on_change``; several shipped plugins
        depend on that and never call ``set_setting`` themselves —
        ``custom_chats_title.plugin:335`` reads back the very key its row
        renders, and ``boykisser_meow.plugin:191-204`` only re-applies the
        overlay live.  Persisting first leaves the plugin's own write as the
        last word when it normalises or re-keys the value.
        """
        self._persist(new_value)
        return self._on_change(new_value, *_args, **_kwargs)

    def apply(self, new_value):
        """Hand a new value to this row the way the host does."""
        handler = self.callback
        if handler is None:
            return False
        handler(new_value)
        return True

    # -- serialisation ----------------------------------------------------- #

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "type": self.kind,
            "text": self.text,
            "title": self.text,
            "subtitle": self.subtext,
            "subtext": self.subtext,
            "key": self.key or "",
            "default": self.default,
            "default_value": self.default,
            "icon": self.icon,
            "hint": self.hint,
            "link_alias": self.link_alias or "",
            "depends_on": self.depends_on,
            "options": self.options,
            "rows": self.rows,
            "disabled": self.disabled,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<%s %r key=%r>" % (type(self).__name__, self.text, self.key)


class Header(Setting):
    """A bold, non-interactive section title."""

    kind = "header"
    _POSITIONAL = ("text", "subtext")


class Divider(Setting):
    """A horizontal rule, optionally with a caption."""

    kind = "divider"
    _POSITIONAL = ("text",)


class Text(Setting):
    """A text row — which is three different widgets in disguise.

    * **action** — ``on_click=`` / ``on_long_click=`` is set;
    * **sub-page** — ``create_sub_fragment=`` is set, which opens a nested page;
    * **info** — neither is set, so the row is a static paragraph.

    The test a host must use::

        callable(row.create_sub_fragment)                   -> "subpage"
        callable(row.on_click) or callable(row.on_long_click) -> "action"
        otherwise                                            -> "info"

    :attr:`role` answers the same question as a string, and the instances are
    really of the :class:`Action` / :class:`Subpage` subclasses, so a host that
    classifies by class name agrees with the attribute test.
    """

    kind = "text"

    _POSITIONAL = ("text", "subtext", "icon", "accent", "red", "on_click",
                   "on_long_click", "create_sub_fragment", "link_alias")

    def __new__(cls, *args, **kwargs):
        if cls is Text:
            if (kwargs.get("create_sub_fragment") is not None
                    or kwargs.get("createSubFragment") is not None):
                cls = Subpage
            elif (kwargs.get("on_click") is not None
                    or kwargs.get("onClick") is not None
                    or kwargs.get("on_long_click") is not None
                    or kwargs.get("onLongClick") is not None):
                cls = Action
        return object.__new__(cls)

    def __init__(self, *args, **kwargs) -> None:
        values = _bind(self._POSITIONAL, args, kwargs, type(self).__name__)
        self.accent = bool(values.get("accent") or False)
        self.red = bool(values.get("red") or False)
        super().__init__(**values)

    @property
    def role(self) -> str:
        """``"action"``, ``"subpage"`` or ``"info"``."""
        if self._create_sub_fragment is not None:
            return "subpage"
        if self._on_click is not None or self._on_long_click is not None:
            return "action"
        return "info"

    @property
    def is_action(self) -> bool:
        return self.role == "action"

    @property
    def is_subpage(self) -> bool:
        return self.role == "subpage"

    @property
    def is_info(self) -> bool:
        return self.role == "info"

    @property
    def callback(self):
        if self._on_change is not None:
            return self._on_change
        if self.role != "info":
            return self._on_click or self._on_long_click
        return None

    @callback.setter
    def callback(self, value):
        self._on_click = _with_optional_view(value) if callable(value) else None

    def build_sub_page(self, *_args, **_kwargs):
        """Run ``create_sub_fragment`` and return the nested rows."""
        factory = self._create_sub_fragment
        if factory is None:
            return []
        rows = factory()
        if rows is None:
            return []
        if not isinstance(rows, (list, tuple)):
            return [rows]
        flat = []
        for row in rows:
            if isinstance(row, (list, tuple)):
                flat.extend(row)
            else:
                flat.append(row)
        return flat

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["role"] = self.role
        data["accent"] = self.accent
        data["red"] = self.red
        data["has_on_click"] = callable(self._on_click)
        data["has_sub_page"] = callable(self._create_sub_fragment)
        return data


class Action(Text):
    """A ``Text`` row with ``on_click`` — a button."""

    kind = "action"


class Subpage(Text):
    """A ``Text`` row with ``create_sub_fragment`` — a navigation row."""

    kind = "subpage"


class ValueRow(Setting):
    """Shared base for the rows that own a persisted value."""

    _POSITIONAL = ("key", "text", "default", "subtext", "icon", "on_change",
                   "link_alias")


class Switch(ValueRow):
    """An on/off checkbox."""

    kind = "switch"


class Input(ValueRow):
    """A single-line text field.

    The positional order is ``Input(key, text, default, ...)`` — the real rows
    are dataclasses.  ``animated_chat_wallpaper.plugin:312`` is the proof::

        Input("video_url", "RAW видео URL", default=url, icon="msg_video", …)
    """

    kind = "input"


class EditText(ValueRow):
    """A multi-line text area.

    The real API has no ``text`` field on ``EditText``; its second positional is
    ``hint``, the placeholder.  ``AutoOtVet.plugin:500`` and
    ``songlinker.plugin:546`` are the only two call sites.
    """

    kind = "textarea"

    _POSITIONAL = ("key", "hint", "default", "multiline", "max_length", "mask",
                   "on_change", "link_alias")

    def __init__(self, *args, **kwargs) -> None:
        values = _bind(self._POSITIONAL, args, kwargs, type(self).__name__)
        self.multiline = bool(values.get("multiline") or False)
        self.max_length = values.get("max_length")
        self.mask = values.get("mask")
        for name in ("multiline", "max_length", "mask"):
            values.pop(name, None)
        super().__init__(**values)

    @property
    def placeholder(self):
        """For a text area ``hint`` is the placeholder."""
        return self.hint


class Selector(ValueRow):
    """A dropdown.

    ``default`` is an **index into ``items``**, never a value: that is the real
    Android contract and every sample relies on it
    (``chatlist_customizer.plugin:4292`` does ``int(v)`` inside ``on_change``).

    ``options`` is exposed to the host as ``(value, label)`` pairs, which is the
    form ``settings_model._options_of`` understands.  Because a selector's value
    *is* its index, that hands the plugin's ``on_change`` an ``int`` — exactly
    what the samples expect.
    """

    kind = "selector"

    _POSITIONAL = ("key", "text", "default", "items", "icon", "on_change",
                   "link_alias")

    @property
    def items(self):
        """The option labels, exactly as the plugin passed them."""
        return self._items

    @items.setter
    def items(self, value):
        self._items = list(value or [])

    @property
    def labels(self):
        """Human readable label of every option."""
        out = []
        for entry in self._items:
            if isinstance(entry, (tuple, list)) and len(entry) >= 2:
                out.append(str(entry[1]))
            elif isinstance(entry, dict) and "label" in entry:
                out.append(str(entry["label"]))
            else:
                out.append("" if entry is None else str(entry))
        return out

    @property
    def values(self):
        """Every option's value — a selector's value is its index."""
        return list(range(len(self._items)))

    @property
    def options(self):
        """``(value, label)`` pairs, the form the host renders from."""
        return list(zip(self.values, self.labels))

    @property
    def selected_index(self) -> int:
        """The index the dropdown starts on, normalised to a valid position."""
        default = self.default
        index = -1
        if isinstance(default, int) and not isinstance(default, bool):
            index = default
        elif isinstance(default, str) and default in self.labels:
            index = self.labels.index(default)
        elif default is not None and default in self.values:
            index = self.values.index(default)
        if not 0 <= index < len(self._items):
            index = 0 if self._items else -1
        return index

    @property
    def selected_value(self):
        """The value of the currently selected option (its index)."""
        index = self.selected_index
        return self.values[index] if index >= 0 else None

    @property
    def selected_label(self) -> str:
        labels = self.labels
        index = self.selected_index
        return labels[index] if 0 <= index < len(labels) else ""

    def index_of(self, value):
        """Index of ``value`` (an index or a label), or ``-1``."""
        if isinstance(value, int) and not isinstance(value, bool):
            return value if 0 <= value < len(self._items) else -1
        try:
            return self.labels.index(str(value))
        except ValueError:
            return -1

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["options"] = self.options
        data["selected"] = self.selected_index
        return data


class Custom(Setting):
    """A row whose widget the plugin supplies itself.

    The Android host mounts an ``android.view.View``; the desktop host has no
    Android view hierarchy, so :meth:`realise` refuses loudly instead of
    pretending the row was rendered.  ``SimpleSettingFactory`` produces these.
    """

    kind = "custom"

    _POSITIONAL = ("item", "view", "factory", "factory_args", "on_click",
                   "on_long_click", "create_sub_fragment", "link_alias")

    def __init__(self, *args, **kwargs) -> None:
        values = _bind(self._POSITIONAL, args, kwargs, type(self).__name__)
        self.item = values.get("item")
        self.view = values.get("view")
        self.factory = values.get("factory")
        self.factory_args = list(values.get("factory_args") or [])
        self.bind = values.get("bind")
        self.is_clickable = bool(values.get("is_clickable") or False)
        self.is_shadow = bool(values.get("is_shadow") or False)
        super().__init__(**values)

    @property
    def options(self):
        return None

    def realise(self, *_args, **_kwargs):
        """Build the plugin's Android view.  Not possible on the desktop."""
        from java import UnsupportedOperation
        raise UnsupportedOperation(
            "Custom row %r cannot be rendered: it needs an Android "
            "android.view.View built by the plugin, and the xuogram desktop "
            "client has no Android view hierarchy. Declare the settings with "
            "Header/Switch/Input/Selector/Text instead, or guard this row "
            "with try/except so the plugin can fall back."
            % (self.link_alias or self.text or type(self).__name__))

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["has_factory"] = callable(self.factory)
        data["is_clickable"] = self.is_clickable
        data["is_shadow"] = self.is_shadow
        return data


class SimpleSettingFactory:
    """Wrap a pair of Android view callbacks into a reusable row factory.

    ``SimpleSettingFactory(create_view, bind_view, ...)`` returns a callable;
    calling it with row keywords produces a :class:`Custom` row::

        Banner = SimpleSettingFactory(create, bind, is_clickable=False,
                                     is_shadow=False)
        rows.append(Banner(link_alias="my_banner"))
    """

    __slots__ = ("create_view", "bind_view", "is_clickable", "is_shadow",
                 "create_item", "on_click", "on_long_click", "attached_view",
                 "equals", "content_equals")

    def __init__(self, create_view=None, bind_view=None, is_clickable=False,
                 is_shadow=False, create_item=None, on_click=None,
                 on_long_click=None, attached_view=None, equals=None,
                 content_equals=None) -> None:
        self.create_view = create_view
        self.bind_view = bind_view
        self.is_clickable = bool(is_clickable)
        self.is_shadow = bool(is_shadow)
        self.create_item = create_item
        self.on_click = on_click
        self.on_long_click = on_long_click
        self.attached_view = attached_view
        self.equals = equals
        self.content_equals = content_equals

    @property
    def instance(self):
        """The Java ``CustomSetting.Factory`` handle — desktop has none."""
        from java import UnsupportedOperation
        raise UnsupportedOperation(
            "SimpleSettingFactory.instance is the Java CustomSetting.Factory "
            "handle; xuogram desktop renders rows itself. Call the factory "
            "instead (Factory(link_alias=...)) to get a Custom row.")

    def __call__(self, *args, **kwargs):
        """Build the :class:`Custom` row.

        Positional arguments land in ``factory_args``, matching the real SDK.
        """
        factory_args = list(kwargs.pop("factory_args", None) or []) + list(args)
        kwargs.setdefault("factory", self.create_view)
        kwargs.setdefault("bind", self.bind_view)
        kwargs.setdefault("is_clickable", self.is_clickable)
        kwargs.setdefault("is_shadow", self.is_shadow)
        kwargs.setdefault("on_click", self.on_click)
        kwargs.setdefault("on_long_click", self.on_long_click)
        return Custom(factory_args=factory_args, **kwargs)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<SimpleSettingFactory clickable=%s shadow=%s>" % (
            self.is_clickable, self.is_shadow)


# --------------------------------------------------------------------------- #
# Page assembly
# --------------------------------------------------------------------------- #

def _require_native(name: str):
    if _native is None or not hasattr(_native, name):
        raise RuntimeError(
            "xuogram_native.%s is unavailable — settings storage only works "
            "inside the xuogram client" % name)
    return getattr(_native, name)


def build_page(settings) -> dict:
    """Turn a list of widgets into the descriptor the host renders.

    Rows carry live callbacks and must stay as objects; this helper is for
    logging and tests.  The real host path is ``settings_model``.
    """
    items = []
    for setting in settings or ():
        if isinstance(setting, (list, tuple)):
            items.extend(build_page(list(setting))["items"])
        elif isinstance(setting, Setting):
            items.append(setting.to_dict())
    return {"type": "xuogram_settings_page", "items": items}


def save_values(values: dict) -> bool:
    _require_native("save_settings")(dict(values or {}))
    return True


def load_values(keys=None) -> dict:
    fetch = _require_native("load_settings")
    if keys is None:
        return fetch()
    return fetch(list(keys))