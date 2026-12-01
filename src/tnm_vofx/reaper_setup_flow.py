"""Setup window for the one-time Reaper setup (see reaper_setup.py for what it does).

A persistent, non-modal window rather than a chain of message boxes: it keeps
the log of what was written where, the next steps, and a status check that
reads Reaper's config back, so after restarting Reaper you can see what is (or
isn't) in place instead of guessing and re-running setup.
"""

import html
import logging
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from tnm_vofx.reaper_setup import (
    ReaperSetupError,
    check_setup,
    configure_reaper,
    default_resource_path,
    is_reaper_running,
)
from tnm_vofx.region_tool.reaper_client import connection_problem

logger = logging.getLogger("tnm_vofx.reaper_setup_flow")


def describe_file_error(exc: OSError) -> str:
    """A file error with the file in it (repr() leaves the path out) and, for permissions, what to do."""
    message = f"{exc.strerror or exc}: {exc.filename}" if exc.filename else str(exc)
    if exc.filename2:
        message += f" -> {exc.filename2}"
    if isinstance(exc, PermissionError) and exc.filename:
        message += (
            "\nThis account isn't allowed to change that file. It's usually owned by another user "
            "(for example after running Reaper with sudo, or copying settings from another account), "
            "or locked. In Finder, select the file, choose File > Get Info, untick Locked and give "
            "yourself Read & Write under Sharing & Permissions -- or delete the file if it's a .bak "
            "-- then click Run Setup again."
            if sys.platform == "darwin"
            else "\nThis account isn't allowed to change that file. Fix its permissions (or delete it "
            "if it's a .bak), then click Run Setup again."
        )
    return message

NEXT_STEPS = (
    "<b>After setup:</b><ol style='margin-left:-20px'>"
    "<li>Start Reaper.</li>"
    "<li>Open <i>Actions &gt; Show action list...</i>, search "
    "<code>tnm_trigger</code>, and give each action (<code>tnm_trigger_region_tool</code>, "
    "<code>tnm_trigger_breathing_tool</code>) a shortcut or toolbar button.</li>"
    "<li>Click <b>Check Status</b> here to confirm everything is green.</li></ol>"
)


class ReaperSetupWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Set up Reaper")
        self.setMinimumWidth(560)
        self._resource_path: Path | None = default_resource_path()

        self.folder_label = QLabel(self)
        self.folder_label.setWordWrap(True)
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        change_button = QPushButton("Change...", self)
        change_button.clicked.connect(self._choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(change_button)

        self.status_label = QLabel(self)
        self.status_label.setTextFormat(Qt.TextFormat.RichText)
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        steps_label = QLabel(NEXT_STEPS, self)
        steps_label.setTextFormat(Qt.TextFormat.RichText)
        steps_label.setWordWrap(True)

        self.log = QPlainTextEdit(self)
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Setup log appears here.")
        self.log.setMinimumHeight(140)

        self.setup_button = QPushButton("Run Setup", self)
        self.setup_button.setObjectName("primary")
        self.setup_button.clicked.connect(self._run_setup)
        check_button = QPushButton("Check Status", self)
        check_button.clicked.connect(lambda: self.refresh_status(check_connection=True))
        close_button = QPushButton("Close", self)
        close_button.clicked.connect(self.close)
        button_row = QHBoxLayout()
        button_row.addWidget(check_button)
        button_row.addStretch(1)
        button_row.addWidget(close_button)
        button_row.addWidget(self.setup_button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<b>Reaper settings folder</b>", self))
        layout.addLayout(folder_row)
        layout.addWidget(QLabel("<b>Status</b>", self))
        layout.addWidget(self.status_label)
        layout.addWidget(steps_label)
        layout.addWidget(QLabel("<b>Log</b>", self))
        layout.addWidget(self.log, 1)
        layout.addLayout(button_row)

        self._update_folder_label()

    # -- helpers -----------------------------------------------------------

    def _append(self, line: str) -> None:
        self.log.appendPlainText(line)
        QGuiApplication.processEvents()  # show progress during the (blocking) setup

    def _update_folder_label(self) -> None:
        if self._resource_path is None:
            self.folder_label.setText(
                "Not found. Launch Reaper once, or click Change... to pick its folder "
                "(for a portable install, the folder containing REAPER)."
            )
        else:
            self.folder_label.setText(str(self._resource_path))
        self.setup_button.setEnabled(self._resource_path is not None)

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose Reaper's resource folder (for a portable install, the folder containing REAPER)",
            str(self._resource_path or Path.home()),
        )
        if chosen:
            self._resource_path = Path(chosen)
            self._update_folder_label()
            self.refresh_status()

    def refresh_status(self, check_connection: bool = False) -> None:
        if self._resource_path is None:
            self.status_label.setText("")
            return
        running = is_reaper_running()
        # The connection check talks to Reaper and can take a moment, so it
        # only runs when asked for (Check Status), not on every refresh.
        problem = connection_problem() if running and check_connection else None
        connected = running and check_connection and problem is None
        items = check_setup(self._resource_path, running, connected, problem)
        if running and not check_connection:
            items = [i for i in items if i.label != "tnm-vofx connected to Reaper"]
        rows = []
        for item in items:
            # Plain words, not symbols: the bundled UI font has no check-mark glyphs.
            mark, color = {True: ("OK", "#3fa34d"), False: ("MISSING", "#d0453c"), None: ("WAITING", "#888888")}[
                item.ok
            ]
            detail = f" <span style='color:#888888'>{html.escape(item.detail)}</span>" if item.detail else ""
            rows.append(f"<b style='color:{color}'>{mark}</b>&nbsp; {html.escape(item.label)}{detail}")
        self.status_label.setText("<br>".join(rows))

    # -- actions -----------------------------------------------------------

    def _run_setup(self) -> None:
        if self._resource_path is None:
            return
        self.log.clear()
        if is_reaper_running():
            self._append(
                "Reaper is running. Quit Reaper (Cmd+Q / File > Quit), then click Run Setup again. "
                "Reaper saves its settings when it quits, which would undo the setup."
            )
            self.refresh_status()
            return

        self._append(f"Setting up Reaper in {self._resource_path}")
        self.setup_button.setEnabled(False)
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = configure_reaper(self._resource_path, progress=self._append)
        except ReaperSetupError as exc:
            self._append(f"FAILED: {exc}")
        except OSError as exc:
            logger.exception("Reaper setup failed")
            self._append(f"FAILED: {describe_file_error(exc)}")
        except Exception as exc:  # surface anything unexpected in the window instead of failing silently
            logger.exception("Reaper setup failed")
            self._append(f"FAILED: {exc!r}")
        else:
            logger.info("Reaper configured at %s (python: %s)", result.resource_path, result.python_library)
            self._append("Done. Now start Reaper and follow the steps above.")
        finally:
            QGuiApplication.restoreOverrideCursor()
            self.setup_button.setEnabled(True)
        self.refresh_status()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_status()
