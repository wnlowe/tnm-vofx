"""Tray-menu flow for the one-time Reaper setup (see reaper_setup.py for what it does)."""

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QMessageBox

from tnm_vofx.reaper_setup import (
    ReaperSetupError,
    configure_reaper,
    default_resource_path,
    is_reaper_running,
)

logger = logging.getLogger("tnm_vofx.reaper_setup_flow")

TITLE = "Set up Reaper"


def _choose_resource_path() -> Path | None:
    default = default_resource_path()
    if default is not None:
        box = QMessageBox(QMessageBox.Icon.Question, TITLE, f"Configure the Reaper install at:\n\n{default}")
        use_btn = box.addButton("Set Up", QMessageBox.ButtonRole.AcceptRole)
        other_btn = box.addButton("Choose Another Folder...", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is use_btn:
            return default
        if box.clickedButton() is not other_btn:
            return None

    chosen = QFileDialog.getExistingDirectory(
        None,
        "Choose Reaper's resource folder (for a portable install, the folder containing REAPER)",
    )
    return Path(chosen) if chosen else None


def run_reaper_setup() -> None:
    if is_reaper_running():
        QMessageBox.warning(
            None,
            TITLE,
            "Please quit Reaper first, then choose Set up Reaper again.\n\n"
            "(Reaper saves its settings when it quits, which would undo the setup.)",
        )
        return

    resource_path = _choose_resource_path()
    if resource_path is None:
        return

    # First run extracts the bundled Python runtime, which takes a few seconds.
    QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        result = configure_reaper(resource_path)
    except ReaperSetupError as exc:
        QGuiApplication.restoreOverrideCursor()
        QMessageBox.critical(None, TITLE, str(exc))
        return
    except Exception as exc:
        QGuiApplication.restoreOverrideCursor()
        logger.exception("Reaper setup failed")
        QMessageBox.critical(None, TITLE, f"Setup failed: {exc}")
        return
    QGuiApplication.restoreOverrideCursor()

    logger.info("Reaper configured at %s (python: %s)", result.resource_path, result.python_library)
    QMessageBox.information(
        None,
        TITLE,
        "Reaper is set up.\n\n"
        "1. Start Reaper.\n"
        "2. Open Actions > Show action list..., search \"tnm_trigger_region_tool\", "
        "and give it a shortcut or toolbar button.\n\n"
        "The tray menu shows \"Reaper: connected\" once Reaper is running.",
    )
