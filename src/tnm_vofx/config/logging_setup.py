import logging
import sys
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
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    file_handler.setFormatter(fmt)
    handlers: list[logging.Handler] = [file_handler]
    # A windowed app (double-clicked on Windows) has no console: sys.stderr is None.
    if sys.stderr is not None:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        handlers.append(stream_handler)

    for handler in handlers:
        root.addHandler(handler)

    # The trigger server's (uvicorn) problems belong in the same log.
    server_logger = logging.getLogger("uvicorn")
    server_logger.setLevel(logging.WARNING)
    for handler in handlers:
        server_logger.addHandler(handler)
