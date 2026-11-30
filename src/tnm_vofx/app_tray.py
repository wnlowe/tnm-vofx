"""The persistent background app: system tray icon + FastAPI server + Qt event loop.

This process must already be running before the Reaper Lua trigger action fires
(reapy's bridge requires a standing connection). The user starts it once and
leaves it running, per the agreed architecture.
"""

import logging
import os
import sys

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from tnm_vofx.config.logging_setup import configure_logging
from tnm_vofx.config.paths import log_dir
from tnm_vofx.gui_focus import install_foreground_on_show
from tnm_vofx.ptrpp.gui.converter_window import ConverterWindow
from tnm_vofx.reaper_setup import secure_installed_runtime
from tnm_vofx.reaper_setup_flow import ReaperSetupWindow
from tnm_vofx.region_tool.bridge import TriggerBridge
from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog
from tnm_vofx.region_tool.gui.floating_dialog import FloatingDialog
from tnm_vofx.region_tool.gui.ingestion_dialog import IngestionDialog
from tnm_vofx.region_tool.reaper_client import (
    clear_trigger_port,
    is_connected,
    publish_trigger_port,
)
from tnm_vofx.region_tool.server import start_server
from tnm_vofx.theming.fonts import load_bundled_fonts
from tnm_vofx.theming.icons import app_icon
from tnm_vofx.theming.theme import build_stylesheet

logger = logging.getLogger("tnm_vofx.app_tray")


class TrayApp:
    def __init__(self, app: QApplication):
        self.app = app
        self.bridge = TriggerBridge()
        self.dialog = FloatingDialog(open_ingestion_dialog_callback=self.open_ingestion_dialog)
        self.breathing_dialog = BreathingDialog(open_ingestion_dialog_callback=self.open_ingestion_dialog)
        self._action_handlers = {
            "regions": self.dialog.open_for_current_project,
            "breathing": self.breathing_dialog.open_for_current_project,
        }
        self.bridge.trigger_received.connect(self._on_trigger)

        self.tray_icon = QSystemTrayIcon(app_icon(), app)
        self.tray_icon.setToolTip("tnm-vofx")
        self._build_menu()
        self.tray_icon.show()

        self.server_handle = start_server(self.bridge)

        # Keep Reaper told which port this app listens on (the Lua trigger reads
        # it from Reaper): as soon as Reaper is up, and again after it restarts.
        self._port_timer = QTimer()
        self._port_timer.timeout.connect(self._publish_port)
        self._port_timer.start(5000)
        QTimer.singleShot(0, self._publish_port)
        self._converter_window: ConverterWindow | None = None
        self._setup_window: ReaperSetupWindow | None = None

    def _build_menu(self) -> None:
        menu = QMenu()

        self.connection_action = menu.addAction("Reaper: checking...")
        self.connection_action.setEnabled(False)

        menu.addAction("Configure Spreadsheet...", self.open_ingestion_dialog)
        menu.addAction("Pro Tools -> Reaper Converter...", self.open_converter_window)
        menu.addSeparator()
        menu.addAction("Set up Reaper...", self.open_reaper_setup)
        menu.addAction("Show Log Folder", self.open_log_folder)
        menu.addSeparator()
        menu.addAction("Quit", self.quit)

        self.tray_icon.setContextMenu(menu)
        menu.aboutToShow.connect(self._refresh_connection_status)

    def _refresh_connection_status(self) -> None:
        # Short bridge timeout: this runs as the menu opens. A working bridge
        # starts well within it; Set up Reaper > Check Status waits longer and says why.
        connected = is_connected(bridge_timeout=1.0)
        self.connection_action.setText(
            "Reaper: connected" if connected else "Reaper: not connected (see Set up Reaper...)"
        )

    def _on_trigger(self, action: str) -> None:
        handler = self._action_handlers.get(action)
        if handler is None:
            logger.warning("No handler for trigger action %r", action)
            return
        handler()

    def open_ingestion_dialog(self) -> None:
        dialog = IngestionDialog()
        dialog.exec()

    def open_converter_window(self) -> None:
        if self._converter_window is None:
            self._converter_window = ConverterWindow()
        self._converter_window.show()
        self._converter_window.raise_()
        self._converter_window.activateWindow()

    def open_reaper_setup(self) -> None:
        if self._setup_window is None:
            self._setup_window = ReaperSetupWindow()
        self._setup_window.show()
        self._setup_window.raise_()
        self._setup_window.activateWindow()

    def open_log_folder(self) -> None:
        """Opens the logs in Finder/Explorer, so a user can send them when something goes wrong."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir())))

    def _publish_port(self) -> None:
        publish_trigger_port(self.server_handle.port)

    def quit(self) -> None:
        self._port_timer.stop()
        clear_trigger_port(self.server_handle.port)
        self.server_handle.stop()
        self.app.quit()


def main() -> None:
    # A windowed app (double-clicked on Windows) has no console, so sys.stdout and
    # sys.stderr are None and anything that prints would crash. Send it nowhere.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115 -- lives as long as the app
    configure_logging()
    logger.info("Starting tnm-vofx")
    try:
        secure_installed_runtime()  # older installs: make reapy's bridge local-only without re-running setup
    except Exception:
        logger.exception("Couldn't make the installed reapy bridge local-only")

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    install_foreground_on_show(app)  # tray/trigger-opened windows otherwise open behind other apps
    app.setWindowIcon(app_icon())  # taskbar/title-bar icon for every window, not just the tray

    load_bundled_fonts()
    app.setStyleSheet(build_stylesheet())

    tray_app = TrayApp(app)  # noqa: F841 (keep alive for the lifetime of the app)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
