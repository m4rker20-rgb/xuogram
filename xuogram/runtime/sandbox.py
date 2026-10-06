"""Writes confined to a single folder.

What this actually does
-----------------------
Plugins run in-process, in the same Python interpreter as the host, so
**there is no sandbox and none is possible at the Python level**.  CPython
offers no isolation primitive for this, and no third-party project has
invented one that would survive contact with ``ctypes``.  Pretending
otherwise would be the most dangerous kind of bug.

What this module *does* give you is a guard rail that catches the accident,
which is by far the most common failure: a plugin that writes its cache into
the working directory, clobbers a file in the Telegram folder, or resolves a
path through a ``..`` and lands somewhere unexpected.  Every write goes
through one chokepoint, and everything outside the plugins folder raises
``PermissionError`` naming both the path and the plugin that asked.

What it deliberately does not stop
---------------------------------
``ctypes``, ``subprocess``, ``os.system``, raw ``socket`` use, and anything
that re-implements ``open`` itself.  A determined plugin can still do
anything the user can.  This is a correctness guard, not a security
boundary — run untrusted plugins in a separate process if you need one.

Usage
-----
``plugin_manager`` calls :func:`install` before the first plugin is imported,
and again for every reload so a freshly imported ``os`` module is wrapped
too.
"""

import builtins
import os
import shutil

__all__ = [
    "ALLOWED_ROOT_NAME",
    "allow",
    "allowed",
    "check_path",
    "install",
    "is_allowed",
    "is_installed",
    "reset",
    "uninstall",
]

#: Name of the single writable folder, relative to the data directory.
ALLOWED_ROOT_NAME = ".plugins_xuogram"

#: The folder everything is confined to. Set by :func:`install`.
_allowed_root = None
_installed = False
#: Extra paths granted on top of the root, e.g. the app's own temp dir.
_extra = set()


def _norm(path):
    """Absolute, symlink-resolved, case-folded path as a plain string."""
    try:
        text = os.fspath(path)
    except TypeError:
        text = str(path)
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    real = os.path.realpath(os.path.abspath(text))
    return os.path.normcase(real)


def _under(path, root):
    """True when *path* is *root* itself or lives inside it."""
    if path == root:
        return True
    return path.startswith(root.rstrip("\\/") + os.sep)


def allowed() -> str:
    """The folder writes are confined to. Empty before :func:`install`."""
    return _allowed_root or ""


def is_allowed(path) -> bool:
    """True when a write to *path* would be permitted."""
    if _allowed_root is None:
        return True                    # not installed: nothing to enforce
    real = _norm(path)
    if _under(real, _allowed_root):
        return True
    return any(_under(real, _norm(extra)) for extra in _extra)


def allow(path) -> str:
    """Grant write access to one more directory; returns the resolved path."""
    real = _norm(path)
    _extra.add(real)
    return real


def check_path(path, operation: str = "write") -> str:
    """Raise :class:`PermissionError` when *path* is outside the sandbox.

    Returns the resolved path when the write is fine, so callers can use it
    as ``path = sandbox.check_path(path)``.
    """
    real = _norm(path)
    if not is_allowed(real):
        raise PermissionError(
            "xuogram sandbox: a plugin tried to %s outside %s: %s\n"
            "Every file a plugin may create or change must live inside the "
            "plugins folder. Use file_utils.get_files_dir(plugin_id) for "
            "per-plugin storage." % (operation, _allowed_root, real)
        )
    return real


def install(allowed_root) -> str:
    """Confine writes to *allowed_root* and everything below it.

    Idempotent: calling it again re-wraps nothing and simply moves the root.
    """
    global _allowed_root, _installed
    _allowed_root = _norm(allowed_root)
    os.makedirs(_allowed_root, exist_ok=True)
    if _installed:
        return _allowed_root
    _wrap_open()
    _wrap_os()
    _wrap_shutil()
    _wrap_pathlib()
    _installed = True
    return _allowed_root


def is_installed() -> bool:
    return _installed


def uninstall() -> None:
    """Restore the originals. Only used by tests and hot reload."""
    global _installed
    if not _installed:
        return
    for module, attribute, original in _originals:
        setattr(module, attribute, original)
    _originals.clear()
    _installed = False


def reset() -> None:
    """Drop the extra grants but keep the wrappers."""
    _extra.clear()


# --------------------------------------------------------------------------- #
# Wrapping
# --------------------------------------------------------------------------- #

#: (module, attribute, original) triples, so uninstall() can put things back.
_originals = []


def _remember(module, attribute, original):
    _originals.append((module, attribute, original))
    return original


# Writing modes only. "rb" must stay untouched or every read would be checked
# against a folder the plugin is perfectly allowed to read from.
_WRITE_MODES = frozenset("wax+")


def _wrap_open() -> None:
    original = _remember(builtins, "open", builtins.open)

    def guarded_open(file, mode="r", *args, **kwargs):
        if "r" not in mode or any(flag in mode for flag in _WRITE_MODES):
            check_path(file, "open(%s)" % mode)
        return original(file, mode, *args, **kwargs)

    builtins.open = guarded_open


def _wrap_os() -> None:
    def make(name, operation):
        original = _remember(os, name, getattr(os, name))

        def guarded(path, *args, **kwargs):
            check_path(path, operation)
            return original(path, *args, **kwargs)

        guarded.__name__ = name
        guarded.__doc__ = original.__doc__
        setattr(os, name, guarded)

    for name, operation in (
        ("mkdir", "os.mkdir"),
        ("makedirs", "os.makedirs"),
        ("remove", "os.remove"),
        ("unlink", "os.unlink"),
        ("rmdir", "os.rmdir"),
        ("removedirs", "os.removedirs"),
        ("rename", "os.rename"),
        ("replace", "os.replace"),
    ):
        if hasattr(os, name):
            make(name, operation)

    # os.open takes flags rather than a mode string.
    original_open = _remember(os, "open", os.open)

    def guarded_open(path, flags, *args, **kwargs):
        # O_WRONLY=1, O_RDWR=2, O_CREAT=0x40, O_APPEND=0x400, O_TRUNC=0x200.
        if flags & (0o1 | 0o2 | 0o100 | 0o1000 | 0o2000):
            check_path(path, "os.open")
        return original_open(path, flags, *args, **kwargs)

    os.open = guarded_open


def _wrap_shutil() -> None:
    for name in ("copy", "copy2", "copyfile", "copytree", "move", "rmtree"):
        if not hasattr(shutil, name):
            continue
        original = _remember(shutil, name, getattr(shutil, name))

        def make(fn, operation):
            def guarded(*paths, **kwargs):
                # copytree's signature is (src, dst); move's is (src, dst).
                # Only the destination is written, the source is only read.
                for path in paths[1:2]:
                    check_path(path, operation)
                return fn(*paths, **kwargs)

            guarded.__name__ = fn.__name__
            guarded.__doc__ = fn.__doc__
            return guarded

        setattr(shutil, name, make(original, "shutil.%s" % name))


def _wrap_pathlib() -> None:
    try:
        import pathlib
    except ImportError:                              # pragma: no cover
        return
    for name in ("write_text", "write_bytes", "unlink", "mkdir", "rmdir",
                 "rename", "replace", "touch", "symlink_to", "hardlink_to"):
        method = getattr(pathlib.Path, name, None)
        if method is None:
            continue

        def make(fn, operation):
            def guarded(self, *args, **kwargs):
                # The first positional argument is the *other* end of the
                # link/rename, so check it too; for the rest self is it.
                check_path(getattr(self, "name", self), operation)
                for arg in args[:1]:
                    if isinstance(arg, (str, bytes)) or hasattr(arg, "__fspath__"):
                        check_path(arg, operation)
                return fn(self, *args, **kwargs)

            guarded.__name__ = fn.__name__
            guarded.__doc__ = fn.__doc__
            return guarded

        setattr(pathlib.Path, name, make(method, "Path.%s" % name))
