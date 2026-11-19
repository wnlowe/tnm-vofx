"""Loads the bundled Work Sans font family (SIL OFL 1.1 -- safe to redistribute).

Century Gothic and Obvia are not bundled: Century Gothic is a commercial Monotype
font and Obvia's license was unverified, so per product decision the app ships
Work Sans only and uses it as the primary UI font.
"""

import logging
from pathlib import Path

from PySide6.QtGui import QFontDatabase

logger = logging.getLogger("tnm_vofx.theming.fonts")

FONTS_DIR = Path(__file__).parent / "assets" / "fonts"
PRIMARY_FONT_FAMILY = "Work Sans"


def load_bundled_fonts() -> None:
    if not FONTS_DIR.is_dir():
        logger.warning("Font assets directory missing: %s", FONTS_DIR)
        return
    for font_path in FONTS_DIR.glob("*.ttf"):
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        if font_id == -1:
            logger.warning("Failed to load bundled font: %s", font_path)
