"""Desktop compatibility shim for ``org.telegram.messenger.browser``.

:class:`Browser` is the single place plugins open links.  xuogram cannot open
a browser window itself without the host's help, so :meth:`Browser.openUrl`
routes through :attr:`Browser.url_handler` when the host installed one and
otherwise raises :class:`~java.UnsupportedOperation` with an explicit message.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["Browser", "UnsupportedOperation"]


class Browser:
    """``org.telegram.messenger.Browser`` - link opening needs the host bridge."""

    _hint = "only the xuogram host may open external links"

    #: Installed by the xuogram host as ``callable(url: str) -> None``.
    url_handler = None

    @staticmethod
    def _open(url):
        if Browser.url_handler is None:
            raise UnsupportedOperation(
                "Browser.openUrl is Android-only in xuogram (%s); the xuogram host "
                "must set Browser.url_handler to open links from plugins" % Browser._hint
            )
        return Browser.url_handler(str(url))

    @staticmethod
    def openUrl(url, *args, **kwargs):  # noqa: ARG001
        """Open ``url`` externally, via the host-installed handler."""
        return Browser._open(url)

    @staticmethod
    def openTelegramLink(url, *args, **kwargs):  # noqa: ARG001
        """Open a ``tg://`` link - tdesktop resolves these itself."""
        return Browser._open(url)

    @staticmethod
    def openLink(url, *args, **kwargs):  # noqa: ARG001
        """Alias used by several plugins for :meth:`openUrl`."""
        return Browser._open(url)

    @staticmethod
    def openIntroLink(url, *args, **kwargs):  # noqa: ARG001
        return Browser._open(url)

    @staticmethod
    def openEventLink(url, *args, **kwargs):  # noqa: ARG001
        return Browser._open(url)


class _UnsupportedBrowser(_Unsupported):
    _hint = "this browser helper needs the xuogram host link bridge"


def __getattr__(name):
    """Unknown names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedBrowser,),
        {"__doc__": "Android stand-in: org.telegram.messenger.browser.%s "
        "is not available in xuogram." % name},
    )