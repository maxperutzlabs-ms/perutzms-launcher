"""A box with rows: a text on the left and a widget, such as a button, on the right."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from perutzms_launcher.ui.colors import LINE_STYLE
from perutzms_launcher.ui.labels import MutedLabel, TextLabel

_STYLE = """
Card {
    background: palette(base);
    border: 1px solid rgba(128, 128, 128, 70);
    border-radius: 6px;
}
"""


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
        """Return the title and the detail, one per line."""
        return "\n".join(filter(None, (self._title.text(), self._detail.text())))


class Card(QFrame):
    """A box with rows that are separated by thin lines."""

    def __init__(self) -> None:
        super().__init__()
        self.setStyleSheet(_STYLE)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(1, 1, 1, 1)
        self._layout.setSpacing(0)
        self._rows: list[CardRow] = []

    def add_row(self, row: CardRow) -> None:
        """Add a row at the end.

        Args:
            row: The row.
        """
        if self._rows:
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet(LINE_STYLE)
            self._layout.addWidget(line)
        self._layout.addWidget(row)
        self._rows.append(row)

    def text(self) -> str:
        """Return the texts of the rows, separated by empty lines."""
        return "\n\n".join(row.text() for row in self._rows)
