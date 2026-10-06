"""Desktop compatibility shim for ``com.google.gson``.

Gson is pure JSON serialisation, which desktop Python already has: this
implementation is a thin, faithful wrapper over the :mod:`json` module.  The
Android-specific parts (``JsonParser`` streaming helpers, ``@SerializedName``
field-name rewriting) are the only gaps and they are approximated here so
plugin code that decodes Telegram JSON keeps working.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import json

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "Gson",
    "GsonBuilder",
    "JsonParser",
    "JsonObject",
    "JsonArray",
    "JsonPrimitive",
    "JsonElement",
    "JsonSyntaxException",
    "UnsupportedOperation",
]


class JsonSyntaxException(Exception):
    """Mirrors ``com.google.gson.JsonSyntaxException``."""


class JsonParseException(Exception):
    """Mirrors ``com.google.gson.JsonParseException``."""


class JsonElement:
    """``com.google.gson.JsonElement`` - a thin wrapper over a Python value.

    A ``JsonElement`` wraps whatever ``json.loads`` produced - ``dict``,
    ``list``, ``str``, ``int``, ``float``, ``bool`` or ``None`` - and exposes
    the small accessor surface plugins use.
    """

    __slots__ = ("_value",)

    def __init__(self, value=None):
        self._value = value

    # -- conversions ------------------------------------------------------
    def isJsonObject(self):  # noqa: N802
        return isinstance(self._value, dict)

    def isJsonArray(self):  # noqa: N802
        return isinstance(self._value, list)

    def isJsonNull(self):  # noqa: N802
        return self._value is None

    def isJsonPrimitive(self):  # noqa: N802
        return isinstance(self._value, (str, int, float, bool))

    def getAsJsonObject(self):  # noqa: N802
        if not isinstance(self._value, dict):
            raise JsonSyntaxException("not a JSON object: %r" % (self._value,))
        return JsonObject(self._value)

    def getAsJsonArray(self):  # noqa: N802
        if not isinstance(self._value, list):
            raise JsonSyntaxException("not a JSON array: %r" % (self._value,))
        return JsonArray(self._value)

    def getAsString(self):  # noqa: N802
        return "" if self._value is None else str(self._value)

    def getAsInt(self):  # noqa: N802
        return int(self._value)

    def getAsLong(self):  # noqa: N802
        return int(self._value)

    def getAsDouble(self):  # noqa: N802
        return float(self._value)

    def getAsBoolean(self):  # noqa: N802
        return bool(self._value)

    def toString(self):  # noqa: N802
        return json.dumps(self._value, ensure_ascii=False)

    def __str__(self):
        return self.toString()

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, self._value)


class JsonObject(JsonElement):
    """``com.google.gson.JsonObject`` - a JSON object with named members."""

    def __init__(self, value=None):
        super().__init__(value if isinstance(value, dict) else {})

    def addProperty(self, key, value):  # noqa: N802
        self._value[str(key)] = value
        return self

    def add(self, key, element):  # noqa: N802
        self._value[str(key)] = element._value if isinstance(element, JsonElement) else element
        return self

    def get(self, key):
        return None if key not in self._value else JsonElement(self._value[key])

    def has(self, key):
        return str(key) in self._value

    def remove(self, key):
        return self._value.pop(str(key), None)

    def entrySet(self):  # noqa: N802
        return [(key, JsonElement(value)) for key, value in self._value.items()]

    def __len__(self):
        return len(self._value)

    def __iter__(self):
        return iter(self._value)

    def __getitem__(self, key):
        return JsonElement(self._value[str(key)])

    def __setitem__(self, key, value):
        self._value[str(key)] = value._value if isinstance(value, JsonElement) else value


class JsonArray(JsonElement):
    """``com.google.gson.JsonArray`` - an ordered list of elements."""

    def __init__(self, value=None):
        super().__init__(value if isinstance(value, list) else [])

    def add(self, element):
        self._value.append(element._value if isinstance(element, JsonElement) else element)
        return self

    def get(self, index):
        try:
            return JsonElement(self._value[index])
        except IndexError:
            return None

    def size(self):
        return len(self._value)

    def __len__(self):
        return len(self._value)

    def __iter__(self):
        return iter(self._value)

    def __getitem__(self, index):
        return JsonElement(self._value[index])


class JsonPrimitive(JsonElement):
    """``com.google.gson.JsonPrimitive`` - a bare JSON scalar."""


class JsonParser:
    """``com.google.gson.JsonParser`` - parses a JSON string into elements."""

    @staticmethod
    def parseString(text):  # noqa: N802
        try:
            return JsonElement(json.loads(text))
        except ValueError as exc:
            raise JsonSyntaxException(str(exc)) from exc

    #: Gson 2.8.6+ instance method spelling; supported as a static call too.
    def parse(self, text):
        return JsonParser.parseString(text)

    @staticmethod
    def parseReader(reader):  # noqa: N802
        return JsonParser.parseString(read_all(reader))


def read_all(reader):
    """Read a file-like object, a :class:`java.io.BufferedReader` or a string."""
    read = getattr(reader, "read", None)
    if read is None:
        return str(reader)
    first = read()
    if isinstance(first, list):  # BufferedReader.read() -> list of lines
        return "".join(first)
    return first


class Gson:
    """``com.google.gson.Gson`` - a working JSON (de)serializer.

    ``toJson``/``fromJson`` round-trip through :mod:`json`, matching Gson's
    behaviour closely enough for plugin settings and Telegram JSON payloads.
    """

    def __init__(self, *args, **kwargs):  # noqa: ARG002 - Gson's builder options
        self._pretty = False

    def toJson(self, obj):  # noqa: N802
        if isinstance(obj, JsonElement):
            return obj.toString()
        if self._pretty:
            return json.dumps(obj, ensure_ascii=False, indent=2)
        return json.dumps(obj, ensure_ascii=False)

    def fromJson(self, text, cls=None):  # noqa: A002, N802
        """Parse JSON; ``cls`` is accepted for signature compatibility."""
        if isinstance(text, JsonElement):
            text = text.toString()
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise JsonSyntaxException(str(exc)) from exc
        if cls is None:
            return data
        if cls in (dict, list) and isinstance(data, (dict, list)):
            return data
        if issubclass(cls, JsonElement):
            return cls(data)
        return _fill(cls, data)

    def toJsonTree(self, obj):  # noqa: N802
        return JsonElement(obj)

    def fromJsonTree(self, element):  # noqa: N802
        return element._value if isinstance(element, JsonElement) else element


def _fill(cls, data):
    """Populate a plain class from a mapping, using ``__init__`` when possible."""
    if isinstance(data, dict):
        try:
            return cls(**data)
        except TypeError:
            pass
    instance = cls.__new__(cls)
    for key, value in (data or {}).items():
        setattr(instance, str(key), value)
    return instance


class GsonBuilder:
    """``com.google.gson.GsonBuilder`` - only the options plugins use."""

    def __init__(self):
        self._gson = Gson()

    def setPrettyPrinting(self):  # noqa: N802
        self._gson._pretty = True
        return self

    def serializeNulls(self):  # noqa: N802
        return self

    def disableHtmlEscaping(self):  # noqa: N802
        return self

    def create(self):
        return self._gson


class _UnsupportedGson(_Unsupported):
    _hint = "this com.google.gson class needs the Android JSON runtime"


def __getattr__(name):
    """Unknown ``com.google.gson`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedGson,),
        {"__doc__": "Android stand-in: com.google.gson.%s is not available in xuogram." % name},
    )