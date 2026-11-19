import logging
from logging.handlers import RotatingFileHandler

from tnm_vofx.config.paths import log_dir


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger("tnm_vofx")
    if root.handlers:
        return
    root.setLevel(level)

    file_handler = RotatingFileHandler(
        log_dir() / "tnm_vofx.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    stream_handler = logging.StreamHandler()

    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    file_handler.setFormatter(fmt)
    stream_handler.setFormatter(fmt)

    root.addHandler(file_handler)
    root.addHandler(stream_handler)
