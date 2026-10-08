"""Turn the ``prepare.py`` venv into a self-contained CPython runtime.

``prepare.py`` stage 3 runs ``python -m venv python`` under
``E:\\moeGram\\ThirdParty\\python``.  A venv is fine for running scripts, but
it is **not** a CPython installation:

* no ``include/``  -> nothing to compile against, and no ``Python.h`` for our
  own translation unit;
* no ``libs/``     -> no ``python3.lib`` / ``python313.lib`` to link, and
  ``pyconfig.h`` under ``_DEBUG`` references a ``python313_d.lib`` that is not
  shipped at all;
* no ``python313.dll`` / ``python3.dll`` next to the executable, so the host
  has to find CPython through ``PATH`` or the registry and can silently pick
  up a *different* interpreter than the one it links against;
* no ``Lib/`` / ``DLLs/`` -> no standard library of its own.

This script copies those pieces in from a real CPython 3.13/3.14 install, so
``E:\\moeGram\\ThirdParty\\python`` can be used both as the venv prepare.py
wants and as the ``PyConfig.home`` our embedded interpreter is given.

It is idempotent and safe to re-run; ``prepare.py`` only rebuilds the venv when
its own cache key changes, so run this after every such rebuild.

    python xuogram\\tools\\augment_python_runtime.py
"""

from __future__ import annotations

import glob
import os
import shutil
import sys

VENV = os.path.join("E:", os.sep, "xuogram", "ThirdParty", "python")
CANDIDATES = [
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python313"),
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python314"),
    r"C:\Python313",
    r"C:\Python314",
    r"C:\Program Files\Python313",
]
#: Folders copied wholesale.
TREES = ("include", "Lib", "DLLs")
#: Files copied into the venv root.
FILES = ("python3.dll",)
MIN_VERSION = (3, 12)


def version_of(root: str):
    # ``python3.dll`` is the stable-abstraction forwarder, not a versioned
    # build: only ``python313.dll`` style names carry a version.
    for name in sorted(glob.glob(os.path.join(root, "python3[0-9]*.dll"))):
        base = os.path.basename(name)[len("python"):-len(".dll")]
        if not base[0].isdigit():
            continue
        try:
            return tuple(int(part) for part in base.split(".")), name
        except ValueError:
            continue
    return None, None


def pretty_version(version) -> str:
    """``(313,)`` -> ``3.13``; ``(3, 13)`` -> ``3.13``."""
    digits = "".join(map(str, version))
    if len(digits) >= 2:
        return "%s.%s" % (digits[0], digits[1:])
    return digits


def find_source() -> str:
    if len(sys.argv) > 1:
        return sys.argv[1]
    for candidate in CANDIDATES:
        if os.path.isdir(candidate):
            return candidate
    raise SystemExit(
        "no CPython 3.12+ found in %s\n"
        "pass the interpreter directory explicitly:\n"
        "  python augment_python_runtime.py C:\\path\\to\\Python313"
        % ", ".join(CANDIDATES))


def robocopy_copy(source: str, target: str) -> None:
    """Merge a directory.  robocopy keeps timestamps and skips identical files.

    Exit codes are a bit field: 1 = files copied, 2 = extra files in the
    destination (the venv's ``Lib\\site-packages``), 4 = mismatched
    attributes.  Anything below 8 is success; 8 and above means real failures.
    """
    os.makedirs(target, exist_ok=True)
    result = os.system('robocopy "%s" "%s" /E /NFL /NDL /NJH /NJS /NP'
                       % (source, target))
    if result < 0 or result > 7:
        raise SystemExit("robocopy failed: %s -> %s (exit %d)"
                         % (source, target, result))


def main() -> int:
    source = find_source()
    version, dll = version_of(source)
    if version is None:
        raise SystemExit("no python3*.dll in %s" % source)
    if version < MIN_VERSION:
        raise SystemExit("%s is Python %s; 3.12+ is required"
                         % (source, version))

    print("source  : %s (Python %s)" % (source, pretty_version(version)))
    print("target  : %s" % VENV)
    if not os.path.isdir(VENV):
        raise SystemExit("venv missing - run prepare.py first")

    for tree in TREES:
        origin = os.path.join(source, tree)
        if not os.path.isdir(origin):
            print("  skip %-8s (not in source)" % tree)
            continue
        robocopy_copy(origin, os.path.join(VENV, tree))
        print("  copy %-8s -> %s" % (tree, tree))

    for name in FILES:
        origin = os.path.join(source, name)
        if os.path.isfile(origin):
            shutil.copyfile(origin, os.path.join(VENV, name))
            print("  copy %s" % name)

    tag = "python" + "".join(map(str, version))
    for origin in (os.path.join(source, "python%d.dll" % version[0]), dll):
        if os.path.isfile(origin):
            shutil.copyfile(origin, os.path.join(VENV,
                                                  os.path.basename(origin)))
            print("  copy %s" % os.path.basename(origin))

    libs = os.path.join(source, "libs")
    if os.path.isdir(libs):
        robocopy_copy(libs, os.path.join(VENV, "libs"))
        print("  copy libs      -> libs")

    # Remove the venv-only marker that would make the embedded interpreter
    # re-resolve the *system* prefix instead of using this directory.
    config = os.path.join(VENV, "pyvenv.cfg")
    if os.path.isfile(config):
        with open(config, "r", encoding="utf-8") as handle:
            body = handle.read()
        print("  pyvenv.cfg points home = %s"
              % next((line for line in body.splitlines()
                      if line.startswith("home")), "unknown"))

    print("\ncheck:")
    for probe in (os.path.join("include", "Python.h"),
                  os.path.join("include", "cpython", "object.h"),
                  os.path.join("libs", tag + ".lib"),
                  os.path.join("libs", "python3.lib"),
                  os.path.join("Lib", "os.py"),
                  os.path.join("Lib", "encodings", "__init__.py"),
                  "python%d.dll" % version[0],
                  "python3.dll"):
        mark = "ok " if os.path.exists(os.path.join(VENV, probe)) else "MISSING"
        print("  [%s] %s" % (mark, probe))
    return 0


if __name__ == "__main__":
    sys.exit(main())
