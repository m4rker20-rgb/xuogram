"""Desktop compatibility shim for ``java.io``.

:class:`File` is a genuine wrapper over :class:`pathlib.Path` so plugins that
persist small files (``ApplicationLoader.getFilesDirFixed()``, theme caches,
"seen message" markers) keep working on the desktop.  The stream classes are
thin wrappers over Python file objects.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import io as _pyio
import os
import pathlib

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "File",
    "IOException",
    "FileNotFoundException",
    "BufferedReader",
    "InputStreamReader",
    "FileInputStream",
    "FileOutputStream",
    "InputStream",
    "OutputStream",
    "UnsupportedOperation",
]


class IOException(UnsupportedOperation):
    """Stand-in for ``java.io.IOException``.

    Inherits from :class:`UnsupportedOperation` so a plugin can catch either
    the xuogram exception or the Java name.
    """


class FileNotFoundException(IOException):
    """Stand-in for ``java.io.FileNotFoundException``."""


class File:
    """``java.io.File`` over :class:`pathlib.Path`.

    ``File(path)`` and ``File(path, "r")`` are both accepted; the second
    ("mode") argument exists only because some plugins pass it and Android's
    ``File`` has no such concept, so it is ignored.
    """

    separator = os.sep
    separatorChar = os.sep  # noqa: N815 - Java naming
    pathSeparator = os.pathsep  # noqa: N815 - Java naming

    def __init__(self, path=".", mode=None):  # noqa: ARG002 - Android File has no mode
        if isinstance(path, File):
            path = path.path
        elif isinstance(path, pathlib.PurePath):
            path = path
        elif isinstance(path, bytes):
            path = path.decode("utf-8", "replace")
        self.path = pathlib.Path(str(path))
        self._mode = mode

    # -- inspection -------------------------------------------------------
    def exists(self):
        """``true`` if the file, directory or link exists."""
        return self.path.exists()

    def isDirectory(self):  # noqa: N802
        """``true`` if this is a directory."""
        return self.path.is_dir()

    def isFile(self):  # noqa: N802
        """``true`` if this is a regular file."""
        return self.path.is_file()

    def isHidden(self):  # noqa: N802
        return self.path.name.startswith(".")

    def canRead(self):  # noqa: N802
        return os.access(self.path, os.R_OK)

    def canWrite(self):  # noqa: N802
        return os.access(self.path, os.W_OK)

    def getName(self):  # noqa: N802
        """Last path component (file name, directory name)."""
        return self.path.name

    def getPath(self):  # noqa: N802
        """The path this File was constructed with."""
        return str(self.path)

    def getAbsolutePath(self):  # noqa: N802
        """Absolute (but not necessarily canonical) path as ``str``."""
        return str(self.path.absolute())

    def getCanonicalPath(self):  # noqa: N802
        return str(self.path.resolve())

    def getParent(self):  # noqa: N802
        """Parent directory as a :class:`File`, or ``None`` at the root."""
        parent = self.path.parent
        if str(parent) in ("", ".") and str(self.path) not in (".", ""):
            return File(".")
        return File(parent)

    def getParentFile(self):  # noqa: N802
        return self.getParent()

    def length(self):
        """File size in bytes; ``0`` for directories and missing files."""
        try:
            if self.path.is_file():
                return self.path.stat().st_size
        except OSError:
            pass
        return 0

    def lastModified(self):  # noqa: N802
        try:
            return int(self.path.stat().st_mtime * 1000)
        except OSError:
            return 0

    def listFiles(self):  # noqa: N802
        """Child entries as :class:`File` objects, or ``None`` if not a directory."""
        if not self.path.is_dir():
            return None
        try:
            return [File(child) for child in sorted(self.path.iterdir())]
        except OSError:
            return None

    def list(self):
        names = self.listFiles()
        return [] if names is None else [item.getName() for item in names]

    # -- mutation ---------------------------------------------------------
    def delete(self):
        """Delete this file or an empty directory; ``true`` on success."""
        try:
            if self.path.is_dir():
                self.path.rmdir()
            elif self.path.exists():
                self.path.unlink()
            else:
                return False
            return True
        except OSError:
            return False

    def mkdir(self):
        """Create a single directory; ``true`` if it was created."""
        try:
            self.path.mkdir()
            return True
        except OSError:
            return False

    def mkdirs(self):
        """Create this directory and any missing parents."""
        try:
            self.path.mkdir(parents=True, exist_ok=True)
            return True
        except OSError:
            return False

    def createNewFile(self):  # noqa: N802
        """Create an empty file if missing; ``true`` if it was created."""
        try:
            if self.path.exists():
                return False
            self.path.touch()
            return True
        except OSError:
            return False

    def renameTo(self, target):  # noqa: N802
        """Rename/move onto ``target`` (a :class:`File` or path)."""
        destination = target.path if isinstance(target, File) else pathlib.Path(str(target))
        try:
            if destination.exists():
                return False
            self.path.rename(destination)
            return True
        except OSError:
            return False

    # -- interop ----------------------------------------------------------
    def toString(self):  # noqa: N802
        return str(self.path)

    def __fspath__(self):
        return str(self.path)

    def __str__(self):
        return str(self.path)

    def __repr__(self):
        return "File(%r)" % (str(self.path),)

    def __eq__(self, other):
        if isinstance(other, File):
            return self.path == other.path
        if isinstance(other, (str, pathlib.PurePath)):
            return str(self.path) == str(other)
        return NotImplemented

    def __hash__(self):
        return hash(str(self.path))

    def __iter__(self):
        """Iterating a directory File yields its children (handy, not Java-like)."""
        entries = self.listFiles()
        if entries is None:
            return iter(())
        return iter(entries)

    def __truediv__(self, other):
        return File(self.path / str(other))


class InputStream(_Unsupported):
    """Android stand-in: raw JVM byte streams are not available in xuogram."""

    _hint = "open the file with open() / io.open() instead"


class OutputStream(_Unsupported):
    """Android stand-in: raw JVM byte streams are not available in xuogram."""

    _hint = "open the file with open(..., 'w') instead"


class FileInputStream:
    """``java.io.FileInputStream`` backed by a Python binary file object."""

    def __init__(self, path):
        self.file = File(path)
        try:
            self._stream = open(self.file.path, "rb")
        except OSError as error:
            raise FileNotFoundException("cannot open %s: %s" % (self.file.path, error)) from error

    def read(self, size=-1):
        return self._stream.read(size)

    def readAllBytes(self):  # noqa: N802
        return self._stream.read()

    def available(self):
        try:
            import os

            return os.fstat(self._stream.fileno()).st_size
        except Exception:
            return 0

    def close(self):
        self._stream.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class FileOutputStream:
    """``java.io.FileOutputStream`` backed by a Python binary file object."""

    def __init__(self, path, append=False):
        self.file = File(path)
        self._stream = open(self.file.path, "ab" if append else "wb")

    def write(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        return self._stream.write(data)

    def flush(self):
        self._stream.flush()

    def close(self):
        self._stream.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class InputStreamReader:
    """``java.io.InputStreamReader`` - decodes bytes into ``str``."""

    def __init__(self, stream, encoding="utf-8"):
        if isinstance(stream, FileInputStream):
            stream = stream._stream
        if isinstance(stream, (bytes, bytearray)):
            self._text = bytes(stream).decode(encoding, "replace")
            self._io = _pyio.StringIO(self._text)
        else:
            self._io = stream
        self.encoding = encoding

    def readLine(self):  # noqa: N802
        return self._io.readline().rstrip("\r\n")

    def read(self):
        return self._io.read()

    def close(self):
        try:
            self._io.close()
        except Exception:
            pass


class BufferedReader(InputStreamReader):
    """``java.io.BufferedReader`` - adds ``lines()`` and iteration over lines."""

    def lines(self):
        """Yield the remaining lines, like Java's ``BufferedReader.lines()``."""
        for line in self._io:
            yield line.rstrip("\r\n")

    def __iter__(self):
        return self.lines()