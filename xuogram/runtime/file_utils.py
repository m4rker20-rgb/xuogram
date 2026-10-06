"""``file_utils`` — where plugins store their data.

xuogram confines every plugin to a single folder:

    <Telegram data dir>/.plugins_xuogram/

That folder holds the ``.plugin`` files, each plugin's JSON settings and
anything the plugin writes through :func:`get_files_dir`.  Nothing outside it
is writable from Python — see ``sandbox.py`` in the runtime root.
"""

from __future__ import annotations

import os
import re
import shutil

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover
    _native = None

__all__ = [
    "PLUGINS_FOLDER_NAME",
    "get_plugins_dir",
    "get_files_dir",
    "ensure_dir_exists",
    "safe_join",
    "is_inside_plugins_dir",
    "list_dir",
    "remove_file",
    "copy_file",
]

PLUGINS_FOLDER_NAME = ".plugins_xuogram"


def get_plugins_dir() -> str:
    """Absolute path of ``.plugins_xuogram``.  Created on first use."""
    if _native is not None and hasattr(_native, "plugins_path"):
        base = _native.plugins_path()
    else:  # pragma: no cover - outside the client
        base = os.path.join(os.path.expanduser("~"), PLUGINS_FOLDER_NAME)
    try:
        os.makedirs(base, exist_ok=True)
    except OSError:
        pass
    return base


def get_files_dir(plugin_id=None) -> str:
    """Per-plugin data directory inside ``.plugins_xuogram``."""
    base = get_plugins_dir()
    if plugin_id is None:
        return base
    path = os.path.join(base, "data_%s" % safe_name(plugin_id))
    ensure_dir_exists(path)
    return path


def safe_name(value) -> str:
    """Turn an arbitrary id into something safe to use as a folder name.

    Plugin ids are strings (``"boykisser_meow"``), but a numeric id is still
    accepted so the Android spelling keeps working.
    """
    text = str(value).strip()
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", text).strip("._-")
    return cleaned[:64] or "plugin"


def ensure_dir_exists(path: str) -> bool:
    """``mkdir -p``.  Returns ``True`` when the directory exists afterwards."""
    if not path:
        return False
    try:
        os.makedirs(path, exist_ok=True)
        return True
    except OSError:
        return os.path.isdir(path)


def is_inside_plugins_dir(path: str) -> bool:
    """Guard used before every write a plugin performs."""
    try:
        root = os.path.realpath(get_plugins_dir())
        target = os.path.realpath(os.path.join(root, str(path)))
    except (OSError, ValueError):
        return False
    return target == root or target.startswith(root + os.sep)


def safe_join(*parts: str) -> str:
    """Join inside ``.plugins_xuogram``, refusing to escape it."""
    root = get_plugins_dir()
    candidate = os.path.join(root, *[str(part) for part in parts])
    if not is_inside_plugins_dir(candidate):
        raise PermissionError(
            "path %r is outside %s" % (candidate, PLUGINS_FOLDER_NAME)
        )
    return candidate


def list_dir(path: str):
    """Directory entries, or ``[]`` when the directory does not exist."""
    try:
        return sorted(os.listdir(path))
    except OSError:
        return []


def remove_file(path: str) -> bool:
    if not is_inside_plugins_dir(path):
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def copy_file(source: str, destination: str) -> bool:
    if not is_inside_plugins_dir(destination):
        return False
    try:
        shutil.copyfile(source, destination)
        return True
    except OSError:
        return False
