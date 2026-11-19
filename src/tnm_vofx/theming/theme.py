"""Builds the app's QSS stylesheet from the brand palette in colors.py.

Generated at runtime (rather than a static .qss file) so colors.py stays the
single source of truth for every hex value used in the UI.
"""

from tnm_vofx.theming import colors
from tnm_vofx.theming.fonts import PRIMARY_FONT_FAMILY

FONT_STACK = f'"{PRIMARY_FONT_FAMILY}", sans-serif'


def build_stylesheet() -> str:
    return f"""
    QWidget {{
        background-color: {colors.WHITE};
        color: {colors.BLACK};
        font-family: {FONT_STACK};
        font-size: 13px;
    }}

    QDialog {{
        background-color: {colors.WHITE};
        border: 1px solid {colors.GRAY_LIGHT};
    }}

    QLabel {{
        color: {colors.GRAY_DARK};
    }}

    QLineEdit {{
        border: 1px solid {colors.GRAY_LIGHT};
        border-radius: 4px;
        padding: 6px 8px;
        background-color: {colors.WHITE};
        selection-background-color: {colors.PINK};
    }}

    QLineEdit:focus {{
        border: 1px solid {colors.PINK};
    }}

    QPushButton {{
        background-color: {colors.BLACK};
        color: {colors.WHITE};
        border: none;
        border-radius: 4px;
        padding: 6px 14px;
    }}

    QPushButton:hover {{
        background-color: {colors.PINK};
    }}

    QPushButton:disabled {{
        background-color: {colors.GRAY_LIGHT};
        color: {colors.GRAY_MID};
    }}

    QPushButton#primary {{
        background-color: {colors.PINK};
    }}

    QPushButton#primary:hover {{
        background-color: {colors.YELLOW_GREEN};
        color: {colors.BLACK};
    }}

    QListWidget {{
        border: 1px solid {colors.GRAY_LIGHT};
        background-color: {colors.WHITE};
        outline: 0;
    }}

    QListWidget::item:selected {{
        background-color: {colors.PINK};
        color: {colors.WHITE};
    }}

    QComboBox {{
        border: 1px solid {colors.GRAY_LIGHT};
        border-radius: 4px;
        padding: 4px 8px;
    }}

    QMenu {{
        background-color: {colors.WHITE};
        color: {colors.BLACK};
        border: 1px solid {colors.GRAY_LIGHT};
        padding: 4px;
    }}

    QMenu::item {{
        padding: 6px 24px 6px 12px;
        border-radius: 3px;
    }}

    QMenu::item:selected {{
        background-color: {colors.PINK};
        color: {colors.WHITE};
    }}

    QMenu::item:disabled {{
        color: {colors.GRAY_MID};
    }}

    QMenu::separator {{
        height: 1px;
        background-color: {colors.GRAY_LIGHT};
        margin: 4px 8px;
    }}
    """
