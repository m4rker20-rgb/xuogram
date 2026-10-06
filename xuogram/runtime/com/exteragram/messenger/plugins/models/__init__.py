"""Desktop compatibility shim for ``com.exteragram.messenger.plugins.models``.

These are the *settings item* types a plugin UI manipulates.  They carry no
behaviour on Android either - a ``HeaderSetting`` is a title string and a type
tag - so they are real here too: constructing one and reading its fields back
works, which is all the settings hooks do before they hand the item to a list
that xuogram never renders.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "SettingItem",
    "HeaderSetting",
    "SwitchSetting",
    "TextSetting",
    "UnsupportedOperation",
]

TYPE_HEADER = 0
TYPE_SWITCH = 1
TYPE_TEXT = 2


class SettingItem:
    """Base of the settings-item hierarchy - carries an id and a payload."""

    type = -1

    def __init__(self, id_=None, value=None, *args, **kwargs):  # noqa: A002
        self.id = id_
        self.value = value
        self.args = args
        self.kwargs = dict(kwargs)

    def getId(self):  # noqa: N802
        return self.id

    def getValue(self):  # noqa: N802
        return self.value

    def setValue(self, value):  # noqa: N802
        self.value = value

    def setTransparent(self, transparent):  # noqa: N802
        """Accepted and recorded; nothing is drawn, so nothing is transparent."""
        self.transparent = bool(transparent)
        return None

    def __repr__(self):
        return "%s(id=%r, value=%r)" % (type(self).__name__, self.id, self.value)


class HeaderSetting(SettingItem):
    """``HeaderSetting(id)`` - a section title above a group of settings."""

    type = TYPE_HEADER

    def __init__(self, id_=None, value=None, *args, **kwargs):  # noqa: A002
        super().__init__(id_, value if value is not None else id_, *args, **kwargs)


class SwitchSetting(SettingItem):
    """``SwitchSetting(id, value)`` - a boolean toggle."""

    type = TYPE_SWITCH

    def __init__(self, id_=None, value=False, *args, **kwargs):  # noqa: A002
        super().__init__(id_, bool(value), *args, **kwargs)


class TextSetting(SettingItem):
    """``TextSetting(id, value)`` - a single-line text field."""

    type = TYPE_TEXT

    def __init__(self, id_=None, value="", *args, **kwargs):  # noqa: A002
        super().__init__(id_, "" if value is None else str(value), *args, **kwargs)


def __getattr__(name):
    """Unknown settings-model names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_Unsupported,),
        {
            "__doc__": "Android stand-in: com.exteragram.messenger.plugins.models.%s "
            "is not available in xuogram." % name,
            "_hint": "this settings-model class belongs to the ExteraGram settings UI",
        },
    )