"""The notice beside the strip that says that an operation has finished."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from perutzms_launcher.ui.colors import current_colors
from perutzms_launcher.ui.signs import Sign, sign_icon

_SIGN_SIZE = 18
_CORNER_RADIUS = 8
_OUTLINE_COLOR = QColor(128, 128, 128, 115)


class DoneNotice(QWidget):
    """A small window with a check mark and a text, which does not take the focus.

    Args:
        parent: The widget that the notice belongs to.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._sign = QLabel()
        self._label = QLabel()
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        layout.addWidget(self._sign)
        layout.addWidget(self._label)

    def text(self) -> str:
        """Return the text."""
        return self._label.text()

    def set_text(self, text: str) -> None:
        """Change the text and fit the size of the notice to it.

        Args:
            text: The new text, shown as plain text.
        """
        icon = sign_icon(Sign.DONE, current_colors().text, _SIGN_SIZE)
        self._sign.setPixmap(icon.pixmap(_SIGN_SIZE, _SIGN_SIZE))
        self._label.setText(text)
        self.adjustSize()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(self.palette().color(QPalette.ColorRole.Window))
        painter.setPen(QPen(_OUTLINE_COLOR, 1))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            _CORNER_RADIUS,
            _CORNER_RADIUS,
        )
        painter.end()
