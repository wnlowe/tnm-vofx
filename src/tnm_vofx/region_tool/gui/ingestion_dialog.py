"""Settings/column-mapping UI: pick the spreadsheet and which column is which."""

import logging

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from tnm_vofx.region_tool import spreadsheet
from tnm_vofx.region_tool.reaper_client import ReaperUnavailableError, current_project
from tnm_vofx.region_tool.settings import (
    ProjectSettings,
    load_global_settings,
    load_project_settings,
    save_global_settings,
    save_project_settings,
)

logger = logging.getLogger("tnm_vofx.region_tool.gui.ingestion_dialog")


class IngestionDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Spreadsheet")
        self.setMinimumWidth(420)

        self._df = None

        self.path_field = QLineEdit(self)
        self.path_field.setReadOnly(True)
        browse_button = QPushButton("Browse...", self)
        browse_button.clicked.connect(self._on_browse)

        path_row = QHBoxLayout()
        path_row.addWidget(self.path_field)
        path_row.addWidget(browse_button)

        self.character_combo = QComboBox(self)
        self.category_combo = QComboBox(self)
        self.dlgid_combo = QComboBox(self)

        form = QFormLayout()
        form.addRow("Spreadsheet", path_row)
        form.addRow("Character column", self.character_combo)
        form.addRow("Category column", self.category_combo)
        form.addRow("DLGID column", self.dlgid_combo)

        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)

        save_button = QPushButton("Save", self)
        save_button.setObjectName("primary")
        save_button.clicked.connect(self._on_save)
        cancel_button = QPushButton("Cancel", self)
        cancel_button.clicked.connect(self.reject)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(cancel_button)
        button_row.addWidget(save_button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.status_label)
        layout.addLayout(button_row)

        self._load_existing_settings()

    def _load_existing_settings(self) -> None:
        project = None
        try:
            project = current_project()
        except ReaperUnavailableError:
            self.status_label.setText(
                "Reaper is not reachable -- showing your last-used spreadsheet settings for this "
                "machine; project-specific settings will apply once Reaper is connected."
            )

        # Project-specific settings (saved for THIS project) always win; a fresh
        # project with none yet falls back to the last-used settings on this
        # machine, so the dialog doesn't start blank every time.
        settings = load_project_settings(project) if project is not None else ProjectSettings()
        if not settings.spreadsheet_path:
            settings = load_global_settings()

        if settings.spreadsheet_path:
            self.path_field.setText(settings.spreadsheet_path)
            self._load_columns(settings.spreadsheet_path)
            self._select_combo(self.character_combo, settings.character_col)
            self._select_combo(self.category_combo, settings.category_col)
            self._select_combo(self.dlgid_combo, settings.dlgid_col)

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select spreadsheet", "", "Spreadsheets (*.xlsx *.xlsm *.csv)"
        )
        if not path:
            return
        self.path_field.setText(path)
        self._load_columns(path)

    def _load_columns(self, path: str) -> None:
        try:
            self._df = spreadsheet.load_sheet(path)
        except Exception as exc:
            logger.exception("Failed to load spreadsheet")
            QMessageBox.critical(self, "Configure Spreadsheet", f"Couldn't read spreadsheet: {exc}")
            self._df = None
            return

        columns = spreadsheet.column_names(self._df)
        for combo in (self.character_combo, self.category_combo, self.dlgid_combo):
            combo.clear()
            combo.addItems(columns)

    def _select_combo(self, combo: QComboBox, value: str) -> None:
        index = combo.findText(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _on_save(self) -> None:
        if self._df is None:
            QMessageBox.warning(self, "Configure Spreadsheet", "Pick a spreadsheet first.")
            return

        try:
            project = current_project()
        except ReaperUnavailableError:
            QMessageBox.critical(self, "Configure Spreadsheet", "Reaper is not reachable right now.")
            return

        existing = load_project_settings(project)
        settings = ProjectSettings(
            spreadsheet_path=self.path_field.text(),
            character_col=self.character_combo.currentText(),
            category_col=self.category_combo.currentText(),
            dlgid_col=self.dlgid_combo.currentText(),
            last_character=existing.last_character,
        )
        save_project_settings(project, settings)
        save_global_settings(settings)
        self.accept()
