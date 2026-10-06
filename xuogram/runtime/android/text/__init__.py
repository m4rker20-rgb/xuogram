"""Desktop compatibility shim for ``android.text``.

:class:`TextUtils` is a genuinely working text helper - ``isEmpty``, ``join``
and ``TruncateAt`` behave exactly as on Android, so plugin formatting code keeps
running.  :class:`Spanned`, :class:`SpannableString` and friends are real
spanned-text records: spans set with ``setSpan`` come back from ``getSpans``
under Android's overlap rule, although no desktop text view draws them.  The
span types live in :mod:`android.text.style`, which is a submodule because the
Android SDK declares it that way.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "TextUtils",
    "Spanned",
    "Spannable",
    "SpannableString",
    "SpannableStringBuilder",
    "Editable",
    "Html",
    "InputFilter",
    "UnsupportedOperation",
]


class TextUtils:
    """``android.text.TextUtils`` - real ``isEmpty``, ``join``, ellipsis, TruncateAt."""

    class TruncateAt:
        """``android.text.TextUtils.TruncateAt`` enum values."""

        START = "start"
        MIDDLE = "middle"
        END = "end"
        MARQUEE = "marquee"

    ELLIPSIS = "…"

    @staticmethod
    def isEmpty(value):  # noqa: N802
        """True when ``value`` is ``None`` or an empty string/collection."""
        if value is None:
            return True
        try:
            return len(value) == 0
        except TypeError:
            return False

    @staticmethod
    def equals(a, b):
        return a == b

    @staticmethod
    def join(delimiter, iterable):
        return (delimiter or "").join(str(item) for item in iterable)

    @staticmethod
    def split(text, expression):
        return str(text).split(str(expression))

    @staticmethod
    def getEllipsizedString(display, text):  # noqa: N802, ARG004
        """No desktop ellipsising; the text is returned unchanged."""
        return text

    @staticmethod
    def getEllipsisTruncateAt():  # noqa: N802
        return TextUtils.TruncateAt.END

    @staticmethod
    def getOffsetAfter(parent, offset):  # noqa: N802, ARG004
        return offset

    @staticmethod
    def getSpaceWidth(display):  # noqa: N802, ARG004
        return 4

    @staticmethod
    def simpleHtmlToHtml(html):  # noqa: N802
        """Pass-through: the desktop client renders no HTML from plugins."""
        return html

    @staticmethod
    def getString(context, res_id, *args):  # noqa: N802, ARG004
        """No Android string resources; returns the id so it stays traceable."""
        return "res/%s" % (res_id,)


class Spanned:
    """``android.text.Spanned`` - text carrying real, queryable span records.

    Spans are stored as ``(what, start, end, flags)`` tuples and are returned by
    :meth:`getSpans` under Android's overlap rule, so plugin code that sets a
    span and then looks it up again behaves exactly as it would on a device.
    Nothing renders them: xuogram's text views are plain strings, and the span
    flags only decide *who sees a span at an edit boundary*, which is the part
    plugin logic actually depends on.
    """

    SPAN_INCLUSIVE_EXCLUSIVE = 0x11
    SPAN_EXCLUSIVE_EXCLUSIVE = 0x12
    SPAN_INCLUSIVE_INCLUSIVE = 0x13
    SPAN_EXCLUSIVE_INCLUSIVE = 0x14
    SPAN_POINT = 0x33
    SPAN_PARAGRAPH = 0x22
    SPAN_USER = 0x100
    SPAN_USER_SHIFT = 24

    def __init__(self, text=""):
        self._text = str(text)
        self._spans = []

    def toString(self):  # noqa: N802
        return self._text

    def getSpans(self, start=0, end=None, cls=None):  # noqa: N802
        """Spans overlapping ``[start, end)``, optionally filtered by type.

        Mirrors Android: the bounds are normalised, a span is returned when the
        two ranges overlap at all, and ``cls`` may be a class, a tuple of
        classes, or ``None`` for "any span".
        """
        text_length = len(self._text)
        if end is None:
            end = text_length
        start, end = int(start), int(end)
        if start > end:
            start, end = end, start
        found = []
        for record in self._spans:
            span_start, span_end = record[1], record[2]
            if span_start > span_end:
                span_start, span_end = span_end, span_start
            if span_start > end or span_end < start:
                continue
            if cls is not None and not isinstance(record[0], cls):
                continue
            found.append(record[0])
        return found

    def getSpanStart(self, what):  # noqa: N802
        for record in self._spans:
            if record[0] is what:
                return record[1]
        return -1

    def getSpanEnd(self, what):  # noqa: N802
        for record in self._spans:
            if record[0] is what:
                return record[2]
        return -1

    def getSpanFlags(self, what):  # noqa: N802
        for record in self._spans:
            if record[0] is what:
                return record[3]
        return 0

    def nextSpanTransition(self, start, limit, cls=None):  # noqa: N802
        """The next span start strictly after ``start``, else ``limit``."""
        best = int(limit)
        for record in self._spans:
            if cls is not None and not isinstance(record[0], cls):
                continue
            candidate = min(record[1], record[2])
            if start < candidate < best:
                best = candidate
        return best

    def __str__(self):
        return self._text

    def __repr__(self):
        return "%s(%r)" % (type(self).__name__, self._text)


class Spannable(Spanned):
    """``android.text.Spannable`` - a spanned text whose spans can be edited."""

    def setSpan(self, what, start=0, end=None, flags=0):  # noqa: N802
        """Attach ``what`` over ``[start, end)``.

        Re-setting the *same* span object replaces its range and flags, exactly
        as Android does, so repeated styling calls do not stack duplicates.
        """
        text_length = len(self._text)
        start = 0 if start is None else int(start)
        end = text_length if end is None else int(end)
        if start > end:
            start, end = end, start
        for index, record in enumerate(self._spans):
            if record[0] is what:
                self._spans[index] = (what, start, end, int(flags))
                return self
        self._spans.append((what, start, end, int(flags)))
        return self

    def removeSpan(self, what):  # noqa: N802
        self._spans = [record for record in self._spans if record[0] is not what]
        return self

    def append(self, text):
        added = len(self._text)
        self._text += str(text)
        self._spans = [
            (what, start + added, end + added, flags)
            for (what, start, end, flags) in self._spans
        ]
        return self

    def replace(self, start, end, text):  # noqa: ARG002
        self._text = str(text)
        self._spans = []
        return self

    def clearSpans(self):  # noqa: N802
        self._spans = []
        return self


class SpannableString(Spannable):
    """``android.text.SpannableString`` - text you can style but not rewrite."""


class SpannableStringBuilder(Spannable):
    """``android.text.SpannableStringBuilder`` - growable spanned text.

    Appends come from :class:`Spannable`, which shifts existing spans by the
    appended length exactly like Android's builder.
    """

    def toString(self):  # noqa: N802
        return self._text


class Editable(Spannable):
    """``android.text.Editable`` - mutable text; edits happen in place."""

    def replace(self, start, end, text):  # noqa: ARG002
        self._text = str(text)
        return self

    def clearText(self):  # noqa: N802
        self._text = ""
        self._spans = []
        return self


class Html(_Unsupported):
    """``android.text.Html``."""

    _hint = "HTML rendering is not available to plugins in xuogram"


class InputFilter(_Unsupported):
    """``android.text.InputFilter`` - input validation inside an EditText."""

    _hint = "plugin text inputs are not hosted by the desktop client"


class _UnsupportedText(_Unsupported):
    _hint = "this android.text class needs the Android text framework"


def __getattr__(name):
    """Unknown ``android.text`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedText,),
        {"__doc__": "Android stand-in: android.text.%s is not available in xuogram." % name},
    )
