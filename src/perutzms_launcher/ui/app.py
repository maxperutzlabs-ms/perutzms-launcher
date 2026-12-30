"""Start of the launcher's desktop application."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialogButtonBox

from perutzms_launcher import REPAIR_COMMAND, TITLE, __version__, system
from perutzms_launcher.logs import configure_logging
from perutzms_launcher.self_update import restart_outcome
from perutzms_launcher.settings import is_first_start, load_settings
from perutzms_launcher.start import STARTUP_FAILED_EXIT_CODE
from perutzms_launcher.system import activate_window, lock_instance
from perutzms_launcher.ui.icons import window_icon
from perutzms_launcher.ui.message_dialog import MessageDialog
from perutzms_launcher.ui.messages import install_excepthook, show_message
from perutzms_launcher.ui.uv_problem import ask_to_check_again
from perutzms_launcher.ui.window import StripWindow
from perutzms_launcher.uv import find_uv_problem

_ALREADY_RUNNING = (
    "It may also be finishing a task or an update. If you do not see it, try again "
    "in a few minutes."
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
    updated. Otherwise, it explains the strip at the first start.

    The strip opens only if `uv` can be used. Otherwise, a dialog says what to do
    until `uv` can be used or the user quits.

    If the log file cannot be opened, the launcher starts without it and shows a
    warning. Unexpected errors during startup are logged and shown in a message
    box with the log folder and repair command (plus the error details if no log
    file could be opened). Once the event loop is running, unexpected errors are
    logged and shown, and the launcher keeps running.

    Returns:
        The exit code of the application: `STARTUP_FAILED_EXIT_CODE` if startup
        fails, 0 if the strip was not opened for another reason, otherwise the
        exit code from Qt.
    """
    try:
        log_file: Path | None = configure_logging()
    except OSError:
        _logger.warning("Could not open the log file", exc_info=True)
        log_file = None
    try:
        return _run(log_file)
    except Exception as error:
        _logger.exception("The launcher failed to start")
        log_note = (
            f"Log folder: {system.user_log_directory()}"
            if log_file is not None
            else (
                f"The log file in {system.user_log_directory()} could not be opened.\n"
                f"Details: {type(error).__name__}: {error}"
            )
        )
        system.show_message_box(
            TITLE,
            "The launcher could not start. Press Ctrl+C now to copy this message, "
            "then close it before doing anything else.\n\n"
            f"{log_note}\n\n"
            "To try repairing the launcher, make sure it is closed and run "
            f"this command in PowerShell:\n\n{REPAIR_COMMAND}",
            error=True,
        )
        return STARTUP_FAILED_EXIT_CODE


def _run(log_file: Path | None) -> int:
    if lock_instance() is None:
        if activate_window(TITLE):
            _logger.info(
                "Launcher %s not started, activated the running strip", __version__
            )
            return 0
        _create_application()
        _logger.info("Launcher %s not started, another one holds the lock", __version__)
        dialog = MessageDialog(None, TITLE, "The launcher is already running")
        dialog.add_text(_ALREADY_RUNNING)
        dialog.add_button("OK", QDialogButtonBox.ButtonRole.AcceptRole, default=True)
        dialog.run()
        return 0
    application = _create_application()
    if log_file is None:
        _logger.warning("Launcher %s started without a log file", __version__)
    else:
        _logger.info("Launcher %s started, log file %s", __version__, log_file)
    outcome = restart_outcome(application.arguments())
    notice = outcome.message if outcome is not None and outcome.updated else ""
    while (problem := find_uv_problem()) is not None:
        _logger.warning("The strip is not opened: %s", problem.message)
        if not ask_to_check_again(TITLE, problem, notice=notice):
            _logger.info("The user quit without a usable uv")
            return 0
    window = StripWindow(load_settings())

    install_excepthook(window)
    window.show()
    if log_file is None:
        show_message(
            window,
            TITLE,
            "The log file could not be opened",
            f"It should be in {system.user_log_directory()}. The launcher keeps "
            "running without writing to the log.",
        )
    window.check_shipped_address()
    window.refresh()
    if outcome is not None:
        if outcome.updated:
            _logger.info(outcome.message)
            show_message(
                window, TITLE, "The launcher is up to date", outcome.message, None
            )
        else:
            _logger.warning(outcome.message)
            show_message(window, TITLE, "The update did not work", outcome.message)
    elif is_first_start():
        window.explain_first_start()
    return application.exec()


def _create_application() -> QApplication:
    system.set_application_id()
    application = QApplication(sys.argv)
    application.setApplicationName(TITLE)
    application.setWindowIcon(window_icon())
    return application
