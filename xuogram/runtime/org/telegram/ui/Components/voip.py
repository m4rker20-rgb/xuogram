"""Desktop compatibility shim for ``org.telegram.ui.Components.voip``.

Call placement lives in the xuogram host, so :class:`VoIPHelper` keeps a small
record of the last call request and raises with an explicit message when a
plugin tries to place one.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["VoIPHelper", "UnsupportedOperation"]


class VoIPHelper:
    """``org.telegram.ui.Components.voip.VoIPHelper`` - call helper record."""

    #: Arguments of the most recent :meth:`start_call` request, for debugging.
    last_call = None

    @staticmethod
    def start_call(user_id, *args, **kwargs):  # noqa: N802
        """Record the request and ask the host to place the call.

        ``VoIPHelper.startCall`` (the camelCase name the Android app uses) is
        routed here as well, so both spellings behave identically.
        """
        VoIPHelper.last_call = {"user_id": user_id, "args": args, "kwargs": kwargs}
        raise UnsupportedOperation(
            "VoIPHelper.startCall needs the Telegram Desktop call UI; "
            "ask the xuogram host to place the call instead"
        )

    #: Android spelling, same behaviour.
    startCall = start_call

    @staticmethod
    def is_call_active(user_id=None):  # noqa: ARG004, N802
        """Whether a call is in progress - always ``False`` inside a plugin."""
        return False

    @staticmethod
    def end_call():  # noqa: N802
        raise UnsupportedOperation(
            "VoIPHelper.endCall needs the Telegram Desktop call UI"
        )

    endCall = end_call


class _UnsupportedVoip(_Unsupported):
    _hint = "this org.telegram.ui.Components.voip class needs the desktop call UI"


def __getattr__(name):
    """Unknown voip names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedVoip,),
        {
            "__doc__": "Android stand-in: org.telegram.ui.Components.voip.%s "
            "is not available in xuogram." % name
        },
    )