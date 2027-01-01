"""A box with rows: a text on the left and a widget, such as a button, on the right."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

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
        title: The text of the row, shown as plain text. Hidden while it is empty.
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
        self._texts = QVBoxLayout()
        self._texts.setSpacing(2)
        self._texts.addWidget(self._title)
        self._texts.addWidget(self._detail)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(14)
        layout.addLayout(self._texts, 1)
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
        self._title.setVisible(bool(title))
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))

    def add_widget(self, widget: QWidget, *, indent: int = 0) -> None:
        """Add a widget below the texts.

        Args:
            widget: The widget.
            indent: Space on the left of the widget in pixels. Defaults to 0.
        """
        line = QHBoxLayout()
        line.setContentsMargins(indent, 0, 0, 0)
        line.addWidget(widget, 1)
        # Without it, the line would limit the width of the row to 0 while the widget
        # is hidden.
        line.addStretch(0)
        self._texts.addLayout(line)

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
        self._in_box = False

    def add_row(self, row: CardRow) -> None:
        """Add a row at the end.

        Args:
            row: The row.
        """
        self._layout.addWidget(row)
        self._rows.append(row)

    def set_rows(self, rows: Sequence[CardRow]) -> None:
        """Replace the rows.

        Args:
            rows: The new rows, which may include rows that the box already has. The
                other old rows are deleted.
        """
        for row in self._rows:
            if row not in rows:
                self._layout.removeWidget(row)
                row.hide()
                row.deleteLater()
        self._rows = list(rows)
        for index, row in enumerate(rows):
            self._layout.insertWidget(index, row)
        self.update()

    def put_in_box(self) -> ScrollingBox:
        """Return a box that scrolls the rows, instead of the card's own box."""
        self._in_box = True
        self._layout.setContentsMargins(0, 0, 0, 0)
        return ScrollingBox(self)

    def text(self) -> str:
        """Return the texts of the rows, separated by empty lines."""
        return "\n\n".join(row.text() for row in self._rows)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._in_box:
            _paint_box(self)
        painter = QPainter(self)
        for row in [row for row in self._rows if not row.isHidden()][1:]:
            painter.fillRect(row.x(), row.y() - 1, row.width(), 1, _LINE_COLOR)
        painter.end()


class ScrollingBox(QWidget):
    """A box in which the rows of a card scroll.

    The box has a closed outline, so that the rows at its edges do not look cut off.

    Create it with `Card.put_in_box()`, which also turns off the card's own box.

    Args:
        card: The card.
    """

    def __init__(self, card: Card) -> None:
        super().__init__()
        self._card = card
        area = QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(card)
        for widget in (area.viewport(), card):
            widget.setAutoFillBackground(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.addWidget(area)

    def limit_height(self, width: int) -> None:
        """Keep the box from growing higher than its rows.

        Args:
            width: The width of the box in pixels.
        """
        self.setMaximumHeight(self._card.heightForWidth(width - 2) + 2)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        _paint_box(self)


def _paint_box(widget: QWidget) -> None:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(widget.palette().color(QPalette.ColorRole.Base))
    painter.setPen(QPen(_LINE_COLOR, 1))
    painter.drawRoundedRect(
        QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
        _CORNER_RADIUS,
        _CORNER_RADIUS,
    )
    painter.end()
