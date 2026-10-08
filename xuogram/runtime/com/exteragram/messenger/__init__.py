"""Desktop compatibility shim for ``com.exteragram.messenger``.

Two things live here.  :class:`BuildConfig` reports *the host the plugin is
actually running on* - see its docstring for why that is the honest answer on
xuogram.  The ``plugins`` subpackage below carries the plugin-host surface.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from org.telegram.messenger import AndroidUtilities, ApplicationLoader

__all__ = ["BuildConfig"]


class BuildConfig:
    """``com.exteragram.messenger.BuildConfig`` - build constants, host's view.

    On Android this is ExteraGram's generated build file.  xuogram is neither
    ExteraGram nor an APK, so it would be a lie to report ExteraGram's version
    code here: a plugin gates features on ``VERSION_CODE`` and would then take
    an Android code path it cannot survive.

    What is truthful, and what a plugin can actually act on, is the host it is
    executing inside.  So ``VERSION_NAME`` / ``VERSION_CODE`` / ``APPLICATION_ID``
    describe xuogram, and ``APPLICATION_ID`` stays the package name plugins use
    to look things up.
    """

    #: The host, not ExteraGram - see the class docstring.
    APPLICATION_ID = "org.telegram.messenger"
    BUILD_TYPE = "desktop"
    DEBUG = False

    VERSION_NAME = AndroidUtilities.getVersionName()
    VERSION_CODE = ApplicationLoader.getVersionCode()

    #: True only when the host really is an ExteraGram build (never, in xuogram).
    IS_EXTERAGRAM = False

    def __init__(self):  # pragma: no cover - constants are read off the class
        raise TypeError("BuildConfig holds class constants; do not instantiate it")

    def __repr__(self):
        return "BuildConfig(%s %s)" % (self.APPLICATION_ID, self.VERSION_NAME)