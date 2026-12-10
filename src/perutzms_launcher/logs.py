"""The launcher's log file."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from perutzms_launcher import system

LOG_FILE_NAME = "perutzms-launcher.log"

_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 3


def configure_logging() -> Path:
    """Write the launcher's log messages to a rotating file in the user log directory.

    Call it once at start. Creates the directory if needed. The file is kept
    below about 1 MB, with three older files.

    Returns:
        The path of the log file.
    """
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("perutzms_launcher")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(
        path, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    return path


def log_file() -> Path:
    """Return the path of the launcher's log file, which may not exist yet."""
    return system.user_log_directory() / LOG_FILE_NAME
