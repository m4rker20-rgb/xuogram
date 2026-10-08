"""Desktop compatibility shim for ``android.net``.

:class:`Uri` is a real, dependency-free implementation over
:mod:`urllib.parse`: plugins build share links with ``Uri.parse(...)`` and
``Uri.Builder`` all the time, and that works on the desktop.  Everything that
needs the Android connectivity stack raises instead.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, quote, unquote, urlsplit

from java import UnsupportedOperation, _Unsupported

__all__ = ["Uri", "ConnectivityManager", "NetworkCapabilities", "UnsupportedOperation"]


class _Builder:
    """``android.net.Uri.Builder`` - accumulates an opaque/s hierarchical URI."""

    def __init__(self, scheme=None, authority=None, path=None, fragment=None):
        self._scheme = scheme
        self._authority = authority
        self._path = path
        self._fragment = fragment
        self._query = []

    def scheme(self, scheme):
        self._scheme = scheme
        return self

    def authority(self, authority):
        self._authority = authority
        return self

    def encodedAuthority(self, authority):  # noqa: N802
        self._authority = authority
        return self

    def path(self, path):
        self._path = path
        return self

    def appendPath(self, segment):  # noqa: N802
        segment = str(segment)
        self._path = (self._path or "") + ("/" if segment.startswith("/") else "/") + segment
        return self

    def appendQueryParameter(self, key, value=None):  # noqa: N802
        self._query.append((key, value))
        return self

    def fragment(self, fragment):
        self._fragment = fragment
        return self

    def opaquePart(self, part):  # noqa: N802
        self._path = part
        return self

    def build(self):
        query = "&".join(
            "%s=%s" % (quote(str(key), safe=""), quote("" if value is None else str(value), safe=""))
            for key, value in self._query
        )
        uri = "%s://%s%s%s" % (
            self._scheme or "",
            self._authority or "",
            self._path or "",
            ("?" + query) if query else "",
        )
        if self._fragment:
            uri += "#" + quote(self._fragment, safe="")
        return Uri.parse(uri)

    def toString(self):  # noqa: N802
        return self.build().toString()


class Uri:
    """``android.net.Uri`` - a real URI object built on :mod:`urllib.parse`."""

    @staticmethod
    def parse(uri):
        """Parse a URI/URL string into a :class:`Uri` (``None`` for empty input)."""
        if uri is None:
            return None
        if isinstance(uri, Uri):
            return uri
        return Uri(str(uri))

    @staticmethod
    def encode(value, allow=None):  # noqa: A002 - Java parameter name
        return quote("" if value is None else str(value), safe=allow or "")

    @staticmethod
    def decode(value):
        return unquote("" if value is None else str(value))

    @staticmethod
    def fromFile(file):  # noqa: A002, N802 - Java parameter name
        """``file://`` URI for a :class:`java.io.File`.

        Matches Android's ``Uri.fromFile``: an absolute path with every
        character that is illegal in a URI percent-escaped.  Sharing such a URI
        across apps only works on Android, where the receiving app gets a
        temporary read grant; xuogram has no such grant, so a plugin that hands
        this URI to another app must go through the host bridge instead.
        """
        path = str(file)
        if not path.startswith("/"):
            path = "/" + path
        return Uri("file://" + quote(path, safe="/-_.~!$&'()*+,;=:@"))

    def __init__(self, raw=""):
        self._raw = str(raw)
        self._parts = urlsplit(self._raw)

    # -- accessors --------------------------------------------------------
    def getScheme(self):  # noqa: N802
        return self._parts.scheme

    def getSchemeSpecificPart(self):  # noqa: N802
        return self._parts.path

    def getAuthority(self):  # noqa: N802
        return self._parts.netloc

    def getUserInfo(self):  # noqa: N802
        return self._parts.username or ""

    def getHost(self):  # noqa: N802
        return self._parts.hostname or ""

    def getPort(self):  # noqa: N802
        return self._parts.port or -1

    def getPath(self):  # noqa: N802
        return self._parts.path

    def getPathSegments(self):  # noqa: N802
        return [part for part in self._parts.path.split("/") if part]

    def getLastPathSegment(self):  # noqa: N802
        segments = self.getPathSegments()
        return segments[-1] if segments else None

    def getQuery(self):  # noqa: N802
        return self._parts.query

    def getQueryParameter(self, key):  # noqa: N802
        for name, value in parse_qsl(self._parts.query, keep_blank_values=True):
            if name == key:
                return value
        return None

    def getQueryParameterNames(self):  # noqa: N802
        return {name for name, _ in parse_qsl(self._parts.query, keep_blank_values=True)}

    def getFragment(self):  # noqa: N802
        return self._parts.fragment

    def isRelative(self):  # noqa: N802
        return not self._parts.scheme

    def isAbsolute(self):  # noqa: N802
        return bool(self._parts.scheme)

    def buildUpon(self):  # noqa: N802
        """A :class:`_Builder` pre-filled with this URI's components."""
        builder = _Builder(self._parts.scheme, self._parts.netloc, self._parts.path, self._parts.fragment)
        builder._query = parse_qsl(self._parts.query, keep_blank_values=True)
        return builder

    # -- Python interop ---------------------------------------------------
    def toString(self):  # noqa: N802
        return self._raw

    def __str__(self):
        return self._raw

    def __repr__(self):
        return "Uri(%r)" % (self._raw,)

    def __eq__(self, other):
        if isinstance(other, Uri):
            return self._raw == other._raw
        if isinstance(other, str):
            return self._raw == other
        return NotImplemented

    def __hash__(self):
        return hash(self._raw)


class ConnectivityManager(_Unsupported):
    """``android.net.ConnectivityManager``."""

    _hint = "network state is owned by the xuogram host, not by a plugin"


class NetworkCapabilities(_Unsupported):
    """``android.net.NetworkCapabilities``."""

    _hint = "network state is owned by the xuogram host, not by a plugin"


class _UnsupportedNet(_Unsupported):
    _hint = "this android.net class needs the Android connectivity stack"


def __getattr__(name):
    """Unknown ``android.net`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedNet,),
        {"__doc__": "Android stand-in: android.net.%s is not available in xuogram." % name},
    )