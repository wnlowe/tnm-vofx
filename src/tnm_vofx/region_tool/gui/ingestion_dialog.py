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
    QListWidget,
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
    DEFAULT_FOLDER_WORDS,
    FOLDER_FROM_MARKER,
    FOLDER_FROM_SHEET,
    CategoryMapping,
    ProjectSettings,
    clean_category_mappings,
    clean_folder_words,
    load_category_mappings,
    load_folder_words,
    load_global_settings,
    load_project_settings,
    save_category_mappings,
    save_folder_words,
    save_global_settings,
    save_project_settings,
)

logger = logging.getLogger("tnm_vofx.region_tool.gui.ingestion_dialog")

# Category mapping table columns, and the "Folder from" choices (label, stored value).
_MARKER_COL, _SHEET_COL, _FOLDER_COL = 0, 1, 2
_FOLDER_CHOICES = (("Marker name", FOLDER_FROM_MARKER), ("Sheet category", FOLDER_FROM_SHEET))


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
        layout.addWidget(self._build_folder_words())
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

    # -- folder words (machine-wide) ------------------------------------------

    def _build_folder_words(self) -> QWidget:
        """Editor for the folder-word list: Add, Remove, and Up/Down (order matters: first match wins)."""
        box = QWidget(self)
        heading = QLabel("<b>Folder words</b> (this computer, all projects)", box)
        explanation = QLabel(
            "A category containing one of these words gets its own folder in the region name, "
            'e.g. with "Mantle": HeavyMantleExit → Mantle/HeavyExit/DLG_001. '
            "If a category contains several, the highest in the list is used.",
            box,
        )
        explanation.setWordWrap(True)

        self.folder_words_list = QListWidget(box)
        self.folder_words_list.setMaximumHeight(110)
        self.folder_words_list.addItems(load_folder_words())

        self.new_word_field = QLineEdit(box)
        self.new_word_field.setPlaceholderText("New word, e.g. Vault")
        self.new_word_field.returnPressed.connect(self._add_folder_word)
        add_button = QPushButton("Add", box)
        add_button.clicked.connect(self._add_folder_word)
        remove_button = QPushButton("Remove", box)
        remove_button.clicked.connect(self._remove_folder_word)
        up_button = QPushButton("Move Up", box)
        up_button.clicked.connect(lambda: self._move_folder_word(-1))
        down_button = QPushButton("Move Down", box)
        down_button.clicked.connect(lambda: self._move_folder_word(1))
        restore_button = QPushButton("Restore Defaults", box)
        restore_button.setToolTip("Put back the built-in list (takes effect when you Save)")
        restore_button.clicked.connect(self._restore_default_folder_words)

        add_row = QHBoxLayout()
        add_row.addWidget(self.new_word_field, 1)
        add_row.addWidget(add_button)
        order_row = QHBoxLayout()
        order_row.addWidget(up_button)
        order_row.addWidget(down_button)
        order_row.addWidget(restore_button)
        order_row.addStretch(1)
        order_row.addWidget(remove_button)

        column = QVBoxLayout(box)
        column.setContentsMargins(0, 8, 0, 0)
        column.addWidget(heading)
        column.addWidget(explanation)
        column.addWidget(self.folder_words_list)
        column.addLayout(order_row)
        column.addLayout(add_row)
        return box

    def folder_words(self) -> list[str]:
        return [self.folder_words_list.item(i).text() for i in range(self.folder_words_list.count())]

    def _add_folder_word(self) -> None:
        word = self.new_word_field.text().strip()
        if not word:
            return
        if "/" in word:
            QMessageBox.warning(self, "Folder words", 'A folder word can\'t contain "/".')
            return
        if word.lower() in (w.lower() for w in self.folder_words()):
            QMessageBox.information(self, "Folder words", f'"{word}" is already in the list.')
            return
        self.folder_words_list.addItem(word)
        self.folder_words_list.setCurrentRow(self.folder_words_list.count() - 1)
        self.new_word_field.clear()

    def _remove_folder_word(self) -> None:
        row = self.folder_words_list.currentRow()
        if row >= 0:
            self.folder_words_list.takeItem(row)

    def _move_folder_word(self, step: int) -> None:
        row = self.folder_words_list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.folder_words_list.count():
            return
        item = self.folder_words_list.takeItem(row)
        self.folder_words_list.insertItem(target, item)
        self.folder_words_list.setCurrentRow(target)

    def _restore_default_folder_words(self) -> None:
        if self.folder_words() == list(DEFAULT_FOLDER_WORDS):
            return
        answer = QMessageBox.question(
            self,
            "Folder words",
            "Replace this computer's folder-word list with the built-in default list?\n\n"
            "Nothing is saved until you click Save.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.folder_words_list.clear()
            self.folder_words_list.addItems(DEFAULT_FOLDER_WORDS)

    # -- category mappings (machine-wide) ---------------------------------------

    def _build_category_mappings(self) -> QWidget:
        """Editor for marker name -> sheet category pairs, each with where its region folder comes from."""
        box = QWidget(self)
        heading = QLabel("<b>Category mappings</b> (this computer, all projects)", box)
        explanation = QLabel(
            "A marker name that means a differently named sheet category, e.g. Grapple Light → Grapple "
            "Normal. The marker finds the sheet category and the DLG IDs come from the sheet. "
            '"Folder from" picks which name the region folder and MISSING names are built from.',
            box,
        )
        explanation.setWordWrap(True)

        self.mappings_table = QTableWidget(0, 3, box)
        self.mappings_table.setHorizontalHeaderLabels(["Marker name", "Sheet category", "Folder from"])
        self.mappings_table.verticalHeader().setVisible(False)
        header = self.mappings_table.horizontalHeader()
        header.setSectionResizeMode(_MARKER_COL, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(_SHEET_COL, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(_FOLDER_COL, QHeaderView.ResizeMode.ResizeToContents)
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
        folder_combo = QComboBox(self.mappings_table)
        for label, value in _FOLDER_CHOICES:
            folder_combo.addItem(label, value)
        folder_combo.setCurrentIndex(max(folder_combo.findData(mapping.folder_from), 0))
        self.mappings_table.setCellWidget(row, _FOLDER_COL, folder_combo)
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
            folder_combo = self.mappings_table.cellWidget(row, _FOLDER_COL)
            mappings.append(
                CategoryMapping(
                    marker.text() if marker else "",
                    sheet.text() if sheet else "",
                    folder_combo.currentData() if folder_combo else FOLDER_FROM_MARKER,
                )
            )
        return mappings

    # -- save ----------------------------------------------------------------

    def _on_save(self) -> None:
        # Machine-wide, independent of the project: saved even if the rest can't be.
        save_folder_words(clean_folder_words(self.folder_words()))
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
