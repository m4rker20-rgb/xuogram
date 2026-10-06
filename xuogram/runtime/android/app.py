"""Desktop compatibility shim for ``android.app``.

Nothing in ``android.app`` can honestly run on the desktop: every class here
owns a window, a task, or a permission decision that belongs to Android.  What
plugins legitimately need is *the name of the type* - to declare a parameter,
to hand a class to ``find_class`` or to build a return value - so the classes
below exist as real, importable, constructible-in-principle symbols that raise
the moment a window would actually be needed.

Creating the types is free; using them is refused.  Nothing raises at import
time, which is what let ``kangel_plugins_manager`` load at all.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "Activity",
    "Dialog",
    "Application",
    "AlertDialog",
    "ActivityInfo",
    "PackageManager",
    "UnsupportedOperation",
]

_HINT = "an Android activity needs the Android window manager"


class Activity(_Unsupported):
    """``android.app.Activity``.

    Only the result-code constants are reproduced, because plugin code
    compares against them: an ``onActivityResult`` handler can still decide
    "that was ``RESULT_OK``" without an activity ever existing.  The constants
    are the platform values, not invented ones.
    """

    RESULT_OK = -1
    RESULT_CANCELED = 0
    RESULT_FIRST_USER = 1
    RESULT_LAST_USER = 0x7FFFFFF0
    RESULT_CANCELED_FIRST_USER = 0x80000000

    REQUEST_CODE_UNSET = -1

    _hint = _HINT

    @staticmethod
    def requestPermissions(permissions, request_code=0):  # noqa: ARG004, N802
        raise UnsupportedOperation(
            "Activity.requestPermissions needs the Android permission dialog, "
            "which xuogram does not have"
        )


class Dialog(_Unsupported):
    """``android.app.Dialog`` - a platform window; unreachable from a plugin."""

    _hint = "an Android dialog needs the Android window manager"

    @staticmethod
    def show(what=None):  # noqa: ARG004
        raise UnsupportedOperation(
            "Dialog needs the Android window manager, which xuogram does not have"
        )


class Application(_Unsupported):
    """``android.app.Application`` - the Android process object."""

    _hint = "Telegram Desktop, not an Android application, owns the process"


class AlertDialog(_Unsupported):
    """``android.app.AlertDialog`` - the framework alert.

    xuogram exposes ``org.telegram.ui.ActionBar.AlertDialog`` and the plugin
    helpers in ``ui.alert`` instead; use those, they map onto the desktop
    window.
    """

    _hint = "use org.telegram.ui.ActionBar.AlertDialog or ui.alert in xuogram"


class ActivityInfo(_Unsupported):
    """``android.content.pm.ActivityInfo`` - package metadata."""

    _hint = "xuogram has no installed-application database"


class PackageManager(_Unsupported):
    """``android.content.pm.PackageManager``."""

    _hint = "xuogram has no installed-application database"


def __getattr__(name):
    """Unknown ``android.app`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_Unsupported,),
        {
            "__doc__": "Android stand-in: android.app.%s is not available in xuogram." % name,
            "_hint": "this android.app class needs the Android application framework",
        },
    )