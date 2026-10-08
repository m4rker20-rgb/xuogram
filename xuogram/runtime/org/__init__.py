"""Desktop compatibility shim: ``org`` package marker.

Android plugins import ``org.telegram.*``; xuogram provides pure-Python stand-ins
so those imports succeed on a desktop with no JVM.  This package exists only to
anchor the ``org.telegram`` namespace.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""