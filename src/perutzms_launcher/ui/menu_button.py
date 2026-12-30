"""The button at the end of the strip that opens its menu."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import (
    QMenu,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolButton,
    QWidget,
)

from perutzms_launcher.ui.colors import current_colors

_NAME = "Menu"
_DOT_OFFSET = QPointF(10, -9)
"""Center of the dot, seen from the center of the button."""
_DOT_RADIUS = 5
_DOT_GAP = 2


class MenuButton(QToolButton):
    """A button with the menu sign, and a dot while the menu has something new.

    Args:
        parent: The strip.
        menu: The menu that a click opens.
    """

    def __init__(self, parent: QWidget, menu: QMenu) -> None:
        super().__init__(parent)
        self._news = ""
        self.setText("☰")
        self.setAutoRaise(True)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.set_news("")

    def set_news(self, news: str) -> None:
        """Show or remove the dot.

        Args:
            news: What is new, for the tooltip and for screen readers, or `''` to
                remove the dot.
        """
        self._news = news
        self.setToolTip(f"{_NAME}: {news}" if news else _NAME)
        self.setAccessibleName(f"{_NAME}, {news}" if news else _NAME)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._news:
            super().paintEvent(event)
            return
        center = QRectF(self.rect()).center() + _DOT_OFFSET
        gap = _DOT_RADIUS + _DOT_GAP
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        outside.addEllipse(center, gap, gap)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        painter = QStylePainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(outside)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        painter.setClipping(False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(current_colors().text)
        painter.drawEllipse(center, _DOT_RADIUS, _DOT_RADIUS)
        painter.end()
