"""Desktop compatibility shim for ``org.telegram.ui.ActionBar``.

:class:`Theme` is the piece plugins actually use: ``getColor``,
``getCurrentTheme``, ``isCurrentThemeDark``, the ``key_*`` constants and the
drawable factories all work against a small built-in palette, so plugin code
that picks a colour or builds a background runs unchanged.  ``applyTheme`` /
wallpaper calls need the desktop window and raise.

The view classes (``ActionBar``, ``BottomSheet``, ``AlertDialog``,
``SimpleTextView``) are configuration records: they store the arguments a plugin
passes and expose them again.  Nothing is rendered.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _JavaObject, _Unsupported

__all__ = [
    "Theme",
    "ActionBar",
    "ActionBarMenuItem",
    "ActionBarDrawable",
    "ActionBarMenu",
    "ActionBarPopupWindow",
    "ActionBarSheet",
    "ActionBarThemeCell",
    "BottomSheet",
    "AlertDialog",
    "SimpleTextView",
    "EditTextBoldCursor",
    "UnsupportedOperation",
]

#: ARGB colours for the theme keys plugins reference.  Values are the Telegram
#: light-theme equivalents so plugin code produces sane desktop colours.
_PALETTE = {
    "key_actionBarBackground": 0xFFFFFFFF,
    "key_actionBarText": 0xFF000000,
    "key_actionBarSubtitleText": 0xFF7F7F7F,
    "key_actionBarDefaultIcon": 0xFF000000,
    "key_actionBarDivider": 0x1F000000,
    "key_actionBarSearch": 0xFFFFFFFF,
    "key_windowBackgroundWhite": 0xFFFFFFFF,
    "key_windowBackgroundGray": 0xFFF2F2F2,
    "key_windowBackgroundGrayLight": 0xFFF7F7F7,
    "key_chat_inBackground": 0xFFFFFFFF,
    "key_chat_outBackground": 0xFFE3FFEC,
    "key_chat_messagePanelBackground": 0xFFF3F3F3,
    "key_chat_messagePanelText": 0xFF000000,
    "key_chat_selectedBackground": 0xFFCCE1FF,
    "key_chat_botButtonBackground": 0xFFEEFFDE,
    "key_textColor": 0xFF000000,
    "key_textColorLight": 0xFFAAAAAA,
    "key_textColorWhite": 0xFFFFFFFF,
    "key_grayText": 0xFF999999,
    "key_destructiveText": 0xFFE53935,
    "key_borderColor": 0xFFE5E5E5,
    "key_separatorColor": 0x1F000000,
    "key_background": 0xFFFFFFFF,
    "key_progressBar": 0xFF5278AC,
    "key_switchTrack": 0xFFB4B4B4,
    "key_switchTrackChecked": 0xFF4E9BD8,
    "key_checkbox": 0xFF707070,
    "key_checkboxCheck": 0xFF4E9BD8,
    "key_wallpaper": 0xFFE4E4E4,
    "key_tg_splash_background": 0xFF5288C1,
    # -- dialog surface and its four text roles -----------------------------
    # Android draws dialogs on a slightly grey sheet with four separate text
    # roles; plugins reference all four, so all four are present rather than
    # falling back to black.
    "key_dialogBackground": 0xFFFFFFFF,
    "key_dialogSearchBackground": 0xFFF2F2F2,
    "key_dialogTextBlack": 0xFF000000,
    "key_dialogTextGray": 0xFF6D6D6D,
    "key_dialogTextGray2": 0xFF8A8A8A,
    "key_dialogTextGray3": 0xFFAAAAAA,
    # -- selectors / sheets / white-window variants -------------------------
    "key_listSelector": 0x1F000000,
    "key_sheet_other": 0xFF6D6D6D,
    "key_sheet_button": 0xFF5288C1,
    "key_windowBackgroundWhiteBlackText": 0xFF000000,
    "key_windowBackgroundWhiteBlueHeader": 0xFF5288C1,
    "key_windowBackgroundWhiteBlueText": 0xFF3C7FE0,
    "key_windowBackgroundWhiteGrayText": 0xFF8A8A8A,
    "key_windowBackgroundWhiteGreenText": 0xFF4B8F2F,
    "key_windowBackgroundWhiteLinkSelection": 0x1F5288C1,
    "key_windowBackgroundForInputSection": 0xFFFFFFFF,
    # -- featured-sticker purchase rows ------------------------------------
    "key_featuredStickers_addButton": 0xFF5288C1,
    "key_featuredStickers_buttonText": 0xFFFFFFFF,
    "key_featuredStickers_sectionText": 0xFF6D6D6D,
    "key_featuredStickers_sectionTitle": 0xFF000000,
}


class Theme:
    """``org.telegram.ui.ActionBar.Theme`` - a working palette, no real theme.

    ``getColor(key)`` returns a real ARGB int from the built-in palette, so
    plugin colour arithmetic is meaningful.  Switching or loading themes needs
    the desktop window, so those methods raise with an explicit message.
    """

    _hint = "theme switching is owned by the desktop client's settings window"

    #: Every ``key_*`` constant, e.g. ``Theme.key_actionBarBackground``.
    _current_theme = "Light"
    _dark = False
    _colors = dict(_PALETTE)
    #: Wallpaper state, recorded rather than rendered.
    _wallpaper = None
    _cached_wallpapers: dict = {}
    _current_wallpaper = None

    def __init_subclass__(cls, **kwargs):  # pragma: no cover - API compatibility
        super().__init_subclass__(**kwargs)

    # -- palette ----------------------------------------------------------
    @staticmethod
    def getColor(key, resources_provider=None):  # noqa: N803
        """ARGB colour for a ``key_*`` name (or a raw int), never ``None``.

        Android has ``getColor(int)`` and ``getColor(int, ResourcesProvider)``
        as an overload pair; there is one palette here, so the provider is
        accepted and ignored rather than leaving a plugin with no answer.
        """
        if isinstance(key, int):
            return key & 0xFFFFFFFF
        return Theme._colors.get(str(key), 0xFF000000)

    #: Android uses the same signature; keep the alias for readability.
    getColorSafe = getColor

    @staticmethod
    def setColor(key, color):
        """Override one palette entry (used by plugins that re-colour icons)."""
        Theme._colors[str(key)] = int(color) & 0xFFFFFFFF

    @staticmethod
    def getCurrentTheme():
        """Name of the active theme as a string, e.g. ``"Light"``."""
        return Theme._current_theme

    @staticmethod
    def isCurrentThemeDark():
        """Whether the active theme is a dark one."""
        return Theme._dark

    @staticmethod
    def isThemeDark():
        return Theme._dark

    @staticmethod
    def getThemePath():
        return None

    # -- drawable factories (real records, nothing is painted) ---------------
    @staticmethod
    def createRoundRectDrawable(radius, color=None, color_or_provider=None):  # noqa: N802
        """A rounded-rectangle drawable configured from the palette.

        Real: the drawable records the radius and colour exactly as Android's
        would, so a plugin that reads them back (or hands the drawable to
        ``setBackground``) gets consistent values.  It is never painted - the
        desktop window draws its own chrome.

        Android's overloads are ``(float radius, int color)`` and
        ``(float radiusX, float radiusY, int color)``; the second colour-looking
        argument here is the 3-argument form's colour, so both spellings work.
        """
        from android.graphics.drawable import GradientDrawable

        if color_or_provider is not None:
            radius, color = color, color_or_provider
        drawable = GradientDrawable(GradientDrawable.ROUNDED_RECT)
        if color is not None:
            drawable.setColor(color)
        drawable.setCornerRadius(radius)
        return drawable

    @staticmethod
    def createSimpleSelectorRoundRectDrawable(  # noqa: N802
        radius, color=None, pressed_color=None
    ):
        """A pressed-state selector wrapping :meth:`createRoundRectDrawable`.

        The state list is recorded with Android's two states
        (``pressed``/``default``) so ``getStateCount()`` reports what Android
        would; no state is ever triggered, because no view is drawn.  The 3-arg
        form Android offers carries the pressed colour, so both are real.
        """
        from android.graphics.drawable import StateListDrawable

        selector = StateListDrawable()
        selector.addState(
            [-2], Theme.createRoundRectDrawable(radius, pressed_color or color)
        )
        selector.addState([], Theme.createRoundRectDrawable(radius, color))
        return selector

    @staticmethod
    def createSelectorDrawable(color):  # noqa: N802
        """A flat pressed/unpressed colour selector built from a palette key."""
        from android.graphics.drawable import ColorDrawable, StateListDrawable

        selector = StateListDrawable()
        selector.addState([-2], ColorDrawable(color))
        selector.addState([], ColorDrawable(color))
        return selector

    class AdaptiveRipple:
        """``Theme.AdaptiveRipple`` - Telegram's themed touch ripple.

        On Android this is a ``RippleDrawable`` that is tinted from the active
        theme so the ripple always reads against whatever background it is on.
        Here the ripple's *colours* are resolved for real, because that is the
        part plugin logic can act on; there is no ripple animation without a
        view tree, and pretending otherwise would be a lie.
        """

        def __init__(self, *drawables, radius=0, mask=None, content=None, delegate=None):
            self._drawables = list(drawables)
            self._radius = radius
            self._mask = mask
            self._content = content
            self._delegate = delegate
            self._color = None

        @staticmethod
        def filledRectByKey(key, corner_radius=None):  # noqa: N802
            """A flat ``ColorDrawable`` filled with the colour of ``key``.

            ``corner_radius`` is Android's optional second argument; a radius
            turns the result into a rounded-rect drawable carrying the same
            colour, which is what Android draws, though it is never painted.
            """
            from android.graphics.drawable import ColorDrawable

            if corner_radius is None:
                return ColorDrawable(Theme.getColor(key))
            return Theme.createRoundRectDrawable(corner_radius, Theme.getColor(key))

        def setColor(self, color):  # noqa: N802
            self._color = int(color) & 0xFFFFFFFF
            return None

        def getColor(self):  # noqa: N802
            return self._color

        def setRadius(self, radius):  # noqa: N802
            self._radius = radius
            return None

        def getRadius(self):  # noqa: N802
            return self._radius

        def getMask(self):  # noqa: N802
            return self._mask

        def getContent(self):  # noqa: N802
            return self._content

        def getDelegate(self):  # noqa: N802
            return self._delegate

        def getIntrinsicWidth(self):  # noqa: N802
            return -1

        def getIntrinsicHeight(self):  # noqa: N802
            return -1

        def __repr__(self):
            return "Theme.AdaptiveRipple(color=%r, radius=%r)" % (self._color, self._radius)

    #: Alias, because Telegram spells it both ways.
    AdaptiveRippleColor = AdaptiveRipple

    # -- theme switching (refused) -----------------------------------------
    @staticmethod
    def _refuse(what):
        raise UnsupportedOperation(
            "Theme.%s is Android-only in xuogram (%s)" % (what, Theme._hint)
        )

    @staticmethod
    def applyTheme(theme=None):  # noqa: ARG004, N802
        Theme._refuse("applyTheme")

    @staticmethod
    def applyThemeFile(file_name=None):  # noqa: ARG004, N802
        Theme._refuse("applyThemeFile")

    @staticmethod
    def saveCurrentTheme():  # noqa: N802
        Theme._refuse("saveCurrentTheme")

    @staticmethod
    def saveAutoNightThemeConfig(config=None):  # noqa: ARG001, N802
        Theme._refuse("saveAutoNightThemeConfig")

    @staticmethod
    def loadWallpaper(wallpaper=None):  # noqa: ARG001, N802
        Theme._refuse("loadWallpaper")

    @staticmethod
    def reloadWallpaper():  # noqa: N802
        Theme._refuse("reloadWallpaper")

    @staticmethod
    def setThemeWallpaper(wallpaper=None):  # noqa: ARG001, N802
        Theme._refuse("setThemeWallpaper")

    @staticmethod
    def getCachedWallpaper(wallpaper=None):  # noqa: ARG001, N802
        """No wallpaper cache on the desktop - always ``None``."""
        return None

    @staticmethod
    def getThemeWallpaper():
        return Theme._cached_wallpapers.get(Theme._current_wallpaper)

    @staticmethod
    def turnOffAutoNight():  # noqa: N802
        Theme._refuse("turnOffAutoNight")

    @staticmethod
    def getDefaultTheme():
        return Theme._current_theme


# Expose every palette entry as a ``Theme.key_*`` attribute.
for _name, _value in _PALETTE.items():
    setattr(Theme, _name, _value)
del _name, _value


class SimpleTextView:
    """``org.telegram.ui.ActionBar.SimpleTextView`` - a stored text record."""

    def __init__(self, context=None):
        self._context = context
        self._text = ""
        self._size = 16
        self._color = None
        self._bold = False
        self._gravity = None
        self._on_click = None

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

    def setGravity(self, gravity):  # noqa: N802
        self._gravity = gravity
        return self

    def setOnClickListener(self, listener):  # noqa: N802
        self._on_click = listener
        return self

    def setOnLongClickListener(self, listener):  # noqa: N802
        self._on_long_click = listener
        return self

    def setVisibility(self, visibility):  # noqa: N802
        self._visibility = visibility
        return self

    def __str__(self):
        return "SimpleTextView(%r)" % (self._text,)

    __repr__ = __str__


class ActionBarMenuItem(_JavaObject):
    """``org.telegram.ui.ActionBar.ActionBarMenuItem`` - a menu entry record."""

    def __init__(self, context=None, icon=None):
        self._context = context
        self._icon = icon
        self._text = ""
        self._listener = None
        self._sub_text = ""

    def setText(self, text):  # noqa: N802
        self._text = "" if text is None else str(text)
        return self

    def getText(self):  # noqa: N802
        return self._text

    def setSubText(self, text):  # noqa: N802
        self._sub_text = "" if text is None else str(text)
        return self

    def setIcon(self, icon):  # noqa: N802
        self._icon = icon
        return self

    def getIcon(self):  # noqa: N802
        return self._icon

    def setActionListener(self, listener):  # noqa: N802
        self._listener = listener
        return self

    def setSubMenu(self, sub_menu):  # noqa: N802
        self._sub_menu = sub_menu
        return self

    def getSubMenu(self):  # noqa: N802
        return getattr(self, "_sub_menu", None)

    def callOnClick(self):  # noqa: N802
        """Invoke the registered listener; ``False`` when there is none."""
        if callable(self._listener):
            self._listener(self)
            return True
        return False

    def __str__(self):
        return "ActionBarMenuItem(%r)" % (self._text,)

    __repr__ = __str__


class ActionBarPopupWindow:
    """``org.telegram.ui.ActionBar.ActionBarPopupWindow`` - popup record."""

    def __init__(self):
        self._items: list = []
        self._title = None

    def addItem(self, index, item):  # noqa: N802
        self._items.insert(index, item)
        return item

    def getItemCount(self):  # noqa: N802
        return len(self._items)

    def getItemAt(self, index):  # noqa: N802
        try:
            return self._items[index]
        except IndexError:
            return None

    def setTitle(self, title):  # noqa: N802
        self._title = title
        return self

    def setDimAlpha(self, alpha):  # noqa: N802
        self._dim_alpha = alpha
        return self

    def setAllowTranslationAbove(self, allow):  # noqa: N802
        self._allow_translation_above = allow
        return self

    def show(self):
        """No window can be shown from a plugin on the desktop."""
        raise UnsupportedOperation(
            "ActionBarPopupWindow.show is Android-only in xuogram; plugins cannot "
            "open Telegram UI popups in the desktop client"
        )

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __repr__(self):
        return "ActionBarPopupWindow(%d items)" % len(self._items)


#: TGN exposes the popup under both names in different versions.
ActionBarSheet = ActionBarPopupWindow


class ActionBar:
    """``org.telegram.ui.ActionBar.ActionBar`` - a title/action-bar record."""

    #: TGN nests Theme inside ActionBar in the Android sources.
    Theme = Theme

    def __init__(self, context=None):
        self._context = context
        self._title = None
        self._subtitle = None
        self._items: list = []
        self._back_button = None
        self._action_menu = None

    def setTitle(self, title):  # noqa: N802
        self._title = title
        return self

    def getTitle(self):  # noqa: N802
        return self._title

    def setSubtitle(self, subtitle):  # noqa: N802
        self._subtitle = subtitle
        return self

    def getSubtitle(self):  # noqa: N802
        return self._subtitle

    def createActionMenu(self):  # noqa: N802
        self._action_menu = ActionBarPopupWindow()
        return self._action_menu

    def getActionMenu(self):  # noqa: N802
        return self._action_menu

    def addActionMenuItem(self, item):  # noqa: N802
        self._items.append(item)
        return item

    def getActionMenuItemCount(self):  # noqa: N802
        return len(self._items)

    def setBackButton(self, image, listener):  # noqa: N802
        self._back_button = (image, listener)
        return self

    def setActionBarMenuItem(self, item):  # noqa: N802
        self._menu_item = item
        return self

    def __repr__(self):
        return "ActionBar(title=%r, items=%d)" % (self._title, len(self._items))


class BottomSheet:
    """``org.telegram.ui.ActionBar.BottomSheet`` - a bottom-sheet record."""

    def __init__(self, context=None, *args, **kwargs):  # noqa: ARG002
        self._context = context
        self._title = None
        self._items: list = []
        self._buttons: list = []
        self._opened = False

    def setTitle(self, title):  # noqa: N802
        self._title = title
        return self

    def getTitle(self):  # noqa: N802
        return self._title

    def createItem(self, context=None):  # noqa: N802
        item = BottomSheetSheetItem(context if context is not None else self._context)
        self._items.append(item)
        return item

    def addItem(self, row):  # noqa: N802
        self._items.append(row)
        return row

    def addButton(self, text, listener=None):  # noqa: N802
        button = (text, listener)
        self._buttons.append(button)
        return button

    def show(self):
        """No sheet can be presented by a plugin on the desktop."""
        raise UnsupportedOperation(
            "BottomSheet.show is Android-only in xuogram; plugins cannot open "
            "Telegram UI sheets in the desktop client"
        )

    def getItemCount(self):  # noqa: N802
        return len(self._items)

    def __repr__(self):
        return "BottomSheet(title=%r, items=%d)" % (self._title, len(self._items))


class BottomSheetSheetItem:
    """``BottomSheet.createItem`` returns one of these row records."""

    def __init__(self, context=None):
        self._context = context
        self._text = ""
        self._icon = None
        self._red = False
        self._listener = None

    def setText(self, text):  # noqa: N802
        self._text = "" if text is None else str(text)
        return self

    def getText(self):  # noqa: N802
        return self._text

    def setIcon(self, icon):  # noqa: N802
        self._icon = icon
        return self

    def setRed(self, red=True):  # noqa: N802
        self._red = bool(red)
        return self

    def setOnClickListener(self, listener):  # noqa: N802
        self._listener = listener
        return self

    def notifyClick(self):
        if callable(self._listener):
            self._listener()
            return True
        return False

    def __str__(self):
        return "BottomSheetSheetItem(%r)" % (self._text,)

    __repr__ = __str__


class AlertDialog:
    """``org.telegram.ui.ActionBar.AlertDialog`` - a dialog record with real builders.

    ``makeBuilder()`` returns a builder whose text/button setters work and
    whose ``create()``/``show()`` raise, because no window can be presented.
    """

    _hint = "plugins cannot open Telegram dialogs in the desktop client"

    def __init__(self, builder=None, context=None):
        self._builder = builder
        self._context = context

    class Builder:
        """``AlertDialog.Builder`` - records the dialog configuration."""

        def __init__(self, context=None):
            self._context = context
            self._title = None
            self._message = None
            self._positive = None
            self._negative = None
            self._neutral = None

        def setTitle(self, title):  # noqa: N802
            self._title = title
            return self

        def setMessage(self, message):  # noqa: N802
            self._message = message
            return self

        def setPositiveButton(self, text, listener=None):  # noqa: N802
            self._positive = (text, listener)
            return self

        def setNegativeButton(self, text, listener=None):  # noqa: N802
            self._negative = (text, listener)
            return self

        def setNeutralButton(self, text, listener=None):  # noqa: N802
            self._neutral = (text, listener)
            return self

        def setCancelable(self, cancelable):  # noqa: ARG002, N802
            return self

        def create(self):
            return AlertDialog(self, self._context)

        def show(self):
            raise UnsupportedOperation(
                "AlertDialog.show is Android-only in xuogram (%s)" % AlertDialog._hint
            )

        def __repr__(self):
            return "AlertDialog.Builder(title=%r)" % (self._title,)

    @classmethod
    def makeBuilder(cls, context=None):  # noqa: N802
        """Return a builder that records the dialog and refuses to show it."""
        return cls.Builder(context)

    @staticmethod
    def showSimpleAlertDialog(context, title, message, button_text=None):  # noqa: ARG004
        """Print a simple alert to stderr instead of showing a window."""
        import sys

        print("[alert] %s: %s" % (title, message), file=sys.stderr)
        return None

    def getTitle(self):  # noqa: N802
        return self._builder._title if self._builder else None

    def getMessage(self):  # noqa: N802
        return self._builder._message if self._builder else None

    def setOnDismissListener(self, listener):  # noqa: N802
        self._on_dismiss = listener
        return self

    def setOnShowListener(self, listener):  # noqa: N802
        self._on_show = listener
        return self

    def show(self):
        raise UnsupportedOperation(
            "AlertDialog.show is Android-only in xuogram (%s)" % AlertDialog._hint
        )

    def dismiss(self):
        self._on_dismiss = getattr(self, "_on_dismiss", None)
        if callable(self._on_dismiss):
            self._on_dismiss(self)

    def __repr__(self):
        return "AlertDialog(title=%r)" % (self.getTitle(),)


class ActionBarDrawable(_Unsupported):
    """``org.telegram.ui.ActionBar.ActionBarDrawable`` - a themed icon drawable.

    Plugins subclass it to paint a custom action-bar icon.  There is no
    desktop canvas, so the draw calls raise :class:`~java.UnsupportedOperation`
    while the pure-data helpers (``setColorFilter``, ``isRTL``) keep working.
    """

    _hint = "there is no desktop canvas for an ActionBarDrawable to draw on"

    def __init__(self, *args, **kwargs):  # noqa: ARG002
        self._color_filter = None
        self._alpha = 255

    def getColorFilter(self):  # noqa: N802
        return self._color_filter

    def setColorFilter(self, color_filter):  # noqa: N802
        self._color_filter = color_filter
        return self

    def setAlpha(self, alpha):  # noqa: N802
        self._alpha = int(alpha)
        return self

    def getAlpha(self):  # noqa: N802
        return self._alpha

    @staticmethod
    def isRTL():
        """The desktop client may run right-to-left; plugins cannot query it."""
        return False

    def draw(self, canvas):  # noqa: ARG002
        raise UnsupportedOperation(
            "ActionBarDrawable.draw is Android-only in xuogram (%s)" % self._hint
        )

    def getIntrinsicWidth(self):  # noqa: N802
        return 0

    def getIntrinsicHeight(self):  # noqa: N802
        return 0


class ActionBarMenu:
    """``org.telegram.ui.ActionBar.ActionBarMenu`` - a row of action-bar items."""

    def __init__(self, context=None):
        self._context = context
        self._items: list = []
        self._listener = None

    def addItem(self, item):  # noqa: N802
        """Add an :class:`ActionBarMenuItem` or a ``(icon, text)`` pair."""
        if not isinstance(item, ActionBarMenuItem):
            item = ActionBarMenuItem(self._context, item if isinstance(item, int) else None)
        self._items.append(item)
        return item

    def getItemCount(self):  # noqa: N802
        return len(self._items)

    def getItemAt(self, index):  # noqa: N802
        try:
            return self._items[index]
        except IndexError:
            return None

    def removeItemAt(self, index):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def setListener(self, listener):  # noqa: N802
        self._listener = listener
        return self

    def getListener(self):  # noqa: N802
        return self._listener

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __repr__(self):
        return "ActionBarMenu(%d items)" % len(self._items)


class EditTextBoldCursor(_Unsupported):
    """``org.telegram.ui.ActionBar.EditTextBoldCursor`` - Telegram's text input.

    Text input belongs to the desktop client's own window, so this raises with a
    message that says where to collect user input instead.
    """

    _hint = "plugins cannot show text inputs inside the desktop client's window"


class ActionBarThemeCell(_Unsupported):
    """``org.telegram.ui.ActionBar.ActionBarThemeCell`` - a theme picker row."""

    _hint = "theme selection is owned by the desktop client's settings window"


class _UnsupportedActionBar(_Unsupported):
    _hint = "this org.telegram.ui.ActionBar class needs the Telegram Android UI"


def __getattr__(name):
    """Unknown ``ActionBar`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedActionBar,),
        {
            "__doc__": "Android stand-in: org.telegram.ui.ActionBar.%s "
            "is not available in xuogram." % name
        },
    )