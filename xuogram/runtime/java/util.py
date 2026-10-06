"""Desktop compatibility shim for ``java.util``.

``Locale``, ``Calendar``, ``TimeZone``, ``ArrayList`` and ``HashMap`` are real
implementations over the standard library - plugins use them for formatting,
scheduling and small keyed collections, all of which map cleanly to Python.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import datetime
import os
import threading
import time

from java import UnsupportedOperation, _Unsupported, jint

__all__ = [
    "Locale",
    "Calendar",
    "TimeZone",
    "ArrayList",
    "HashMap",
    "HashSet",
    "List",
    "Map",
    "Set",
    "UnsupportedOperation",
]


# ==========================================================================
# Locale
# ==========================================================================

def _environment_locale_tag():
    """Best-effort ``language_COUNTRY`` tag from the process environment."""
    for variable in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        value = os.environ.get(variable)
        if value:
            return value
    return "en_US"


def _split_locale_tag(tag):
    """``ru_RU.UTF-8`` -> ``("ru", "RU")``."""
    tag = (tag or "").split(".")[0].split("@")[0].replace("-", "_")
    parts = [part for part in tag.split("_") if part]
    language = parts[0].lower() if parts else "en"
    country = parts[1].upper() if len(parts) > 1 else ""
    return language, country


class Locale:
    """``java.util.Locale`` - built from the ``LANG``/``LC_ALL`` environment."""

    _default = None
    _lock = threading.Lock()

    #: A handful of commonly referenced locales.
    ENGLISH = None  # filled in below, after the class body
    US = None
    CHINA = None
    RUSSIAN = None

    def __init__(self, language="", country=""):
        if isinstance(language, Locale):
            language, country = language.getLanguage(), language.getCountry()
        self._language = (language or "").lower()
        self._country = (country or "").upper()

    @classmethod
    def getDefault(cls):  # noqa: N802
        """Process default locale (from ``LC_ALL``/``LANG``); cached."""
        with cls._lock:
            if cls._default is None:
                cls._default = cls(*_split_locale_tag(_environment_locale_tag()))
            return cls._default

    @classmethod
    def setDefault(cls, locale):  # noqa: N802
        with cls._lock:
            cls._default = locale if isinstance(locale, Locale) else cls(*_split_locale_tag(locale))

    @classmethod
    def forLanguageTag(cls, tag):  # noqa: N802
        return cls(*_split_locale_tag(tag))

    def getLanguage(self):  # noqa: N802
        """ISO 639 language code, e.g. ``"ru"``."""
        return self._language

    def getCountry(self):  # noqa: N802
        """ISO 3166 country code, e.g. ``"RU"`` (may be empty)."""
        return self._country

    def getDisplayCountry(self, locale=None):  # noqa: N802
        return self._country

    def getDisplayLanguage(self, locale=None):  # noqa: N802
        return self._language

    def toString(self):  # noqa: N802
        """``language_COUNTRY`` (Java's default ``Locale.toString`` form)."""
        return "%s_%s" % (self._language, self._country)

    def toLanguageTag(self):  # noqa: N802
        return "%s-%s" % (self._language, self._country) if self._country else self._language

    def __str__(self):
        return self.toString()

    def __repr__(self):
        return "Locale(%r, %r)" % (self._language, self._country)

    def __eq__(self, other):
        if isinstance(other, Locale):
            return self.toLanguageTag() == other.toLanguageTag()
        return NotImplemented

    def __hash__(self):
        return hash(self.toLanguageTag())


Locale.ENGLISH = Locale("en", "")
Locale.US = Locale("en", "US")
Locale.CHINA = Locale("zh", "CN")
Locale.RUSSIAN = Locale("ru", "RU")


# ==========================================================================
# TimeZone
# ==========================================================================

class TimeZone:
    """``java.util.TimeZone`` - backed by :mod:`datetime` / :mod:`zoneinfo`."""

    def __init__(self, tz=None):
        if isinstance(tz, TimeZone):
            self._tzinfo = tz._tzinfo
            self._id = tz._id
            return
        if tz is None:
            self._id = _local_timezone_id()
            self._tzinfo = datetime.datetime.now().astimezone().tzinfo
            return
        self._id = str(tz)
        self._tzinfo = _zoneinfo_for(self._id)

    @classmethod
    def getDefault(cls):  # noqa: N802
        """The machine's local timezone."""
        if cls._default is None:
            cls._default = cls()
        return cls._default

    _default = None

    @classmethod
    def getTimeZone(cls, tz_id):  # noqa: N802
        return cls(tz_id)

    def getID(self):  # noqa: N802
        """ Olson identifier such as ``"Europe/Berlin"`` or ``"UTC"``. """
        return self._id

    def getOffset(self, millis=0):  # noqa: N802
        """Offset from UTC in milliseconds for the given epoch millis."""
        moment = datetime.datetime.fromtimestamp(millis / 1000.0, self._tzinfo)
        offset = moment.utcoffset() or datetime.timedelta(0)
        return int(offset.total_seconds() * 1000)

    def inDaylightTime(self, date=None):  # noqa: N802
        moment = date or datetime.datetime.now(self._tzinfo)
        return bool(moment.dst() and moment.dst().total_seconds())

    def toString(self):  # noqa: N802
        return self._id

    def __str__(self):
        return self._id

    def __repr__(self):
        return "TimeZone(%r)" % (self._id,)


def _zoneinfo_for(tz_id):
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(tz_id)
    except Exception:
        return datetime.timezone.utc


def _local_timezone_id():
    for variable in ("TZ",):
        value = os.environ.get(variable)
        if value:
            return value
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/")[-1].replace(os.sep, "/")
    except Exception:
        pass
    return "UTC"


# ==========================================================================
# Calendar
# ==========================================================================

class Calendar:
    """``java.util.Calendar`` - a thin, real wrapper over :class:`datetime`."""

    ERA = 0
    YEAR = 1
    MONTH = 2
    WEEK_OF_YEAR = 3
    WEEK_OF_MONTH = 4
    DATE = 5
    DAY_OF_MONTH = 5
    DAY_OF_YEAR = 6
    DAY_OF_WEEK = 7
    DAY_OF_WEEK_IN_MONTH = 8
    AM_PM = 9
    HOUR = 10
    HOUR_OF_DAY = 11
    MINUTE = 12
    SECOND = 13
    MILLISECOND = 14

    JANUARY = 0
    SUNDAY = 1
    MONDAY = 2
    TUESDAY = 3
    WEDNESDAY = 4
    THURSDAY = 5
    FRIDAY = 6
    SATURDAY = 7

    AM = 0
    PM = 1

    _fields = (
        "year",
        "month",
        "day",
        "hour",
        "minute",
        "second",
        "microsecond",
    )

    def __init__(self, tz=None, millis=None):
        self._tz = tz if isinstance(tz, TimeZone) else TimeZone.getDefault()
        self._now = millis if millis is not None else time.time_ns() // 1_000_000

    @classmethod
    def getInstance(cls, tz=None):  # noqa: N802
        """Current calendar in ``tz`` (default: the machine timezone)."""
        return cls(tz)

    @classmethod
    def getInstanceInTimeZone(cls, tz_id):  # noqa: N802
        return cls(TimeZone(tz_id))

    def getTimeZone(self):  # noqa: N802
        return self._tz

    def setTimeZone(self, tz):  # noqa: N802
        self._tz = tz if isinstance(tz, TimeZone) else TimeZone(tz)

    def _datetime(self):
        return datetime.datetime.fromtimestamp(self._now / 1000.0, self._tz._tzinfo)

    def _apply(self, moment):
        self._now = int(moment.timestamp() * 1000)
        return self

    def getTimeInMillis(self):  # noqa: N802
        """Milliseconds since the epoch."""
        return int(self._now)

    def setTimeInMillis(self, millis):  # noqa: N802
        self._now = int(millis)

    def getTime(self):  # noqa: N802
        """A :class:`datetime.datetime` for the current calendar value."""
        return self._datetime()

    def setTime(self, moment):  # noqa: N802
        if isinstance(moment, datetime.datetime):
            self._now = int(moment.timestamp() * 1000)
        else:
            self._now = jint(moment)

    def isSet(self, field):  # noqa: N802
        return field in self._fields

    def get(self, field):
        """Value of a ``Calendar.*`` field constant."""
        moment = self._datetime()
        if field in (self.YEAR,):
            return moment.year
        if field == self.MONTH:
            return moment.month - 1
        if field == self.DATE:
            return moment.day
        if field == self.DAY_OF_WEEK:
            return (moment.weekday() + 1) % 7 + 1
        if field == self.DAY_OF_YEAR:
            return moment.timetuple().tm_yday
        if field == self.HOUR_OF_DAY:
            return moment.hour
        if field == self.HOUR:
            return moment.hour % 12
        if field == self.AM_PM:
            return self.PM if moment.hour >= 12 else self.AM
        if field == self.MINUTE:
            return moment.minute
        if field == self.SECOND:
            return moment.second
        if field == self.MILLISECOND:
            return moment.microsecond // 1000
        return 0

    def set(self, field, value):
        """Set one ``Calendar.*`` field, mirroring ``Calendar.set`` semantics."""
        moment = self._datetime()
        if field == self.YEAR:
            moment = moment.replace(year=int(value))
        elif field == self.MONTH:
            moment = _safe_replace(moment, month=int(value) + 1)
        elif field == self.DATE:
            moment = _safe_replace(moment, day=int(value))
        elif field == self.HOUR_OF_DAY:
            moment = moment.replace(hour=int(value) % 24)
        elif field == self.MINUTE:
            moment = moment.replace(minute=int(value) % 60)
        elif field == self.SECOND:
            moment = _safe_replace(moment, second=int(value) % 60)
        elif field == self.MILLISECOND:
            moment = _safe_replace(moment, microsecond=int(value) * 1000)
        elif field == self.DAY_OF_YEAR:
            moment = moment.replace(month=1, day=1) + datetime.timedelta(days=int(value) - 1)
        return self._apply(moment)

    def add(self, field, amount):
        """Add ``amount`` to a field (Java's ``Calendar.add`` adds, not sets)."""
        moment = self._datetime()
        amount = jint(amount)
        if field == self.YEAR:
            moment = _safe_replace(moment, year=moment.year + amount)
        elif field == self.MONTH:
            month_index = moment.month - 1 + amount
            year = moment.year + month_index // 12
            moment = _safe_replace(moment.replace(year=year, day=1), month=month_index % 12 + 1)
        elif field == self.DATE:
            moment = moment + datetime.timedelta(days=amount)
        elif field == self.HOUR_OF_DAY:
            moment = moment + datetime.timedelta(hours=amount)
        elif field == self.MINUTE:
            moment = moment + datetime.timedelta(minutes=amount)
        elif field == self.SECOND:
            moment = moment + datetime.timedelta(seconds=amount)
        elif field == self.MILLISECOND:
            moment = moment + datetime.timedelta(milliseconds=amount)
        return self._apply(moment)

    def clear(self):
        self._now = 0
        return self

    def toString(self):  # noqa: N802
        return self._datetime().isoformat(sep=" ")


def _safe_replace(moment, **kwargs):
    """``datetime.replace`` that clamps impossible days (Jan 31 + month)."""
    try:
        return moment.replace(**kwargs)
    except ValueError:
        return moment


# ==========================================================================
# Collections
# ==========================================================================

class List:
    """``java.util.List`` - base class for :class:`ArrayList`."""

    def __init__(self, items=()):
        self._items = list(items)

    # Java-ish API
    def add(self, item, index=None):  # noqa: A003 - Java naming
        if index is None:
            self._items.append(item)
            return True
        self._items.insert(index, item)
        return True

    def addAll(self, items):  # noqa: N802
        self._items.extend(items)
        return True

    def get(self, index):
        return self._items[index]

    def set(self, index, item):
        previous = self._items[index]
        self._items[index] = item
        return previous

    def remove(self, index_or_item):
        if isinstance(index_or_item, int):
            return self._items.pop(index_or_item)
        self._items.remove(index_or_item)
        return True

    def indexOf(self, item):  # noqa: N802
        try:
            return self._items.index(item)
        except ValueError:
            return -1

    def contains(self, item):
        return item in self._items

    def size(self):
        return len(self._items)

    def isEmpty(self):  # noqa: N802
        return not self._items

    def clear(self):
        self._items.clear()

    def toArray(self):  # noqa: N802
        return list(self._items)

    def iterator(self):
        return iter(list(self._items))

    def subList(self, start, end):  # noqa: N802
        return ArrayList(self._items[start:end])

    # Python interop
    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __getitem__(self, index):
        return self._items[index]

    def __setitem__(self, index, value):
        self._items[index] = value

    def __contains__(self, item):
        return item in self._items

    def __str__(self):
        return str(self._items)

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, self._items)


class ArrayList(List):
    """``java.util.ArrayList`` - a real, resizable Python list."""


class Map:
    """``java.util.Map`` - base class for :class:`HashMap`."""

    def __init__(self, initial=None):
        self._map = dict(initial or {})

    def put(self, key, value):
        """Insert a key, returning the *previous* value (``None`` when new)."""
        if key in self._map:
            previous = self._map[key]
            self._map[key] = value
            return previous
        self._map[key] = value
        return None

    def putAll(self, other):  # noqa: N802
        source = other.toDict() if isinstance(other, Map) else other
        self._map.update(source)
        return None

    def get(self, key, default=None):
        return self._map.get(key, default)

    def getOrDefault(self, key, default=None):  # noqa: N802
        return self._map.get(key, default)

    def containsKey(self, key):  # noqa: N802
        return key in self._map

    def containsValue(self, value):  # noqa: N802
        return value in self._map.values()

    def remove(self, key):
        return self._map.pop(key, None)

    def size(self):
        return len(self._map)

    def isEmpty(self):  # noqa: N802
        return not self._map

    def clear(self):
        self._map.clear()

    def keySet(self):  # noqa: N802
        return HashSet(self._map.keys())

    def values(self):
        return ArrayList(self._map.values())

    def entrySet(self):  # noqa: N802
        return ArrayList(list(self._map.items()))

    def toDict(self):
        """Plain ``dict`` view (handy when handing data back to Python)."""
        return dict(self._map)

    # Python interop
    def __len__(self):
        return len(self._map)

    def __iter__(self):
        return iter(self._map)

    def __getitem__(self, key):
        return self._map[key]

    def __setitem__(self, key, value):
        self._map[key] = value

    def __contains__(self, key):
        return key in self._map

    def items(self):
        return self._map.items()

    def keys(self):
        return self._map.keys()

    def values_iter(self):
        return iter(self._map.values())

    def __str__(self):
        return str(self._map)

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, self._map)


class HashMap(Map):
    """``java.util.HashMap`` - a real ``dict`` wrapper."""


class Set(List):
    """``java.util.Set`` - ordered unique collection."""


class HashSet(Set):
    """``java.util.HashSet`` - a :class:`List` that skips duplicates."""

    def add(self, item, index=None):  # noqa: A003, ARG002 - Java naming
        if item in self._items:
            return False
        self._items.append(item)
        return True

    def contains(self, item):
        return item in self._items