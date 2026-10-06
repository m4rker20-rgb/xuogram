"""Offline smoke test for the xuogram plugin layer.

Runs the whole plugin stack — shims, loader, ``.plugin`` loader — against the
real example plugins **without** Telegram, using a fake ``xuogram_native``.
That is the fastest way to find out whether a plugin file would even load, and
it is what CI can run on every change.

    python xuogram\\test\\test_plugins_offline.py
    python xuogram\\test\\test_plugins_offline.py "C:\\path\\to\\*.plugin"

Exit code 0 when every plugin loaded, 1 otherwise.
"""

from __future__ import annotations

import glob
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.join(os.path.dirname(HERE), "runtime")
DEFAULT_SAMPLES = r"C:\Users\user2\Desktop\Новая папка (10)\примеры\*.plugin"

# Плагины, которые xuogram заведомо не исполняет: Android-плагин может прийти
# как DEX-полезная нагрузка, а xuogram — это CPython, а не ART. Их отказ
# заложен архитектурой, поэтому он не считается регрессией.
EXPECTED_UNSUPPORTED = {
    "spam_collapse": "DEX payload; xuogram is CPython, not an ART runtime",
}


# --------------------------------------------------------------------------- #
# A stand-in for the C++ module, so plugins can be exercised outside Telegram.
# --------------------------------------------------------------------------- #

class FakeNative:
    """Implements just enough of ``xuogram_native`` to drive the shims."""

    def __init__(self) -> None:
        self.hooks = []              # (id, owner, method, arity, phase)
        self.menu_items = []
        self.listeners = []
        self.dialogs = []
        self.bulletins = []
        self.log_lines = []
        self.settings = {}
        self._next_id = 1
        self.plugins_path_value = ""

    # -- hooks ------------------------------------------------------------ #

    def add_hook(self, owner="", method="", arity=0, phase="before", order=0,
                 callable=None, self_obj=None):
        handle = self._next_id
        self._next_id += 1
        self.hooks.append((handle, owner, method, arity, phase, order))
        return handle

    def remove_hook(self, handle) -> bool:
        before = len(self.hooks)
        self.hooks = [h for h in self.hooks if h[0] != handle]
        return len(self.hooks) != before

    def set_enabled(self, plugin_id, enabled) -> bool:
        return bool(enabled)

    def is_enabled(self, plugin_id) -> bool:
        return True

    def stats(self) -> str:
        return "%d hooks" % len(self.hooks)

    # -- host services ---------------------------------------------------- #

    def log(self, line) -> None:
        self.log_lines.append(str(line))

    def app_version(self) -> str:
        return "4.16.0 xuogram offline"

    def data_path(self, plugin_id="") -> str:
        return os.path.join(self.plugins_path_value, "data_%s" % (plugin_id or "0"))

    def plugins_path(self) -> str:
        return self.plugins_path_value

    def runtime_path(self) -> str:
        return RUNTIME

    # -- account ----------------------------------------------------------- #

    def current_user_id(self, account=0) -> int:
        return 777000

    def current_user(self, account=0):
        return {"id": 777000, "first_name": "Offline", "last_name": "Tester",
                "username": "xuogram_offline", "phone": "+10000000000",
                "premium": False, "bot": False, "verified": True}

    def is_premium(self, account=0) -> bool:
        return False

    def is_verified(self, account=0) -> bool:
        return True

    def current_user_phone(self, account=0) -> str:
        return "+10000000000"

    def account_instance(self, account=0):
        return {"account": account, "user_id": 777000, "is_premium": False,
                "name": "Offline Tester"}

    def push_plugin(self, plugin_id, enabled) -> None:
        pass

    def pop_plugin(self, plugin_id) -> None:
        pass

    def plugin_id(self, value=None):
        return 0

    def dispatch(self, name, *args) -> int:
        return 0

    # -- UI ---------------------------------------------------------------- #

    def show_bulletin(self, text, kind="info", timeout_ms=3000) -> bool:
        self.bulletins.append((kind, str(text)))
        return True

    def show_dialog(self, title, message, buttons, kind) -> bool:
        self.dialogs.append((title, message, buttons))
        return True

    def save_settings(self, values) -> bool:
        self.settings.update(values or {})
        return True

    def load_settings(self, keys=None):
        if keys is None:
            return dict(self.settings)
        return {key: self.settings[key] for key in keys if key in self.settings}

    def add_menu_item(self, menu_type=0, text="", icon=None, priority=0,
                      callback=None, plugin_id=""):
        handle = self._next_id
        self._next_id += 1
        self.menu_items.append((handle, menu_type, text, plugin_id))
        return handle

    def remove_menu_item(self, handle) -> bool:
        before = len(self.menu_items)
        self.menu_items = [m for m in self.menu_items if m[0] != handle]
        return len(self.menu_items) != before

    def add_listener(self, event, callback, plugin_id=""):
        handle = self._next_id
        self._next_id += 1
        self.listeners.append((handle, event, plugin_id))
        return handle

    def remove_listener(self, handle) -> bool:
        before = len(self.listeners)
        self.listeners = [item for item in self.listeners if item[0] != handle]
        return len(self.listeners) != before

    def find_class(self, name):
        """No real classes offline — the Android stub layer answers this."""
        return None

    def run_on_ui_thread(self, callback, delay_ms=0) -> bool:
        # Run inline: the host would queue this onto the Qt thread.
        try:
            callback()
        except Exception:                            # noqa: BLE001
            self.log("run_on_ui_thread callback failed: %s"
                     % traceback.format_exc())
        return True


def install_fake_native(plugins_dir: str) -> FakeNative:
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader("xuogram_native", loader=None))
    fake = FakeNative()
    fake.plugins_path_value = plugins_dir
    for name in dir(fake):
        if not name.startswith("_"):
            setattr(module, name, getattr(fake, name))
    sys.modules["xuogram_native"] = module
    return fake


# --------------------------------------------------------------------------- #
# Test driver
# --------------------------------------------------------------------------- #

def stage_plugins(patterns) -> str:
    """Copy the samples into a throw-away ``.plugins_xuogram`` folder."""
    sources = []
    for pattern in patterns:
        matched = sorted(glob.glob(pattern))
        if matched:
            sources.extend(matched)
        else:
            print("no files match %s" % pattern)
    if not sources:
        raise SystemExit("nothing to test: no .plugin files found")

    root = tempfile.mkdtemp(prefix="xuogram_offline_")
    plugins_dir = os.path.join(root, ".plugins_xuogram")
    os.makedirs(plugins_dir, exist_ok=True)
    for path in sources:
        shutil.copyfile(path, os.path.join(plugins_dir,
                                           os.path.basename(path)))
    print("staged %d plugin files into %s\n" % (len(sources), plugins_dir))
    return root


def main(argv) -> int:
    # Plugin output is full of emoji and Cyrillic; the Windows console
    # default (cp1251/cp866) would abort the run with UnicodeEncodeError.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    patterns = argv[1:] or [DEFAULT_SAMPLES]
    root = stage_plugins(patterns)
    plugins_dir = os.path.join(root, ".plugins_xuogram")

    sys.path.insert(0, RUNTIME)
    fake = install_fake_native(plugins_dir)

    import plugin_manager as pm

    manager = pm.PluginManager(plugins_dir)
    discovered = manager.discover()
    print("discovered %d plugins" % len(discovered))
    print("%-34s %-26s %-22s %s" % ("ID", "NAME", "AUTHOR", "VERSION"))
    print("-" * 92)
    for info in discovered:
        print("%-34s %-26s %-22s %s"
              % (info.plugin_id[:34], info.name[:26], info.author[:22],
                 info.version or "-"))
    print("")

    # Silence plugin chatter unless we are diagnosing a failure.
    verbose = os.environ.get("XUOGRAM_VERBOSE") == "1"
    results = []
    for info in discovered:
        buffer = io.StringIO()
        stdout = sys.stdout
        if not verbose:
            sys.stdout = buffer
        try:
            loaded = manager.load(info, app_version=fake.app_version())
            results.append((info, True, ""))
            hooks = len([h for h in fake.hooks
                         if h[1] and h[2]])
        except Exception as exc:                      # noqa: BLE001
            results.append((info, False, "%s: %s" % (type(exc).__name__, exc)))
            hooks = 0
        finally:
            sys.stdout = stdout

        status = "OK  " if results[-1][1] else "FAIL"
        detail = results[-1][2]
        if results[-1][1]:
            detail = "%d hooks, %d log lines" % (hooks, len(buffer.getvalue()))
        print("%-6s %-32s %s" % (status, info.plugin_id[:32], detail))

    print("")
    ok = sum(1 for _, good, _ in results if good)
    print("loaded %d/%d" % (ok, len(results)))

    if not verbose:
        print("\n--- native log (plugin output) ---")
        for line in fake.log_lines[:40]:
            print(line)
        if len(fake.log_lines) > 40:
            print("... %d more lines" % (len(fake.log_lines) - 40))

    failures = [(info, error) for info, good, error in results if not good]
    if failures:
        print("\n--- failures ---")
        for info, error in failures:
            print("%s: %s" % (info.plugin_id, error))
        if os.environ.get("XUOGRAM_TRACEBACK") == "1":
            for info, _ in failures:
                try:
                    manager.load(info, app_version=fake.app_version())
                except Exception:                      # noqa: BLE001
                    print(traceback.format_exc())

    unexpected = [(info, error)
                  for info, error in failures
                  if info.plugin_id not in EXPECTED_UNSUPPORTED]
    expected = len(failures) - len(unexpected)
    if expected:
        print("\nожидаемые отказы (платформа их не поддерживает, "
              "это не регрессия): %d" % expected)
        for info, _ in failures:
            if info.plugin_id in EXPECTED_UNSUPPORTED:
                print("  %s - %s" % (info.plugin_id,
                                     EXPECTED_UNSUPPORTED[info.plugin_id]))

    shutil.rmtree(root, ignore_errors=True)
    if unexpected:
        print("\nНЕОЖИДАННЫХ ОТКАЗОВ: %d" % len(unexpected))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
