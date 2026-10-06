"""Desktop compatibility shim for ``android.media``.

Media playback on the desktop belongs to the xuogram host (tdesktop's own
audio stack), so :class:`MediaPlayer` keeps a small record of the state a
plugin sets (``uri``, ``looping``, ``volume``, ``position``) and refuses to
actually play anything.  Importing this module never raises.

See ``E:\\xuogram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["MediaPlayer", "MediaRecorder", "AudioManager", "UnsupportedOperation"]


class MediaPlayer:
    """``android.media.MediaPlayer`` - state record, playback is host-owned.

    Construction, setters and the simple queries work.  ``start``/``pause``/
    ``stop``/``release`` raise :class:`~java.UnsupportedOperation`, because
    silently pretending to play audio would hide a real bug in the plugin.
    """

    MEDIA_PLAYER_STATE_IDLE = 1
    MEDIA_PLAYER_STATE_INITIALIZED = 2
    MEDIA_PLAYER_STATE_PREPARED = 3
    MEDIA_PLAYER_STATE_STARTED = 4
    MEDIA_PLAYER_STATE_PAUSED = 5
    MEDIA_PLAYER_STATE_STOPPED = 6
    MEDIA_PLAYER_STATE_COMPLETED = 7
    MEDIA_PLAYER_STATE_ERROR = 8

    _hint = "audio playback is owned by the xuogram host, not by a plugin"

    def __init__(self):
        self._uri = None
        self._data_source = None
        self._looping = False
        self._volume = 1.0
        self._left_volume = 1.0
        self._right_volume = 1.0
        self._position = 0
        self._duration = 0
        self._state = MediaPlayer.MEDIA_PLAYER_STATE_IDLE

    # -- configuration (all real) ----------------------------------------
    def setDataSource(self, *args, **kwargs):  # noqa: N802
        """Record the data source without opening it."""
        if args:
            self._data_source = args[0]
            self._uri = args[0]
        self._state = MediaPlayer.MEDIA_PLAYER_STATE_INITIALIZED
        return None

    def setLooping(self, looping):  # noqa: N802
        self._looping = bool(looping)

    def isLooping(self):  # noqa: N802
        return self._looping

    def setVolume(self, left, right=None):  # noqa: N802
        self._left_volume = float(left)
        self._right_volume = self._left_volume if right is None else float(right)

    def getVolume(self):  # noqa: N802
        return self._left_volume

    def getCurrentPosition(self):  # noqa: N802
        """Position in milliseconds - 0 unless the host updates it."""
        return self._position

    def getDuration(self):  # noqa: N802
        """Duration in milliseconds - 0, because nothing was prepared."""
        return self._duration

    def getAudioAttributes(self):  # noqa: N802
        return None

    def getState(self):  # noqa: N802
        return self._state

    # -- playback (not available) -----------------------------------------
    def start(self):
        raise UnsupportedOperation("MediaPlayer.start is Android-only in xuogram (%s)" % self._hint)

    def pause(self):
        raise UnsupportedOperation("MediaPlayer.pause is Android-only in xuogram (%s)" % self._hint)

    def stop(self):
        raise UnsupportedOperation("MediaPlayer.stop is Android-only in xuogram (%s)" % self._hint)

    def release(self):
        raise UnsupportedOperation("MediaPlayer.release is Android-only in xuogram (%s)" % self._hint)

    def reset(self):
        self._state = MediaPlayer.MEDIA_PLAYER_STATE_IDLE
        self._position = 0

    def __repr__(self):
        return "MediaPlayer(uri=%r, looping=%r, state=%d)" % (self._uri, self._looping, self._state)


class MediaRecorder(_Unsupported):
    """``android.media.MediaRecorder``."""

    _hint = "the desktop client has no microphone capture for plugins"


class AudioManager(_Unsupported):
    """``android.media.AudioManager``."""

    _hint = "the desktop client manages its own audio stream"


class _UnsupportedMedia(_Unsupported):
    _hint = "this android.media class needs the Android media framework"


def __getattr__(name):
    """Unknown ``android.media`` classes resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedMedia,),
        {"__doc__": "Android stand-in: android.media.%s is not available in xuogram." % name},
    )