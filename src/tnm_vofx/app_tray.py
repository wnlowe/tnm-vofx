"""The persistent background app: system tray icon + FastAPI server + Qt event loop.

This process must already be running before the Reaper Lua trigger action fires
(reapy's bridge requires a standing connection). The user starts it once and
leaves it running, per the agreed architecture.
"""

import logging
import sys

from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from tnm_vofx.config.logging_setup import configure_logging
from tnm_vofx.gui_focus import install_foreground_on_show
from tnm_vofx.ptrpp.gui.converter_window import ConverterWindow
from tnm_vofx.reaper_setup_flow import ReaperSetupWindow
from tnm_vofx.region_tool.bridge import TriggerBridge
from tnm_vofx.region_tool.gui.floating_dialog import FloatingDialog
from tnm_vofx.region_tool.gui.ingestion_dialog import IngestionDialog
from tnm_vofx.region_tool.reaper_client import is_connected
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
        self.bridge.trigger_received.connect(self.dialog.open_for_current_project)

        self.tray_icon = QSystemTrayIcon(app_icon(), app)
        self.tray_icon.setToolTip("tnm-vofx")
        self._build_menu()
        self.tray_icon.show()

        self.server_handle = start_server(self.bridge)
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
        menu.addSeparator()
        menu.addAction("Quit", self.quit)

        self.tray_icon.setContextMenu(menu)
        menu.aboutToShow.connect(self._refresh_connection_status)

    def _refresh_connection_status(self) -> None:
        connected = is_connected()
        self.connection_action.setText("Reaper: connected" if connected else "Reaper: not connected")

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

    def quit(self) -> None:
        self.server_handle.stop()
        self.app.quit()


def main() -> None:
    configure_logging()
    logger.info("Starting tnm-vofx")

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
