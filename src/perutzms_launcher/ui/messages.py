"""Messages to the user, and the handling of unexpected errors.

Every dialog opened by this module is centred on the available area of its
parent widget's screen.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Sequence
from functools import partial
from types import TracebackType

import shiboken6
from PySide6.QtCore import QSize, Qt, QThread, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher import ISSUES_URL, PRIVATE_REPOSITORIES_URL, REPORT_URL, git, uv
from perutzms_launcher.errors import TRY_AGAIN

_logger = logging.getLogger(__name__)

_UNEXPECTED_ERROR_BOX = "unexpected-error"

_ADDRESS_BUTTONS = (
    ("Report a problem", REPORT_URL, (REPORT_URL, ISSUES_URL)),
    ("Open instructions", PRIVATE_REPOSITORIES_URL, (PRIVATE_REPOSITORIES_URL,)),
    ("Get Git", git.DOWNLOAD_URL, (git.DOWNLOAD_URL,)),
    ("Get uv", uv.INSTALL_URL, (uv.INSTALL_URL,)),
)

_DIALOG_SIZE = QSize(560, 420)
_SECTION_SPACE = 12


def show_message(
    parent: QWidget,
    title: str,
    text: str,
    icon: QMessageBox.Icon = QMessageBox.Icon.Warning,
    *,
    details: str = "",
    rich_text: bool = False,
    action: tuple[str, Callable[[], None]] | None = None,
    address_buttons: bool = True,
) -> QMessageBox:
    """Show a message in a dialog without waiting for the user to close it.

    The dialog opens centred on the available area of `parent`'s screen. If the
    message contains the address for reporting a problem, of the instructions for
    private repositories, or for installing Git or uv, a button opens that page,
    because the address in a plain text can be neither clicked nor selected.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        text: Main text of the message.
        icon: Icon shown next to the text. Defaults to
            `QMessageBox.Icon.Warning`.
        details: Secondary text shown below `text`. Defaults to `''`.
        rich_text: If True, renders `text` as rich text with clickable links.
            Otherwise, renders it as plain text. Defaults to False.
        action: Optional `(label, callback)` pair for an extra action button.
            Defaults to None.
        address_buttons: If True, adds the buttons that open the addresses in the
            message. Defaults to True.

    Returns:
        The dialog, which is deleted when the user closes it.
    """
    box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, parent)
    if rich_text:
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    else:
        box.setTextFormat(Qt.TextFormat.PlainText)
    if details:
        box.setInformativeText(details)
    if action is not None:
        label, callback = action
        box.addButton(label, QMessageBox.ButtonRole.ActionRole).clicked.connect(
            callback
        )
    if address_buttons:
        for label, callback in _address_actions(parent, f"{text}\n{details}"):
            box.addButton(label, QMessageBox.ButtonRole.ActionRole).clicked.connect(
                callback
            )
    # With several buttons, Qt finds no button for Esc and the window's X by itself.
    box.setEscapeButton(QMessageBox.StandardButton.Ok)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.adjustSize()
    open_centred(box, parent)
    return box


def ask(
    parent: QWidget,
    title: str,
    question: str,
    *,
    details: str,
    accept_text: str,
    on_accept: Callable[[], None],
    on_cancel: Callable[[], None] | None = None,
    default_cancel: bool = False,
) -> None:
    """Ask the user to confirm an action, without waiting for the answer.

    The texts are shown as plain text, since they may contain text from
    definition files.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        accept_text: Text of the button that accepts, such as "Install".
        on_accept: Called when the user accepts.
        on_cancel: Called when the user cancels or closes the dialog, or None.
        default_cancel: If True, Cancel is the default button, so pressing
            Enter cancels instead of accepting. Defaults to False.
    """
    box = QMessageBox(
        QMessageBox.Icon.Question,
        title,
        question,
        QMessageBox.StandardButton.Cancel,
        parent,
    )
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setInformativeText(details)
    box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole).clicked.connect(
        on_accept
    )
    if default_cancel:
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
    if on_cancel is not None:
        box.rejected.connect(on_cancel)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.adjustSize()
    open_centred(box, parent)


def ask_about_list(
    parent: QWidget,
    title: str,
    question: str,
    *,
    details: str,
    items: Sequence[str],
    accept_text: str,
    on_accept: Callable[[], None],
) -> None:
    """Ask the user to confirm an action that a list describes, like `ask()`.

    The list is shown in a box that scrolls, so that a long list still fits on
    the screen. All texts are shown as plain text.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        items: The list, one paragraph per item.
        accept_text: Text of the button that accepts, such as "Accept".
        on_accept: Called when the user accepts. Nothing is called on cancel.
    """
    listing = QPlainTextEdit("\n\n".join(items))
    listing.setReadOnly(True)
    dialog, _ = question_dialog(
        parent, title, (question, details), listing, accept_text
    )
    dialog.accepted.connect(on_accept)
    dialog.resize(_DIALOG_SIZE)
    open_centred(dialog, parent)


def ask_about_document(
    parent: QWidget,
    title: str,
    question: str,
    *,
    details: str,
    heading: str,
    document: str,
    accept_text: str,
    on_accept: Callable[[], None],
    open_link: Callable[[QUrl], None],
) -> QTextBrowser:
    """Ask the user to confirm an action that a document describes, like `ask()`.

    The document is shown in a box that scrolls. The question, the details and the
    heading are shown as plain text.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        heading: What the document is, shown above it.
        document: The document as Markdown.
        accept_text: Text of the button that accepts, such as "Update".
        on_accept: Called when the user accepts. Nothing is called on cancel.
        open_link: Called with the address when the user clicks an `https` link
            in the document. Other links do nothing.

    Returns:
        The box with the document, for replacing the document while the dialog is
        open. It is deleted when the user closes the dialog.
    """
    browser = QTextBrowser()
    browser.setOpenLinks(False)
    browser.setMarkdown(document)
    browser.anchorClicked.connect(
        lambda url: open_link(url) if url.scheme() == "https" else None
    )
    label = QLabel(heading)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    section = QWidget()
    layout = QVBoxLayout(section)
    layout.setContentsMargins(0, _SECTION_SPACE, 0, 0)
    layout.addWidget(label)
    layout.addWidget(browser)
    dialog, _ = question_dialog(
        parent, title, (question, details), section, accept_text
    )
    dialog.accepted.connect(on_accept)
    dialog.resize(_DIALOG_SIZE)
    open_centred(dialog, parent)
    return browser


def ask_for_text(
    parent: QWidget,
    title: str,
    question: str,
    *,
    details: str,
    text: str,
    default: str,
    default_text: str,
    accept_text: str,
    on_accept: Callable[[str], None],
    problem: str | None = None,
) -> None:
    """Ask the user for a line of text, without waiting for the answer.

    A button labelled `default_text` fills in the default. All texts are shown
    as plain text. An address in `problem` gets a button, as in `show_message()`.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        text: The text filled in.
        default: The text that the button `default_text` fills in.
        default_text: Text of the button that fills in the default, such as
            "Facility address".
        accept_text: Text of the button that accepts, such as "Download".
        on_accept: Called with the text, without spaces around it, when the user
            accepts. Nothing is called on cancel.
        problem: What was wrong with the text entered before, shown first, or
            None.
    """
    field = QLineEdit(text)
    texts = (question, details) if problem is None else (problem, question, details)
    dialog, buttons = question_dialog(parent, title, texts, field, accept_text)
    buttons.addButton(
        default_text, QDialogButtonBox.ButtonRole.ResetRole
    ).clicked.connect(lambda: field.setText(default))
    for label, callback in _address_actions(parent, problem or ""):
        buttons.addButton(
            label, QDialogButtonBox.ButtonRole.ActionRole
        ).clicked.connect(callback)
    dialog.accepted.connect(lambda: on_accept(field.text().strip()))
    dialog.resize(_DIALOG_SIZE.width(), dialog.sizeHint().height())
    open_centred(dialog, parent)


def open_web_page(parent: QWidget, url: QUrl) -> None:
    """Open a page in the web browser, or show its address if that fails."""
    open_url(parent, url, advice="Open it in your web browser.")


def open_url(parent: QWidget, url: QUrl, *, advice: str) -> None:
    """Open a web page, file or folder with the program that Windows uses for it.

    Args:
        parent: The widget that the message about a failure belongs to.
        url: The address of the page, file or folder.
        advice: What the user can do instead if it cannot be opened.
    """
    if not QDesktopServices.openUrl(url):
        location = url.toLocalFile() or url.toString()
        show_message(
            parent,
            "Could not open",
            f"The launcher could not open {location}. {advice}",
            address_buttons=False,
        )


def open_centred(dialog: QDialog, parent: QWidget) -> None:
    """Open a dialog centred on the available area of `parent`'s screen."""
    screen = parent.screen() or QGuiApplication.primaryScreen()
    if screen is not None:
        area = screen.availableGeometry()
        left = max(area.left(), area.left() + (area.width() - dialog.width()) // 2)
        top = max(area.top(), area.top() + (area.height() - dialog.height()) // 2)
        dialog.move(left, top)
    dialog.open()


def question_dialog(
    parent: QWidget,
    title: str,
    texts: Sequence[str],
    widget: QWidget,
    accept_text: str,
) -> tuple[QDialog, QDialogButtonBox]:
    """Create a dialog with texts, a widget and buttons to accept and to cancel.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        texts: Paragraphs above the widget, shown as plain text.
        widget: The widget below the texts.
        accept_text: Text of the button that accepts.

    Returns:
        The dialog, which is deleted when the user closes it, and its buttons.
        Open it with `open_centred()`.
    """
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    layout = QVBoxLayout(dialog)
    for text in texts:
        label = QLabel(text, dialog)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
    layout.addWidget(widget)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel, dialog)
    buttons.addButton(accept_text, QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return dialog, buttons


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


def _address_actions(
    parent: QWidget, text: str
) -> list[tuple[str, Callable[[], None]]]:
    return [
        (label, partial(open_web_page, parent, QUrl(url)))
        for label, url, addresses in _ADDRESS_BUTTONS
        if any(address in text for address in addresses)
    ]
