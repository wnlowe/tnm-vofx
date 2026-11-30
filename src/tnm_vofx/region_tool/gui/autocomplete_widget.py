"""A QLineEdit backed by fuzzy.py ranking instead of Qt's built-in QCompleter.

QCompleter's own matching (prefix/contains) can't do word-order- or
camelCase-insensitive matching, so this widget owns its own popup list and
re-ranks on every keystroke via region_tool.fuzzy.best_matches.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLineEdit, QListWidget, QVBoxLayout, QWidget

from tnm_vofx.region_tool.fuzzy import best_matches


class AutocompleteField(QWidget):
    value_committed = Signal(str)

    def __init__(self, placeholder: str, candidates: list[str] | None = None, parent=None):
        super().__init__(parent)
        self._candidates: list[str] = candidates or []
        self._aliases: dict[str, str] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.line_edit = QLineEdit(self)
        self.line_edit.setPlaceholderText(placeholder)
        layout.addWidget(self.line_edit)

        self.popup = QListWidget(self)
        self.popup.setMaximumHeight(140)
        layout.addWidget(self.popup)

        self.line_edit.textEdited.connect(self._on_text_edited)
        self.popup.itemClicked.connect(self._on_item_clicked)

        self._refresh_popup("")

    def set_candidates(self, candidates: list[str], aliases: dict[str, str] | None = None) -> None:
        """aliases: extra searchable names for a candidate, never listed (see fuzzy.best_matches)."""
        self._candidates = candidates
        self._aliases = aliases or {}
        self._refresh_popup(self.line_edit.text())

    def value(self) -> str:
        return self.line_edit.text()

    def set_value(self, value: str) -> None:
        self.line_edit.setText(value)
        self._refresh_popup(value)

    def _on_text_edited(self, text: str) -> None:
        self._refresh_popup(text)

    def _refresh_popup(self, query: str) -> None:
        self.popup.clear()
        matches = best_matches(query, self._candidates, aliases=self._aliases)
        self.popup.addItems(matches)

    def _on_item_clicked(self, item) -> None:
        text = item.text()
        self.line_edit.setText(text)
        self.value_committed.emit(text)
        self._refresh_popup(text)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.popup.count() == 1:
            self._on_item_clicked(self.popup.item(0))
            return
        super().keyPressEvent(event)
