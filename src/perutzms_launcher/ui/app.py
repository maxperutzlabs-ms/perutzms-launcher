"""Start of the launcher's desktop application."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from perutzms_launcher import __version__
from perutzms_launcher.logs import configure_logging
from perutzms_launcher.settings import load_settings
from perutzms_launcher.system import lock_instance
from perutzms_launcher.ui.messages import install_excepthook
from perutzms_launcher.ui.window import TITLE, StripWindow

_ALREADY_RUNNING = (
    "The launcher is already running, or is finishing a task or an update. "
    "If you don't see it, try again in a few minutes."
)
"""Message when another launcher, or the self-update, holds the lock."""

_logger = logging.getLogger(__name__)


def main() -> int:
    """Start the launcher: set up the log file, show the strip and fill it.

    Only one launcher runs at a time: if another one, or the self-update, holds
    the per-user lock, the launcher says so and exits. The lock is held until
    the process exits, also while an operation finishes after Quit.

    Unexpected errors are logged and shown, and the launcher keeps running.

    Returns:
        The exit code of the application.
    """
    log_file = configure_logging()
    application = QApplication(sys.argv)
    application.setApplicationName(TITLE)
    if lock_instance() is None:
        _logger.info("Launcher %s not started, another one holds the lock", __version__)
        QMessageBox.information(None, TITLE, _ALREADY_RUNNING)
        return 0
    _logger.info("Launcher %s started, log file %s", __version__, log_file)
    window = StripWindow(load_settings())

    install_excepthook(window)
    window.show()
    window.refresh()
    return application.exec()
