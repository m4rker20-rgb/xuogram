"""The settings page model.

``create_settings()`` returns a flat list of row objects that carry **live
Python callables**.  Those objects cannot cross into C++: a bound method is
not a value.  So this module is the boundary.  It

* keeps the row objects alive in a registry (``_pages``), so a callback that
  the page is holding never turns into a dangling reference,
* copies everything the Qt layer actually needs into plain Python scalars,
* and answers the two follow-up calls the host makes — *apply this value* and
  *give me the next page*.

Nothing here knows about Qt.  The host asks for a page, draws it, and asks
again after every change; plugins that rebuild their list dynamically
(``chatlist_customizer``, ``auto_otvet``, ``hook_inspector``,
``animated_chat_wallpaper``) therefore never go stale — the next
``create_settings()`` call re-runs their code.

    page = build_page("auto_otvet")   # -> {"page_id": 1, "title": ..., "rows": [...]}
    apply_change(1, 3, "hello")       # -> True, rebuild the page
    build_page(1)                     # -> the same page after the change
"""

from __future__ import annotations

import threading

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover - offline test provides a fake
    _native = None

__all__ = [
    "build_page",
    "refresh",
    "publish",
    "apply_change",
    "activate_row",
    "release_page",
    "page_title",
    "SCHEMA",
    "ROW_TYPES",
]

# The contract with xuogram/src/settings_window.cpp.  Every key is always
# present in every row dict, so the C++ side never has to probe for a field.
SCHEMA = (
    "index type title subtitle text icon key alias hint placeholder value "
    "options option_values selected enabled visible rows"
).split()

ROW_TYPES = (
    "header",     # section title
    "divider",    # horizontal rule
    "switch",     # checkbox
    "input",      # single line text field
    "textarea",   # multi line text field
    "selector",   # dropdown
    "action",     # clickable row with a callback
    "subpage",    # clickable row that opens another page
    "info",       # static paragraph
    "unknown",    # anything we could not classify; drawn as a disabled row
)


class _Page:
    """One page of settings: the plugin, its title, and the live row objects."""

    __slots__ = ("page_id", "plugin_id", "title", "rows", "parent", "root")

    def __init__(self, page_id: int, plugin_id: str, title: str, rows: list,
                 parent, root: str) -> None:
        self.page_id = page_id
        self.plugin_id = plugin_id
        self.title = title
        self.rows = rows            # strong references to the live objects
        self.parent = parent        # page id to go back to, or None
        self.root = root            # plugin id this navigation stack belongs to


_lock = threading.RLock()
_pages: dict[int, _Page] = {}
_next_page_id = 1


def _allocate(plugin_id: str, title: str, rows: list, parent) -> int:
    global _next_page_id
    with _lock:
        page_id = _next_page_id
        _next_page_id += 1
        root = _pages[parent].root if parent in _pages else plugin_id
        _pages[page_id] = _Page(page_id, plugin_id, title, rows, parent, root)
        return page_id


def _manager():
    """The process-wide PluginManager, or None when there is no interpreter."""
    if _native is None:
        return None
    import plugin_manager
    return getattr(plugin_manager, "manager", None)


def _instance(plugin_id: str):
    manager = _manager()
    if manager is None:
        return None
    loaded = manager.plugins.get(str(plugin_id))
    if loaded is None:
        return None
    return getattr(loaded, "instance", None)


def build_page(plugin_id, page_id=None):
    """Return a page descriptor, or None when the plugin has no page.

    ``page_id`` re-reads an already built page, which is what the host does
    after every change.  A root page asks the plugin for its list again, the
    way the Android host does when it reopens the settings screen: several
    plugins add and remove rows depending on the values just set, and only a
    fresh ``create_settings()`` shows that.  Sub-pages keep their rows, since
    their builder function is not something we can safely call twice.
    """
    if page_id is not None:
        with _lock:
            page = _pages.get(int(page_id))
        if page is None:
            return None
        if page.parent is None:
            instance = _instance(page.plugin_id)
            rows = _call_create_settings(instance) if instance is not None \
                else page.rows
            with _lock:
                page.rows = rows       # keep the page, drop the stale objects
        else:
            rows = page.rows
        return _describe(page.page_id, page.title, rows, page.parent)

    plugin_id = str(plugin_id)
    instance = _instance(plugin_id)
    if instance is None:
        return None
    rows = _call_create_settings(instance)
    title = (getattr(instance, "__plugin_name__", None)
             or getattr(instance, "name", None)
             or plugin_id)
    new_id = _allocate(plugin_id, str(title), rows, None)
    return _describe(new_id, str(title), rows, None)


def page_title(page_id):
    with _lock:
        page = _pages.get(int(page_id))
    return page.title if page else None


def refresh(page_id):
    """Re-read an open page, republish it, and return the descriptor.

    Plugins that rebuild their settings list in response to a change are why
    this exists: the host never patches a row in place, it asks for the page
    again and gets whatever the plugin now wants shown.
    """
    page = build_page(None, page_id)
    if page is not None:
        publish(page)
    return page


def publish(page: dict) -> None:
    """Hand a built page to the host.

    Inside the client this is the native ``show_settings_page``; offline it is
    the log, which is what lets the smoke test check the page without Qt.
    """
    if _native is not None and hasattr(_native, "show_settings_page"):
        _native.show_settings_page(
            int(page["page_id"]),
            str(page["title"]),
            page["parent_id"] if page["parent_id"] is None
            else int(page["parent_id"]),
            page["rows"],
        )
        return
    print("[xuogram] settings page %s (%s): %d rows"
          % (page["page_id"], page["title"], len(page["rows"])))


def release_page(page_id) -> None:
    """Drop a page and everything below it in the navigation stack."""
    with _lock:
        page_id = int(page_id)
        page = _pages.pop(page_id, None)
        if page is None:
            return
        for other in [pid for pid, p in _pages.items() if p.parent == page_id]:
            _pages.pop(other, None)


def _call_create_settings(instance):
    """``create_settings()`` with every failure mode flattened to a list."""
    maker = getattr(instance, "create_settings", None)
    if not callable(maker):
        return []
    try:
        rows = maker()
    except Exception as exc:                        # noqa: BLE001
        _log("create_settings() failed for %s: %s"
             % (getattr(instance, "__id__", "?"), exc))
        return []
    if rows is None:
        return []
    if not isinstance(rows, (list, tuple)):
        rows = [rows]
    # Plugins may nest a list per group; flatten one level, which is what the
    # Android host does when it fills the settings list.
    flat = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            flat.extend(row)
        else:
            flat.append(row)
    return flat


# --------------------------------------------------------------------------- #
# Row classification
# --------------------------------------------------------------------------- #

# Attribute names each real row type is known to use for its label.  The
# Android client is not consistent about this: Header/Text take ``text``,
# the value rows take ``title``.
_LABEL_ATTRS = ("title", "text", "label", "name", "value_text")

# Value rows, in the order the host treats them.
_VALUE_ROWS = {
    "switch": "switch",
    "input": "input",
    "edittext": "textarea",
    "textarea": "textarea",
    "selector": "selector",
    "list": "selector",
    "spinner": "selector",
    "combobox": "selector",
}

_DECOR_ROWS = {
    "header": "header",
    "divider": "divider",
    "separator": "divider",
    "text": "info",
    "info": "info",
    "description": "info",
}


def _classify(row) -> str:
    """Name the row after its class, whatever the plugin called it.

    The result is the single source of truth: both the descriptor the host
    renders and the activate_row() that opens a sub-page must agree on it, or
    a row drawn as a button would silently do nothing when pressed.
    """
    name = type(row).__name__.strip().lower()
    callback = _callback_of(row)
    if name in _VALUE_ROWS:
        kind = _VALUE_ROWS[name]
    elif name in _DECOR_ROWS:
        kind = _DECOR_ROWS[name]
    elif name in ("action", "button", "clickable"):
        kind = "action"
    elif name in ("subpage", "page", "navigation", "navigate"):
        kind = "subpage"
    elif getattr(row, "options", None) is not None and not callable(
            getattr(row, "options", None)):
        kind = "selector"
    elif callback is not None:
        kind = "action"
    else:
        kind = "unknown"

    if kind == "info" and callback is not None:
        kind = "action"          # a Text row with a callback is a button
    if kind == "action":
        subpage = _attr(row, "subpage", "page", "items", "children",
                        default=None)
        if callable(subpage):
            kind = "subpage"
    return kind


def _attr(row, *names, default=None):
    for name in names:
        value = getattr(row, name, None)
        if value is not None:
            return value
    return default


def _callback_of(row):
    for name in ("callback", "on_change", "on_value_change", "on_changed",
                 "on_click", "onClick", "action", "handler"):
        value = getattr(row, name, None)
        if callable(value):
            return value
    return None


def _label(row) -> str:
    for name in _LABEL_ATTRS:
        value = getattr(row, name, None)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, (int, float)) and value:
            return str(value)
    return ""


def _options_of(row) -> tuple[list, list]:
    """Return ``(labels, values)`` for a selector row.

    The Android client accepts a list of strings and a list of
    ``(value, label)`` pairs interchangeably, so both are accepted here.
    """
    raw = _attr(row, "options", "values", "items", default=None)
    if raw is None or callable(raw):
        return [], []
    if isinstance(raw, (str, bytes)):
        return [str(raw)], [str(raw)]
    labels, values = [], []
    try:
        iterator = list(raw)
    except TypeError:
        return [], []
    for entry in iterator:
        if isinstance(entry, (tuple, list)) and len(entry) >= 2:
            values.append(entry[0])
            labels.append(str(entry[1]))
        elif isinstance(entry, dict) and "label" in entry:
            labels.append(str(entry["label"]))
            values.append(entry.get("value"))
        else:
            labels.append("" if entry is None else str(entry))
            values.append(entry)
    return labels, values


def _current_value(row, kind, labels, values) -> object:
    """The value the widget should start with.

    ``Selector.default`` is an **index**, not a value — that is the Android
    contract and several plugins rely on it.
    """
    if kind == "switch":
        return bool(_attr(row, "default", "default_value", "value", default=False))
    if kind in ("input", "textarea"):
        default = _attr(row, "default", "default_value", "value", default="")
        return "" if default is None else str(default)
    if kind == "selector":
        default = _attr(row, "default", "default_value", "selected", default=None)
        index = -1
        if isinstance(default, bool):
            index = -1
        elif isinstance(default, int):
            index = default
        elif isinstance(default, str):
            index = values.index(default) if default in values else -1
        elif default is not None and default in values:
            index = values.index(default)
        if not 0 <= index < len(values):
            index = 0 if values else -1
        return index
    return None


def _depends_on(row) -> str:
    value = _attr(row, "depends_on", "dependsOn", "require", default=None)
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)) and value:
        return str(value[0])
    return ""


def _describe(page_id: int, title: str, rows: list, parent) -> dict:
    described = [_describe_row(row, index) for index, row in enumerate(rows)]
    _apply_depends(described)
    return {
        "page_id": page_id,
        "parent_id": parent,
        "title": title,
        "rows": _strip(described),
    }


def _describe_row(row, index: int) -> dict:
    kind = _classify(row)
    labels, values = _options_of(row)
    selected = _current_value(row, "selector", labels, values)
    if "enabled" in getattr(row, "__dict__", {}):
        enabled = bool(getattr(row, "enabled"))
    else:
        enabled = not bool(_attr(row, "disabled", default=False))

    return {
        "index": index,
        "type": kind,
        "title": _label(row),
        "subtitle": str(_attr(row, "subtitle", "description", default="") or ""),
        "text": str(_attr(row, "text", "title", default="") or ""),
        "icon": str(_attr(row, "icon", "icon_name", "drawable", default="") or ""),
        "key": str(_attr(row, "key", default="") or ""),
        "alias": str(_attr(row, "link_alias", "alias", default="") or ""),
        "hint": str(_attr(row, "hint", "help", default="") or ""),
        "placeholder": str(_attr(row, "placeholder", "hint_text", default="") or ""),
        "value": selected if kind == "selector" else _current_value(
            row, kind, labels, values),
        "options": labels,
        "option_values": values,
        "selected": selected if kind == "selector" else -1,
        "enabled": enabled,
        "visible": True,
        "rows": int(_attr(row, "rows", "lines", default=4) or 4),
        "_row": row,
    }


def _apply_depends(described: list) -> None:
    """Hide rows whose ``depends_on`` target is currently falsy."""
    by_key = {}
    for item in described:
        for name in (item["key"], item["alias"], item["title"]):
            if name:
                by_key.setdefault(name, item)
    for item in described:
        need = _depends_on(item["_row"])
        if not need:
            continue
        target = by_key.get(need)
        if target is None:
            item["visible"] = False       # a row that hides on a missing
            continue                      # key would be unreachable anyway
        value = target["value"]
        if isinstance(value, int) and target["type"] == "selector":
            value = target["options"][value] if 0 <= value < len(
                target["options"]) else ""
        item["visible"] = bool(value)


def _strip(described: list) -> list:
    """The wire form: no live objects, only JSON-safe scalars."""
    return [{name: item[name] for name in
             ("index", "type", "title", "subtitle", "text", "icon", "key",
              "alias", "hint", "placeholder", "value", "options",
              "option_values", "selected", "enabled", "visible", "rows")}
            for item in described]


# --------------------------------------------------------------------------- #
# Calls the host makes back
# --------------------------------------------------------------------------- #

def apply_change(page_id, index, value) -> bool:
    """Hand a new value to the row that owns it. Returns True when the page
    must be rebuilt, which is what every dynamic plugin needs.

    ``key`` is deliberately not used as the storage key: at least one plugin
    renders one key while reading and writing a different one.  The plugin's
    own ``on_change`` is the only trustworthy path to its storage.
    """
    with _lock:
        page = _pages.get(int(page_id))
        if page is None:
            return False
        row = page.rows[int(index)] if 0 <= int(index) < len(page.rows) else None
    if row is None:
        return False
    kind = _classify(row)
    if kind == "selector":
        labels, values = _options_of(row)
        value = values[int(value)] if 0 <= int(value) < len(values) else None
    callback = _callback_of(row)
    if callback is None:
        return True
    try:
        callback(value)
    except Exception as exc:                        # noqa: BLE001
        _log("settings callback failed on %s: %r"
             % (type(row).__name__, exc))
    return True


def activate_row(page_id, index):
    """Activate a non-value row.

    Returns a new page descriptor for a sub-page, or ``None`` when the row
    was an action with nothing to navigate to.
    """
    with _lock:
        page = _pages.get(int(page_id))
        if page is None:
            return None
        row = page.rows[int(index)] if 0 <= int(index) < len(page.rows) else None
    if row is None:
        return None
    kind = _classify(row)
    if kind not in ("action", "subpage"):
        return None

    title = _label(row)
    callback = _callback_of(row)
    source = _attr(row, "subpage", "page", "items", "children", default=None)
    if source is None and callable(callback):
        source = callback

    rows: list = []
    if callable(source):
        try:
            source = source()
        except Exception as exc:                    # noqa: BLE001
            _log("sub-page builder failed for %s: %r" % (title, exc))
            source = None
    if isinstance(source, (list, tuple)):
        for entry in source:
            if isinstance(entry, (list, tuple)):
                rows.extend(entry)
            else:
                rows.append(entry)
    elif isinstance(source, str) and source:
        # A sub-page identified by name: ask the plugin for that page's rows.
        rows = _page_rows_by_name(page, source)

    if callback is not None and not rows:
        try:
            callback()
        except Exception as exc:                    # noqa: BLE001
            _log("settings action failed for %r: %r" % (title, exc))
        return None
    if not rows:
        return None

    new_id = _allocate(page.plugin_id, title, rows, page.page_id)
    described = _describe(new_id, title, rows, page.page_id)
    publish(described)
    return described


def _page_rows_by_name(page, name: str) -> list:
    """Look for a sub-page factory on the plugin by a few usual names."""
    instance = _instance(page.plugin_id)
    if instance is None:
        return []
    for attr in (name, "create_" + name, "get_" + name, "build_" + name,
                 "page_" + name):
        maker = getattr(instance, attr, None)
        if callable(maker):
            try:
                produced = maker()
            except Exception:                       # noqa: BLE001
                continue
            if isinstance(produced, (list, tuple)):
                return [row for entry in produced for row in
                        (entry if isinstance(entry, (list, tuple)) else [entry])]
    return []


def _log(message: str) -> None:
    if _native is not None:
        try:
            _native.log("[xuogram] " + message)
            return
        except Exception:                            # noqa: BLE001
            pass
    print("[xuogram] " + message)
