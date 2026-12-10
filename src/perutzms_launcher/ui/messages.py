"""Messages to the user, and the handling of unexpected errors."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from types import TracebackType

import shiboken6
from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import QMessageBox, QWidget

from perutzms_launcher.errors import TRY_AGAIN

_logger = logging.getLogger(__name__)

_UNEXPECTED_ERROR_BOX = "unexpected-error"


def show_message(
    parent: QWidget,
    title: str,
    text: str,
    icon: QMessageBox.Icon = QMessageBox.Icon.Warning,
) -> QMessageBox:
    """Show a message in a dialog without waiting for the user to close it.

    Returns:
        The dialog, which is deleted when the user closes it.
    """
    box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, parent)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.open()
    return box


def ask(
    parent: QWidget,
    title: str,
    question: str,
    details: str,
    accept_text: str,
    on_accept: Callable[[], None],
) -> None:
    """Ask the user to confirm an action, without waiting for the answer.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        accept_text: Text of the button that accepts, such as "Install".
        on_accept: Called when the user accepts. Nothing is called on cancel.
    """
    box = QMessageBox(
        QMessageBox.Icon.Question,
        title,
        question,
        QMessageBox.StandardButton.Cancel,
        parent,
    )
    box.setInformativeText(details)
    box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole).clicked.connect(
        on_accept
    )
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.open()


def report_unexpected_error(parent: QWidget, error: BaseException) -> None:
    """Log an unexpected error, a bug, with its traceback, and tell the user.

    The launcher keeps running. While the message about an earlier unexpected
    error is open, the error is only logged, so that a recurring error does not
    open a dialog each time.
    """
    _logger.error("Unexpected error", exc_info=error)
    if parent.findChild(QMessageBox, _UNEXPECTED_ERROR_BOX) is None:
        box = show_message(
            parent,
            "Unexpected problem",
            f"Something went wrong in the launcher. {TRY_AGAIN}",
            QMessageBox.Icon.Critical,
        )
        box.setObjectName(_UNEXPECTED_ERROR_BOX)


def install_excepthook(parent: QWidget) -> None:
    """Report uncaught errors with `report_unexpected_error`.

    Qt passes errors raised in event handlers and slots to `sys.excepthook`,
    and the launcher keeps running. Errors in other threads, or after the parent
    is deleted, are only logged, since only the UI thread may show dialogs.
    Errors that are not an `Exception`, such as `KeyboardInterrupt`, and every
    error when the launcher runs with a console, also go to Python's default
    hook.

    Args:
        parent: The widget that the messages belong to.
    """

    def excepthook(
        kind: type[BaseException],
        error: BaseException,
        traceback: TracebackType | None,
    ) -> None:
        if sys.stderr is not None or not isinstance(error, Exception):
            sys.__excepthook__(kind, error, traceback)
        if not isinstance(error, Exception):
            return
        if shiboken6.isValid(parent) and QThread.currentThread() is parent.thread():
            report_unexpected_error(parent, error)
        else:
            _logger.error("Unexpected error", exc_info=error)

    sys.excepthook = excepthook
