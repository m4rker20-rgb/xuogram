"""Desktop compatibility shim for ``org.telegram.ui.Components``.

Layout maths is the useful part: :class:`LayoutHelper` really does compute
sizes and produces a layout-parameter record, so plugin code that sizes views
runs and can be inspected afterwards.  The view classes themselves are records
or unsupported stubs - the desktop client owns its own window tree.

This is a package (not a module) so that ``org.telegram.ui.Components.voip``
can exist alongside it, exactly as in the Android SDK.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported
from org.telegram.ui.ActionBar import Theme

__all__ = [
    "LayoutHelper",
    "LayoutParamsRecord",
    "BackupImageView",
    "UItem",
    "RLottieDrawable",
    "WebView",
    "ProgressView",
    "TextStyleSpan",
    "LineProgressView",
    "AvatarDrawable",
    "Theme",
    "UnsupportedOperation",
]


class LayoutParamsRecord:
    """A stand-in for ``android.view.ViewGroup.LayoutParams``.

    Carries the width/height/margins/gravity a plugin computed and exposes
    them as attributes, plus ``toString()`` so plugin logging still reads well.
    """

    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    def __init__(self, width=WRAP_CONTENT, height=WRAP_CONTENT, margins=(0, 0, 0, 0), weight=0.0):
        self.width = int(width)
        self.height = int(height)
        self.left, self.top, self.right, self.bottom = (int(value) for value in margins)
        self.weight = float(weight)

    # -- Android LayoutParams field names ----------------------------------
    @property
    def margins(self):
        return (self.left, self.top, self.right, self.bottom)

    def setMargins(self, left, top, right, bottom):  # noqa: N802
        self.left, self.top, self.right, self.bottom = (
            int(left),
            int(top),
            int(right),
            int(bottom),
        )
        return self

    def __repr__(self):
        return "LayoutParamsRecord(%dx%d, margins=%r, weight=%r)" % (
            self.width,
            self.height,
            self.margins,
            self.weight,
        )


class LayoutHelper:
    """``org.telegram.ui.Components.LayoutHelper`` - real size maths.

    ``dp``/``dpx``/``ramp`` match Android's density conversion, and the
    ``create*`` factory methods return a :class:`LayoutParamsRecord` carrying
    the requested geometry.
    """

    @staticmethod
    def dp(value=1, scale=None):  # noqa: A002
        """Density-independent pixels -> pixels (integer, like Android)."""
        from org.telegram.messenger import AndroidUtilities

        return int(round(float(value) * (scale if scale is not None else AndroidUtilities.density)))

    @staticmethod
    def dpx(value, scale=None):
        """Density-independent pixels -> pixels (float)."""
        from org.telegram.messenger import AndroidUtilities

        return float(value) * (scale if scale is not None else AndroidUtilities.density)

    @staticmethod
    def ramp(value=1):
        """Density multiplier, used for scaling animations."""
        from org.telegram.messenger import AndroidUtilities

        return AndroidUtilities.density

    @staticmethod
    def rr(value=1, scale=None):
        """Round ``value * ramp(scale)``, the Android ``(int)`` cast."""
        return int(round(float(value) * (scale if scale is not None else LayoutHelper.ramp())))

    @staticmethod
    def createFrame(width, height, gravity=0, **kwargs):
        """A frame layout-parameters record."""
        record = LayoutParamsRecord(width, height, margins=kwargs.pop("margins", (0, 0, 0, 0)))
        record.gravity = gravity
        record.kind = "frame"
        return record

    @staticmethod
    def createLinear(width, height, weight=0.0, margins=(0, 0, 0, 0), **kwargs):  # noqa: ARG001
        """A linear layout layout-parameters record."""
        record = LayoutParamsRecord(width, height, margins=margins, weight=weight)
        record.kind = "linear"
        return record

    @staticmethod
    def createRelative(width, height, **kwargs):  # noqa: ARG001
        """A relative layout layout-parameters record."""
        record = LayoutParamsRecord(width, height)
        record.kind = "relative"
        return record

    @staticmethod
    def createFrameLayoutParams(width, height, gravity=0):  # noqa: N802
        return LayoutHelper.createFrame(width, height, gravity)

    @staticmethod
    def createLinearLayoutParams(width, height, weight=0.0):  # noqa: N802
        return LayoutHelper.createLinear(width, height, weight)

    @staticmethod
    def checkTouchMove(parent, x, y, radius):  # noqa: ARG001
        """Touch slop check - there is no touch input for plugins."""
        return False

    @staticmethod
    def getViewParent(view):  # noqa: ARG001
        """Plugins have no view hierarchy in the desktop client."""
        return None

    @staticmethod
    def isAnimatedLayoutChange():  # noqa: N802
        return False


class UItem:
    """``org.telegram.ui.Components.UItem`` - universal-item factory.

    Each ``as*`` factory returns a real record describing the row a plugin asked
    for (kind plus the arguments).  ``UniversalRecyclerView`` never renders in
    xuogram, so the record exists so that list-building code - which plugins
    write a lot of - keeps a consistent data flow instead of failing halfway
    through with a missing attribute.
    """

    def __init__(self, kind="custom", view=None, *args):
        self.kind = kind
        self.view = view
        self.args = list(args)

    @staticmethod
    def asCustom(view):  # noqa: N802
        """A plain user-supplied view."""
        return UItem("custom", view)

    @staticmethod
    def asShadow(view=None):  # noqa: N802
        """A separator/shadow row."""
        return UItem("shadow", view)

    @staticmethod
    def asSpace(height=0):  # noqa: N802
        """Empty spacing row of ``height`` pixels (``0`` when unspecified)."""
        return UItem("space", None, height)

    @staticmethod
    def asSeparator():  # noqa: N802
        return UItem("separator", None)

    @staticmethod
    def asCheck(text, checked=False, onClick=None):  # noqa: N802, ARG004
        """A checkable row: label plus the checked state.

        ``onClick`` is accepted and recorded so the shape of the call matches
        Android, but it is never invoked - nothing is drawn and nothing is
        touched, so there is no event to deliver.
        """
        return UItem("check", None, text, bool(checked), onClick)

    @staticmethod
    def asButton(text, callback=None):  # noqa: N802, ARG004
        """A button row: label plus the callback that would run on a tap."""
        return UItem("button", None, text, callback)

    @staticmethod
    def asText(text, bold=False):  # noqa: N802
        """A static text row."""
        return UItem("text", None, text, bool(bold))

    @staticmethod
    def asSlideLayout(items=None, callback=None):  # noqa: N802, ARG004
        """A horizontal slide container holding ``items``."""
        return UItem("slide", None, list(items or ()), callback)

    @staticmethod
    def asLayout(view):  # noqa: N802
        """A container row holding other rows."""
        return UItem("layout", view)

    @staticmethod
    def asPlugin(plugin_icon=None, plugin_delegate=None, plugin=None, args=None):  # noqa: N802
        """A plugin row.

        exteraGram renders this through ``PluginCell.Factory``; the plugin icon,
        delegate and extras are recorded here so a caller can still tell which
        plugin a row referred to after the fact.  ``args`` keeps the optional
        trailing arguments some call sites pass.
        """
        return UItem(
            "plugin",
            None,
            plugin_icon,
            plugin_delegate,
            plugin,
            args,
        )

    def __repr__(self):
        return "UItem(%r, %r, %r)" % (self.kind, self.view, self.args)


class TextStyleSpan:
    """``org.telegram.ui.Components.TextStyleSpan`` - a styled-text range record.

    Records the style arguments (``start``/``length``/style flags) and exposes
    them, since there is no text layout engine to apply them to.
    """

    T_TYPE = 0
    T_SIZE = 1
    T_COLOR = 2
    T_STYLE = 3
    T_URL = 4

    def __init__(self, type_=0, args=None, start=0, length=0):  # noqa: A002
        self.type = type_
        self.args = args
        self.start = int(start)
        self.length = int(length)

    def __repr__(self):
        return "TextStyleSpan(type=%r, args=%r, start=%r, length=%r)" % (
            self.type,
            self.args,
            self.start,
            self.length,
        )


class _ImageReceiver:
    """``ImageReceiver`` - the decode settings a plugin tunes on a view.

    Real as a settings record: ``setCrossfadeWithOldImage(True)`` is stored and
    readable.  Nothing is decoded, because there is no image pipeline on desktop.
    """

    def __init__(self, view_tag=None):
        self._tag = view_tag
        self._crossfade = False

    def setCrossfadeWithOldImage(self, crossfade):  # noqa: N802
        self._crossfade = bool(crossfade)
        return self

    def setIgnoreConstraints(self, ignore):  # noqa: N802
        self._ignore_constraints = bool(ignore)
        return self

    def setStaticDrawable(self, drawable):  # noqa: N802
        self._static_drawable = drawable
        return self

    def setGradientGloss(self, gloss, position):  # noqa: N802
        self._gradient_gloss = (gloss, position)
        return self

    def __repr__(self):
        return "ImageReceiver(tag=%r, crossfade=%r)" % (self._tag, self._crossfade)


class BackupImageView:
    """``org.telegram.ui.Components.BackupImageView`` - an image container record.

    Setters store what was set so plugin code can inspect the result; no image
    is decoded because the desktop client renders its own avatars.
    """

    def __init__(self, context=None):
        self._context = context
        self._image_location = None
        self._placeholder = None
        self._filter = None
        self._avatar_size = 0
        self._round_radius = 0
        self._image_receiver = None
        self._options = None

    def setImageLocation(self, location, options=None, **kwargs):  # noqa: N802, ARG002
        """Record the requested image location."""
        self._image_location = location
        self._options = options
        return self

    def setImage(self, location, options=None, placeholder=None,  # noqa: N802
                 avatar_size=0, document=None):
        """Android's five-argument ``setImage``.

        Everything is recorded; no image is fetched or decoded, because the
        desktop client renders its own avatars from the same Telegram source.
        """
        self._image_location = location
        self._options = options
        self._placeholder = placeholder
        self._avatar_size = int(avatar_size)
        self._document = document
        return self

    def setRoundRadius(self, radius):  # noqa: N802
        self._round_radius = int(radius)
        return self

    def getRoundRadius(self):  # noqa: N802
        return self._round_radius

    def getImageReceiver(self):  # noqa: N802
        """The receiver a plugin crossfades through; created on first use."""
        if self._image_receiver is None:
            self._image_receiver = _ImageReceiver()
        return self._image_receiver

    def setImageDrawable(self, drawable):  # noqa: N802
        self._placeholder = drawable
        return self

    def setPlaceholderImageDrawable(self, drawable):  # noqa: N802
        self._placeholder = drawable
        return self

    def setFilter(self, filter):  # noqa: N802
        self._filter = filter
        return self

    def setAvatarSize(self, size):  # noqa: N802
        self._avatar_size = int(size)
        return self

    def getAvatarSize(self):  # noqa: N802
        return self._avatar_size

    def getImageLocation(self):  # noqa: N802
        return self._image_location

    def setOnClickListener(self, listener):  # noqa: N802
        self._on_click = listener
        return self

    def __repr__(self):
        return "BackupImageView(location=%r, avatarSize=%d)" % (
            self._image_location,
            self._avatar_size,
        )


class AvatarDrawable:
    """``org.telegram.ui.Components.AvatarDrawable`` - a colour-avatar record."""

    def __init__(self, context=None):
        self._context = context
        self._colors: list = []
        self._text = ""

    def setColors(self, colors):  # noqa: N802
        self._colors = list(colors or ())
        return self

    def setText(self, text):  # noqa: N802
        self._text = "" if text is None else str(text)
        return self

    def getText(self):  # noqa: N802
        return self._text

    def getColors(self):  # noqa: N802
        return list(self._colors)

    def getDrawable(self):  # noqa: N802
        """The desktop client draws avatars itself - returns ``None``."""
        return None

    def __repr__(self):
        return "AvatarDrawable(%r, %d colors)" % (self._text, len(self._colors))


class ProgressView:
    """``org.telegram.ui.Components.ProgressView`` - an indeterminate-spinner record."""

    def __init__(self, context=None):
        self._context = context
        self._progress = 0
        self._indeterminate = True
        self._color = None
        self._show_percents = True

    def setProgress(self, progress):  # noqa: N802
        self._progress = progress
        return self

    def getProgress(self):  # noqa: N802
        return self._progress

    def setIndeterminate(self, value=True):  # noqa: N802
        self._indeterminate = bool(value)
        return self

    def setColor(self, color):  # noqa: N802
        self._color = color
        return self

    def setShowPercent(self, show):  # noqa: N802
        self._show_percents = bool(show)
        return self

    def __repr__(self):
        return "ProgressView(progress=%r, indeterminate=%r)" % (
            self._progress,
            self._indeterminate,
        )


class LineProgressView:
    """``org.telegram.ui.Components.LineProgressView`` - a determinate bar record."""

    def __init__(self, context=None):
        self._context = context
        self._progress = 0.0
        self._progress_segments = 1
        self._color = None
        self._back_color = None

    def setProgress(self, progress):  # noqa: N802
        self._progress = float(progress)
        return self

    def setProgressSegments(self, count):  # noqa: N802
        self._progress_segments = int(count)
        return self

    def setProgressColor(self, color):  # noqa: N802
        self._color = color
        return self

    def setBackColor(self, color):  # noqa: N802
        self._back_color = color
        return self

    def getProgress(self):  # noqa: N802
        return self._progress

    def __repr__(self):
        return "LineProgressView(progress=%r)" % (self._progress,)


class WebView:
    """``org.telegram.ui.Components.WebView`` - the desktop client owns web views."""

    _hint = "the desktop client renders its own web content"

    def __init__(self, context=None):
        self._context = context
        self._url = None

    def loadUrl(self, url, *args, **kwargs):  # noqa: ARG002, N802
        """Record the requested URL instead of loading it."""
        self._url = url
        return self

    def getUrl(self):  # noqa: N802
        return self._url

    def setWebViewClient(self, client):  # noqa: N802
        self._client = client
        return self

    def setWebChromeClient(self, client):  # noqa: N802
        self._chrome_client = client
        return self

    def postVisualStateCallback(self, request_id, callback):  # noqa: N802
        if callable(callback):
            callback(request_id, None)
        return self

    def __repr__(self):
        return "WebView(url=%r)" % (self._url,)


class RLottieDrawable:
    """``org.telegram.ui.Components.RLottieDrawable`` - animation control record.

    Playback state is tracked so plugin logic that starts and stops animations
    still behaves correctly; no animation is rendered.
    """

    def __init__(self, context=None):
        self._context = context
        self._animation = None
        self._playing = False
        self._repeat_count = 0
        self._speed = 1.0
        self._listeners: list = []

    def setAnimation(self, animation):  # noqa: N802
        self._animation = animation
        return self

    def setAutoPlay(self, autoplay):  # noqa: N802
        self._auto_play = bool(autoplay)
        if autoplay:
            self.start()
        return self

    def start(self):
        self._playing = True
        for listener in list(self._listeners):
            try:
                listener.onStart(None)
            except Exception:  # pragma: no cover - listener is plugin code
                pass
        return self

    def stop(self):
        self._playing = False
        for listener in list(self._listeners):
            try:
                listener.onStop(None)
            except Exception:  # pragma: no cover - listener is plugin code
                pass
        return self

    def pause(self):
        return self.stop()

    def isRunning(self):  # noqa: N802
        return self._playing

    def setRepeatCount(self, count):  # noqa: N802
        self._repeat_count = int(count)
        return self

    def setSpeed(self, speed):  # noqa: N802
        self._speed = float(speed)
        return self

    def addUpdateListener(self, listener):  # noqa: N802
        self._listeners.append(listener)
        return self

    def setProgress(self, progress):  # noqa: N802
        self._progress = float(progress)
        return self

    def __repr__(self):
        return "RLottieDrawable(animation=%r, playing=%r)" % (self._animation, self._playing)


class RecyclerView:
    """``org.telegram.ui.Components.RecyclerView`` - a list-data record.

    Adapter and list operations are recorded against an in-memory row list, so
    plugin list logic (filtering, sorting, empty states) runs; no cells are
    ever drawn.
    """

    HORIZONTAL = 0
    VERTICAL = 1

    def __init__(self, context=None):
        self._context = context
        self._adapter = None
        self._rows: list = []
        self._layout = RecyclerView.VERTICAL
        self._empty_view = None

    def setAdapter(self, adapter):  # noqa: N802
        self._adapter = adapter
        return self

    def getAdapter(self):  # noqa: N802
        return self._adapter

    def setLayoutManager(self, layout_manager):  # noqa: N802
        self._layout_manager = layout_manager
        return self

    def getLayoutManager(self):  # noqa: N802
        return getattr(self, "_layout_manager", None)

    def setEmptyView(self, view):  # noqa: N802
        self._empty_view = view
        return self

    def getItemCount(self):  # noqa: N802
        return len(self._rows)

    def getItemAt(self, index):  # noqa: N802
        try:
            return self._rows[index]
        except IndexError:
            return None

    def addView(self, view):  # noqa: N802
        """Record a child view; the desktop client has no view tree."""
        self._rows.append(view)
        return view

    def removeView(self, view):  # noqa: N802
        if view in self._rows:
            self._rows.remove(view)

    def removeAllViews(self):  # noqa: N802
        self._rows.clear()

    def scrollToPosition(self, position):  # noqa: N802
        """Record the requested scroll position; nothing scrolls."""
        self._scroll_position = position
        return self

    def __len__(self):
        return len(self._rows)

    def __repr__(self):
        return "%s(rows=%d, layout=%d)" % (type(self).__name__, len(self._rows), self._layout)


class RecyclerListView(RecyclerView):
    """``org.telegram.ui.Components.RecyclerListView`` - Telegram's list view."""

    def __setList(self, rows):
        """Seed the row list a plugin wants to work with."""
        self._rows = list(rows or ())

    def setList(self, rows):
        return self.__setList(rows)


class ListView(RecyclerView):
    """``org.telegram.ui.Components.ListView`` - plain list-view record."""


class HorizontalListView(RecyclerView):
    """``org.telegram.ui.Components.HorizontalListView`` - horizontal list record."""

    def __init__(self, context=None):
        super().__init__(context)
        self._layout = RecyclerView.HORIZONTAL


class ViewPager:
    """``org.telegram.ui.Components.ViewPager`` - a page container record."""

    def __init__(self, context=None):
        self._context = context
        self._pages: list = []
        self._current = 0

    def addView(self, view):  # noqa: N802
        self._pages.append(view)
        return view

    def getCount(self):  # noqa: N802
        return len(self._pages)

    def getCurrentItem(self):  # noqa: N802
        return self._current

    def setCurrentItem(self, position, smooth_scroll=False):  # noqa: ARG002, N802
        """Record the requested page; nothing scrolls on the desktop."""
        self._current = int(position)
        return self

    def setAdapter(self, adapter):  # noqa: N802
        self._adapter = adapter
        return self

    def __len__(self):
        return len(self._pages)

    def __repr__(self):
        return "ViewPager(pages=%d, current=%d)" % (len(self._pages), self._current)


class TextView:
    """``org.telegram.ui.Components.TextView`` - a text-widget record.

    ``TextView`` here is TGN's own subclass of ``android.widget.TextView``.  All
    setters store their value; ``getText`` and friends return it again, which is
    what plugin formatting code needs.
    """

    def __init__(self, context=None):
        self._context = context
        self._text = ""
        self._size = 16
        self._color = None
        self._bold = False
        self._ellipsize = None
        self._gravity = None
        self._typeface = None

    def setText(self, text):  # noqa: N802
        self._text = "" if text is None else str(text)
        return self

    def getText(self):  # noqa: N802
        return self._text

    def setTextSize(self, size):  # noqa: N802
        self._size = float(size)
        return self

    def getTextSize(self):  # noqa: N802
        return self._size

    def setTextColor(self, color):  # noqa: N802
        self._color = color
        return self

    def getTextColor(self):  # noqa: N802
        return self._color if self._color is not None else Theme.getColor("key_textColor")

    def setTypeface(self, typeface):  # noqa: N802
        self._typeface = typeface
        return self

    def setBold(self, bold=True):  # noqa: N802
        self._bold = bool(bold)
        return self

    def setEllipsize(self, ellipsize):  # noqa: N802
        self._ellipsize = ellipsize
        return self

    def setSingleLine(self, single_line=True):  # noqa: N802
        self._single_line = bool(single_line)
        return self

    def setMaxLines(self, lines):  # noqa: N802
        self._max_lines = int(lines)
        return self

    def setGravity(self, gravity):  # noqa: N802
        self._gravity = gravity
        return self

    def setBackgroundDrawable(self, drawable):  # noqa: N802
        self._background = drawable
        return self

    def setOnClickListener(self, listener):  # noqa: N802
        self._on_click = listener
        return self

    def setVisibility(self, visibility):  # noqa: N802
        self._visibility = visibility
        return self

    def __str__(self):
        return "%s(%r)" % (type(self).__name__, self._text)

    __repr__ = __str__


class EditText(TextView):
    """``org.telegram.ui.Components.EditText`` - a text-input record."""

    def setHint(self, hint):  # noqa: N802
        self._hint = hint
        return self

    def getHint(self):  # noqa: N802
        return getattr(self, "_hint", None)

    def setInputType(self, input_type):  # noqa: N802
        self._input_type = input_type
        return self


class RLayoutImageView(BackupImageView):
    """``org.telegram.ui.Components.RLayoutImageView`` - image view with a radius."""

    def __init__(self, context=None):
        super().__init__(context)
        self._corner_radius = 0

    def setRoundRadius(self, radius):  # noqa: N802
        self._corner_radius = float(radius)
        return self

    def setCircle(self, circle=True):  # noqa: N802
        self._circle = bool(circle)
        return self

    def getCornerRadius(self):  # noqa: N802
        return self._corner_radius


class _UnsupportedComponents(_Unsupported):
    _hint = "this org.telegram.ui.Components class needs the Telegram Android UI"


def __getattr__(name):
    """Unknown ``Components`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedComponents,),
        {
            "__doc__": "Android stand-in: org.telegram.ui.Components.%s "
            "is not available in xuogram." % name
        },
    )