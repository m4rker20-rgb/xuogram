"""Exceptions raised by :mod:`requests`.

Same names and the same hierarchy as the PyPI library, so ``except
requests.exceptions.Timeout`` in a plugin keeps working.
"""

from __future__ import annotations

__all__ = [
    "RequestException",
    "InvalidURL",
    "HTTPError",
    "ConnectionError",
    "ProxyError",
    "SSLError",
    "Timeout",
    "ConnectTimeout",
    "ReadTimeout",
    "URLRequired",
    "TooManyRedirects",
    "ContentDecodingError",
    "ChunkedEncodingError",
]


class RequestException(IOError):
    """Base of every error this module raises."""

    def __init__(self, *args, response=None, request=None) -> None:
        super().__init__(*args)
        self.response = response
        self.request = request


class InvalidURL(RequestException, ValueError):
    """The URL is missing or malformed."""


class URLRequired(RequestException):
    """A request was made without a URL."""


class HTTPError(RequestException):
    """The server answered with a 4xx or 5xx status."""


class ConnectionError(RequestException):
    """The host could not be reached at all."""


class ProxyError(ConnectionError):
    """The proxy refused or failed the connection."""


class SSLError(ConnectionError):
    """The TLS handshake failed, or the certificate did not verify."""


class Timeout(RequestException):
    """The request took longer than the timeout allows."""


class ConnectTimeout(ConnectionError, Timeout):
    """Could not open the connection in time."""


class ReadTimeout(Timeout):
    """The connection opened but the server stopped sending in time."""


class TooManyRedirects(RequestException):
    """Redirect loop."""


class ContentDecodingError(RequestException):
    """gzip/deflate body could not be decompressed."""


class ChunkedEncodingError(RequestException):
    """The chunked body ended in the middle of a chunk."""
