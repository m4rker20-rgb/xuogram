"""Desktop compatibility shim for ``androidx.core.content``.

``FileProvider`` turns a file into a ``content://`` URI so another app can read
it.  xuogram shares files through the filesystem, so the URI cannot be built -
the method that matters raises with the reason.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["FileProvider", "UnsupportedOperation"]


class FileProvider:
    """``androidx.core.content.FileProvider`` - a ``content://`` URI factory."""

    _authority = "xuogram.fileprovider"

    def __init__(self, context=None):
        self._context = context

    def getUriForFile(self, path):  # noqa: N802
        """Refuses: there is no Android content provider to hand a URI to."""
        raise UnsupportedOperation(
            "FileProvider.getUriForFile is Android-only in xuogram; "
            "pass the file path to the host instead"
        )

    @staticmethod
    def getUriForFileStatic(path):  # noqa: N802
        raise UnsupportedOperation(
            "FileProvider.getUriForFile is Android-only in xuogram; "
            "pass the file path to the host instead"
        )

    def __repr__(self):
        return "FileProvider(context=%r)" % (self._context,)


class _UnsupportedContentProvider(_Unsupported):
    _hint = "content providers belong to the Android runtime, not the desktop client"


def __getattr__(name):
    """Unknown ``androidx.core.content`` names resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedContentProvider,),
        {
            "__doc__": "Android stand-in: androidx.core.content.%s is not available in xuogram."
            % name
        },
    )