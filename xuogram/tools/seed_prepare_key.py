"""Seed ``prepare.py`` cache keys for stages provisioned by hand.

Why this exists
---------------
``Telegram/build/prepare/prepare.py`` downloads some tools from
``master.qt.io`` / ``download.qt.io``.  Qt's CDN answers this machine's IP
with::

    iwr : Download from your IP address is not allowed      (HTTP 403)

and the mirrors we can reach (``qt.mirrorservice.org``) are plain HTTP, so
``Invoke-WebRequest`` inside the stage cannot use them.  The stage therefore
fails, and because the stage *starts* with ``rmdir /Q /S jom`` it also
destroys the copy we placed there by hand.

``prepare.py`` skips a stage when two things hold:

* the output directory exists, and
* ``<location>/cache_keys/<name>`` contains ``computeCacheKey(stage)``.

The key is a pure function of the stage definition, so it can be computed
without running anything.  This script execs only the *stage declarations*
of ``prepare.py`` (everything before the final ``runStages()`` call), then
writes the key for each named stage.

tdesktop is never modified — this lives in xuogram/tools and only writes into
``E:\\xuogram\\ThirdParty``.

    python xuogram\\tools\\seed_prepare_key.py qt6 silent jom
"""

from __future__ import annotations

import os
import sys

PREPARE = os.path.join("E:", os.sep, "xuogram", "tdesktop", "Telegram",
                       "build", "prepare", "prepare.py")
#: Everything up to here is stage declarations; after it the stages run.
TAIL_MARKER = "\nif win:\n    currentCodePage"


def load_stage_table(options):
    with open(PREPARE, "r", encoding="utf-8") as handle:
        source = handle.read()
    cut = source.index(TAIL_MARKER)
    namespace = {"__name__": "prepare_declarations", "__file__": PREPARE}
    saved = sys.argv
    sys.argv = ["prepare.py"] + list(options)
    try:
        exec(compile(source[:cut], PREPARE, "exec"), namespace)  # noqa: S102
    finally:
        sys.argv = saved
    return namespace


def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2

    options, wanted = ["qt6"], []
    for arg in argv[1:]:
        (wanted if arg in ("jom", "python", "msys64", "patches", "NuGet")
         else options).append(arg)

    namespace = load_stage_table(options)
    compute = namespace["computeCacheKey"]
    key_path = namespace["keyPath"]
    stages = {entry["name"]: entry for entry in namespace["stages"]}

    failures = 0
    for name in wanted:
        entry = stages.get(name)
        if entry is None:
            print("%-12s no such stage" % name)
            failures += 1
            continue
        target = key_path(entry)
        os.makedirs(entry["directory"], exist_ok=True)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        key = compute(entry)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(key)
        print("%-12s %s  ->  %s" % (name, key, target))

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
