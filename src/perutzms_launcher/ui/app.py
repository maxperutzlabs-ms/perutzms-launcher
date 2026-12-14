"""Start of the launcher's desktop application."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from perutzms_launcher import __version__
from perutzms_launcher.logs import configure_logging
from perutzms_launcher.self_update import restart_outcome
from perutzms_launcher.settings import load_settings
from perutzms_launcher.system import activate_window, lock_instance
from perutzms_launcher.ui.messages import install_excepthook, show_message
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
    the per-user lock, the launcher brings the running strip to the front and
    exits, or says that it is already running if no strip window is open. The
    lock is held until the process exits, also while an operation finishes after
    Quit. After a restart by the update helper, the launcher says whether it was
    updated.

    Unexpected errors are logged and shown, and the launcher keeps running.

    Returns:
        The exit code of the application.
    """
    log_file = configure_logging()
    if lock_instance() is None:
        if activate_window(TITLE):
            _logger.info(
                "Launcher %s not started, activated the running strip", __version__
            )
            return 0
        application = QApplication(sys.argv)
        application.setApplicationName(TITLE)
        _logger.info("Launcher %s not started, another one holds the lock", __version__)
        QMessageBox.information(None, TITLE, _ALREADY_RUNNING)
        return 0
    application = QApplication(sys.argv)
    application.setApplicationName(TITLE)
    _logger.info("Launcher %s started, log file %s", __version__, log_file)
    window = StripWindow(load_settings())

    install_excepthook(window)
    window.show()
    window.check_shipped_address()
    window.refresh()
    if (outcome := restart_outcome(application.arguments())) is not None:
        if outcome.updated:
            _logger.info(outcome.message)
            icon = QMessageBox.Icon.Information
        else:
            _logger.warning(outcome.message)
            icon = QMessageBox.Icon.Warning
        show_message(window, TITLE, outcome.message, icon)
    return application.exec()
