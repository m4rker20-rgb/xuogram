"""Desktop compatibility shim for ``com.radolyn.ayugram``.

AyuGram is an Android Telegram fork.  Plugins written for it import
``com.radolyn.ayugram.BuildConfig`` to discover which fork they are running on.
xuogram is neither AyuGram nor an APK, so this package exists to answer that
question honestly rather than to impersonate another client.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from org.telegram.messenger import AndroidUtilities, ApplicationLoader

__all__ = ["BuildConfig"]


class BuildConfig:
    """``com.radolyn.ayugram.BuildConfig`` - reports the host, not AyuGram.

    ``VERSION_NAME`` / ``VERSION_CODE`` describe the xuogram host the plugin is
    really executing inside.  ``IS_AYUGRAM`` is the honest signal for the one
    thing a fork-aware plugin actually needs to branch on, and it is ``False``
    here - the AyuGram-only features (message deletion for others, ghost mode,
    the Ayugram database layout) have no desktop equivalent.
    """

    APPLICATION_ID = "org.telegram.messenger"
    BUILD_TYPE = "desktop"
    DEBUG = False

    VERSION_NAME = AndroidUtilities.getVersionName()
    VERSION_CODE = ApplicationLoader.getVersionCode()

    #: False: none of the AyuGram-only APIs exist in xuogram.
    IS_AYUGRAM = False

    def __init__(self):  # pragma: no cover - constants are read off the class
        raise TypeError("BuildConfig holds class constants; do not instantiate it")

    def __repr__(self):
        return "BuildConfig(%s %s)" % (self.APPLICATION_ID, self.VERSION_NAME)