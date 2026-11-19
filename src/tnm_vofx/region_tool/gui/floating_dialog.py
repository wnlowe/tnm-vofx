"""The floating, always-on-top Character/Category dialog shown over Reaper.

Runs entirely on the Qt main thread (it's shown via TriggerBridge's queued
signal), so it's safe to call reapy directly here.
"""

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from tnm_vofx.region_tool import reaper_actions, spreadsheet
from tnm_vofx.region_tool.gui.autocomplete_widget import AutocompleteField
from tnm_vofx.region_tool.reaper_client import ReaperUnavailableError, current_project
from tnm_vofx.region_tool.settings import load_project_settings, save_project_settings
from tnm_vofx.theming.icons import phosphor_icon

logger = logging.getLogger("tnm_vofx.region_tool.gui.floating_dialog")


class FloatingDialog(QDialog):
    def __init__(self, open_ingestion_dialog_callback, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Name Regions")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.CustomizeWindowHint
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self._open_ingestion_dialog = open_ingestion_dialog_callback
        self._project = None
        self._sheet = None
        self._settings = None

        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)

        self.character_field = AutocompleteField("Character")
        self.category_field = AutocompleteField("Category")

        self.settings_button = QPushButton(self)
        self.settings_button.setIcon(phosphor_icon("gear-six"))
        self.settings_button.setToolTip("Configure spreadsheet")
        self.settings_button.clicked.connect(self._open_ingestion_dialog)

        self.confirm_button = QPushButton("Create Regions", self)
        self.confirm_button.setObjectName("primary")
        self.confirm_button.clicked.connect(self._on_confirm)

        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.clicked.connect(self.reject)

        button_row = QHBoxLayout()
        button_row.addWidget(self.settings_button)
        button_row.addStretch(1)
        button_row.addWidget(self.cancel_button)
        button_row.addWidget(self.confirm_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.status_label)
        layout.addWidget(self.character_field)
        layout.addWidget(self.category_field)
        layout.addLayout(button_row)

        self.setMinimumWidth(320)

    def open_for_current_project(self) -> None:
        """Called right before show(): loads live project/settings/spreadsheet state."""
        try:
            self._project = current_project()
        except ReaperUnavailableError:
            self.status_label.setText("Reaper is not reachable. Make sure it's running.")
            self._set_inputs_enabled(False)
            self.show()
            self.raise_()
            self.activateWindow()
            return

        self._settings = load_project_settings(self._project)
        if not self._settings.is_configured():
            self.status_label.setText(
                "No spreadsheet configured for this project yet. Click the gear icon to set one up."
            )
            self._set_inputs_enabled(False)
            self.show()
            self.raise_()
            self.activateWindow()
            return

        try:
            self._sheet = spreadsheet.load_sheet(self._settings.spreadsheet_path)
        except Exception as exc:
            logger.exception("Failed to load spreadsheet")
            self.status_label.setText(f"Couldn't load spreadsheet: {exc}")
            self._set_inputs_enabled(False)
            self.show()
            self.raise_()
            self.activateWindow()
            return

        self._set_inputs_enabled(True)
        self.status_label.setText("")
        self.character_field.set_candidates(
            spreadsheet.unique_values(self._sheet, self._settings.character_col)
        )
        self.category_field.set_candidates(
            spreadsheet.unique_values(self._sheet, self._settings.category_col)
        )
        self.character_field.set_value(self._settings.last_character)
        self.category_field.set_value("")

        self.show()
        self.raise_()
        self.activateWindow()

    def _set_inputs_enabled(self, enabled: bool) -> None:
        self.character_field.setEnabled(enabled)
        self.category_field.setEnabled(enabled)
        self.confirm_button.setEnabled(enabled)

    def _on_confirm(self) -> None:
        character = self.character_field.value().strip()
        category = self.category_field.value().strip()
        if not character or not category:
            QMessageBox.warning(self, "Name Regions", "Pick both a Character and a Category.")
            return

        dlgids = spreadsheet.filter_exact(
            self._sheet,
            character_col=self._settings.character_col,
            category_col=self._settings.category_col,
            dlgid_col=self._settings.dlgid_col,
            character=character,
            category=category,
        )

        try:
            regions = reaper_actions.run_region_naming(self._project, dlgids)
        except Exception as exc:
            logger.exception("Region creation failed")
            QMessageBox.critical(self, "Name Regions", f"Failed to create regions: {exc}")
            return

        self._settings.last_character = character
        save_project_settings(self._project, self._settings)

        n_selected_unmuted = len(reaper_actions.get_unmuted_selected_items_sorted(self._project))
        leftover_items = max(0, n_selected_unmuted - len(regions))
        message = f"Created {len(regions)} region(s)."
        if leftover_items:
            message += f" {leftover_items} selected item(s) had no matching row and were left unnamed."
        QMessageBox.information(self, "Name Regions", message)

        self.accept()
