#!/usr/bin/env python
"""Unit tests for runtime/settings_model.py.

settings_model is the only piece of the settings path that can be tested
without Qt: it turns the live Python row objects into a JSON-safe descriptor
and keeps the reverse channel (apply_change / activate_row / refresh /
release) working.  Everything here drives the module directly, with a fake
xuogram_native standing in for the C++ host.

Run:  python E:\\xuogram\\xuogram\\test\\test_settings_model.py
"""

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.normpath(os.path.join(HERE, os.pardir, "runtime"))
PLUGINS = r"C:\Users\user2\Desktop\Новая папка (10)\примеры"

sys.path.insert(0, RUNTIME)


# --------------------------------------------------------------------------- #
# Fake host
# --------------------------------------------------------------------------- #

class FakeNative:
    """Records what settings_model hands to the C++ side."""

    def __init__(self):
        self.pages = []            # (page_id, title, parent_id, rows)
        self.logs = []

    def log(self, message):
        self.logs.append(str(message))

    def show_settings_page(self, page_id, title, parent_id, rows):
        self.pages.append((int(page_id), str(title),
                           None if parent_id is None else int(parent_id),
                           rows))

    @property
    def last(self):
        return self.pages[-1] if self.pages else None


def install_fake_native():
    module = types.ModuleType("xuogram_native")
    fake = FakeNative()
    for name in dir(fake):
        if not name.startswith("_") and name != "last":
            setattr(module, name, getattr(fake, name))
    sys.modules["xuogram_native"] = module
    return fake


# --------------------------------------------------------------------------- #
# Row doubles
#
# Named exactly like the real ui.settings classes because settings_model
# classifies a row by its class name first.  The shapes mirror what the 16
# sample .plugin files actually pass.
# --------------------------------------------------------------------------- #

class Header:
    def __init__(self, text="", **kw):
        self.text = text


class Divider:
    pass


class Text:
    def __init__(self, text="", callback=None, **kw):
        self.text = text
        if callback is not None:
            self.callback = callback


class Switch:
    def __init__(self, title="", default=False, on_change=None, key="",
                 link_alias="", icon="", **kw):
        self.title = title
        self.default = default
        self.key = key
        self.link_alias = link_alias
        self.icon = icon
        self.seen = []
        if on_change is not None:
            self.on_change = lambda value: (self.seen.append(value),
                                            on_change(value))


class Input:
    def __init__(self, title="", default="", on_change=None, key="",
                 depends_on=None, **kw):
        self.title = title
        self.default = default
        self.key = key
        if depends_on is not None:
            self.depends_on = depends_on
        self.seen = []
        if on_change is not None:
            self.on_change = lambda value: (self.seen.append(value),
                                            on_change(value))


class EditText(Input):
    pass


class Selector:
    """`default` is an INDEX here, which is the Android contract."""

    def __init__(self, title="", options=None, default=0, on_change=None,
                 key="", **kw):
        self.title = title
        self.options = list(options or [])
        self.default = default
        self.key = key
        self.seen = []
        if on_change is not None:
            self.on_change = lambda value: (self.seen.append(value),
                                            on_change(value))


class FakePlugin:
    """A plugin whose create_settings() returns a list of live rows.

    ``build`` mirrors what real plugins do: each call makes *new* row objects
    out of the stored settings, so a row that was edited no longer reflects the
    new value and the host has to ask again.  That is exactly the case
    build_page(page_id) has to survive.
    """

    def __init__(self, rows=None, raises=None, name="Demo", build=None):
        self.__id__ = name.lower()
        self.__plugin_name__ = name
        self.name = name
        self.rows = rows
        self.raises = raises
        self.build = build
        self.state = {}
        self.calls = 0

    def create_settings(self):
        self.calls += 1
        if self.raises:
            raise self.raises
        if self.build is not None:
            return list(self.build(self.state))
        return list(self.rows or [])


def register(plugin_id, plugin):
    """Put the plugin where settings_model._instance() expects to find it."""
    import plugin_manager
    entry = types.SimpleNamespace(instance=plugin)
    plugin_manager.manager.plugins[str(plugin_id)] = entry


# --------------------------------------------------------------------------- #
# Assertions
# --------------------------------------------------------------------------- #

FAILURES = []
PASSED = 0


def check(condition, what):
    global PASSED
    if condition:
        PASSED += 1
        print("  ok   %s" % what)
    else:
        FAILURES.append(what)
        print("  FAIL %s" % what)


def section(name):
    print("\n== %s" % name)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #

def main() -> int:
    native = install_fake_native()
    import settings_model as sm
    import plugin_manager

    section("descriptor shape")
    events = []
    switch = Switch(title="Enabled", default=True, on_change=events.append,
                    key="acw_enabled", link_alias="wallpaper_enabled",
                    icon="ic_switch")
    selector = Selector(title="Mode", options=["low", "mid", "high"],
                        default=2, on_change=events.append, key="mode")
    editor = EditText(title="URL", default="https://example", key="url",
                      on_change=events.append)
    header = Header(text="Section")
    divider = Divider()
    info = Text(text="Just a paragraph")
    click = Text(text="Open dialog", callback=lambda: events.append("clicked"))
    plugin = FakePlugin([header, divider, switch, selector, editor, info,
                         click])
    register("demo", plugin)

    page = sm.build_page("demo")
    check(page is not None, "build_page returns a descriptor")
    rows = page["rows"]
    check(len(rows) == 7, "all seven rows survive (%d)" % len(rows))
    kinds = [r["type"] for r in rows]
    check(kinds == ["header", "divider", "switch", "selector", "textarea",
                    "info", "action"],
          "row kinds: %s" % kinds)
    for row in rows:
        missing = [name for name in sm.SCHEMA if name not in row]
        check(not missing, "row %d carries every SCHEMA key (missing %s)"
              % (row["index"], missing or "-"))
    check(rows[2]["alias"] == "wallpaper_enabled",
          "link_alias lands in alias, not key")
    check(rows[2]["icon"] == "ic_switch", "icon reaches the host")
    check(rows[3]["options"] == ["low", "mid", "high"],
          "selector options survive")
    check(rows[3]["selected"] == 2, "Selector.default=2 is read as an index")
    check(native.pages == [],
          "build_page only builds; publishing is somebody else's job")
    sm.publish(page)
    check(native.last is not None and native.last[0] == page["page_id"],
          "publish hands the page to show_settings_page")
    check(native.last[3] is page["rows"], "publish passes the wire rows")

    section("values travel to the plugin, not the key")
    check(sm.apply_change(page["page_id"], 2, False) is True,
          "apply_change asks for a rebuild")
    check(switch.seen == [False], "switch on_change got the bool")
    check(sm.apply_change(page["page_id"], 4, "https://other") is True,
          "textarea change accepted")
    check(editor.seen == ["https://other"], "EditText on_change got the text")
    check(sm.apply_change(page["page_id"], 3, 0) is True,
          "selector change accepted")
    check(selector.seen == ["low"],
          "selector callback gets the VALUE, not the index")

    section("out-of-range and missing rows are survivable")
    check(sm.apply_change(page["page_id"], 99, True) is False,
          "index past the end is ignored")
    check(sm.apply_change(99999, 0, True) is False,
          "unknown page is ignored")
    check(sm.activate_row(page["page_id"], 2) is None,
          "activating a switch is not a navigation")

    section("depends_on hides rows, and refresh really asks again")
    def build_deps(state):
        return [Switch(title="Show advanced", default=state.get("adv", False),
                       key="adv",
                       on_change=lambda value: state.__setitem__("adv", value)),
                Input(title="Advanced URL", key="adv_url", depends_on="adv")]

    plugin2 = FakePlugin(name="Deps", build=build_deps)
    register("deps", plugin2)
    page2 = sm.build_page("deps")
    check(page2["rows"][0]["visible"] is True, "the gate itself stays visible")
    check(page2["rows"][1]["visible"] is False,
          "a dependent row is hidden while its target is off")
    sm.apply_change(page2["page_id"], 0, True)
    refreshed = sm.refresh(page2["page_id"])
    check(refreshed["rows"][1]["visible"] is True,
          "and it comes back once the target is on")
    check(native.last[0] == page2["page_id"],
          "refresh republishes the same page id")
    check(plugin2.calls == 2,
          "refresh called create_settings() again, not a cached list")
    check(refreshed["rows"][0]["value"] is True,
          "the refreshed switch shows the value the plugin now stores")

    section("sub-pages")
    def build_extra():
        return [Header(text="Extra"), Input(title="Extra key", key="extra")]

    opener = Text(text="Advanced settings", callback=build_extra)
    plugin3 = FakePlugin([opener], name="Nested")
    register("nested", plugin3)
    page3 = sm.build_page("nested")
    check(page3["rows"][0]["type"] == "action",
          "a Text row with a callback is a button, not a paragraph")
    child = sm.activate_row(page3["page_id"], 0)
    check(child is not None, "activating the row produced a page")
    if child is not None:
        check(child["parent_id"] == page3["page_id"],
              "the child knows where to go back to")
        check(child["title"] == "Advanced settings",
              "the child is titled after the row")
        check(len(child["rows"]) == 2, "the child carries its own rows")
        check(native.last[0] == child["page_id"],
              "the child page was published, not just returned")
        back = sm.refresh(child["parent_id"])
        check(back["page_id"] == page3["page_id"],
              "refresh on the parent id returns the root page")

    section("release drops the whole stack")
    if child is not None:
        child_id = child["page_id"]
        root_id = page3["page_id"]
        sm.release_page(root_id)
        check(sm.refresh(root_id) is None, "the root page is gone")
        check(sm.refresh(child_id) is None, "and so is the page below it")
    else:
        check(False, "release needs a real child page")

    section("empty and failing plugins")
    empty = FakePlugin([], name="Nothing")
    register("empty", empty)
    empty_page = sm.build_page("empty")
    check(empty_page is not None and empty_page["rows"] == [],
          "a plugin with no settings still gets a page, just empty")

    register("none", FakePlugin(raises=ValueError("boom")))
    broken_page = sm.build_page("none")
    check(broken_page is not None and broken_page["rows"] == [],
          "create_settings() raising does not take the window down")
    check(any("boom" in line for line in native.logs),
          "and the failure reaches the log")
    check(sm.build_page("no-such-plugin") is None,
          "an unknown plugin has no page")

    section("nested lists are flattened")
    grouped = FakePlugin([[Header(text="A"), Input(title="a")],
                          [Input(title="b")]], name="Grouped")
    register("grouped", grouped)
    grouped_page = sm.build_page("grouped")
    check([r["title"] for r in grouped_page["rows"]] == ["A", "a", "b"],
          "a list of groups flattens into one row list")

    print("\n%d passed, %d failed" % (PASSED, len(FAILURES)))
    for item in FAILURES:
        print("  FAILED: %s" % item)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())