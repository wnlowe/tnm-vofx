"""Settings/column-mapping UI: pick the spreadsheet and which column is which."""

import logging

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tnm_vofx.region_tool import spreadsheet
from tnm_vofx.region_tool.reaper_client import ReaperUnavailableError, current_project
from tnm_vofx.region_tool.settings import (
    CategoryMapping,
    ProjectSettings,
    clean_category_mappings,
    load_category_mappings,
    load_global_settings,
    load_project_settings,
    save_category_mappings,
    save_global_settings,
    save_project_settings,
)

logger = logging.getLogger("tnm_vofx.region_tool.gui.ingestion_dialog")

# Category mapping table columns.
_MARKER_COL, _SHEET_COL = 0, 1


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

        # Workbooks: only the chosen sheet is read (other sheets may reuse the
        # same column names for unrelated rows). Hidden for CSV files.
        self.sheet_combo = QComboBox(self)
        self.sheet_combo.currentTextChanged.connect(self._on_sheet_changed)

        self.character_combo = QComboBox(self)
        self.category_combo = QComboBox(self)
        self.dlgid_combo = QComboBox(self)

        form = QFormLayout()
        self._form = form
        form.addRow("Spreadsheet", path_row)
        form.addRow("Sheet", self.sheet_combo)
        form.setRowVisible(self.sheet_combo, False)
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
        layout.addWidget(self._build_category_mappings())
        layout.addWidget(self.status_label)
        layout.addLayout(button_row)

        self._load_existing_settings()

    def _load_existing_settings(self) -> None:
        project = None
        try:
            project = current_project()
        except ReaperUnavailableError as exc:
            self.status_label.setText(
                f"{exc}\nShowing your last-used spreadsheet settings for this machine; "
                "project-specific settings will apply once Reaper is connected."
            )

        # Project-specific settings (saved for THIS project) always win; a fresh
        # project with none yet falls back to the last-used settings on this
        # machine, so the dialog doesn't start blank every time.
        settings = load_project_settings(project) if project is not None else ProjectSettings()
        if not settings.spreadsheet_path:
            settings = load_global_settings()

        if settings.spreadsheet_path:
            self.path_field.setText(settings.spreadsheet_path)
            self._load_sheets(settings.spreadsheet_path, preferred=settings.sheet_name)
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
        self._load_sheets(path)
        self._load_columns(path)

    def _selected_sheet(self) -> str:
        return self.sheet_combo.currentText() if self._form.isRowVisible(self.sheet_combo) else ""

    def _load_sheets(self, path: str, preferred: str = "") -> None:
        """Fill the Sheet list for a workbook (preferring the saved sheet); hide it for CSV."""
        try:
            names = spreadsheet.sheet_names(path)
        except Exception as exc:
            logger.exception("Failed to list sheets")
            QMessageBox.critical(self, "Configure Spreadsheet", f"Couldn't read spreadsheet: {exc}")
            names = []
        self.sheet_combo.blockSignals(True)  # columns are loaded once, by the caller
        self.sheet_combo.clear()
        self.sheet_combo.addItems(names)
        if preferred in names:
            self.sheet_combo.setCurrentText(preferred)
        self.sheet_combo.blockSignals(False)
        self._form.setRowVisible(self.sheet_combo, bool(names))

    def _on_sheet_changed(self, _sheet: str) -> None:
        path = self.path_field.text()
        if not path:
            return
        previous = {c: c.currentText() for c in (self.character_combo, self.category_combo, self.dlgid_combo)}
        self._load_columns(path)
        for combo, value in previous.items():  # same layout on another sheet: keep the picks
            self._select_combo(combo, value)

    def _load_columns(self, path: str) -> None:
        try:
            self._df = spreadsheet.load_sheet(path, self._selected_sheet())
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

    # -- category mappings (machine-wide) ---------------------------------------

    def _build_category_mappings(self) -> QWidget:
        """Editor for marker name -> sheet category pairs."""
        box = QWidget(self)
        heading = QLabel("<b>Category mappings</b> (this computer, all projects)", box)
        explanation = QLabel(
            "A marker name that means a differently named sheet category, e.g. Grapple Light → Grapple "
            "Normal. The marker finds the sheet category; the DLG IDs, region folder and MISSING "
            "names always come from the sheet category.",
            box,
        )
        explanation.setWordWrap(True)

        self.mappings_table = QTableWidget(0, 2, box)
        self.mappings_table.setHorizontalHeaderLabels(["Marker name", "Sheet category"])
        self.mappings_table.verticalHeader().setVisible(False)
        header = self.mappings_table.horizontalHeader()
        header.setSectionResizeMode(_MARKER_COL, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(_SHEET_COL, QHeaderView.ResizeMode.Stretch)
        self.mappings_table.setMaximumHeight(130)
        for mapping in load_category_mappings():
            self._add_mapping_row(mapping)

        add_button = QPushButton("Add", box)
        add_button.clicked.connect(self._on_add_mapping)
        remove_button = QPushButton("Remove", box)
        remove_button.clicked.connect(self._remove_mapping)

        button_row = QHBoxLayout()
        button_row.addWidget(add_button)
        button_row.addStretch(1)
        button_row.addWidget(remove_button)

        column = QVBoxLayout(box)
        column.setContentsMargins(0, 8, 0, 0)
        column.addWidget(heading)
        column.addWidget(explanation)
        column.addWidget(self.mappings_table)
        column.addLayout(button_row)
        return box

    def _add_mapping_row(self, mapping: CategoryMapping) -> int:
        row = self.mappings_table.rowCount()
        self.mappings_table.insertRow(row)
        self.mappings_table.setItem(row, _MARKER_COL, QTableWidgetItem(mapping.marker))
        self.mappings_table.setItem(row, _SHEET_COL, QTableWidgetItem(mapping.sheet))
        return row

    def _on_add_mapping(self) -> None:
        row = self._add_mapping_row(CategoryMapping("", ""))
        self.mappings_table.setCurrentCell(row, _MARKER_COL)
        self.mappings_table.editItem(self.mappings_table.item(row, _MARKER_COL))

    def _remove_mapping(self) -> None:
        row = self.mappings_table.currentRow()
        if row >= 0:
            self.mappings_table.removeRow(row)

    def category_mappings(self) -> list[CategoryMapping]:
        """The table's rows as typed (blank rows included; saving cleans them)."""
        mappings = []
        for row in range(self.mappings_table.rowCount()):
            marker = self.mappings_table.item(row, _MARKER_COL)
            sheet = self.mappings_table.item(row, _SHEET_COL)
            mappings.append(CategoryMapping(marker.text() if marker else "", sheet.text() if sheet else ""))
        return mappings

    # -- save ----------------------------------------------------------------

    def _on_save(self) -> None:
        # Machine-wide, independent of the project: saved even if the rest can't be.
        save_category_mappings(clean_category_mappings(self.category_mappings()))

        if self._df is None:
            QMessageBox.warning(self, "Configure Spreadsheet", "Pick a spreadsheet first.")
            return

        settings = ProjectSettings(
            spreadsheet_path=self.path_field.text(),
            sheet_name=self._selected_sheet(),
            character_col=self.character_combo.currentText(),
            category_col=self.category_combo.currentText(),
            dlgid_col=self.dlgid_combo.currentText(),
        )
        try:
            project = current_project()
        except ReaperUnavailableError as exc:
            # Keep the choice as this machine's last-used settings so it isn't
            # lost; it's offered again next time this dialog opens.
            save_global_settings(settings)
            QMessageBox.critical(
                self,
                "Configure Spreadsheet",
                "Couldn't save these settings to the Reaper project because Reaper "
                f"isn't reachable:\n\n{exc}\n\n"
                "They've been kept as this computer's last-used settings; open this "
                "window again and Save once Reaper is connected.",
            )
            return

        settings.last_character = load_project_settings(project).last_character
        save_project_settings(project, settings)
        save_global_settings(settings)
        self.accept()
