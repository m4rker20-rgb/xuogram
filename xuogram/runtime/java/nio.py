"""Desktop compatibility shim for ``java.nio``.

Plugins import ``java.nio.ByteBuffer`` for binary parsing of Telegram payloads.
:func:`ByteBuffer.wrap` / :func:`ByteBuffer.allocate` produce a real little-
endian buffer with the ordering methods that are trivially mappable
(``get*``/``put*``), so simple decoders keep working on the desktop.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import struct

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "ByteBuffer",
    "ByteOrder",
    "Buffer",
    "CharBuffer",
    "ShortBuffer",
    "IntBuffer",
    "LongBuffer",
    "FloatBuffer",
    "DoubleBuffer",
    "UnsupportedOperation",
]


class ByteOrder:
    """``java.nio.ByteOrder``."""

    BIG_ENDIAN = "BIG_ENDIAN"
    LITTLE_ENDIAN = "LITTLE_ENDIAN"

    @staticmethod
    def nativeOrder():  # noqa: N802
        return ByteOrder.LITTLE_ENDIAN

    @staticmethod
    def BIG_ENDIAN_ORDER():  # noqa: N802
        return ByteOrder.BIG_ENDIAN

    @staticmethod
    def LITTLE_ENDIAN_ORDER():  # noqa: N802
        return ByteOrder.LITTLE_ENDIAN


class Buffer:
    """``java.nio.Buffer`` - shared position/limit bookkeeping."""

    def __init__(self, capacity):
        self._capacity = int(capacity)
        self._position = 0
        self._limit = int(capacity)
        self._order = ByteOrder.LITTLE_ENDIAN

    def position(self, value=None):
        if value is None:
            return self._position
        self._position = int(value)
        return self

    def limit(self, value=None):
        if value is None:
            return self._limit
        self._limit = int(value)
        return self

    def capacity(self):
        return self._capacity

    def remaining(self):
        return max(0, self._limit - self._position)

    def hasRemaining(self):  # noqa: N802
        return self.remaining() > 0

    def clear(self):
        self._position = 0
        self._limit = self._capacity
        return self

    def flip(self):
        self._limit = self._position
        self._position = 0
        return self

    def rewind(self):
        self._position = 0
        return self

    def order(self, value=None):
        if value is None:
            return self._order
        self._order = value
        return self

    def isDirect(self):  # noqa: N802
        return False


class ByteBuffer(Buffer):
    """``java.nio.ByteBuffer`` over ``bytes``.

    Unlike Android, ``ByteBuffer.allocate(n)`` is backed by a real ``bytearray``
    (Java's direct buffers are effectively final); ``wrap(bytes)`` wraps an
    existing ``bytes``/``bytearray``.
    """

    _FORMATS = {
        "b": ("b", 1),
        "B": ("B", 1),
        "h": ("h", 2),
        "H": ("H", 2),
        "i": ("i", 4),
        "I": ("I", 4),
        "l": ("q", 8),
        "L": ("Q", 8),
        "q": ("q", 8),
        "Q": ("Q", 8),
        "f": ("f", 4),
        "d": ("d", 8),
    }

    @classmethod
    def allocate(cls, capacity):
        buffer = cls(capacity)
        buffer._data = bytearray(int(capacity))
        return buffer

    @classmethod
    def allocateDirect(cls, capacity):  # noqa: N802
        return cls.allocate(capacity)

    @classmethod
    def wrap(cls, data, offset=0, length=None):
        buffer = cls(len(data))
        raw = bytes(data)
        buffer._data = bytearray(raw)
        buffer._position = int(offset)
        buffer._limit = int(offset + len(raw)) if length is None else int(offset + length)
        return buffer

    def __init__(self, capacity=0):
        super().__init__(capacity)
        self._data = bytearray(int(capacity))

    # -- raw access -------------------------------------------------------
    @property
    def data(self):
        """The underlying ``bytearray`` (read/write)."""
        return self._data

    def array(self):
        return self._data

    def arrayOffset(self):  # noqa: N802
        return 0

    def get(self, index=None):
        offset = self._position if index is None else int(index)
        value = self._data[offset]
        if index is None:
            self._position += 1
        return value - 256 if value > 127 else value

    def getBytes(self, length, array=None):  # noqa: N802
        """Read ``length`` bytes; optionally copy them into ``array``."""
        chunk = bytes(self._data[self._position : self._position + int(length)])
        self._position += int(length)
        if array is not None:
            for index, value in enumerate(chunk):
                array[index] = value
        return chunk

    def put(self, value, index=None):
        offset = self._position if index is None else int(index)
        self._data[offset] = int(value) & 0xFF
        if index is None:
            self._position += 1
        return self

    def putBytes(self, data):  # noqa: N802
        raw = bytes(data)
        self._data[self._position : self._position + len(raw)] = raw
        self._position += len(raw)
        return self

    # -- typed access -----------------------------------------------------
    def _read(self, code, size):
        fmt = self._FORMATS[code][0]
        prefix = "<" if self._order == ByteOrder.LITTLE_ENDIAN else ">"
        (value,) = struct.unpack_from(prefix + fmt, self._data, self._position)
        self._position += size
        return value

    def _write(self, code, size, value):
        fmt = self._FORMATS[code][0]
        prefix = "<" if self._order == ByteOrder.LITTLE_ENDIAN else ">"
        struct.pack_into(prefix + fmt, self._data, self._position, value)
        self._position += size
        return self

    def getByte(self):  # noqa: N802
        return self._read("b", 1)

    def getShort(self):  # noqa: N802
        return self._read("h", 2)

    def getInt(self):  # noqa: N802
        return self._read("i", 4)

    def getLong(self):  # noqa: N802
        return self._read("q", 8)

    def getFloat(self):  # noqa: N802
        return self._read("f", 4)

    def getDouble(self):  # noqa: N802
        return self._read("d", 8)

    def putByte(self, value):  # noqa: N802
        return self._write("b", 1, value)

    def putShort(self, value):  # noqa: N802
        return self._write("h", 2, value)

    def putInt(self, value):  # noqa: N802
        return self._write("i", 4, value)

    def putLong(self, value):  # noqa: N802
        return self._write("q", 8, value)

    def putFloat(self, value):  # noqa: N802
        return self._write("f", 4, value)

    def putDouble(self, value):  # noqa: N802
        return self._write("d", 8, value)

    # -- conversion -------------------------------------------------------
    def asReadOnlyBuffer(self):  # noqa: N802
        return self

    def asWritableBuffer(self):  # noqa: N802
        return self

    def duplicate(self):
        clone = ByteBuffer.wrap(self._data)
        clone._position = self._position
        clone._limit = self._limit
        return clone

    def slice(self):
        return ByteBuffer.wrap(bytes(self._data[self._position : self._limit]))

    def compact(self):
        tail = bytes(self._data[self._position : self._limit])
        self._data = bytearray(tail) + bytearray(self._capacity - len(tail))
        self._position = len(tail)
        self._limit = self._capacity
        return self

    def toString(self):  # noqa: N802
        return "ByteBuffer[pos=%d lim=%d cap=%d]" % (
            self._position,
            self._limit,
            self._capacity,
        )

    def __len__(self):
        return len(self._data)

    def __bytes__(self):
        return bytes(self._data)


class CharBuffer(ByteBuffer):
    """``java.nio.CharBuffer`` - kept as a byte buffer (UTF-16 not supported)."""


class ShortBuffer(ByteBuffer):
    """``java.nio.ShortBuffer``."""


class IntBuffer(ByteBuffer):
    """``java.nio.IntBuffer``."""


class LongBuffer(ByteBuffer):
    """``java.nio.LongBuffer``."""


class FloatBuffer(ByteBuffer):
    """``java.nio.FloatBuffer``."""


class DoubleBuffer(ByteBuffer):
    """``java.nio.DoubleBuffer``."""


class _UnsupportedBuffer(_Unsupported):
    _hint = "use java.nio.ByteBuffer or a Python bytes object"


def __getattr__(name):
    """Unknown ``java.nio`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedBuffer,),
        {"__doc__": "Android stand-in: java.nio.%s is not available in xuogram." % name},
    )