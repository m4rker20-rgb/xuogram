"""``ui.alert`` — modal dialogs.

Android plugins build an ``AlertDialogBuilder`` and call ``show()``.  Here that
becomes a native desktop message box.  Buttons take a plain callable, which the
host invokes with this dialog as the only argument:

    builder = AlertDialogBuilder(ctx, AlertDialogBuilder.ALERT_TYPE_MESSAGE)
    builder.set_title("Reset filters")
    builder.set_message("Really reset everything?")
    builder.set_positive_button("Reset", lambda d: do_reset(d.context))
    builder.set_negative_button("Cancel", None)
    builder.show()

What does not exist on the desktop, and raises :class:`UnsupportedOperation`
instead of failing later: custom ``View`` objects and spinner layouts.  Use a
Qt-native flow or ``ui.settings`` for anything richer.
"""

from __future__ import annotations

try:
    import xuogram_native as _native
except ImportError:  # pragma: no cover
    _native = None

from java import UnsupportedOperation

__all__ = ["AlertDialog", "AlertDialogBuilder", "UnsupportedOperation"]


class AlertDialog:
    """A dialog that has been shown (or is waiting to be shown)."""

    def __init__(self, context=None, kind: str = "message") -> None:
        self.context = context
        self.kind = kind
        self.title = ""
        self.message = ""
        self.text_input = ""
        self.buttons = []          # [(text, callback), ...]
        self.shown = False
        self.result = None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<AlertDialog %r shown=%s>" % (self.title, self.shown)


class AlertDialogBuilder:
    """Mirrors the Android builder, including the ALERT_TYPE_* constants."""

    ALERT_TYPE_MESSAGE = "message"
    ALERT_TYPE_SPINNER = "spinner"
    ALERT_TYPE_INPUT = "input"

    def __init__(self, context=None, alert_type: str = ALERT_TYPE_MESSAGE) -> None:
        self.context = context
        self.alert_type = alert_type
        self._dialog = AlertDialog(context, alert_type)

    # -- content ---------------------------------------------------------- #

    def set_title(self, title) -> "AlertDialogBuilder":
        self._dialog.title = "" if title is None else str(title)
        return self

    def set_message(self, message) -> "AlertDialogBuilder":
        self._dialog.message = "" if message is None else str(message)
        return self

    def set_text_input(self, initial="") -> "AlertDialogBuilder":
        self._dialog.text_input = "" if initial is None else str(initial)
        return self

    def set_positive_button(self, text, callback=None) -> "AlertDialogBuilder":
        self._dialog.buttons.append([str(text), callback])
        return self

    def set_negative_button(self, text, callback=None) -> "AlertDialogBuilder":
        self._dialog.buttons.append([str(text), callback])
        return self

    def add_button(self, text, callback=None) -> "AlertDialogBuilder":
        self._dialog.buttons.append([str(text), callback])
        return self

    def set_cancel_listener(self, listener) -> "AlertDialogBuilder":
        self._cancel_listener = listener
        return self

    def set_dismiss_listener(self, listener) -> "AlertDialogBuilder":
        self._dismiss_listener = listener
        return self

    # -- Android-only features -------------------------------------------- #

    def set_view(self, view) -> None:
        raise UnsupportedOperation(
            "set_view() needs an Android View; build the dialog from "
            "ui.settings widgets instead"
        )

    def set_neutral_button(self, text, callback=None) -> None:
        raise UnsupportedOperation(
            "the desktop dialog supports exactly positive and negative buttons"
        )

    # -- showing ---------------------------------------------------------- #

    def show(self) -> AlertDialog:
        """Render the dialog and return it.

        Without a running client the dialog is only recorded (nothing blocks),
        which keeps plugins testable outside Telegram.
        """
        dialog = self._dialog
        dialog.shown = True
        if _native is not None and hasattr(_native, "show_dialog"):
            _native.show_dialog(
                dialog.title,
                dialog.message,
                [[text, bool(cb)] for text, cb in dialog.buttons],
                dialog.alert_type,
            )
        return dialog

    @property
    def dialog(self) -> AlertDialog:
        return self._dialog
