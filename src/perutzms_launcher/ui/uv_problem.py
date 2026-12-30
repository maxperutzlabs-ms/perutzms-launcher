"""The dialog that is shown instead of the strip if `uv` cannot be used."""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialogButtonBox, QLineEdit

from perutzms_launcher.ui.message_dialog import MessageDialog
from perutzms_launcher.ui.signs import Sign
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
    dialog = MessageDialog(
        None,
        title,
        "There is a problem with uv",
        picture=Sign.WARNING,
        width=_WIDTH,
    )
    for text in (notice, problem.message, problem.advice):
        dialog.add_text(text)
    command = QLineEdit(problem.command)
    command.setReadOnly(True)
    command.setCursorPosition(0)
    dialog.add_widget(command, grows=False)
    dialog.add_text(
        "If the command does not work, see "
        f'<a href="{INSTALL_URL}">how to install and update uv</a>.',
        rich=True,
    )
    check_again = dialog.add_button(
        "Check again", QDialogButtonBox.ButtonRole.AcceptRole, default=True
    )
    check_again.setFocus()
    dialog.add_button(
        "Copy command", QDialogButtonBox.ButtonRole.ActionRole
    ).clicked.connect(lambda: QGuiApplication.clipboard().setText(problem.command))
    dialog.add_button("Quit", QDialogButtonBox.ButtonRole.RejectRole)
    return dialog.run()
