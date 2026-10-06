"""``requests`` — HTTP client for plugins.

xuogram ships this module so that a plugin's ``__requirements__`` does not have
to bundle the real PyPI ``requests``.  It implements the small part of that API
plugins actually use — ``requests.get``/``post`` with ``headers``,
``timeout`` and ``stream``, plus a ``Response`` with ``status_code``,
``text``, ``content``, ``json()``, ``iter_content()`` and ``raise_for_status()``
— on top of the standard library, so it works on every supported Python.

    r = requests.get(url, timeout=6, headers={"User-Agent": "Mozilla/5.0"})
    if r.ok:
        open(file_utils.safe_join("theme.json"), "wb").write(r.content)

Network access is allowed on purpose (several plugins download themes and
wallpapers).  Files downloaded this way must still be written inside
``.plugins_xuogram`` — see ``file_utils.safe_join``.
"""

from __future__ import annotations

import base64
import gzip
import json as _json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zlib

try:
    from . import exceptions          # imported as part of a package
except ImportError:                   # imported as a top-level module
    import exceptions

__all__ = ["get", "post", "put", "patch", "delete", "head", "options",
           "request", "Response", "Session", "exceptions"]

__version__ = "1.0.0"

DEFAULT_TIMEOUT = 20.0
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) xuogram-plugin"

#: Plugins poll on the main thread; cap how long a download may block the UI.
MAX_TIMEOUT = 120.0


class Response:
    """What ``requests.get`` returns."""

    __slots__ = ("status_code", "headers", "url", "_raw", "_content",
                 "history", "encoding")

    def __init__(self, status_code: int, headers, url: str, raw, encoding="utf-8"):
        self.status_code = int(status_code)
        self.headers = dict(headers or {})
        self.url = url
        self._raw = raw
        self._content = None
        self.history = []
        self.encoding = encoding or "utf-8"

    # -- status ----------------------------------------------------------- #

    @property
    def ok(self) -> bool:
        return self.status_code < 400

    def raise_for_status(self) -> "Response":
        if self.status_code >= 400:
            raise exceptions.HTTPError(
                "%d %s for %s" % (self.status_code,
                                  self.reason_for(self.status_code),
                                  self.url),
                response=self,
            )
        return self

    @staticmethod
    def reason_for(code: int) -> str:
        return {
            200: "OK", 201: "Created", 204: "No Content",
            301: "Moved Permanently", 302: "Found", 304: "Not Modified",
            400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
            404: "Not Found", 429: "Too Many Requests",
            500: "Internal Server Error", 502: "Bad Gateway",
            503: "Service Unavailable",
        }.get(int(code), "HTTP %d" % int(code))

    # -- payload ---------------------------------------------------------- #

    @property
    def content(self) -> bytes:
        if self._content is None:
            self._content = b"".join(self._raw)
            self._close_raw()
        return self._content

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding, errors="replace")

    def json(self, **kwargs):
        return _json.loads(self.text, **kwargs)

    def iter_content(self, chunk_size: int = 8192):
        """Stream the body in chunks — for downloads, without buffering it all."""
        if self._content is not None:
            if chunk_size and chunk_size > 0:
                for offset in range(0, len(self._content), chunk_size):
                    yield self._content[offset:offset + chunk_size]
            else:
                yield self._content
            return
        try:
            while True:
                chunk = self._raw.read(chunk_size or 8192)
                if not chunk:
                    break
                yield chunk
        finally:
            self._close_raw()

    def iter_lines(self, chunk_size: int = 8192):
        pending = b""
        for chunk in self.iter_content(chunk_size):
            pending += chunk
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                yield line.decode(self.encoding, errors="replace")
        if pending:
            yield pending.decode(self.encoding, errors="replace")

    def close(self) -> None:
        self._close_raw()

    def _close_raw(self) -> None:
        raw, self._raw = self._raw, None
        if raw is not None:
            try:
                raw.close()
            except Exception:
                pass

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *_exc) -> bool:
        self.close()
        return False

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<Response [%d]>" % self.status_code


# --------------------------------------------------------------------------- #
# The request itself
# --------------------------------------------------------------------------- #

def _decode_body(raw, encoding: str):
    """Undo the transfer/content encodings, yielding decoded chunks."""
    if not encoding:
        for chunk in raw:
            yield chunk
        return
    encoding = encoding.lower()
    if encoding == "gzip":
        reader = gzip.GzipFile(fileobj=raw)
        while True:
            chunk = reader.read(32768)
            if not chunk:
                break
            yield chunk
    elif encoding in ("deflate", "zlib"):
        decompressor = zlib.decompressobj()
        while True:
            chunk = raw.read(32768)
            if not chunk:
                break
            try:
                out = decompressor.decompress(chunk)
            except zlib.error as exc:
                raise exceptions.ContentDecodingError(str(exc)) from exc
            if out:
                yield out
    else:
        # Unknown encoding: hand back the bytes untouched rather than guess.
        for chunk in raw:
            yield chunk


def request(method: str, url: str, *, headers=None, params=None, data=None,
            json=None, timeout=DEFAULT_TIMEOUT, stream: bool = False,
            allow_redirects: bool = True, verify: bool = True,
            cookies=None, auth=None) -> Response:
    """Perform one HTTP request.

    Raises :class:`exceptions.Timeout`, :class:`exceptions.ConnectionError` or
    :class:`exceptions.HTTPError` — the same names the real library uses, so
    plugin ``except`` clauses keep working.
    """
    method = str(method or "GET").upper()
    if not isinstance(url, str) or not url:
        raise exceptions.InvalidURL("no URL given for %s" % method)

    if params:
        flat = {}
        for key, value in dict(params).items():
            if isinstance(value, (list, tuple, set)):
                flat[key] = [str(item) for item in value]
            else:
                flat[key] = value
        url = url + ("&" if urllib.parse.urlparse(url).query else "?") + \
            urllib.parse.urlencode(flat, doseq=True)

    body = None
    send_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}
    for key, value in dict(headers or {}).items():
        if value is not None:
            send_headers[str(key)] = str(value)

    if json is not None:
        body = _json.dumps(json).encode("utf-8")
        send_headers.setdefault("Content-Type", "application/json")
    elif isinstance(data, str):
        body = data.encode("utf-8")
    elif isinstance(data, (bytes, bytearray)):
        body = bytes(data)
    elif isinstance(data, dict):
        body = urllib.parse.urlencode(data, doseq=True).encode("utf-8")
        send_headers.setdefault("Content-Type",
                                "application/x-www-form-urlencoded")
    elif data is not None:
        body = bytes(data)

    if cookies:
        cookie = "; ".join("%s=%s" % (k, v) for k, v in dict(cookies).items())
        send_headers.setdefault("Cookie", cookie)
    if auth:
        token = "%s:%s" % (auth[0], auth[1])
        send_headers.setdefault(
            "Authorization",
            "Basic " + base64.b64encode(token.encode("utf-8")).decode("ascii"))

    try:
        seconds = DEFAULT_TIMEOUT if timeout is None else float(timeout)
    except (TypeError, ValueError):
        seconds = DEFAULT_TIMEOUT
    seconds = max(0.001, min(seconds, MAX_TIMEOUT))

    req = urllib.request.Request(url, data=body, method=method)
    for key, value in send_headers.items():
        req.add_header(key, value)

    context = None
    if not verify:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

    handlers = [urllib.request.HTTPSHandler(context=context) if context else
                urllib.request.HTTPSHandler()]
    if not allow_redirects:
        handlers.append(_NoRedirect())
    opener = urllib.request.build_opener(*handlers)

    try:
        raw, status = opener.open(req, timeout=seconds)
    except urllib.error.HTTPError as exc:            # 4xx / 5xx are responses
        raw, status = exc, exc.code
    except socket.timeout:
        raise exceptions.Timeout("timed out after %gs: %s" % (seconds, url))
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if _is_timeout(reason):
            raise exceptions.Timeout("timed out after %gs: %s" % (seconds, url))
        raise exceptions.ConnectionError("cannot reach %s: %s" % (url, reason))
    except OSError as exc:
        raise exceptions.ConnectionError("cannot reach %s: %s" % (url, exc))

    try:
        response_headers = dict(raw.headers.items())
        encoding = response_headers.get("Content-Encoding") or ""
        chunks = _decode_body(raw, encoding)
        response = Response(status, response_headers, url, chunks)
        if not stream:
            # Materialise now so the socket is released even if the caller
            # forgets to close — plugins poll on the UI thread.
            _ = response.content
        return response
    except Exception:
        try:
            raw.close()
        except Exception:
            pass
        raise


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _is_timeout(reason) -> bool:
    name = type(reason).__name__.lower()
    return "timeout" in name or "timed out" in str(reason).lower()


# --------------------------------------------------------------------------- #
# Convenience verbs
# --------------------------------------------------------------------------- #

def get(url, **kwargs) -> Response:
    return request("GET", url, **kwargs)


def post(url, data=None, json=None, **kwargs) -> Response:
    return request("POST", url, data=data, json=json, **kwargs)


def put(url, data=None, **kwargs) -> Response:
    return request("PUT", url, data=data, **kwargs)


def patch(url, data=None, **kwargs) -> Response:
    return request("PATCH", url, data=data, **kwargs)


def delete(url, **kwargs) -> Response:
    return request("DELETE", url, **kwargs)


def head(url, **kwargs) -> Response:
    kwargs.setdefault("stream", False)
    return request("HEAD", url, **kwargs)


def options(url, **kwargs) -> Response:
    return request("OPTIONS", url, **kwargs)


class Session:
    """Keeps headers and cookies between calls.

    Plugins that poll the same host repeatedly should use one session instead of
    re-opening a connection per poll.
    """

    def __init__(self, headers=None, cookies=None, timeout=DEFAULT_TIMEOUT,
                 verify: bool = True) -> None:
        self.headers = dict(headers or {})
        self.cookies = dict(cookies or {})
        self.timeout = timeout
        self.verify = verify

    def request(self, method: str, url: str, **kwargs) -> Response:
        merged = dict(self.headers)
        merged.update(kwargs.pop("headers", None) or {})
        merged_cookies = dict(self.cookies)
        merged_cookies.update(kwargs.pop("cookies", None) or {})
        kwargs.setdefault("timeout", self.timeout)
        kwargs.setdefault("verify", self.verify)
        response = request(method, url, headers=merged, cookies=merged_cookies,
                           **kwargs)
        for key, value in response.headers.items():
            if key.lower() == "set-cookie" and "=" in value:
                name, _, rest = value.partition("=")
                self.cookies[name.strip()] = rest.split(";", 1)[0]
        return response

    def get(self, url, **kwargs) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs) -> Response:
        return self.request("POST", url, **kwargs)

    def put(self, url, **kwargs) -> Response:
        return self.request("PUT", url, **kwargs)

    def delete(self, url, **kwargs) -> Response:
        return self.request("DELETE", url, **kwargs)

    def close(self) -> None:
        self.cookies.clear()

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *_exc) -> bool:
        self.close()
        return False
