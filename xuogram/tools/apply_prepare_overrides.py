"""Install xuogram's patches into tdesktop's prepare.py dependency tree.

Why this exists
---------------
``tdesktop`` must stay byte-for-byte identical to upstream so that
``git pull`` can never conflict with our work.  But some of its pinned
dependencies do not build on a machine whose configuration upstream never
tested -- the current one is a Russian-locale Windows with VS 2022 17.14.

So the fixes live here, in xuogram's own tree, and this script copies them
into the place prepare.py already reads from:

    <Libraries>/<arch>/patches/ffmpeg.patch

prepare.py's ffmpeg stage runs ``git apply ../patches/ffmpeg.patch`` after
cloning FFmpeg, so appending a second, well-formed diff to that file makes
our fix apply on every run, including a run on a freshly cloned machine.

Idempotent: appending is skipped when the marker is already present, and the
appended block is only ever added, never rewritten.  Safe to run before
every prepare.py invocation; ``prepare_win64.bat`` does it for you.

It also normalises line endings of the shell scripts in the patches
directory.  Those scripts are cloned on a machine where
``core.autocrlf=true`` is set globally, so a line continuation written as
``make -j$N`` followed by a backslash and a newline arrives with a CR before
the LF.  bash then does not continue the line: it runs the first half as a
command and the second half (``-type f -name '*.d' -delete``) as another, and
``set -e`` aborts the build.  The symptom is two errors instead of one hard
clue::

    find: <path>: No such file or directory
    build_ffmpeg_win.sh: line 153: -type: command not found

Usage::

    python xuogram/tools/apply_prepare_overrides.py
    python xuogram/tools/apply_prepare_overrides.py --check
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import textwrap

# The probe line our patch rewrites. Used as the idempotency marker: if the
# target already contains the fixed spelling, the override is in place.
MARKER = 'grep -qi "Microsoft (R) C/C++"'

# The line our mslink patch introduces. Same idea, second defect: the
# compiler is now recognised, but compat/windows/mslink still receives a
# unix "-o" that link.exe rejects with LNK4044.
MSLINK_MARKER = 'expect_out=0'

# Only these destinations are ever touched. Each entry is
#   (target file name, source patch inside xuogram/patches, idempotency marker).
# Two entries may share a target: each is appended independently under its
# own marker, so applying this script twice is still a no-op.
PATCHES = (
    (
        "ffmpeg.patch",
        "ffmpeg-msvc-localized-banner.patch",
        MARKER,
    ),
    (
        "ffmpeg.patch",
        "ffmpeg-msvc-mslink-output.patch",
        MSLINK_MARKER,
    ),
)

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
XUOGRAM_DIR = os.path.dirname(THIS_DIR)
REPO_ROOT = os.path.dirname(XUOGRAM_DIR)


def patches_dir(explicit: str = "") -> str:
    """Locate ``<Libraries>/win64/patches``.

    prepare.py derives its libraries directory from its own location, which
    for the default layout is a sibling of the tdesktop clone. Falls back to
    the environment so the script stays usable in unusual checkouts.
    """
    if explicit:
        return os.path.abspath(explicit)
    override = os.environ.get("XUOGRAM_PATCHES_DIR")
    if override:
        return os.path.abspath(override)
    guess = os.path.join(REPO_ROOT, "Libraries", "win64", "patches")
    if os.path.isdir(guess):
        return guess
    return guess


def extract_diff(source: str) -> str:
    """Return only the diff from a patch file, dropping the prose above it.

    ``git apply`` ignores leading text, but keeping the appended block pure
    makes ``git apply --stat`` and manual reading of ffmpeg.patch sane.
    """
    with open(source, "r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    text = text.replace("\r\n", "\n")
    index = text.find("diff --git ")
    if index < 0:
        raise SystemExit("no diff found in %s" % source)
    diff = textwrap.dedent(text[index:]).rstrip("\n")
    if not diff.endswith("\n"):
        diff += "\n"
    return diff


def apply_one(target: str, source: str, marker: str, check: bool) -> str:
    """Append one override diff to one upstream patch file."""
    if check:
        if not os.path.isfile(target):
            return "MISSING   %s" % target
        with open(target, "r", encoding="utf-8", errors="replace") as handle:
            present = marker in handle.read()
        return ("OK        " if present else "NEEDS     ") + target
    if not os.path.isfile(target):
        return "SKIP      %s does not exist (run prepare.py once first)" % target
    with open(target, "r", encoding="utf-8", errors="replace") as handle:
        current = handle.read()
    if marker in current:
        return "ALREADY   %s" % target
    diff = extract_diff(source)
    newline = "\r\n" if "\r\n" in current else "\n"
    if current and not current.endswith(("\n", "\r")):
        current += newline
    if not current.endswith(newline):
        current += newline
    current += (
        newline
        + "# --- xuogram override ---" + newline
        + "# Added by xuogram/tools/apply_prepare_overrides.py. Do not edit by" + newline
        + "# hand: the block is idempotently appended, and re-applying it to a" + newline
        + "# fresh clone of tdesktop is what makes a new machine build." + newline
        + diff
    )
    with open(target, "w", encoding="utf-8", newline="") as handle:
        handle.write(current)
    return "PATCHED   %s" % target


def normalize_shell_scripts(directory: str, check: bool) -> list:
    """Rewrite CRLF to LF in every ``*.sh`` under the patches directory.

    Returns one status line per file that was changed or would be changed.
    """
    results = []
    for root, _dirs, files in os.walk(directory):
        for name in sorted(files):
            if not name.endswith(".sh"):
                continue
            path = os.path.join(root, name)
            try:
                with open(path, "rb") as handle:
                    raw = handle.read()
            except OSError as exc:
                results.append("UNREADABLE %s (%s)" % (path, exc))
                continue
            if b"\r\n" not in raw:
                continue
            if check:
                results.append("NEEDS     %s (CRLF)" % path)
                continue
            fixed = raw.replace(b"\r\n", b"\n")
            with open(path, "wb") as handle:
                handle.write(fixed)
            results.append("EOL       %s (CRLF -> LF)" % path)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="report status without writing anything")
    parser.add_argument("--patches-dir", default="",
                        help="override the target patches directory")
    args = parser.parse_args(argv)

    directory = patches_dir(args.patches_dir)
    print("xuogram prepare overrides")
    print("  target : %s" % directory)
    print("  mode   : %s" % ("check" if args.check else "apply"))
    if not os.path.isdir(directory):
        print("  ERROR  directory does not exist; run prepare_win64.bat once")
        return 1
    print("  source : %s" % os.path.join(XUOGRAM_DIR, "patches"))

    failed = False
    for name, relative_source, marker in PATCHES:
        source = os.path.join(XUOGRAM_DIR, "patches", relative_source)
        target = os.path.join(directory, name)
        if not os.path.isfile(source):
            print("  MISSING source patch %s" % source)
            failed = True
            continue
        line = apply_one(target, source, marker, args.check)
        print("  %s  <- %s" % (line, relative_source))
        if line.startswith("MISSING") or line.startswith("NEEDS"):
            failed = True

    for line in normalize_shell_scripts(directory, args.check):
        print("  %s" % line)
        if line.startswith("NEEDS") or line.startswith("UNREADABLE"):
            failed = True
    return 1 if (failed and args.check) else 0


if __name__ == "__main__":
    sys.exit(main())
