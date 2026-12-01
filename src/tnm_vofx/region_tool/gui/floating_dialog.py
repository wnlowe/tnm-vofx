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
    QSpinBox,
    QVBoxLayout,
)

from tnm_vofx.region_tool import reaper_actions, spreadsheet
from tnm_vofx.region_tool.gui.autocomplete_widget import AutocompleteField
from tnm_vofx.region_tool.reaper_client import ReaperUnavailableError, current_project
from tnm_vofx.region_tool.settings import (
    PRE_EXISTING_REGIONS,
    load_category_mappings,
    load_folder_words,
    load_pre_existing,
    load_project_settings,
    mapping_for,
    marker_aliases,
    naming_category,
    pre_existing_key,
    remember_pre_existing,
    save_project_settings,
)
from tnm_vofx.theming.icons import phosphor_icon

logger = logging.getLogger("tnm_vofx.region_tool.gui.floating_dialog")


def _shorten(ids: list[str], limit: int = 20) -> str:
    """The first `limit` IDs, comma-separated, then "and N more"."""
    shown = ", ".join(ids[:limit])
    return shown + (f" and {len(ids) - limit} more" if len(ids) > limit else "")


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
        self._mappings = []
        self._pre_existing: dict[str, int] = {}  # this project's saved counts (see settings.py)

        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)

        self.character_field = AutocompleteField("Character")
        self.category_field = AutocompleteField("Category")
        self.category_field.line_edit.textChanged.connect(self._update_mapping_note)
        self.character_field.line_edit.textChanged.connect(self._show_saved_pre_existing)
        self.category_field.line_edit.textChanged.connect(self._show_saved_pre_existing)

        # Shown when the category has a mapping: which name the region folder comes from.
        self.mapping_note = QLabel(self)
        self.mapping_note.setWordWrap(True)
        self.mapping_note.setVisible(False)

        # DLG IDs already made outside this session: the first N in sheet order are skipped.
        self.pre_existing_spin = QSpinBox(self)
        self.pre_existing_spin.setRange(0, 9999)
        self.pre_existing_spin.setToolTip(
            "How many DLG IDs for this Character and Category were already made outside this "
            "session. That many are skipped, counting from the top of the spreadsheet."
        )
        pre_existing_row = QHBoxLayout()
        pre_existing_row.addWidget(QLabel("Pre-existing", self))
        pre_existing_row.addWidget(self.pre_existing_spin)
        pre_existing_row.addStretch(1)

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
        layout.addWidget(self.mapping_note)
        layout.addLayout(pre_existing_row)
        layout.addLayout(button_row)

        self.setMinimumWidth(320)

    def open_for_current_project(self) -> None:
        """Called right before show(): loads live project/settings/spreadsheet state."""
        try:
            self._project = current_project()
        except ReaperUnavailableError as exc:
            self.status_label.setText(str(exc))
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
            self._sheet = spreadsheet.load_sheet(self._settings.spreadsheet_path, self._settings.sheet_name)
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
        self._pre_existing = load_pre_existing(self._project)
        self.character_field.set_candidates(spreadsheet.unique_values(self._sheet, self._settings.character_col))
        categories = spreadsheet.unique_values(self._sheet, self._settings.category_col)
        self._mappings = load_category_mappings()
        self.category_field.set_candidates(categories, marker_aliases(self._mappings))
        self.character_field.set_value(self._settings.last_character)
        self.category_field.set_value(self._suggested_category(categories))

        self.show()
        self.raise_()
        self.activateWindow()

    def _suggested_category(self, categories: list[str]) -> str:
        """Top fuzzy match for the name of the closest marker at or before the first selected item ('' if none)."""
        try:
            marker = reaper_actions.marker_before_selection(self._project)
        except Exception:  # a suggestion is optional; never block the dialog over it
            logger.warning("Couldn't read markers for the category suggestion", exc_info=True)
            return ""
        suggestion = reaper_actions.suggest_from_marker(marker, categories, marker_aliases(self._mappings))
        logger.info("Category suggestion from marker %r: %r", marker, suggestion)
        return suggestion

    def _update_mapping_note(self, category: str) -> None:
        mapping = mapping_for(category, self._mappings)
        if mapping is None:
            self.mapping_note.setVisible(False)
            return
        prefix = reaper_actions.category_prefix(mapping.folder_name, load_folder_words())
        self.mapping_note.setText(
            f'Mapped from marker "{mapping.marker}": DLG IDs from "{mapping.sheet}", '
            f"regions named {prefix}/..."
        )
        self.mapping_note.setVisible(True)

    def _pre_existing_key(self) -> str:
        return pre_existing_key(PRE_EXISTING_REGIONS, self.character_field.value(), self.category_field.value())

    def _show_saved_pre_existing(self, _text: str = "") -> None:
        """The count saved for the Character+Category now entered (0 if none)."""
        self.pre_existing_spin.setValue(self._pre_existing.get(self._pre_existing_key(), 0))

    def _set_inputs_enabled(self, enabled: bool) -> None:
        self.character_field.setEnabled(enabled)
        self.category_field.setEnabled(enabled)
        self.pre_existing_spin.setEnabled(enabled)
        self.confirm_button.setEnabled(enabled)

    def _on_confirm(self) -> None:
        character = self.character_field.value().strip()
        category = self.category_field.value().strip()
        if not character or not category:
            QMessageBox.warning(self, "Name Regions", "Pick both a Character and a Category.")
            return

        folder_words = load_folder_words()
        # A mapped category names its regions after the marker or sheet name, as the mapping says.
        name = naming_category(category, self._mappings)

        # The category becomes part of every region name, so a typo would quietly
        # produce "<typo>/MISSING_..._1"...: confirm values that aren't in the sheet.
        unknown = [
            f'{label} "{value}"'
            for label, value, column in (
                ("Character", character, self._settings.character_col),
                ("Category", category, self._settings.category_col),
            )
            if value not in spreadsheet.unique_values(self._sheet, column)
        ]
        if unknown:
            answer = QMessageBox.question(
                self,
                "Name Regions",
                f"{' and '.join(unknown)} isn't in the spreadsheet, so every region would be named "
                f"{reaper_actions.category_prefix(name, folder_words)}/"
                f"{reaper_actions.missing_stem(character, name)}_n.\n\nCreate the regions anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        dlgids = spreadsheet.filter_exact(
            self._sheet,
            character_col=self._settings.character_col,
            category_col=self._settings.category_col,
            dlgid_col=self._settings.dlgid_col,
            character=character,
            category=category,
        )

        pre_existing = self.pre_existing_spin.value()
        try:
            result = reaper_actions.run_region_naming(
                self._project, character, name, dlgids, folder_words, pre_existing=pre_existing
            )
        except Exception as exc:
            logger.exception("Region creation failed")
            QMessageBox.critical(self, "Name Regions", f"Failed to create regions: {exc}")
            return

        if not result.selected:
            QMessageBox.information(self, "Name Regions", "No unmuted items are selected, so no regions were created.")
            return

        self._settings.last_character = character
        save_project_settings(self._project, self._settings)
        remember_pre_existing(self._project, self._pre_existing, self._pre_existing_key(), pre_existing)

        if result.regions:
            message = f"Created {len(result.regions)} region(s)."
        else:
            message = "No regions were created."
        if result.already_named_items:
            message += (
                f"\n{result.already_named_items} selected item(s) already had a region for this category "
                "and were skipped."
            )
        if result.ids_pre_existing:
            message += f"\nSkipped (pre-existing): {_shorten(result.ids_pre_existing)}"
        if result.ids_in_session:
            message += f"\nSkipped (already in the session): {_shorten(result.ids_in_session)}"
        if result.missing:
            last = result.first_missing + result.missing - 1
            stem = reaper_actions.missing_stem(character, name)
            names = f"{stem}_{last}" if result.missing == 1 else f"{stem}_{result.first_missing} to {stem}_{last}"
            message += f"\n{result.missing} had no DLG ID left in the spreadsheet and were named {names}."
        if result.unused_dlgids:
            message += f"\n{result.unused_dlgids} DLG ID(s) for this Character and Category weren't used."
        QMessageBox.information(self, "Name Regions", message)

        self.accept()
