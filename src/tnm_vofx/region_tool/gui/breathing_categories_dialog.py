"""Breathing category editor: the folder tree under BREATHING, plus the health words.

Opened from the Breathing dialog. Built-in folders, categories and the four core
health words are shown but locked; anything added here can be renamed or
removed. Nothing is written until Save: then the set goes into the project
(.rpp), and existing regions the person chose to rename are renamed.
Rules and storage: breathing_custom.py.
"""

import copy
import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool import breathing_custom as bc
from tnm_vofx.region_tool import reaper_actions
from tnm_vofx.region_tool.breathing import BreathingError, HealthWord
from tnm_vofx.theming.colors import GRAY_MID

logger = logging.getLogger("tnm_vofx.region_tool.gui.breathing_categories_dialog")

_TITLE = "Breathing Categories"
_ROLE = Qt.ItemDataRole.UserRole
_LOCKED = QBrush(QColor(GRAY_MID))  # built-in entries
_PATTERNS = (
    ("Inhale/Exhale before the character  (_Inhale_CROSS_01A)", False),
    ("in/out after the character  (_CROSS_in_01A)", True),
)


def example_file_name(category: b.BreathingCategory) -> str:
    number = "01A" if category.mode == b.TRANSITION else "01"
    return f"{category.stem('CROSS', b.IN)}{number}"


class CategoryEditor(QDialog):
    """Add one category (or one per ticked health word), or edit an added one."""

    def __init__(self, custom: bc.BreathingCustom, folder: str, existing: bc.CustomCategory | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Category" if existing else "Add Category")
        self._custom = custom
        self._folder = existing.folder if existing else folder
        self._existing = existing
        self._kind_edited = existing is not None
        self.categories: list[bc.CustomCategory] = []

        self.mode_combo = QComboBox(self)
        self.mode_combo.addItems(b.MODES)
        self.name_edit = QLineEdit(self)
        self.per_health_check = QCheckBox("One category per health word (named <health word> <name>)", self)
        self.health_combo = QComboBox(self)
        self.health_list = QListWidget(self)
        self.health_list.setMaximumHeight(120)
        for word in custom.all_health_words():
            self.health_combo.addItem(word.name)
            item = QListWidgetItem(word.name, self.health_list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
        self.kind_label = QLabel(self)
        self.kind_edit = QLineEdit(self)
        self.pattern_label = QLabel("In/out in the name", self)
        self.pattern_combo = QComboBox(self)
        for label, value in _PATTERNS:
            self.pattern_combo.addItem(label, value)
        self.preview = QLabel(self)
        self.preview.setWordWrap(True)
        self.preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        form = QFormLayout()
        form.addRow("Folder", QLabel(f"{b.TOP_FOLDER}/{self._folder}", self))
        form.addRow("Mode", self.mode_combo)
        form.addRow("Name", self.name_edit)
        form.addRow("", self.per_health_check)
        form.addRow("Health word", self.health_combo)
        form.addRow("Health words", self.health_list)
        form.addRow(self.kind_label, self.kind_edit)
        form.addRow(self.pattern_label, self.pattern_combo)
        self._form = form

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.preview)
        layout.addWidget(buttons)
        self.setMinimumWidth(480)

        if existing:
            self.mode_combo.setCurrentText(existing.mode)
            self.name_edit.setText(existing.name)
            self.health_combo.setCurrentText(existing.health)
            self.kind_edit.setText(existing.kind)
            self.pattern_combo.setCurrentIndex(1 if existing.in_out_after_character else 0)
            self.per_health_check.hide()
        else:
            self.mode_combo.setCurrentText(custom.default_mode(folder))

        self.mode_combo.currentTextChanged.connect(self._refresh)
        self.name_edit.textEdited.connect(self._on_name_edited)
        self.kind_edit.textEdited.connect(self._on_kind_edited)
        self.per_health_check.toggled.connect(self._refresh)
        self.health_combo.currentTextChanged.connect(self._on_name_edited)
        self.health_list.itemChanged.connect(self._refresh)
        self.pattern_combo.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _is_transition(self) -> bool:
        return self.mode_combo.currentText() == b.TRANSITION

    def _on_name_edited(self, *_args) -> None:
        if not self._kind_edited and not self._is_transition():
            health = "" if self.per_health_check.isChecked() else self.health_combo.currentText()
            self.kind_edit.setText(bc.suggested_kind(self.name_edit.text(), health))
        self._refresh()

    def _on_kind_edited(self, text: str) -> None:
        self._kind_edited = bool(text)
        self._refresh()

    def _set_row_visible(self, widget, visible: bool) -> None:
        self._form.setRowVisible(widget, visible)

    def _build(self) -> list[bc.CustomCategory]:
        mode, name, kind = self.mode_combo.currentText(), self.name_edit.text().strip(), self.kind_edit.text().strip()
        after = bool(self.pattern_combo.currentData())
        if self.per_health_check.isChecked():
            healths = [
                self.health_list.item(i).text()
                for i in range(self.health_list.count())
                if self.health_list.item(i).checkState() == Qt.CheckState.Checked
            ]
            return [bc.CustomCategory(mode, self._folder, f"{h} {name}", h, kind, after) for h in healths]
        return [bc.CustomCategory(mode, self._folder, name, self.health_combo.currentText(), kind, after)]

    def _refresh(self, *_args) -> None:
        per_health = self.per_health_check.isChecked()
        transition = self._is_transition()
        self._set_row_visible(self.health_combo, not per_health)
        self._set_row_visible(self.health_list, per_health)
        self._set_row_visible(self.pattern_combo, transition)
        self.kind_label.setText("Transition code" if transition else "File-name word")
        self.kind_edit.setPlaceholderText("e.g. L2X" if transition else "e.g. panting")

        lines = []
        for category in self._build()[:3]:
            converted = self._custom.to_breathing_category(category)
            if converted is not None and category.name and category.kind:
                lines.append(f"{converted.path}/{example_file_name(converted)}")
        more = len(self._build()) - 3
        if more > 0:
            lines.append(f"... and {more} more")
        self.preview.setText("Regions will be named like:\n" + "\n".join(lines) if lines else "")

    def _on_ok(self) -> None:
        categories = self._build()
        if not categories:
            QMessageBox.warning(self, _TITLE, "Tick at least one health word.")
            return
        try:
            if self._existing is None:
                trial = copy.deepcopy(self._custom)
                trial.add_categories(categories)
            else:
                self._custom.check_category(categories[0], replacing=self._existing)
        except BreathingError as exc:
            QMessageBox.warning(self, _TITLE, str(exc))
            return
        self.categories = categories
        self.accept()


class HealthWordEditor(QDialog):
    def __init__(self, existing: HealthWord | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Health Word" if existing else "Add Health Word")
        self._words_edited = existing is not None
        self.word: HealthWord | None = None
        self.name_edit = QLineEdit(existing.name if existing else "", self)
        self.breath_edit = QLineEdit(existing.breath_word if existing else "", self)
        self.transition_edit = QLineEdit(existing.transition_word if existing else "", self)
        form = QFormLayout()
        form.addRow("Name", self.name_edit)
        form.addRow("Breath/Effort word", self.breath_edit)
        form.addRow("Transition word", self.transition_edit)
        hint = QLabel('Used in file names, e.g. vox_breath_<b>exhausted</b>_light_CROSS_in_01 and '
                      "vox_breath_<b>Exhausted</b>_H2M_Inhale_CROSS_01A.", self)
        hint.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)
        self.name_edit.textEdited.connect(self._on_name_edited)
        self.breath_edit.textEdited.connect(self._on_word_edited)
        self.transition_edit.textEdited.connect(self._on_word_edited)

    def _on_name_edited(self, text: str) -> None:
        if not self._words_edited:
            self.breath_edit.setText(bc.file_word(text))
            self.transition_edit.setText(bc.transition_word(text))

    def _on_word_edited(self, _text: str) -> None:
        self._words_edited = True

    def _on_ok(self) -> None:
        self.word = HealthWord(self.name_edit.text(), self.breath_edit.text(), self.transition_edit.text())
        self.accept()


class BreathingCategoriesDialog(QDialog):
    def __init__(self, project, custom: bc.BreathingCustom, region_names: list[str] | None, parent=None):
        """region_names: the project's region names (None if they couldn't be read: no renaming offered)."""
        super().__init__(parent)
        self.setWindowTitle(_TITLE)
        self._project = project
        self.custom = copy.deepcopy(custom)
        self._can_rename = region_names is not None
        self._names = {name: name for name in region_names or []}  # region name now -> name after Save
        self._changed = False

        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["Name", "Mode", "Example file name"])
        self.tree.setColumnWidth(0, 300)
        self.tree.setColumnWidth(1, 80)
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self.tree.itemDoubleClicked.connect(lambda *_: self._edit_selected())

        self.add_folder_button = QPushButton("+ Folder", self)
        self.add_folder_button.clicked.connect(self._add_folder)
        self.add_category_button = QPushButton("+ Category", self)
        self.add_category_button.clicked.connect(self._add_category)
        self.edit_button = QPushButton("Rename / Edit", self)
        self.edit_button.clicked.connect(self._edit_selected)
        self.remove_button = QPushButton("Remove", self)
        self.remove_button.clicked.connect(self._remove_selected)
        tree_buttons = QHBoxLayout()
        for button in (self.add_folder_button, self.add_category_button, self.edit_button, self.remove_button):
            tree_buttons.addWidget(button)
        tree_buttons.addStretch(1)

        health_box = QGroupBox("Health words", self)
        self.health_list = QListWidget(health_box)
        self.health_list.itemSelectionChanged.connect(self._update_buttons)
        self.health_list.itemDoubleClicked.connect(lambda *_: self._edit_health_word())
        self.add_health_button = QPushButton("+ Health word", health_box)
        self.add_health_button.clicked.connect(self._add_health_word)
        self.edit_health_button = QPushButton("Edit", health_box)
        self.edit_health_button.clicked.connect(self._edit_health_word)
        self.remove_health_button = QPushButton("Remove", health_box)
        self.remove_health_button.clicked.connect(self._remove_health_word)
        health_buttons = QHBoxLayout()
        for button in (self.add_health_button, self.edit_health_button, self.remove_health_button):
            health_buttons.addWidget(button)
        health_layout = QVBoxLayout(health_box)
        health_layout.addWidget(self.health_list)
        health_layout.addLayout(health_buttons)

        tree_column = QVBoxLayout()
        tree_column.addWidget(self.tree)
        tree_column.addLayout(tree_buttons)
        body = QHBoxLayout()
        body.addLayout(tree_column, 3)
        body.addWidget(health_box, 1)

        self.import_button = QPushButton("Import from .rpp...", self)
        self.import_button.setToolTip("Add the categories, folders and health words another project added")
        self.import_button.clicked.connect(self._import)
        save_button = QPushButton("Save", self)
        save_button.setObjectName("primary")
        save_button.clicked.connect(self._save)
        cancel_button = QPushButton("Cancel", self)
        cancel_button.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.import_button)
        bottom.addStretch(1)
        bottom.addWidget(cancel_button)
        bottom.addWidget(save_button)

        hint = QLabel("Built-in entries are greyed out and locked. Select a folder, then add to it.", self)
        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addLayout(body)
        layout.addLayout(bottom)
        self.resize(900, 560)
        self._rebuild()

    # -- tree ------------------------------------------------------------------

    def _rebuild(self, select: tuple | None = None) -> None:
        """Redraw the tree and health words; `select` = ("folder", path) or ("category", path) to select."""
        self.tree.clear()
        root = QTreeWidgetItem(self.tree, [b.TOP_FOLDER])
        root.setData(0, _ROLE, ("folder", ""))
        self._lock(root)
        folders = {"": root}
        for path in self.custom.all_folders():
            parent = folders.get(path.rpartition("/")[0].lower(), root)
            item = QTreeWidgetItem(parent, [path.rpartition("/")[2]])
            item.setData(0, _ROLE, ("folder", path))
            if not self.custom.is_custom_folder(path):
                self._lock(item)
            folders[path.lower()] = item
        custom_by_path = {c.path: c for c in self.custom.categories}
        for category in b.all_categories(self.custom):
            parent = folders.get(category.folder.lower(), root)
            name = category.name if category.name == category.label else f"{category.name}  (listed as {category.label})"
            item = QTreeWidgetItem(parent, [name, category.mode, example_file_name(category)])
            item.setData(0, _ROLE, ("category", category.path, custom_by_path.get(category.path)))
            if not category.custom:
                self._lock(item)
        # Open only what leads to added entries; the 32 built-ins would bury them.
        root.setExpanded(True)
        for item in self._all_items():
            data = item.data(0, _ROLE)
            added = data[2] is not None if data[0] == "category" else self.custom.is_custom_folder(data[1])
            parent = item.parent() if added else None
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()

        self.health_list.clear()
        for word in self.custom.all_health_words():
            item = QListWidgetItem(f"{word.name}   ({word.breath_word} / {word.transition_word})", self.health_list)
            item.setData(_ROLE, word.name)
            if word.built_in:
                item.setForeground(_LOCKED)
                item.setToolTip("Core health word (locked)")

        if select:
            for item in self._all_items():
                data = item.data(0, _ROLE)
                if data[0] == select[0] and data[1].lower() == select[1].lower():
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
                    break
        self._update_buttons()

    def _lock(self, item: QTreeWidgetItem) -> None:
        for column in range(3):
            item.setForeground(column, _LOCKED)
        item.setToolTip(0, "Built in (locked)")

    def _all_items(self):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            yield item
            stack.extend(item.child(i) for i in range(item.childCount()))

    def _selected(self) -> tuple | None:
        items = self.tree.selectedItems()
        return items[0].data(0, _ROLE) if items else None

    def _selected_folder(self) -> str | None:
        """The selected folder, or the folder of the selected category (None if nothing selected)."""
        data = self._selected()
        if data is None:
            return None
        if data[0] == "folder":
            return data[1]
        return data[1][len(b.TOP_FOLDER) + 1 :].rpartition("/")[0]

    def _is_editable(self, data) -> bool:
        if data is None:
            return False
        if data[0] == "folder":
            return self.custom.is_custom_folder(data[1])
        return data[2] is not None

    def _update_buttons(self) -> None:
        data = self._selected()
        folder = self._selected_folder()
        self.add_folder_button.setEnabled(folder is not None)
        self.add_category_button.setEnabled(bool(folder))
        self.edit_button.setEnabled(self._is_editable(data))
        self.remove_button.setEnabled(self._is_editable(data))
        word = self._selected_health_word()
        editable_word = word is not None and not word.built_in
        self.edit_health_button.setEnabled(editable_word)
        self.remove_health_button.setEnabled(editable_word)

    # -- folders and categories --------------------------------------------------

    def _add_folder(self) -> None:
        parent = self._selected_folder()
        if parent is None:
            return
        name, ok = QInputDialog.getText(self, _TITLE, f"New folder in {b.TOP_FOLDER}/{parent}".rstrip("/") + ":")
        if not ok:
            return
        try:
            path = self.custom.add_folder(parent, name)
        except BreathingError as exc:
            QMessageBox.warning(self, _TITLE, str(exc))
            return
        self._changed = True
        self._rebuild(("folder", path))

    def _add_category(self) -> None:
        folder = self._selected_folder()
        if not folder:
            QMessageBox.information(self, _TITLE, "Select the folder the category goes in first.")
            return
        editor = CategoryEditor(self.custom, folder, parent=self)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            added = self.custom.add_categories(editor.categories)
        except BreathingError as exc:
            QMessageBox.warning(self, _TITLE, str(exc))
            return
        self._changed = True
        self._rebuild(("category", added[0].path))

    def _edit_selected(self) -> None:
        data = self._selected()
        if not self._is_editable(data):
            return
        if data[0] == "folder":
            old_name = data[1].rpartition("/")[2]
            name, ok = QInputDialog.getText(self, _TITLE, "Rename folder:", text=old_name)
            if not ok or name.strip() == old_name:
                return
            try:
                changes = self.custom.rename_folder(data[1], name)
            except BreathingError as exc:
                QMessageBox.warning(self, _TITLE, str(exc))
                return
            parent = data[1].rpartition("/")[0]
            select = ("folder", f"{parent}/{name.strip()}" if parent else name.strip())
        else:
            old = data[2]
            editor = CategoryEditor(self.custom, old.folder, existing=old, parent=self)
            if editor.exec() != QDialog.DialogCode.Accepted:
                return
            try:
                change = self.custom.update_category(old, editor.categories[0])
            except BreathingError as exc:
                QMessageBox.warning(self, _TITLE, str(exc))
                return
            changes = [change] if change else []
            select = ("category", editor.categories[0].path)
        self._changed = True
        self._offer_region_renames(changes)
        self._rebuild(select)

    def _remove_selected(self) -> None:
        data = self._selected()
        if not self._is_editable(data):
            return
        if data[0] == "folder":
            inside = [c for c in self.custom.categories if bc.is_within(c.folder, data[1])]
            question = f'Remove the folder "{data[1]}"'
            question += f" and the {len(inside)} categor{'y' if len(inside) == 1 else 'ies'} in it?" if inside else "?"
        else:
            question = f'Remove the category "{data[2].name}"?'
        question += "\n\nRegions already named stay as they are."
        if QMessageBox.question(self, _TITLE, question) != QMessageBox.StandardButton.Yes:
            return
        if data[0] == "folder":
            self.custom.remove_folder(data[1])
        else:
            self.custom.remove_category(data[2])
        self._changed = True
        self._rebuild()

    # -- health words ------------------------------------------------------------

    def _selected_health_word(self) -> HealthWord | None:
        items = self.health_list.selectedItems()
        return self.custom.health_word(items[0].data(_ROLE)) if items else None

    def _add_health_word(self) -> None:
        editor = HealthWordEditor(parent=self)
        while editor.exec() == QDialog.DialogCode.Accepted:
            try:
                self.custom.add_health_word(editor.word)
            except BreathingError as exc:
                QMessageBox.warning(self, _TITLE, str(exc))
                continue
            self._changed = True
            self._rebuild()
            return

    def _edit_health_word(self) -> None:
        word = self._selected_health_word()
        if word is None or word.built_in:
            return
        editor = HealthWordEditor(word, parent=self)
        while editor.exec() == QDialog.DialogCode.Accepted:
            try:
                changes = self.custom.update_health_word(word.name, editor.word)
            except BreathingError as exc:
                QMessageBox.warning(self, _TITLE, str(exc))
                continue
            self._changed = True
            self._offer_region_renames(changes)
            self._rebuild()
            return

    def _remove_health_word(self) -> None:
        word = self._selected_health_word()
        if word is None or word.built_in:
            return
        try:
            self.custom.remove_health_word(word.name)
        except BreathingError as exc:
            QMessageBox.warning(self, _TITLE, str(exc))
            return
        self._changed = True
        self._rebuild()

    # -- regions, import, save -------------------------------------------------------

    def _offer_region_renames(self, changes) -> None:
        """Ask whether to rename the regions an edit renames; remembered until Save."""
        if not changes or not self._can_rename:
            return
        renames = bc.region_renames(changes, list(set(self._names.values())))
        if not renames:
            return
        first_old, first_new = next(iter(renames.items()))
        answer = QMessageBox.question(
            self,
            _TITLE,
            f"{len(renames)} region(s) in this project use the old name, e.g.\n\n{first_old}\n\n"
            f"Rename them to match? That one would become\n\n{first_new}\n\n"
            "(They're renamed when you click Save, as one undo step.)",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._names = {original: renames.get(now, now) for original, now in self._names.items()}

    def pending_region_renames(self) -> dict[str, str]:
        return {original: now for original, now in self._names.items() if original != now}

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import from Reaper project", "", "Reaper projects (*.rpp *.RPP)")
        if not path:
            return
        try:
            other = bc.read_breathing_custom_from_rpp(path)
        except OSError as exc:
            QMessageBox.warning(self, _TITLE, f"Couldn't read that project: {exc}")
            return
        if other == bc.BreathingCustom():
            QMessageBox.information(self, _TITLE, "That project has no added Breathing categories, folders or health words.\n\n"
                                    "(Only what's been saved in it counts.)")
            return
        report = self.custom.merge(other)
        if report.added:
            self._changed = True
        self._rebuild()
        message = f"Imported {len(report.added)} item(s)." if report.added else "Nothing new to import."
        if report.kept:
            message += (f"\n\n{len(report.kept)} already here (this project's version kept) or not valid here:\n"
                        + "\n".join(report.kept[:10]) + ("\n..." if len(report.kept) > 10 else ""))
        QMessageBox.information(self, _TITLE, message)

    def _save(self) -> None:
        renames = self.pending_region_renames()
        try:
            bc.save_breathing_custom(self._project, self.custom)
            renamed = reaper_actions.rename_regions(self._project, renames) if renames else 0
        except Exception as exc:
            logger.exception("Saving breathing categories failed")
            QMessageBox.critical(self, _TITLE, f"Couldn't save: {exc}")
            return
        if renamed:
            QMessageBox.information(self, _TITLE, f"Saved. Renamed {renamed} region(s).")
        self._changed = False
        self.accept()

    def reject(self) -> None:
        if self._changed and QMessageBox.question(self, _TITLE, "Discard your changes?") != QMessageBox.StandardButton.Yes:
            return
        super().reject()
