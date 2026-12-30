"""Messages to the user, and the handling of unexpected errors.

Every dialog opened by this module is a `MessageDialog`, centred on the available
area of its parent widget's screen.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Sequence
from functools import partial
from types import TracebackType

import shiboken6
from PySide6.QtCore import QThread, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QTextBrowser,
    QWidget,
)

from perutzms_launcher import (
    ISSUES_URL,
    PRIVATE_REPOSITORIES_URL,
    REPORT_URL,
    TITLE,
    git,
    uv,
)
from perutzms_launcher.errors import TRY_AGAIN
from perutzms_launcher.merge import ChangeKind, ToolChange
from perutzms_launcher.ui.card import Card, CardRow, Tag
from perutzms_launcher.ui.message_dialog import MessageDialog
from perutzms_launcher.ui.signs import Sign

_logger = logging.getLogger(__name__)

_UNEXPECTED_ERROR_DIALOG = "unexpected-error"

_ADDRESS_BUTTONS = (
    ("Report a problem", REPORT_URL, (REPORT_URL, ISSUES_URL)),
    ("Open instructions", PRIVATE_REPOSITORIES_URL, (PRIVATE_REPOSITORIES_URL,)),
    ("Get Git", git.DOWNLOAD_URL, (git.DOWNLOAD_URL,)),
    ("Get uv", uv.INSTALL_URL, (uv.INSTALL_URL,)),
)

_KIND_TEXT = {
    ChangeKind.NEW: "New tool",
    ChangeKind.CHANGED: "Changed",
    ChangeKind.REMOVED: "Removed",
}

_WIDE = 560
_DOCUMENT_HEIGHT = 240


def show_message(
    parent: QWidget,
    title: str,
    heading: str,
    text: str,
    picture: QIcon | Sign | None = Sign.WARNING,
    *,
    items: Sequence[str] = (),
    action: tuple[str, Callable[[], None]] | None = None,
    address_buttons: bool = True,
) -> MessageDialog:
    """Show a message in a dialog without waiting for the user to close it.

    If the message contains the address for reporting a problem, of the
    instructions for private repositories, or for installing Git or uv, a button
    opens that page, because the address in a plain text can be neither clicked nor
    selected. Every button closes the dialog.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the window: the name of the launcher or of a tool.
        heading: What happened, in a short sentence.
        text: The message, shown as plain text.
        picture: Icon of a tool or a sign before the heading, or None. Defaults to
            `Sign.WARNING`.
        items: Texts that are shown below `text` in a box that scrolls. Defaults to
            an empty tuple.
        action: Optional `(label, callback)` pair for an extra action button.
            Defaults to None.
        address_buttons: If True, adds the buttons that open the addresses in the
            message. Defaults to True.

    Returns:
        The dialog, which is deleted when the user closes it.
    """
    dialog = MessageDialog(parent, title, heading, picture=picture)
    dialog.add_text(text)
    if items:
        dialog.add_list(items)
    actions = [] if action is None else [action]
    if address_buttons:
        actions += _address_actions(parent, "\n".join((text, *items)))
    for label, callback in actions:
        button = dialog.add_button(label, QDialogButtonBox.ButtonRole.ActionRole)
        # Closing the dialog activates its parent, so a window that the callback opens
        # would lose the focus if the dialog closed after it.
        button.clicked.connect(dialog.accept)
        button.clicked.connect(callback)
    dialog.add_button("OK", QDialogButtonBox.ButtonRole.AcceptRole, default=True)
    dialog.open_centred()
    return dialog


def ask(
    parent: QWidget,
    title: str,
    question: str,
    *,
    details: str,
    accept_text: str,
    on_accept: Callable[[], None],
    on_cancel: Callable[[], None] | None = None,
    note: str = "",
    picture: QIcon | None = None,
    default_cancel: bool = False,
) -> None:
    """Ask the user to confirm an action, without waiting for the answer.

    The texts are shown as plain text, since they may contain text from
    definition files.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the window: the name of the launcher or of a tool.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        accept_text: Text of the button that accepts, such as "Install".
        on_accept: Called when the user accepts.
        on_cancel: Called when the user cancels or closes the dialog, or None.
        note: Something less important, shown in grey below `details`. Defaults to
            `''`.
        picture: Icon of the tool before the question. Defaults to None.
        default_cancel: If True, Cancel is the default button, so pressing
            Enter cancels instead of accepting. Defaults to False.
    """
    dialog = MessageDialog(parent, title, question, picture=picture)
    dialog.add_text(details)
    dialog.add_text(note, muted=True)
    if on_cancel is not None:
        dialog.rejected.connect(on_cancel)
    _open_question(dialog, accept_text, on_accept, default_cancel=default_cancel)


def ask_about_changes(
    parent: QWidget,
    title: str,
    question: str,
    *,
    details: str,
    changes: Sequence[ToolChange],
    note: str,
    accept_text: str,
    on_accept: Callable[[], None],
    cancel_text: str = "Cancel",
) -> None:
    """Ask the user to accept changes of the list of tools, like `ask()`.

    A box shows a row per tool with a line per change. It scrolls if it is long,
    so that the dialog still fits on the screen. All texts are shown as plain text.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the window.
        question: The question, in a short sentence.
        details: What the user should know before the changes, or `''`.
        changes: The changes. Without changes, there is no box.
        note: What happens when the user accepts, shown in grey below the box.
        accept_text: Text of the button that accepts, such as "Accept".
        on_accept: Called when the user accepts. Nothing is called on cancel.
        cancel_text: Text of the button that cancels. Defaults to `'Cancel'`.
    """
    dialog = MessageDialog(parent, title, question, width=_WIDE)
    dialog.add_text(details)
    if changes:
        dialog.add_card(_changes_card(changes))
    dialog.add_text(note, muted=True)
    _open_question(dialog, accept_text, on_accept, cancel_text=cancel_text)


def ask_about_document(
    parent: QWidget,
    title: str,
    question: str,
    *,
    subtitle: str,
    document: str,
    document_name: str,
    details: str,
    accept_text: str,
    cancel_text: str,
    on_accept: Callable[[], None],
    open_link: Callable[[QUrl], None],
) -> QTextBrowser:
    """Ask the user to confirm an action that a document describes, like `ask()`.

    The document is shown in a box that scrolls. The other texts are shown as
    plain text.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the window.
        question: The question, in a short sentence.
        subtitle: Text directly below the question.
        document: The document as Markdown.
        document_name: What the document is, for screen readers.
        details: What happens when the user accepts, shown below the document.
        accept_text: Text of the button that accepts, such as "Update now".
        cancel_text: Text of the button that cancels, such as "Not now".
        on_accept: Called when the user accepts. Nothing is called on cancel.
        open_link: Called with the address when the user clicks an `https` link
            in the document. Other links do nothing.

    Returns:
        The box with the document, for replacing the document while the dialog is
        open. It is deleted when the user closes the dialog.
    """
    browser = QTextBrowser()
    browser.setAccessibleName(document_name)
    browser.setMinimumHeight(_DOCUMENT_HEIGHT)
    browser.setOpenLinks(False)
    browser.setMarkdown(document)
    browser.anchorClicked.connect(
        lambda url: open_link(url) if url.scheme() == "https" else None
    )
    dialog = MessageDialog(parent, title, question, subtitle=subtitle, width=_WIDE)
    dialog.add_widget(browser)
    dialog.add_text(details)
    _open_question(dialog, accept_text, on_accept, cancel_text=cancel_text)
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
    as plain text. An address in `problem` gets a button, as in `show_message()`,
    which leaves the dialog open.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the window.
        question: The question, in a short sentence.
        details: What happens when the user accepts.
        text: The text filled in.
        default: The text that the button `default_text` fills in.
        default_text: Text of the button that fills in the default, such as
            "Facility address".
        accept_text: Text of the button that accepts, such as "Download".
        on_accept: Called with the text, without spaces around it, when the user
            accepts. Nothing is called on cancel.
        problem: What was wrong with the text entered before, shown below the
            question with a warning sign, or None.
    """
    field = QLineEdit(text)
    dialog = MessageDialog(
        parent,
        title,
        question,
        picture=None if problem is None else Sign.WARNING,
        width=_WIDE,
    )
    dialog.add_text(problem or "")
    dialog.add_text(details)
    dialog.add_widget(field, grows=False)
    dialog.add_button(
        default_text, QDialogButtonBox.ButtonRole.ResetRole
    ).clicked.connect(lambda: field.setText(default))
    for label, callback in _address_actions(parent, problem or ""):
        dialog.add_button(
            label, QDialogButtonBox.ButtonRole.ActionRole
        ).clicked.connect(callback)
    _open_question(dialog, accept_text, lambda: on_accept(field.text().strip()))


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
            TITLE,
            "This could not be opened",
            f"The launcher could not open {location}. {advice}",
            address_buttons=False,
        )


def report_unexpected_error(parent: QWidget, error: BaseException) -> None:
    """Log an unexpected error, a bug, with its traceback, and tell the user.

    The launcher keeps running. While the message about an earlier unexpected
    error is open, the error is only logged, so that a recurring error does not
    open a dialog each time.
    """
    _logger.error("Unexpected error", exc_info=error)
    if parent.findChild(QDialog, _UNEXPECTED_ERROR_DIALOG) is None:
        dialog = show_message(
            parent,
            TITLE,
            "Something went wrong in the launcher",
            TRY_AGAIN,
            Sign.PROBLEM,
        )
        dialog.setObjectName(_UNEXPECTED_ERROR_DIALOG)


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


def _open_question(
    dialog: MessageDialog,
    accept_text: str,
    on_accept: Callable[[], None],
    *,
    cancel_text: str = "Cancel",
    default_cancel: bool = False,
) -> None:
    dialog.add_button(
        accept_text, QDialogButtonBox.ButtonRole.AcceptRole, default=not default_cancel
    )
    dialog.add_button(
        cancel_text, QDialogButtonBox.ButtonRole.RejectRole, default=default_cancel
    )
    dialog.accepted.connect(on_accept)
    dialog.open_centred()


def _changes_card(changes: Sequence[ToolChange]) -> Card:
    lines: dict[tuple[str, str, ChangeKind], list[str]] = {}
    for change in changes:
        key = (change.package, change.tool, change.kind)
        lines.setdefault(key, []).append(change.text)
    card = Card()
    for (_, tool, kind), texts in lines.items():
        tag = Tag(_KIND_TEXT[kind], warning=kind is not ChangeKind.NEW)
        card.add_row(CardRow(tool, "\n".join(texts), tag))
    return card


def _address_actions(
    parent: QWidget, text: str
) -> list[tuple[str, Callable[[], None]]]:
    return [
        (label, partial(open_web_page, parent, QUrl(url)))
        for label, url, addresses in _ADDRESS_BUTTONS
        if any(address in text for address in addresses)
    ]
