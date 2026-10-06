"""Desktop compatibility shim for ``android.text.style``.

Android text spans describe *rich text the client renders*.  xuogram has no
such renderer, but a span is only a small record - a colour, a size, a
typeface, a URL - so every span here is a real object with real getters.  Plugin
code that builds a styled message runs unchanged; only the drawing is missing.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "CharacterStyle",
    "MetricAffectingSpan",
    "ParagraphStyle",
    "StyleSpan",
    "TypefaceSpan",
    "ForegroundColorSpan",
    "BackgroundColorSpan",
    "RelativeSizeSpan",
    "AbsoluteSizeSpan",
    "SubscriptSpan",
    "SuperscriptSpan",
    "StrikethroughSpan",
    "UnderlineSpan",
    "URLSpan",
    "ClickableSpan",
    "ImageSpan",
    "ReplacementSpan",
    "LeadingMarginSpan",
    "QuoteSpan",
    "LineHeightSpan",
    "TabStopSpan",
    "ScaleXSpan",
    "LineBackgroundSpan",
    "LocaleSpan",
    "UnsupportedOperation",
]


class _Span:
    """Shared behaviour: every span answers ``getSpanStart``/``getSpanEnd``."""

    def __init__(self, start=0, end=-1, *args, **kwargs):  # noqa: ARG002
        self._start = int(start)
        self._end = int(end)

    def getSpanStart(self):  # noqa: N802
        return self._start

    def getSpanEnd(self):  # noqa: N802
        return self._end

    def updateMeasureState(self, *args, **kwargs):  # noqa: N802, ARG002
        """No-op: there is no text measurement pass for plugin spans."""

    def updateDrawState(self, *args, **kwargs):  # noqa: N802, ARG002
        """No-op: there is no canvas for plugin spans."""

    def __repr__(self):
        return "%s(start=%d, end=%d)" % (type(self).__name__, self._start, self._end)


class CharacterStyle:
    """``android.text.style.CharacterStyle`` - marker base for character spans."""

    def __repr__(self):
        return "%s()" % (type(self).__name__,)


class MetricAffectingSpan(CharacterStyle):
    """``android.text.style.MetricAffectingSpan`` - changes glyph metrics."""

    def updateMeasureState(self, text_paint=None):  # noqa: N802, ARG002
        """No-op: xuogram does not run Android's text measurement."""


class ParagraphStyle:
    """``android.text.style.ParagraphStyle`` - marker base for paragraph spans."""

    def __repr__(self):
        return "%s()" % (type(self).__name__,)


class StyleSpan(_Span, MetricAffectingSpan):
    """``android.text.style.StyleSpan`` - a named text style such as ``Typeface.BOLD``."""

    NORMAL = 0
    BOLD = 1
    ITALIC = 2
    BOLD_ITALIC = 3

    def __init__(self, style=0, start=0, end=-1):
        super().__init__(start, end)
        self._style = style

    def getStyle(self):  # noqa: N802
        return self._style


class TypefaceSpan(_Span, MetricAffectingSpan):
    """``android.text.style.TypefaceSpan`` - a typeface over a range."""

    NORMAL = 0
    BOLD = 1
    ITALIC = 2
    BOLD_ITALIC = 3
    SERIF = 4
    SANS_SERIF = 5
    MONOSPACE = 6

    def __init__(self, family=None, style=0, start=0, end=-1):
        super().__init__(start, end)
        self._family = family
        self._style = style

    def getFamily(self):  # noqa: N802
        return self._family

    def getStyle(self):  # noqa: N802
        return self._style


class ForegroundColorSpan(_Span):
    """``android.text.style.ForegroundColorSpan`` - text colour."""

    def __init__(self, color=None, start=0, end=-1):
        super().__init__(start, end)
        self._color = color

    def getForegroundColor(self):  # noqa: N802
        return self._color


class BackgroundColorSpan(_Span):
    """``android.text.style.BackgroundColorSpan`` - highlight behind the text."""

    def __init__(self, color=None, start=0, end=-1):
        super().__init__(start, end)
        self._color = color

    def getBackgroundColor(self):  # noqa: N802
        return self._color


class RelativeSizeSpan(_Span, MetricAffectingSpan):
    """``android.text.style.RelativeSizeSpan`` - size multiplier."""

    def __init__(self, size_change=1.0, start=0, end=-1):
        super().__init__(start, end)
        self._size_change = float(size_change)

    def getSizeChange(self):  # noqa: N802
        return self._size_change


class AbsoluteSizeSpan(_Span, MetricAffectingSpan):
    """``android.text.style.AbsoluteSizeSpan`` - size in pixels."""

    def __init__(self, size=0, start=0, end=-1):
        super().__init__(start, end)
        self._size = int(size)

    def getSize(self):  # noqa: N802
        return self._size


class SubscriptSpan(_Span, MetricAffectingSpan):
    """``android.text.style.SubscriptSpan``."""


class SuperscriptSpan(_Span, MetricAffectingSpan):
    """``android.text.style.SuperscriptSpan``."""


class StrikethroughSpan(_Span):
    """``android.text.style.StrikethroughSpan``."""


class UnderlineSpan(_Span):
    """``android.text.style.UnderlineSpan``."""


class ScaleXSpan(_Span, MetricAffectingSpan):
    """``android.text.style.ScaleXSpan`` - horizontal scale."""

    def __init__(self, factor=1.0, start=0, end=-1):
        super().__init__(start, end)
        self._factor = float(factor)

    def getScaleX(self):  # noqa: N802
        return self._factor


class LocaleSpan(_Span, MetricAffectingSpan):
    """``android.text.style.LocaleSpan`` - locale-sensitive glyphs."""

    def __init__(self, locale=None, start=0, end=-1):
        super().__init__(start, end)
        self._locale = locale

    def getLocale(self):  # noqa: N802
        return self._locale


class LineBackgroundSpan(_Span):
    """``android.text.style.LineBackgroundSpan`` - per-line background."""

    def getLeadingMargin(self):  # noqa: N802
        return 0


class ClickableSpan(CharacterStyle):
    """``android.text.style.ClickableSpan`` - a clickable range of text.

    The plugin keeps its ``onClick`` callable so the callback path stays
    testable; only the client is missing to trigger it.
    """

    def __init__(self, start=0, end=-1, on_click=None):
        self._start = int(start)
        self._end = int(end)
        self.onClick = on_click  # noqa: N815 - the Android field name

    def onClick(self, widget=None):  # noqa: N802, F811
        """Run the plugin's click handler, if it supplied one."""
        if callable(getattr(self, "onClick", None)):
            return self.onClick(widget)

    def getSpanStart(self):  # noqa: N802
        return self._start

    def getSpanEnd(self):  # noqa: N802
        return self._end

    def __repr__(self):
        return "ClickableSpan(start=%d, end=%d)" % (self._start, self._end)


class URLSpan(ClickableSpan):
    """``android.text.style.URLSpan`` - a clickable link."""

    def __init__(self, url=None, start=0, end=-1):
        super().__init__(start, end)
        self._url = url

    def getURL(self):  # noqa: N802
        return self._url

    def __repr__(self):
        return "URLSpan(url=%r)" % (self._url,)


class ImageSpan(_Unsupported):
    """``android.text.style.ImageSpan`` - an inline image in text.

    Constructing one is harmless (it is just a size and a source), but nothing
    can draw it: there is no canvas inside the desktop client.
    """

    _hint = "an inline image span cannot be drawn inside the desktop client"

    def __init__(self, *args, **kwargs):
        self._source = args[0] if args else kwargs.get("source")
        self._width = kwargs.get("width", 0)
        self._height = kwargs.get("height", 0)

    def getDrawable(self):  # noqa: N802
        return None

    def getSource(self):  # noqa: N802
        return self._source

    def __repr__(self):
        return "ImageSpan(source=%r)" % (self._source,)


class ReplacementSpan(CharacterStyle):
    """``android.text.style.ReplacementSpan`` - replaces glyphs with a view."""

    _hint = "a replacement span needs a view tree the desktop client does not expose"

    def __init__(self, *args, **kwargs):
        raise UnsupportedOperation("ReplacementSpan is Android-only in xuogram")


class LeadingMarginSpan(ParagraphStyle):
    """``android.text.style.LeadingMarginSpan`` - first-line indentation."""

    def __init__(self, first=0, rest=0, start=0, end=-1):
        self._first = first
        self._rest = rest
        self._start = start
        self._end = end

    def getLeadingMarginFirst(self):  # noqa: N802
        return self._first

    def getLeadingMarginRest(self):  # noqa: N802
        return self._rest

    def __repr__(self):
        return "LeadingMarginSpan(first=%s, rest=%s)" % (self._first, self._rest)


class QuoteSpan(ParagraphStyle):
    """``android.text.style.QuoteSpan`` - the block-quote bar."""

    def __init__(self, color=None, start=0, end=-1):
        self._color = color
        self._start = start
        self._end = end

    def getColor(self):  # noqa: N802
        return self._color

    def __repr__(self):
        return "QuoteSpan(color=%r)" % (self._color,)


class LineHeightSpan(_Span):
    """``android.text.style.LineHeightSpan`` - per-line height override."""

    def __init__(self, height=-1, start=0, end=-1):
        super().__init__(start, end)
        self._height = height

    def getHeight(self):  # noqa: N802
        return self._height

    def __repr__(self):
        return "LineHeightSpan(height=%s)" % (self._height,)


class TabStopSpan(ParagraphStyle):
    """``android.text.style.TabStopSpan`` - custom tab stops."""

    def __init__(self, stops=None, start=0, end=-1):
        self._stops = list(stops or ())
        self._start = start
        self._end = end

    def getTabStops(self):  # noqa: N802
        return self._stops

    def __repr__(self):
        return "TabStopSpan(stops=%r)" % (self._stops,)


class _UnsupportedStyle(_Unsupported):
    _hint = "this android.text.style class needs the Android text layout engine"


def __getattr__(name):
    """Unknown ``android.text.style`` classes resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedStyle,),
        {
            "__doc__": "Android stand-in: android.text.style.%s is not available in xuogram."
            % name
        },
    )
