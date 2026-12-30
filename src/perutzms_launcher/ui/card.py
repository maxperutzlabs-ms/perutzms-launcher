"""A box with rows: a text on the left and a widget, such as a button, on the right."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from perutzms_launcher.ui.colors import current_colors
from perutzms_launcher.ui.labels import MutedLabel, TextLabel

_CORNER_RADIUS = 6
_LINE_COLOR = QColor(128, 128, 128, 70)


class Tag(QLabel):
    """A short text on a colored background, for the end of a `CardRow`.

    Args:
        text: The text.
        warning: If True, the color is the one for something that the user should
            check. Otherwise, it is grey. Defaults to False.
    """

    def __init__(self, text: str, *, warning: bool = False) -> None:
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._warning = warning
        self._apply_colors()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply_colors)

    def _apply_colors(self) -> None:
        colors = current_colors()
        background = colors.warning if self._warning else colors.neutral
        text = colors.on_warning if self._warning else colors.on_neutral
        self.setStyleSheet(
            f"background: {background.name()}; color: {text.name()};"
            "border-radius: 3px; padding: 2px 7px;"
        )


class CardRow(QWidget):
    """A row of a `Card`.

    Args:
        title: The text of the row, shown as plain text.
        detail: Text below the title, shown in grey as plain text. Hidden while it
            is empty. Defaults to `''`.
        side: Widget at the right end, or None. Defaults to None.
    """

    def __init__(
        self, title: str, detail: str = "", side: QWidget | None = None
    ) -> None:
        super().__init__()
        self._title = TextLabel("")
        self._detail = MutedLabel("")
        self._tag = side if isinstance(side, Tag) else None
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self._title)
        texts.addWidget(self._detail)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(14)
        layout.addLayout(texts, 1)
        if side is not None:
            layout.addWidget(side, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.set_text(title, detail)

    def set_text(self, title: str, detail: str = "") -> None:
        """Change the texts.

        Args:
            title: The new text of the row.
            detail: The new text below it, or `''` to hide it. Defaults to `''`.
        """
        self._title.setText(title)
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))

    def text(self) -> str:
        """Return the title, with the text of a `Tag`, and the detail below it."""
        title = self._title.text()
        if self._tag is not None:
            title = f"{title} ({self._tag.text()})"
        return "\n".join(filter(None, (title, self._detail.text())))


class Card(QWidget):
    """A box with rows that are separated by thin lines. Rows can be hidden.

    It is painted, because the widgets in a box with a style sheet keep their colors
    when the mode of Windows changes.
    """

    def __init__(self) -> None:
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(1, 1, 1, 1)
        self._layout.setSpacing(1)
        self._rows: list[CardRow] = []

    def add_row(self, row: CardRow) -> None:
        """Add a row at the end.

        Args:
            row: The row.
        """
        self._layout.addWidget(row)
        self._rows.append(row)

    def text(self) -> str:
        """Return the texts of the rows, separated by empty lines."""
        return "\n\n".join(row.text() for row in self._rows)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(self.palette().color(QPalette.ColorRole.Base))
        painter.setPen(QPen(_LINE_COLOR, 1))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            _CORNER_RADIUS,
            _CORNER_RADIUS,
        )
        for row in [row for row in self._rows if not row.isHidden()][1:]:
            painter.fillRect(1, row.y() - 1, self.width() - 2, 1, _LINE_COLOR)
        painter.end()
