"""Make app windows actually come to the front when they open.

This app has no main window: everything opens from the tray menu or from the
Reaper trigger (an HTTP call while Reaper is the active app). Both macOS and
Windows refuse to let a background app take focus, so a plain
show()/raise_()/activateWindow() often leaves the window behind Reaper (macOS),
or just flashes the taskbar button (Windows).

install_foreground_on_show() hooks every top-level window's Show event and
brings it forward with the platform-specific workaround:
- macOS: activate the app itself via [NSApp activateIgnoringOtherApps:YES]
  (through the Objective-C runtime with ctypes; no pyobjc dependency).
- Windows: briefly attach to the foreground window's input thread, which is
  the documented condition under which SetForegroundWindow is allowed.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

logger = logging.getLogger("tnm_vofx.gui_focus")

# Only real windows/dialogs: not menus, tooltips, completer popups, etc.
_FOREGROUND_TYPES = {Qt.WindowType.Window, Qt.WindowType.Dialog}


def _activate_app_macos() -> None:
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    # objc_msgSend must be called through an exact (non-variadic) prototype on arm64.
    msg_send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
    send_id = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(msg_send)
    send_bool = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool)(msg_send)

    ns_app = send_id(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
    if ns_app:
        send_bool(ns_app, objc.sel_registerName(b"activateIgnoringOtherApps:"), True)


def _force_foreground_windows(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.BringWindowToTop.argtypes = [ctypes.c_void_p]

    foreground = user32.GetForegroundWindow()
    this_thread = kernel32.GetCurrentThreadId()
    fg_thread = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
    attached = bool(fg_thread and fg_thread != this_thread and user32.AttachThreadInput(this_thread, fg_thread, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(this_thread, fg_thread, False)


def bring_to_front(widget: QWidget) -> None:
    """Show-time helper: make widget's window the active, frontmost window."""
    try:
        if sys.platform == "darwin":
            _activate_app_macos()
        elif sys.platform.startswith("win"):
            _force_foreground_windows(int(widget.winId()))
    except Exception:
        logger.exception("Couldn't bring window to front")
    widget.raise_()
    widget.activateWindow()


class _ForegroundOnShow(QObject):
    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.Show
            and isinstance(obj, QWidget)
            and obj.isWindow()
            and obj.windowType() in _FOREGROUND_TYPES
        ):
            # Defer until the native window is actually mapped.
            QTimer.singleShot(0, lambda w=obj: bring_to_front(w) if w.isVisible() else None)
        return False


def install_foreground_on_show(app: QApplication) -> None:
    app._foreground_filter = _ForegroundOnShow(app)  # keep a reference alive
    app.installEventFilter(app._foreground_filter)
