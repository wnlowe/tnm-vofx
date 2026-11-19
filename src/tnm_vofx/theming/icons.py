"""Loads bundled Phosphor icons (MIT licensed, phosphoricons.com) and recolors them.

Phosphor's "regular" weight SVGs use `fill="currentColor"` style paths; to recolor
for our palette we string-replace fill/stroke attributes before rasterizing, rather
than depending on a Qt-level currentColor mechanism QSS doesn't support for SVGs.
"""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from tnm_vofx.theming.colors import GRAY_DARK, PINK

ICONS_DIR = Path(__file__).parent / "assets" / "icons"

# App/taskbar/title-bar identity icon: brand pink, not flat black.
APP_ICON_COLOR = PINK
# Small in-dialog functional icons (gear, search, ...): soft dark gray, matching
# QLabel's text color in theme.py, rather than harsh pure black.
DEFAULT_ICON_COLOR = GRAY_DARK

_APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _render_pixmap(svg_text: str, color: str, size: int) -> QPixmap:
    colored_svg = svg_text.replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(colored_svg.encode("utf-8")))

    # QPixmap.fill(0) is NOT transparent -- 0 resolves to Qt.GlobalColor.color0,
    # a 1-bit palette index, which rendered as solid black. An alpha-channel
    # QImage filled with Qt.transparent, then converted to QPixmap, is the
    # correct way to get a transparent background here.
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return QPixmap.fromImage(image)


@lru_cache(maxsize=64)
def phosphor_icon(name: str, color: str = DEFAULT_ICON_COLOR, size: int = 24) -> QIcon:
    svg_path = ICONS_DIR / f"{name}.svg"
    if not svg_path.is_file():
        return QIcon()
    svg_text = svg_path.read_text(encoding="utf-8")
    return QIcon(_render_pixmap(svg_text, color, size))


@lru_cache(maxsize=16)
def app_icon(name: str = "waveform", color: str = APP_ICON_COLOR) -> QIcon:
    """Multi-resolution icon for QApplication.setWindowIcon()/the tray icon --
    taskbar, alt-tab, and title bars each pick whichever baked-in size is sharpest."""
    svg_path = ICONS_DIR / f"{name}.svg"
    if not svg_path.is_file():
        return QIcon()
    svg_text = svg_path.read_text(encoding="utf-8")

    icon = QIcon()
    for size in _APP_ICON_SIZES:
        icon.addPixmap(_render_pixmap(svg_text, color, size))
    return icon
