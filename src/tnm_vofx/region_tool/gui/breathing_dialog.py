"""The floating, always-on-top Breathing dialog (breath / effort / transition) shown over Reaper.

Opened by the tnm_trigger_breathing_tool Reaper action. Runs on the Qt main
thread, so it's safe to call reapy directly here. Naming rules: breathing.py.
"""

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from tnm_vofx.region_tool import breathing, reaper_actions, spreadsheet
from tnm_vofx.region_tool.breathing_custom import BreathingCustom, load_breathing_custom
from tnm_vofx.region_tool.gui.autocomplete_widget import AutocompleteField
from tnm_vofx.region_tool.reaper_client import ReaperUnavailableError, current_project
from tnm_vofx.region_tool.settings import (
    PRE_EXISTING_BREATHING,
    load_pre_existing,
    load_project_settings,
    pre_existing_key,
    remember_pre_existing,
    save_project_settings,
)
from tnm_vofx.theming.icons import phosphor_icon

logger = logging.getLogger("tnm_vofx.region_tool.gui.breathing_dialog")

_BREATH_DIRECTIONS = (
    ("All In", breathing.ALL_IN),
    ("All Out", breathing.ALL_OUT),
    ("Combo, first is In", breathing.COMBO_IN_FIRST),
    ("Combo, first is Out", breathing.COMBO_OUT_FIRST),
)
_TRANSITION_DIRECTIONS = (
    ("All Inhale", breathing.ALL_IN),
    ("All Exhale", breathing.ALL_OUT),
)


class BreathingDialog(QDialog):
    def __init__(self, open_ingestion_dialog_callback, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Breathing")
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
        self._marker: str | None = None
        self._custom = BreathingCustom()  # categories etc. added to this project (saved in the .rpp)
        self._pre_existing: dict[str, int] = {}  # this project's saved counts (see settings.py)

        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)

        # Standard / Xeno / Stealth Xeno / Guardian: each has its own modes and categories.
        self.type_combo = QComboBox(self)
        self.type_combo.addItems(breathing.CREATURES)
        self.type_combo.currentTextChanged.connect(self._on_type_changed)

        self.mode_combo = QComboBox(self)
        self.mode_combo.addItems(breathing.MODES)
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)

        self.character_field = AutocompleteField("Character")
        self.category_field = AutocompleteField("Category")
        self.character_field.line_edit.textChanged.connect(self._show_saved_pre_existing)
        self.category_field.line_edit.textChanged.connect(self._show_saved_pre_existing)

        # Breath/Effort only: files _01.._N per direction were already made outside this session.
        self.pre_existing_spin = QSpinBox(self)
        self.pre_existing_spin.setRange(0, 9999)
        self.pre_existing_spin.setToolTip(
            "How many files for this category and character were already made outside this "
            "session, for each direction. Numbering continues after them."
        )
        self.pre_existing_row = QWidget(self)
        pre_existing_layout = QHBoxLayout(self.pre_existing_row)
        pre_existing_layout.setContentsMargins(0, 0, 0, 0)
        pre_existing_layout.addWidget(QLabel("Pre-existing", self.pre_existing_row))
        pre_existing_layout.addWidget(self.pre_existing_spin)
        pre_existing_layout.addStretch(1)

        self.direction_combo = QComboBox(self)

        # Transitions only: how the selection is split into sets (01A, 01B, ... 02A, ...).
        self.sets_spin = QSpinBox(self)
        self.sets_spin.setRange(1, 99)
        self.per_set_spin = QSpinBox(self)
        self.per_set_spin.setRange(1, 26)
        self.per_set_spin.setValue(4)
        self.sets_row = QWidget(self)
        sets_layout = QHBoxLayout(self.sets_row)
        sets_layout.setContentsMargins(0, 0, 0, 0)
        sets_layout.addWidget(QLabel("Sets", self.sets_row))
        sets_layout.addWidget(self.sets_spin)
        sets_layout.addSpacing(12)
        sets_layout.addWidget(QLabel("Items per set", self.sets_row))
        sets_layout.addWidget(self.per_set_spin)
        sets_layout.addStretch(1)
        self.sets_hint = QLabel("The last set takes whatever items remain.", self)
        self.sets_hint.setWordWrap(True)

        form = QFormLayout()
        self._form = form
        form.addRow("Type", self.type_combo)
        form.addRow("Mode", self.mode_combo)
        form.addRow("Direction", self.direction_combo)

        self.settings_button = QPushButton(self)
        self.settings_button.setIcon(phosphor_icon("gear-six"))
        self.settings_button.setToolTip("Configure spreadsheet")
        self.settings_button.clicked.connect(self._open_ingestion_dialog)

        self.categories_button = QPushButton("Categories...", self)
        self.categories_button.setToolTip("Add Standard categories and health words to this project")
        self.categories_button.clicked.connect(self._open_category_editor)

        self.confirm_button = QPushButton("Create Regions", self)
        self.confirm_button.setObjectName("primary")
        self.confirm_button.clicked.connect(self._on_confirm)

        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.clicked.connect(self.reject)

        button_row = QHBoxLayout()
        button_row.addWidget(self.settings_button)
        button_row.addWidget(self.categories_button)
        button_row.addStretch(1)
        button_row.addWidget(self.cancel_button)
        button_row.addWidget(self.confirm_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.status_label)
        layout.addLayout(form)
        layout.addWidget(self.character_field)
        layout.addWidget(self.category_field)
        layout.addWidget(self.pre_existing_row)
        layout.addWidget(self.sets_row)
        layout.addWidget(self.sets_hint)
        layout.addLayout(button_row)

        self.setMinimumWidth(360)
        self._on_mode_changed(self.mode_combo.currentText())

    # -- opening -------------------------------------------------------------

    def open_for_current_project(self) -> None:
        """Called by the trigger: loads live project/settings/spreadsheet state, then shows."""
        if self._load():
            self._set_inputs_enabled(True)
            self.status_label.setText("")
            self.character_field.set_value(self._settings.last_character)
            self._on_mode_changed(self.mode_combo.currentText())
        else:
            self._set_inputs_enabled(False)
        # Editing categories only needs the project, not the spreadsheet.
        self.categories_button.setEnabled(self._project is not None)
        self.show()
        self.raise_()
        self.activateWindow()

    def _load(self) -> bool:
        try:
            self._project = current_project()
        except ReaperUnavailableError as exc:
            self._project = None
            self.status_label.setText(str(exc))
            return False
        self._custom = load_breathing_custom(self._project)
        self._pre_existing = load_pre_existing(self._project)

        self._settings = load_project_settings(self._project)
        if not self._settings.is_configured():
            self.status_label.setText(
                "No spreadsheet configured for this project yet (it provides the Character list). "
                "Click the gear icon to set one up."
            )
            return False
        try:
            self._sheet = spreadsheet.load_sheet(self._settings.spreadsheet_path, self._settings.sheet_name)
        except Exception as exc:
            logger.exception("Failed to load spreadsheet")
            self.status_label.setText(f"Couldn't load spreadsheet: {exc}")
            return False
        self.character_field.set_candidates(spreadsheet.unique_values(self._sheet, self._settings.character_col))

        try:
            self._marker = reaper_actions.marker_before_selection(self._project)
        except Exception:  # a suggestion is optional; never block the dialog over it
            logger.warning("Couldn't read markers for the category suggestion", exc_info=True)
            self._marker = None
        return True

    def _set_inputs_enabled(self, enabled: bool) -> None:
        for widget in (
            self.type_combo,
            self.mode_combo,
            self.direction_combo,
            self.character_field,
            self.category_field,
            self.pre_existing_row,
            self.sets_row,
            self.confirm_button,
        ):
            widget.setEnabled(enabled)

    # -- pre-existing --------------------------------------------------------

    def _pre_existing_key(self) -> str | None:
        """Key for the category (Breath/Effort) and character now entered; None if there's no such category."""
        mode = self.mode_combo.currentText()
        if mode == breathing.TRANSITION:
            return None
        category = breathing.find_category(mode, self.category_field.value(), self._custom, self._creature())
        if category is None:
            return None
        return pre_existing_key(PRE_EXISTING_BREATHING, self.character_field.value(), category.key)

    def _show_saved_pre_existing(self, _text: str = "") -> None:
        key = self._pre_existing_key()
        self.pre_existing_spin.setValue(self._pre_existing.get(key, 0) if key else 0)

    # -- type and mode -------------------------------------------------------

    def _creature(self) -> str:
        return self.type_combo.currentText()

    def _on_type_changed(self, creature: str) -> None:
        """Each type has its own modes; keep the mode if the new type has it too."""
        mode = self.mode_combo.currentText()
        modes = breathing.modes_for(creature)
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        self.mode_combo.addItems(modes)
        if mode in modes:
            self.mode_combo.setCurrentText(mode)
        self.mode_combo.blockSignals(False)
        self._on_mode_changed(self.mode_combo.currentText())

    def _on_mode_changed(self, mode: str) -> None:
        """Each mode has its own categories and direction choices; re-suggest the category from the marker."""
        creature = self._creature()
        names = breathing.labels_for(mode, self._custom, creature)
        # Old names ("Healthy Jog") find "Healthy Medium".
        aliases = breathing.search_aliases(mode, self._custom, creature)
        self.category_field.set_candidates(names, aliases)
        suggestion = reaper_actions.suggest_from_marker(self._marker, names, aliases)
        logger.info("Breathing category suggestion (%s %s) from marker %r: %r", creature, mode, self._marker, suggestion)
        # A lone category (Guardian) needs no picking.
        self.category_field.set_value(names[0] if len(names) == 1 else suggestion)

        is_transition = mode == breathing.TRANSITION
        self.direction_combo.clear()
        for label, choice in _TRANSITION_DIRECTIONS if is_transition else _BREATH_DIRECTIONS:
            self.direction_combo.addItem(label, choice)
        self._form.setRowVisible(self.direction_combo, mode != breathing.TIC)  # tics have no in/out
        self.sets_row.setVisible(is_transition)
        self.sets_hint.setVisible(is_transition)
        self.pre_existing_row.setVisible(not is_transition)
        self._show_saved_pre_existing()

    # -- category editor -----------------------------------------------------

    def _open_category_editor(self) -> None:
        from tnm_vofx.region_tool.gui.breathing_categories_dialog import (
            BreathingCategoriesDialog,
        )

        if self._project is None:
            return
        try:
            region_names = [region.name for region in reaper_actions.read_existing_regions(self._project)]
        except Exception:  # renaming existing regions is optional; editing still works without it
            logger.warning("Couldn't read regions for the category editor", exc_info=True)
            region_names = None
        editor = BreathingCategoriesDialog(self._project, self._custom, region_names, self)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return
        self._custom = editor.custom
        typed = self.category_field.value()
        mode, creature = self.mode_combo.currentText(), self._creature()
        self.category_field.set_candidates(
            breathing.labels_for(mode, self._custom, creature),
            breathing.search_aliases(mode, self._custom, creature),
        )
        self.category_field.set_value(typed)

    # -- confirm -------------------------------------------------------------

    def _on_confirm(self) -> None:
        mode = self.mode_combo.currentText()
        character = self.character_field.value().strip()
        category_name = self.category_field.value().strip()
        if not character or not category_name:
            QMessageBox.warning(self, "Breathing", "Pick both a Character and a Category.")
            return
        creature = self._creature()
        category = breathing.find_category(mode, category_name, self._custom, creature)
        if category is None:
            kind = mode if creature == breathing.STANDARD else f"{creature} {mode}"
            QMessageBox.warning(self, "Breathing", f'"{category_name}" isn\'t a {kind} category. Pick one from the list.')
            return
        if character not in spreadsheet.unique_values(self._sheet, self._settings.character_col):
            answer = QMessageBox.question(
                self,
                "Breathing",
                f'Character "{character}" isn\'t in the spreadsheet.\n\nCreate the regions anyway?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        pre_existing = 0 if mode == breathing.TRANSITION else self.pre_existing_spin.value()
        try:
            result = breathing.run_breathing(
                self._project,
                category,
                character,
                self.direction_combo.currentData(),
                sets=self.sets_spin.value(),
                per_set=self.per_set_spin.value(),
                pre_existing=pre_existing,
            )
        except breathing.BreathingError as exc:
            QMessageBox.warning(self, "Breathing", str(exc))
            return
        except Exception as exc:
            logger.exception("Breathing region creation failed")
            QMessageBox.critical(self, "Breathing", f"Failed to create regions: {exc}")
            return

        if not result.selected:
            QMessageBox.information(self, "Breathing", "No unmuted items are selected, so no regions were created.")
            return

        self._settings.last_character = character
        save_project_settings(self._project, self._settings)
        if mode != breathing.TRANSITION:
            key = pre_existing_key(PRE_EXISTING_BREATHING, character, category.key)
            remember_pre_existing(self._project, self._pre_existing, key, pre_existing)

        skipped = (
            f"{result.already_named_items} selected item(s) already had a region in this category "
            "and were skipped."
            if result.already_named_items
            else ""
        )
        if result.regions:
            first, last = result.names[0].rpartition("/")[2], result.names[-1].rpartition("/")[2]
            span = first if first == last else f"{first}\nto {last}"
            message = f"Created {len(result.regions)} region(s) in {category.full_path(character)}:\n\n{span}"
            if skipped:
                message += f"\n\n{skipped}"
        else:
            message = f"No regions were created. {skipped}"
        if result.overlapping_pre_existing:
            overlap = result.overlapping_pre_existing
            shown = ", ".join(overlap[:10]) + (f" and {len(overlap) - 10} more" if len(overlap) > 10 else "")
            message += (
                f"\n\nWarning: Pre-existing is {pre_existing}, but the session already has regions numbered "
                f"within 1 to {pre_existing}, which overlap the pre-existing files: {shown}"
            )
        QMessageBox.information(self, "Breathing", message)
        self.accept()
