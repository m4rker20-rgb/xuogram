#!/usr/bin/env python3
"""Seed prepare.py's stage cache keys for stages we already built by hand.

Why this exists
---------------
``prepare.py`` records a cache key under ``Libraries/cache_keys/<stage>`` only
after a stage's commands succeed.  The Qt 6.11.2 stage did not get that far:
its commands are

    cmake --build . --config Debug
    cmake --install . --config Debug
    cmake --build .            <-- builds every config, and Ninja's default
    cmake --install .              parallelism (12+2 on 12 logical CPUs) killed
                                   the heaviest targets, ~15 "FAILED:" blocks
                                   with zero compiler diagnostics

so the whole dependency rebuild was aborted even though Qt was fine.  We then
finished Qt by hand, one config at a time, with ``-j 4 -k 0``.

The next time ``prepare.py`` runs it would see no key, print
"(r)ebuild, rebuild (a)ll..." and wipe six hours of work.  This script computes
exactly the key prepare.py would have computed and writes it, so the stage is
skipped.

It does not guess: it loads prepare.py's own source, stops it right before the
final ``runStages()`` call, and calls the module's own ``computeCacheKey()``.
Same env, same dependency hashes, same algorithm -- so a future run agrees.

Usage (from Telegram/build/prepare):

    python E:\\xuogram\\xuogram\\tools\\seed_prepare_cache_key.py qt_6.11.2
    python E:\\xuogram\\xuogram\\tools\\seed_prepare_cache_key.py --check
"""

from __future__ import annotations

import io
import os
import sys

# .../xuogram/tools/<this file> -> .../xuogram -> tdesktop/Telegram/build/prepare
PREPARE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "tdesktop", "Telegram", "build", "prepare",
)

# prepare.py ends with:
#   if win:
#       ... chcp ...
#       runStages()
#   else:
#       runStages()
# Everything above that line is pure declaration: stage tables, cache-key
# helpers, and the environment snapshot.  Cutting there keeps the side effects
# out while leaving computeCacheKey() intact.
TAIL_MARKER = "if win:"


def load_prepare_module():
    path = os.path.join(PREPARE_DIR, "prepare.py")
    with io.open(path, encoding="utf-8") as handle:
        source = handle.read()
    cut = source.rfind(TAIL_MARKER)
    if cut < 0:
        raise SystemExit("seed_prepare_cache_key: cannot find the tail marker "
                         "in %s -- prepare.py changed shape" % path)
    source = source[:cut]
    namespace = {"__name__": "prepare_definitions", "__file__": path}
    # prepare.py imports qt_version, whose resolve() looks at sys.argv for the
    # literal "qt6" and then OVERWRITES os.environ['QT'].  Setting the QT
    # environment variable ourselves is therefore pointless -- the stage table
    # would still be built for Qt 5 and our stage would be named
    # qt_5.15.19.  Real runs pass "qt6" on the command line, so we do too.
    argv = list(sys.argv)
    if "qt6" not in argv:
        argv.append("qt6")
    sys.argv = argv
    # prepare.py resolves Libraries/ and ThirdParty/ from os.getcwd().
    previous = os.getcwd()
    os.chdir(PREPARE_DIR)
    try:
        exec(compile(source, path, "exec"), namespace)  # noqa: S102
    finally:
        os.chdir(previous)
    return namespace


def main(argv):
    module = load_prepare_module()
    stages = module["stages"]
    by_name = {}
    for stage in stages:
        by_name.setdefault(stage["name"], stage)

    if not argv or argv[0] == "--check":
        missing = [stage["name"] for stage in stages
                   if not os.path.exists(module["keyPath"](stage))]
        print("%d of %d stages have a cache key" % (
            len(stages) - len(missing), len(stages)))
        if missing:
            print("without a key: " + ", ".join(missing))
        return 0

    written = 0
    for name in argv:
        stage = by_name.get(name)
        if stage is None:
            print("unknown stage: %s" % name)
            return 1
        key = module["computeCacheKey"](stage)
        path = module["keyPath"](stage)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write(key)
        print("seeded %-16s %s" % (name, path))
        written += 1
    print("%d key(s) written" % written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))