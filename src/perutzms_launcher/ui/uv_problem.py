"""The dialog that is shown instead of the strip if `uv` cannot be used."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from perutzms_launcher.uv import INSTALL_URL, UvProblem

_WIDTH = 600


def ask_to_check_again(title: str, problem: UvProblem, *, notice: str = "") -> bool:
    """Show a problem with `uv` and wait until the user has decided what to do.

    The dialog shows the command that solves the problem, and stays open when the
    user copies it.

    Args:
        title: Title of the dialog.
        problem: The problem.
        notice: Text shown before the problem. Defaults to `''`.

    Returns:
        True if `uv` should be checked again, False if the user wants to quit.
    """
    dialog = QDialog()
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    for text in filter(None, (notice, problem.message, problem.advice)):
        label = QLabel(text, dialog)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
    command = QLineEdit(problem.command, dialog)
    command.setReadOnly(True)
    command.setCursorPosition(0)
    layout.addWidget(command)
    link = QLabel(
        "If the command does not work, see "
        f'<a href="{INSTALL_URL}">how to install and update uv</a>.',
        dialog,
    )
    link.setWordWrap(True)
    link.setOpenExternalLinks(True)
    layout.addWidget(link)

    buttons = QDialogButtonBox(dialog)
    check_again = buttons.addButton(
        "Check again", QDialogButtonBox.ButtonRole.AcceptRole
    )
    check_again.setDefault(True)
    check_again.setFocus()
    buttons.addButton(
        "Copy command", QDialogButtonBox.ButtonRole.ActionRole
    ).clicked.connect(lambda: QGuiApplication.clipboard().setText(problem.command))
    buttons.addButton("Quit", QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(_WIDTH, dialog.sizeHint().height())
    return dialog.exec() == QDialog.DialogCode.Accepted
