"""Desktop UI helpers for plugins.

Submodules are imported lazily so that ``import ui`` stays cheap and a broken
optional piece cannot take the whole package down:

    from ui.settings import SimpleSettingFactory
    from ui.bulletin import BulletinHelper
    from ui.alert import AlertDialogBuilder
"""

__all__ = ["settings", "bulletin", "alert"]

__version__ = "1.0"


def __getattr__(name):
    if name in __all__:
        import importlib

        module = importlib.import_module("%s.%s" % (__name__, name))
        globals()[name] = module
        return module
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


def __dir__():
    return sorted(set(globals()) | set(__all__))
