"""A window wrapping the PT -> RPP converter, opened from the tray menu.

Pure UI over ptrpp.cli's logic; no reapy/FastAPI dependency, so this window
works even when Reaper isn't running.
"""

import logging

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

logger = logging.getLogger("tnm_vofx.ptrpp.gui.converter_window")


def _path_row(parent: QWidget, placeholder: str, file_filter: str, save: bool = False):
    field = QLineEdit(parent)
    field.setPlaceholderText(placeholder)
    button = QPushButton("Browse...", parent)

    def browse():
        if save:
            path, _ = QFileDialog.getSaveFileName(parent, placeholder, "", file_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(parent, placeholder, "", file_filter)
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
        self.audio_dir_field, audio_row = _path_row(self, "Folder containing source audio (optional)", "")
        self.template_field, template_row = _path_row(
            self, "Template .rpp from your Reaper (strongly recommended)", "Reaper projects (*.rpp)"
        )
        self.out_field, out_row = _path_row(self, "Output .rpp path", "Reaper projects (*.rpp)", save=True)

        form = QFormLayout()
        form.addRow("PT export", session_row)
        form.addRow("Audio folder", audio_row)
        form.addRow("Template .rpp", template_row)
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
        out_path = self.out_field.text().strip()
        if not session_path or not out_path:
            QMessageBox.warning(self, "Convert", "Pick both a PT export and an output .rpp path.")
            return

        template_path = self.template_field.text().strip() or None
        if not template_path:
            self.status_label.setText(
                "No template given -- using the bundled fallback (not verified against a real Reaper save)."
            )

        try:
            with open(session_path, encoding="utf-8") as f:
                session = parse_session_info_text(f.read())
        except Exception as exc:
            logger.exception("PT parse failed")
            QMessageBox.critical(self, "Convert", f"Couldn't parse PT export: {exc}")
            return

        audio_dir = self.audio_dir_field.text().strip() or None
        from pathlib import Path

        resolver = AudioResolver(audio_dir, rpp_dir=Path(out_path).parent)

        try:
            write_rpp(session, out_path, template_path=template_path, resolve_audio=resolver.resolve)
        except Exception as exc:
            logger.exception("RPP write failed")
            QMessageBox.critical(self, "Convert", f"Couldn't write RPP: {exc}")
            return

        message = f"Wrote {out_path} ({len(session.tracks)} tracks, {len(session.markers)} markers)."
        if resolver.unresolved:
            message += f"\n{len(resolver.unresolved)} source file(s) could not be resolved."
        self.status_label.setText(message)
