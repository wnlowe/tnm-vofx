"""Thread-safe hop from the FastAPI/uvicorn thread into the Qt GUI thread.

Qt's queued signal/slot connections are thread-safe by design when the emitter
and receiver live on different threads; this is the ONLY safe way to react to
an HTTP request from Qt widget code. Never call QWidget methods directly from
inside a FastAPI route handler.
"""

from PySide6.QtCore import QObject, Signal


class TriggerBridge(QObject):
    # Carries the action name (see server.ACTIONS), e.g. "regions" or "breathing".
    trigger_received = Signal(str)
