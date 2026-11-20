"""A window wrapping the PT -> RPP converter, opened from the tray menu.

Pure UI over ptrpp.cli's logic; no reapy/FastAPI dependency, so this window
works even when Reaper isn't running.
"""

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tnm_vofx.ptrpp.audio_resolver import AudioResolver
from tnm_vofx.ptrpp.media_copy import (
    CopyCancelled,
    MediaPlan,
    copy_media,
    plan_media_copy,
)
from tnm_vofx.ptrpp.pt_parser import parse_session_info_text
from tnm_vofx.ptrpp.rpp_writer import write_rpp
from tnm_vofx.ptrpp.source_offsets import assign_source_offsets

logger = logging.getLogger("tnm_vofx.ptrpp.gui.converter_window")


class _CopySignals(QObject):
    """Carries progress from the copy thread back to the window (Qt queues it onto the UI thread)."""

    progress = Signal(int, int, str)  # bytes done, bytes total, current file name
    finished = Signal(object)  # None on success, else the exception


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

        note = QLabel(
            'The audio used by the session is copied into a "Media" folder next to the .rpp. '
            "The original files aren't changed.",
            self,
        )
        note.setWordWrap(True)

        self.convert_button = QPushButton("Convert", self)
        self.convert_button.setObjectName("primary")
        self.convert_button.clicked.connect(self._on_convert)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(self.status_label)
        layout.addWidget(self.convert_button)

        self._copy_signals = _CopySignals(self)
        self._copy_signals.progress.connect(self._on_copy_progress)
        self._copy_signals.finished.connect(self._on_copy_finished)
        self._cancel_copy = threading.Event()
        self._progress_dialog: QProgressDialog | None = None
        self._pending: dict | None = None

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
            plan = plan_media_copy(session, resolver.find, out_path)
        except OSError as exc:
            logger.exception("Media copy planning failed")
            QMessageBox.critical(self, "Convert", f"Couldn't prepare the Media folder: {exc}")
            return

        self._pending = {
            "session": session,
            "out_path": out_path,
            "template_path": template_path,
            "plan": plan,
            "report": report,
        }
        if not plan.copies:
            self._on_copy_finished(None)
            return
        self._start_copy(plan)

    # -- copying the audio (background thread) --------------------------------

    def _start_copy(self, plan: MediaPlan) -> None:
        self.convert_button.setEnabled(False)
        self._cancel_copy.clear()
        dialog = QProgressDialog("Copying audio into the Media folder...", "Cancel", 0, 1000, self)
        dialog.setWindowTitle("Convert")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.canceled.connect(self._cancel_copy.set)
        dialog.setValue(0)
        self._progress_dialog = dialog

        signals = self._copy_signals
        cancel = self._cancel_copy

        def run() -> None:
            try:
                copy_media(plan, signals.progress.emit, cancel.is_set)
            except BaseException as exc:  # noqa: BLE001 -- reported back to the UI thread
                signals.finished.emit(exc)
            else:
                signals.finished.emit(None)

        threading.Thread(target=run, name="tnm-vofx-media-copy", daemon=True).start()

    def _on_copy_progress(self, done: int, total: int, name: str) -> None:
        if self._progress_dialog is None:
            return
        megabyte = 1024 * 1024
        self._progress_dialog.setLabelText(
            f"Copying audio into the Media folder...\n{name}\n{done // megabyte} of {total // megabyte} MB"
        )
        self._progress_dialog.setValue(done * 1000 // max(total, 1))

    def _on_copy_finished(self, error: BaseException | None) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.close()
            self._progress_dialog = None
        self.convert_button.setEnabled(True)
        pending, self._pending = self._pending, None
        if pending is None:
            return
        plan: MediaPlan = pending["plan"]

        if isinstance(error, CopyCancelled):
            self.status_label.setText(
                "Cancelled. No .rpp was written; files already copied were left in the Media folder "
                "and will be reused next time."
            )
            return
        if error is not None:
            logger.error("Media copy failed", exc_info=error)
            QMessageBox.critical(
                self, "Convert", f"Couldn't copy the audio into {plan.media_dir}:\n{error}\n\nNo .rpp was written."
            )
            return

        session, out_path, report = (pending["session"], pending["out_path"], pending["report"])
        try:
            write_rpp(session, out_path, template_path=pending["template_path"], resolve_audio=plan.resolve)
        except Exception as exc:
            logger.exception("RPP write failed")
            QMessageBox.critical(self, "Convert", f"Couldn't write RPP: {exc}")
            return

        message = f"Wrote {out_path} ({len(session.tracks)} tracks, {len(session.markers)} markers)."
        message += f"\nAudio: {len(plan.copies)} file(s) copied into the Media folder"
        message += f", {plan.reused} already there." if plan.reused else "."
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
