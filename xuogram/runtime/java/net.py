"""Desktop compatibility shim for ``java.net``.

``URL`` is a genuine, network-free object: it parses an absolute URL and
exposes the Java accessors plugins use.  Opening a stream is refused - xuogram
plugins have no business doing socket I/O; the host decides networking.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit, urlunsplit

from java import UnsupportedOperation, _Unsupported

__all__ = ["URL", "URI", "MalformedURLException", "UnknownHostException", "UnsupportedOperation"]


class MalformedURLException(UnsupportedOperation):
    """Stand-in for ``java.net.MalformedURLException``."""


class UnknownHostException(UnsupportedOperation):
    """Stand-in for ``java.net.UnknownHostException``."""


class URL:
    """``java.net.URL`` - parsed, but never opened.

    ``URL("https://example.org/a?b=c")`` gives working ``getProtocol``,
    ``getHost``, ``getPath``, ``getQuery`` and ``toString`` accessors.  Any
    attempt to open a connection raises :class:`UnsupportedOperation`.
    """

    def __init__(self, url=None):
        self._raw = "" if url is None else str(url)
        parts = urlsplit(self._raw)
        self._parts = parts

    # -- parsing ----------------------------------------------------------
    def getProtocol(self):  # noqa: N802
        return self._parts.scheme

    def getHost(self):  # noqa: N802
        return self._parts.hostname or ""

    def getPort(self):  # noqa: N802
        return self._parts.port or -1

    def getDefaultPort(self):  # noqa: N802
        return {"http": 80, "https": 443, "ftp": 21}.get(self.getProtocol(), -1)

    def getPath(self):  # noqa: N802
        return self._parts.path

    def getFile(self):  # noqa: N802
        return self._parts.path.rpartition("/")[2]

    def getQuery(self):  # noqa: N802
        return self._parts.query

    def getRef(self):  # noqa: N802
        return self._parts.fragment

    def getAuthority(self):  # noqa: N802
        return self._parts.netloc

    def getUserInfo(self):  # noqa: N802
        return self._parts.username or ""

    def getContent(self):  # noqa: N802
        raise UnsupportedOperation(
            "URL.openStream/getContent needs network access, which xuogram "
            "plugins do not have (use the host's request API instead)"
        )

    def openStream(self):  # noqa: N802
        raise UnsupportedOperation(
            "URL.openStream needs network access, which xuogram plugins do not have "
            "(use the host's request API instead)"
        )

    def openConnection(self):  # noqa: N802
        raise UnsupportedOperation(
            "URL.openConnection is Android-only in xuogram "
            "(use the host's request API instead)"
        )

    def toString(self):  # noqa: N802
        return self._raw

    def toExternalForm(self):  # noqa: N802
        return self._raw

    def equals(self, other):  # noqa: N802
        return isinstance(other, URL) and self._raw == other._raw

    def hashCode(self):  # noqa: N802
        return hash(self._raw)

    def __str__(self):
        return self._raw

    def __repr__(self):
        return "URL(%r)" % (self._raw,)

    def __eq__(self, other):
        if isinstance(other, URL):
            return self._raw == other._raw
        if isinstance(other, str):
            return self._raw == other
        return NotImplemented

    def __hash__(self):
        return hash(self._raw)


class URI(URL):
    """``java.net.URI`` - same parsing rules as :class:`URL`."""

    def getScheme(self):  # noqa: N802
        return self._parts.scheme

    def getSchemeSpecificPart(self):  # noqa: N802
        return urlunsplit(("", self._parts.netloc, self._parts.path, self._parts.query, ""))

    def getQueryParameters(self):  # noqa: N802
        return {key: values[0] for key, values in parse_qs(self._parts.query).items()}


class _UnsupportedNet(_Unsupported):
    _hint = "xuogram plugins have no socket layer"


def __getattr__(name):
    """Unknown ``java.net`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedNet,),
        {"__doc__": "Android stand-in: java.net.%s is not available in xuogram." % name},
    )