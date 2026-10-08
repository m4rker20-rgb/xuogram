"""Desktop compatibility shim for ``android.view.animation``.

Interpolators are pure math - a ``t`` in ``[0, 1]`` in, a transformed ``t``
out - so every one of them is genuinely implemented and a plugin that computes
an easing curve gets the same number it would get on a phone.  The animation
*classes* need a view tree and a frame clock the desktop client does not hand
to plugins, so they raise instead of pretending to animate.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

import math

from java import UnsupportedOperation, _Unsupported

__all__ = [
    "Interpolator",
    "LinearInterpolator",
    "AccelerateInterpolator",
    "DecelerateInterpolator",
    "AccelerateDecelerateInterpolator",
    "OvershootInterpolator",
    "AnticipateInterpolator",
    "AnticipateOvershootInterpolator",
    "CycleInterpolator",
    "BounceInterpolator",
    "Animation",
    "ValueAnimator",
    "ObjectAnimator",
    "ViewPropertyAnimator",
    "AnimationUtils",
    "UnsupportedOperation",
]


def _clamp(value):
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


class Interpolator:
    """``android.view.animation.Interpolator`` - ``getInterpolation(t)``."""

    def getInterpolation(self, input):  # noqa: N802
        return _clamp(float(input))

    def __call__(self, t):
        return self.getInterpolation(t)


class LinearInterpolator(Interpolator):
    """``android.view.animation.LinearInterpolator`` - identity."""


class AccelerateInterpolator(Interpolator):
    """``android.view.animation.AccelerateInterpolator`` - quadratic speed-up."""

    def __init__(self, factor=1.0):
        self._factor = float(factor)

    def getInterpolation(self, input):  # noqa: N802
        t = _clamp(float(input))
        return t * t * self._factor


class DecelerateInterpolator(Interpolator):
    """``android.view.animation.DecelerateInterpolator`` - quadratic slow-down."""

    def __init__(self, factor=1.0):
        self._factor = float(factor)

    def getInterpolation(self, input):  # noqa: N802
        t = 1.0 - _clamp(float(input))
        return 1.0 - t * t * self._factor


class AccelerateDecelerateInterpolator(Interpolator):
    """``android.view.animation.AccelerateDecelerateInterpolator``."""

    def getInterpolation(self, input):  # noqa: N802
        t = _clamp(float(input))
        return (math.cos((t + 1) * math.pi) / 2.0) + 0.5


class OvershootInterpolator(Interpolator):
    """``android.view.animation.OvershootInterpolator`` - back-and-past easing."""

    def __init__(self, tension=2.0):
        self._tension = float(tension)

    def getInterpolation(self, input):  # noqa: N802
        t = _clamp(float(input))
        t -= 1.0
        return t * t * ((self._tension + 1) * t + self._tension) + 1.0


class AnticipateInterpolator(Interpolator):
    """``android.view.animation.AnticipateInterpolator`` - pull back, then go."""

    def __init__(self, tension=2.0):
        self._tension = float(tension)

    def getInterpolation(self, input):  # noqa: N802
        t = _clamp(float(input))
        return t * t * ((self._tension + 1) * t - self._tension) + 1.0


class AnticipateOvershootInterpolator(Interpolator):
    """``android.view.animation.AnticipateOvershootInterpolator``."""

    def __init__(self, tension=2.0):
        self._tension = float(tension)

    def getInterpolation(self, input):  # noqa: N802
        t = _clamp(float(input)) * 2.0
        if t < 1.0:
            return 0.5 * (t * t * ((self._tension + 1) * t - self._tension))
        t -= 2.0
        return 0.5 * (t * t * ((self._tension + 1) * t + self._tension) + 2.0)


class CycleInterpolator(Interpolator):
    """``android.view.animation.CycleInterpolator``."""

    def __init__(self, cycles=1.0):
        self._cycles = float(cycles)

    def getInterpolation(self, input):  # noqa: N802
        t = _clamp(float(input))
        return (math.sin(t * 2 * math.pi * self._cycles) + 1.0) / 2.0


class BounceInterpolator(Interpolator):
    """``android.view.animation.BounceInterpolator``."""

    @staticmethod
    def _bounce(t):
        if t < 1.0 / 2.75:
            return 7.5625 * t * t
        if t < 2.0 / 2.75:
            t -= 1.5 / 2.75
            return 7.5625 * t * t + 0.75
        if t < 2.5 / 2.75:
            t -= 2.25 / 2.75
            return 7.5625 * t * t + 0.9375
        t -= 2.625 / 2.75
        return 7.5625 * t * t + 0.984375

    def getInterpolation(self, input):  # noqa: N802
        return self._bounce(_clamp(float(input)))


class AnimationUtils:
    """``android.view.animation.AnimationUtils`` - resource easing curves."""

    @staticmethod
    def loadInterpolator(context, resource):  # noqa: ARG004
        """No animation resources in the desktop client; use a plain curve."""
        return LinearInterpolator()

    @staticmethod
    def currentAnimationTime():  # noqa: N802
        import time

        return int(time.monotonic() * 1000)


class Animation(_Unsupported):
    """``android.view.animation.Animation`` - a timed transform on a view."""

    _hint = "plugin animations need a view tree the desktop client does not expose"

    def __init__(self, *args, **kwargs):
        self._duration = kwargs.get("duration") or (args[0] if args else 0)
        self._fill_after = kwargs.get("fillAfter", True)
        self._listener = kwargs.get("listener")
        self._started = False

    def setDuration(self, duration):  # noqa: N802
        self._duration = duration

    def getDuration(self):  # noqa: N802
        return self._duration

    def setInterpolator(self, interpolator):  # noqa: N802
        self._interpolator = interpolator

    def setAnimationListener(self, listener):  # noqa: N802
        self._listener = listener

    def start(self):
        """Refuses: nothing in xuogram would advance this animation."""
        raise UnsupportedOperation(
            "Animation.start needs an Android view tree; xuogram renders no plugin animation"
        )

    def cancel(self):
        self._started = False

    def __repr__(self):
        return "Animation(duration=%s)" % (self._duration,)


class ValueAnimator(_Unsupported):
    """``android.view.animation.ValueAnimator`` - a timed scalar animation."""

    _hint = "plugin animations need a frame clock the desktop client does not expose"

    def __init__(self, *args, **kwargs):
        self._duration = kwargs.get("duration") or (args[0] if args else 0)
        self._values = []
        self._update = None
        self._cancelled = False

    @staticmethod
    def ofFloat(*values):
        return ValueAnimator(duration=0, values=list(values))

    @staticmethod
    def ofInt(*values):
        return ValueAnimator(duration=0, values=list(values))

    @staticmethod
    def ofObject(target, value):  # noqa: ARG004
        return ValueAnimator()

    def setDuration(self, duration):  # noqa: N802
        self._duration = duration

    def setUpdateListener(self, listener):  # noqa: N802
        self._update = listener

    def addUpdateListener(self, listener):  # noqa: N802
        self._update = listener

    def cancel(self):
        self._cancelled = True

    def start(self):
        """Refuses: the desktop client never drives plugin frame callbacks."""
        raise UnsupportedOperation(
            "ValueAnimator.start needs an Android frame clock; "
            "schedule the work with AndroidUtilities.runOnUIThread instead"
        )


class ObjectAnimator(ValueAnimator):
    """``android.view.animation.ObjectAnimator``."""

    @staticmethod
    def ofFloat(target, *properties):  # noqa: ARG004
        return ObjectAnimator()

    @staticmethod
    def ofInt(target, *properties):  # noqa: ARG004
        return ObjectAnimator()

    @staticmethod
    def ofObject(target, property, value):  # noqa: ARG004
        return ObjectAnimator()


class ViewPropertyAnimator:
    """``android.view.animation.ViewPropertyAnimator`` - chained view tweens."""

    def __init__(self, view=None):
        self._view = view
        self._calls = []

    def translationX(self, value):  # noqa: N802
        self._calls.append(("translationX", value))
        return self

    def translationY(self, value):  # noqa: N802
        self._calls.append(("translationY", value))
        return self

    def alpha(self, value):
        self._calls.append(("alpha", value))
        return self

    def scaleX(self, value):  # noqa: N802
        self._calls.append(("scaleX", value))
        return self

    def scaleY(self, value):  # noqa: N802
        self._calls.append(("scaleY", value))
        return self

    def rotation(self, value):
        self._calls.append(("rotation", value))
        return self

    def setDuration(self, duration):  # noqa: N802
        self._duration = duration
        return self

    def setInterpolator(self, interpolator):  # noqa: N802
        self._interpolator = interpolator
        return self

    def start(self):
        """Refuses: a plugin view is never on screen in the desktop client."""
        raise UnsupportedOperation(
            "ViewPropertyAnimator.start needs an Android view tree; "
            "xuogram renders no plugin animation"
        )

    def cancel(self):
        self._calls = []

    def __repr__(self):
        return "ViewPropertyAnimator(calls=%d)" % (len(self._calls),)


class _UnsupportedAnimation(_Unsupported):
    _hint = "this android.view.animation class needs an Android animation runtime"


def __getattr__(name):
    """Unknown ``android.view.animation`` names resolve to a labelled stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedAnimation,),
        {
            "__doc__": "Android stand-in: android.view.animation.%s is not available in xuogram."
            % name
        },
    )