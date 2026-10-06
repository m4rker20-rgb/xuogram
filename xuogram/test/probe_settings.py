"""Probe: call ``create_settings()`` on every example plugin.

The offline smoke test only proves a plugin *loads*; it never asks the plugin
for its settings page.  That is where the real API surface hides: the Android
client's ``ui.settings`` rows are declared positionally as often as by keyword,
they carry live callbacks, and the shim has to accept whatever the plugins
actually pass.  This probe prints, per plugin, either the failure or the shape
of every row it produced, so the C++ renderer can be written against facts
instead of guesses.

    python xuogram\\test\\probe_settings.py
    XUOGRAM_VERBOSE=1 python xuogram\\test\\probe_settings.py <plugin-id>
"""

from __future__ import annotations

import io
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))

# Тот же список заложенных ограничений, что и в test_plugins_offline.py:
# DEX-плагин xuogram не исполняет, это не регрессия.
EXPECTED_UNSUPPORTED = {
    "spam_collapse": "DEX payload; xuogram is CPython, not an ART runtime",
}
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_plugins_offline as harness  # noqa: E402


def describe(row) -> str:
    """One line per row: class, title, and the fields the host cares about."""
    name = type(row).__name__
    parts = [name]
    for attr in ("title", "text", "label", "name"):
        if hasattr(row, attr) and not callable(getattr(row, attr)):
            parts.append("%s=%r" % (attr, _short(getattr(row, attr))))
            break
    for attr in ("link_alias", "key", "default", "default_value", "icon",
                 "depends_on", "placeholder", "rows", "id"):
        if hasattr(row, attr):
            value = getattr(row, attr)
            if callable(value) and attr == "id":
                continue
            parts.append("%s=%r" % (attr, _short(value)))
    for attr in ("callback", "on_change", "on_click", "on_value_change"):
        if callable(getattr(row, attr, None)):
            parts.append("%s=%s" % (attr, getattr(row, attr).__name__))
    options = getattr(row, "options", None)
    if options:
        parts.append("options=%r" % (_short(options),))
    return "  " + " ".join(parts)


def _short(value, limit=70):
    text = repr(value)
    return text if len(text) <= limit else text[:limit - 3] + "..."


def main(argv) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    only = argv[1] if len(argv) > 1 else None
    root = harness.stage_plugins([harness.DEFAULT_SAMPLES])
    plugins_dir = os.path.join(root, ".plugins_xuogram")
    sys.path.insert(0, harness.RUNTIME)
    harness.install_fake_native(plugins_dir)

    import plugin_manager as pm

    manager = pm.PluginManager(plugins_dir)
    verbose = os.environ.get("XUOGRAM_VERBOSE") == "1"

    good = bad = 0
    for info in manager.discover():
        if only and only not in info.plugin_id:
            continue
        try:
            # The sandbox refuses os.devnull (it is outside the plugins
            # folder, which is the point of the sandbox), so silence plugin
            # chatter with an in-memory buffer instead.
            sys.stdout = io.StringIO()
            manager.load(info, app_version="4.16.0 xuogram offline")
        except Exception:                              # noqa: BLE001
            sys.stdout = sys.__stdout__
            if info.plugin_id in EXPECTED_UNSUPPORTED:
                print("%-34s LOAD FAILED (ожидаемо: %s)"
                      % (info.plugin_id[:34],
                         EXPECTED_UNSUPPORTED[info.plugin_id]))
            else:
                print("%-34s LOAD FAILED" % info.plugin_id[:34])
                bad += 1
            continue
        try:
            rows = manager.plugins[str(info.plugin_id)].instance.create_settings()
        except Exception as exc:                       # noqa: BLE001
            sys.stdout = sys.__stdout__
            print("%-34s create_settings() RAISED %s: %s"
                  % (info.plugin_id[:34], type(exc).__name__, exc))
            if os.environ.get("XUOGRAM_TRACEBACK") == "1":
                traceback.print_exc()
            bad += 1
            continue
        finally:
            sys.stdout = sys.__stdout__

        if rows is None:
            rows = []
        elif not isinstance(rows, (list, tuple)):
            rows = [rows]
        print("%-34s %d rows" % (info.plugin_id[:34], len(rows)))
        for row in rows:
            print(describe(row))
        good += 1

    print("\n%d plugin(s) produced a page, %d failed" % (good, bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
