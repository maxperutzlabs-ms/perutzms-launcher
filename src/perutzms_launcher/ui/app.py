"""Start of the launcher's desktop application."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from perutzms_launcher import __version__
from perutzms_launcher.logs import configure_logging
from perutzms_launcher.settings import load_settings
from perutzms_launcher.ui.messages import install_excepthook
from perutzms_launcher.ui.window import TITLE, StripWindow

_logger = logging.getLogger(__name__)


def main() -> int:
    """Start the launcher: set up the log file, show the strip and fill it.

    Unexpected errors are logged and shown, and the launcher keeps running.

    Returns:
        The exit code of the application.
    """
    log_file = configure_logging()
    _logger.info("Launcher %s started, log file %s", __version__, log_file)
    application = QApplication(sys.argv)
    application.setApplicationName(TITLE)
    window = StripWindow(load_settings())

    install_excepthook(window)
    window.show()
    window.refresh()
    return application.exec()
