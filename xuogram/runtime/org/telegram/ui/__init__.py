"""Desktop compatibility shim: ``org.telegram.ui`` package marker.

Android plugins import UI classes from ``org.telegram.ui.*``.  xuogram ships
Python stand-ins so those imports succeed; the UI classes themselves are
records and unsupported stubs, because the desktop client owns its own window.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""