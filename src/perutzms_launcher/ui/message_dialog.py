"""The layout that all questions and messages of the launcher share."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
    QFont,
    QGuiApplication,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPalette,
    QScreen,
    QShowEvent,
    QTextDocumentFragment,
)
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher.ui.colors import LINE_STYLE, current_colors
from perutzms_launcher.ui.icons import ICON_SIZE
from perutzms_launcher.ui.signs import Sign, sign_icon

_WIDTH = 480
_MARGIN = 20
_SPACING = 12
_SIGN_SIZE = 32
_TITLE_BAR = 40
"""Height in pixels kept free for the title bar, which Qt knows only later."""
_HEADING_SCALE = 1.45
_LIST_HEIGHT = 240
"""Height in pixels from which a list scrolls instead of growing."""


class MessageDialog(QDialog):
    """A dialog with a picture, a heading, texts and a row of buttons.

    Add the content in the order in which it is shown, then the buttons, then
    open the dialog with `open_centred()` or `run()`. Esc and the window's X
    reject the dialog. Ctrl+C copies the heading, the texts and the lists, unless
    a widget with a selection of its own has the focus. A screen reader gets the
    same text as the description of the dialog.

    Args:
        parent: The widget that the dialog belongs to, or None.
        title: Title of the window.
        heading: What the dialog is about, in a short sentence. Shown as plain
            text.
        picture: Icon of a tool, or a sign, before the heading. Defaults to None.
        subtitle: Text below the heading, shown as plain text. Defaults to `''`.
        width: Width of the dialog in pixels. Defaults to 480.
    """

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        heading: str,
        *,
        picture: QIcon | Sign | None = None,
        subtitle: str = "",
        width: int = _WIDTH,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._width = width
        self._picture = picture
        self._picture_label = QLabel()
        self._muted: list[QLabel] = []
        self._texts = [text for text in (heading, subtitle) if text]
        self._resizable = False
        self._has_field = False

        header = QGridLayout()
        header.setHorizontalSpacing(14)
        header.setVerticalSpacing(0)
        header.setColumnStretch(1, 1)
        if picture is not None:
            header.addWidget(
                self._picture_label,
                0,
                0,
                2 if subtitle else 1,
                1,
                Qt.AlignmentFlag.AlignVCenter,
            )
        heading_label = _text_label(heading)
        font = heading_label.font()
        font.setPointSizeF(font.pointSizeF() * _HEADING_SCALE)
        font.setWeight(QFont.Weight.DemiBold)
        heading_label.setFont(font)
        header.addWidget(heading_label, 0, 1)
        if subtitle:
            header.addWidget(self._muted_label(subtitle), 1, 1)

        self._body = QVBoxLayout()
        self._body.setContentsMargins(_MARGIN, _MARGIN, _MARGIN, _MARGIN)
        self._body.setSpacing(_SPACING)
        self._body.addLayout(header)

        self._buttons = QDialogButtonBox()
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        footer = QFrame()
        footer.setAutoFillBackground(True)
        footer.setBackgroundRole(QPalette.ColorRole.Base)
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(_MARGIN, _SPACING, _MARGIN, _SPACING)
        footer_layout.addWidget(self._buttons)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(LINE_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self._body, 1)
        layout.addWidget(line)
        layout.addWidget(footer)

        self._apply_colors()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply_colors)

    def add_text(self, text: str, *, muted: bool = False, rich: bool = False) -> None:
        """Add a paragraph, or nothing if the text is empty.

        Args:
            text: The text.
            muted: If True, shows the text in grey, for something less important.
                Defaults to False.
            rich: If True, shows the text as rich text whose links open in the web
                browser. Otherwise, shows it as plain text. Defaults to False.
        """
        if not text:
            return
        label = self._muted_label(text) if muted else _text_label(text)
        if rich:
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            label.setOpenExternalLinks(True)
            text = QTextDocumentFragment.fromHtml(text).toPlainText()
        self._texts.append(text)
        self._body.addWidget(label)

    def add_list(self, items: Sequence[str]) -> None:
        """Add a box with one paragraph per item, which scrolls if it is long.

        Args:
            items: The items, shown as plain text.
        """
        text = "\n\n".join(items)
        listing = QTextEdit()
        listing.setReadOnly(True)
        listing.setTabChangesFocus(True)
        listing.setPlainText(text)
        document = listing.document()
        document.setTextWidth(self._width - 2 * (_MARGIN + listing.frameWidth()))
        height = round(document.size().height()) + 2 * listing.frameWidth() + 2
        if height <= _LIST_HEIGHT:
            listing.setFixedHeight(height)
            self._body.addWidget(listing)
        else:
            listing.setMinimumHeight(_LIST_HEIGHT)
            self._body.addWidget(listing, 1)
            self._resizable = True
        self._texts.append(text)

    def add_widget(self, widget: QWidget, *, grows: bool = True) -> None:
        """Add a widget.

        The widget, or its first field, gets the focus when the dialog opens.

        Args:
            widget: The widget.
            grows: If True, the user can resize the dialog, and the widget takes the
                space. Defaults to True.
        """
        self._has_field = True
        self._resizable = self._resizable or grows
        self._body.addWidget(widget, 1 if grows else 0)

    def add_button(
        self, text: str, role: QDialogButtonBox.ButtonRole, *, default: bool = False
    ) -> QPushButton:
        """Add a button.

        Args:
            text: Text of the button, which names the action.
            role: The role. A button to accept or to reject closes the dialog.
            default: If True, Enter clicks the button. Defaults to False.

        Returns:
            The button.
        """
        button = self._buttons.addButton(text, role)
        if default:
            button.setDefault(True)
            if not self._has_field:
                button.setFocus()
        return button

    def open_centred(self) -> None:
        """Open the dialog centred on the available area of the parent's screen.

        Does not wait for the user. The dialog is deleted when it is closed.
        """
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._fit()
        screen = self._target_screen()
        if screen is not None:
            area = screen.availableGeometry()
            left = max(area.left(), area.left() + (area.width() - self.width()) // 2)
            top = max(area.top(), area.top() + (area.height() - self.height()) // 2)
            self.move(left, top)
        self.open()

    def run(self) -> bool:
        """Open the dialog and wait until the user has closed it.

        Returns:
            True if the user accepted, otherwise False.
        """
        self._fit()
        return self.exec() == QDialog.DialogCode.Accepted

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Copy):
            QGuiApplication.clipboard().setText("\n\n".join(self._texts))
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        self.setAccessibleDescription("\n".join(self._texts))
        super().showEvent(event)
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.Alert))

    def _fit(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        self.ensurePolished()
        width = max(self._width, layout.totalMinimumSize().width())
        height = layout.totalHeightForWidth(width)
        if not self._resizable:
            self.setFixedSize(width, height)
            return
        screen = self._target_screen()
        if screen is not None:
            height = min(height, screen.availableGeometry().height() - _TITLE_BAR)
        self.setMinimumWidth(width)
        self.resize(width, height)

    def _target_screen(self) -> QScreen | None:
        parent = self.parentWidget()
        screen = None if parent is None else parent.screen()
        return screen or QGuiApplication.primaryScreen()

    def _muted_label(self, text: str) -> QLabel:
        label = _text_label(text)
        _mute(label)
        self._muted.append(label)
        return label

    def _apply_colors(self) -> None:
        for label in self._muted:
            _mute(label)
        if isinstance(self._picture, Sign):
            colors = current_colors()
            color = (
                colors.error if self._picture is Sign.PROBLEM else colors.warning_sign
            )
            icon = sign_icon(self._picture, color, _SIGN_SIZE)
            self._picture_label.setPixmap(icon.pixmap(_SIGN_SIZE, _SIGN_SIZE))
        elif self._picture is not None:
            self._picture_label.setPixmap(self._picture.pixmap(ICON_SIZE, ICON_SIZE))


def _text_label(text: str) -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    label.setWordWrap(True)
    return label


def _mute(label: QLabel) -> None:
    palette = label.palette()
    palette.setColor(QPalette.ColorRole.WindowText, current_colors().neutral)
    label.setPalette(palette)
