"""A window wrapping the PT -> RPP converter, opened from the tray menu.

Pure UI over ptrpp.cli's logic; no reapy/FastAPI dependency, so this window
works even when Reaper isn't running.
"""

import logging
from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tnm_vofx.ptrpp.audio_resolver import AudioResolver
from tnm_vofx.ptrpp.pt_parser import parse_session_info_text
from tnm_vofx.ptrpp.rpp_writer import write_rpp
from tnm_vofx.ptrpp.source_offsets import assign_source_offsets

logger = logging.getLogger("tnm_vofx.ptrpp.gui.converter_window")


def _path_row(parent: QWidget, placeholder: str, file_filter: str, mode: str = "open"):
    """A path field + Browse button. mode: "open" (file), "save" (file), or "folder"."""
    field = QLineEdit(parent)
    field.setPlaceholderText(placeholder)
    button = QPushButton("Browse...", parent)

    def browse():
        start = field.text().strip()
        if mode == "folder":
            path = QFileDialog.getExistingDirectory(parent, placeholder, start)
        elif mode == "save":
            path, _ = QFileDialog.getSaveFileName(parent, placeholder, start, file_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(parent, placeholder, start, file_filter)
        if path:
            field.setText(path)

    button.clicked.connect(browse)
    row = QHBoxLayout()
    row.addWidget(field)
    row.addWidget(button)
    return field, row


class ConverterWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pro Tools -> Reaper Converter")
        self.setMinimumWidth(480)

        self.session_field, session_row = _path_row(self, "Session Info as Text export", "Text files (*.txt)")
        self.audio_dir_field, audio_row = _path_row(
            self, "Folder containing the session's audio files", "", mode="folder"
        )
        self.template_field, template_row = _path_row(
            self, "Optional: a Reaper project to start from (its tracks are kept)", "Reaper projects (*.rpp)"
        )
        self.out_field, out_row = _path_row(self, "Output .rpp path", "Reaper projects (*.rpp)", mode="save")

        form = QFormLayout()
        form.addRow("PT export", session_row)
        form.addRow("Audio folder", audio_row)
        form.addRow("Start from", template_row)
        form.addRow("Output .rpp", out_row)

        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)

        convert_button = QPushButton("Convert", self)
        convert_button.setObjectName("primary")
        convert_button.clicked.connect(self._on_convert)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.status_label)
        layout.addWidget(convert_button)

    def _on_convert(self) -> None:
        session_path = self.session_field.text().strip()
        audio_dir = self.audio_dir_field.text().strip()
        out_path = self.out_field.text().strip()
        if not session_path or not audio_dir or not out_path:
            QMessageBox.warning(self, "Convert", "Pick the PT export, the audio folder and where to save the .rpp.")
            return
        if not Path(audio_dir).is_dir():
            QMessageBox.warning(self, "Convert", f"The audio folder doesn't exist:\n{audio_dir}")
            return

        template_path = self.template_field.text().strip() or None

        try:
            with open(session_path, encoding="utf-8") as f:
                session = parse_session_info_text(f.read())
        except Exception as exc:
            logger.exception("PT parse failed")
            QMessageBox.critical(self, "Convert", f"Couldn't parse PT export: {exc}")
            return

        resolver = AudioResolver(audio_dir, rpp_dir=Path(out_path).parent)
        report = assign_source_offsets(session, resolver.find)

        try:
            write_rpp(session, out_path, template_path=template_path, resolve_audio=resolver.resolve)
        except Exception as exc:
            logger.exception("RPP write failed")
            QMessageBox.critical(self, "Convert", f"Couldn't write RPP: {exc}")
            return

        message = f"Wrote {out_path} ({len(session.tracks)} tracks, {len(session.markers)} markers)."
        if report.missing_files:
            message += (
                f"\n{len(report.missing_files)} audio file(s) weren't found in the audio folder: "
                f'{len(report.missing_clips)} clip(s) were placed as empty "MISSING: ..." items.'
            )
        if report.estimated_clips:
            message += (
                f"\n{len(report.estimated_clips)} clip(s) had no timestamp in their audio file, so their "
                "start point in the file was estimated from the timeline."
            )
        self.status_label.setText(message)
