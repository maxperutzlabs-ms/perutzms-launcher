"""The layout that all questions and messages of the launcher share."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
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
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher.ui.card import Card
from perutzms_launcher.ui.colors import LINE_STYLE, current_colors
from perutzms_launcher.ui.icons import ICON_SIZE, launcher_icon
from perutzms_launcher.ui.labels import HeadingLabel, MutedLabel, TextLabel
from perutzms_launcher.ui.main_button import MainButton
from perutzms_launcher.ui.signs import Sign, sign_icon

_WIDTH = 480
_MARGIN = 20
_SPACING = 12
_SIGN_SIZE = 32
_TITLE_BAR = 40
"""Height in pixels kept free for the title bar, which Qt knows only later."""
_LIST_HEIGHT = 240
"""Height in pixels from which a list or a card scrolls instead of growing."""


class MessageDialog(QDialog):
    """A dialog with a picture, a heading, texts and a row of buttons.

    Add the content in the order in which it is shown, then the buttons, then
    open the dialog with `open_centred()` or `run()`. Esc and the window's X
    reject the dialog. Ctrl+C copies all texts except those of other widgets, unless
    a widget with a selection of its own has the focus. A screen reader gets the
    same text as the description of the dialog.

    Args:
        parent: The widget that the dialog belongs to, or None.
        title: Title of the window.
        heading: What the dialog is about, in a short sentence. Shown as plain
            text.
        picture: A sign, or a function that draws the icon of a tool, before the
            heading. The function is called again by `draw_picture()`. If None
            (default), shows the icon of the launcher.
        subtitle: Text below the heading, shown as plain text. Defaults to `''`.
        width: Width of the dialog in pixels. Defaults to 480.
    """

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        heading: str,
        *,
        picture: Sign | Callable[[], QIcon] | None = None,
        subtitle: str = "",
        width: int = _WIDTH,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._width = width
        self._picture = launcher_icon if picture is None else picture
        self._picture_label = QLabel()
        self._texts: list[str | Card] = [text for text in (heading, subtitle) if text]
        self._resizable = False
        self._has_field = False

        header = QGridLayout()
        header.setHorizontalSpacing(14)
        header.setVerticalSpacing(0)
        header.setColumnStretch(1, 1)
        header.addWidget(
            self._picture_label,
            0,
            0,
            2 if subtitle else 1,
            1,
            Qt.AlignmentFlag.AlignVCenter,
        )
        header.addWidget(HeadingLabel(heading), 0, 1)
        if subtitle:
            header.addWidget(MutedLabel(subtitle), 1, 1)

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

        self.draw_picture()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.draw_picture)

    def draw_picture(self) -> None:
        """Draw the picture again, for the current mode of Windows."""
        if isinstance(self._picture, Sign):
            colors = current_colors()
            color = (
                colors.error if self._picture is Sign.PROBLEM else colors.warning_sign
            )
            icon = sign_icon(self._picture, color, _SIGN_SIZE)
            self._picture_label.setPixmap(icon.pixmap(_SIGN_SIZE, _SIGN_SIZE))
        else:
            self._picture_label.setPixmap(self._picture().pixmap(ICON_SIZE, ICON_SIZE))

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
        label = MutedLabel(text) if muted else TextLabel(text)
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

    def add_card(self, card: Card) -> None:
        """Add a box with rows, which scrolls if it is long.

        Args:
            card: The box. Its texts may change while the dialog is open.
        """
        self._texts.append(card)
        if card.heightForWidth(self._width - 2 * _MARGIN) <= _LIST_HEIGHT:
            self._body.addWidget(card)
            return
        area = QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(card)
        area.setMinimumHeight(_LIST_HEIGHT)
        self._body.addWidget(area, 1)
        self._resizable = True

    def add_table(self, rows: Sequence[tuple[str, str]]) -> None:
        """Add a table of names and values.

        Args:
            rows: The name, shown in grey, and the value of each row, both shown as
                plain text.
        """
        table = QGridLayout()
        table.setHorizontalSpacing(24)
        table.setVerticalSpacing(4)
        table.setColumnStretch(1, 1)
        for number, (name, value) in enumerate(rows):
            table.addWidget(
                MutedLabel(name), number, 0, alignment=Qt.AlignmentFlag.AlignTop
            )
            table.addWidget(TextLabel(value), number, 1)
        self._texts.append("\n".join(f"{name}: {value}" for name, value in rows))
        self._body.addLayout(table)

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
        self,
        text: str,
        role: QDialogButtonBox.ButtonRole,
        *,
        default: bool = False,
        filled: bool = True,
    ) -> QPushButton:
        """Add a button.

        Args:
            text: Text of the button, which names the action.
            role: The role. A button to accept or to reject closes the dialog.
            default: If True, Enter clicks the button. Defaults to False.
            filled: If True, a default button is filled with the accent color, as the
                main button of the dialog. Has no effect on other buttons. Defaults to
                True.

        Returns:
            The button.
        """
        button = MainButton(text) if default and filled else QPushButton(text)
        self._buttons.addButton(button, role)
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
        self.fit()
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
        self.fit()
        return self.exec() == QDialog.DialogCode.Accepted

    def fit(self) -> None:
        """Fit the size of the dialog to its content."""
        layout = self.layout()
        if layout is None:
            return
        # Qt would pass style sheets and changed texts on to the outer layouts only
        # when it processes events.
        for widget in reversed(self.findChildren(QWidget)):
            widget.ensurePolished()
            if (inner := widget.layout()) is not None:
                inner.invalidate()
                inner.activate()
        layout.invalidate()
        layout.activate()
        width = max(self._width, layout.totalMinimumSize().width())
        for area in self.findChildren(QScrollArea):
            if (content := area.widget()) is not None:
                # Its own size hint ignores that the texts wrap.
                area.setMaximumHeight(content.heightForWidth(width - 2 * _MARGIN))
        layout.invalidate()
        layout.activate()
        height = layout.totalHeightForWidth(width)
        if not self._resizable:
            self.setFixedSize(width, height)
            return
        screen = self._target_screen()
        if screen is not None:
            height = min(height, screen.availableGeometry().height() - _TITLE_BAR)
        self.setMinimumWidth(width)
        self.resize(width, height)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Copy):
            QGuiApplication.clipboard().setText(self._text("\n\n"))
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        self.setAccessibleDescription(self._text("\n"))
        super().showEvent(event)
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.Alert))

    def _target_screen(self) -> QScreen | None:
        parent = self.parentWidget()
        screen = None if parent is None else parent.screen()
        return screen or QGuiApplication.primaryScreen()

    def _text(self, separator: str) -> str:
        return separator.join(
            text.text() if isinstance(text, Card) else text for text in self._texts
        )
