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
from perutzms_launcher.ui.icons import ICON_SIZE

_NAME = "Menu"
_BAR_LENGTH = 14
_BAR_DISTANCE = 5
"""Distance between the centers of two bars of the menu sign."""
_BAR_THICKNESS = 2
_DOT_OFFSET = QPointF(10, -9)
"""Center of the dot, seen from the center of a button for medium icons."""
_DOT_RADIUS = 5
_DOT_GAP = 2
_SMALLEST_SCALE = 0.8
"""Scale of the sign and the dot, compared with medium icons, for small icons."""


class MenuButton(QToolButton):
    """A button with the menu sign, and a dot while the menu has something new.

    Args:
        parent: The strip.
        menu: The menu that a click opens.
    """

    def __init__(self, parent: QWidget, menu: QMenu) -> None:
        super().__init__(parent)
        self._news = ""
        self._scale = 1.0
        self.setAutoRaise(True)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.set_news("")

    def set_icon_size(self, size: int) -> None:
        """Make the button as large as an icon; its sign and dot grow with it.

        With small icons, the sign and the dot stay large enough to be seen.

        Args:
            size: Width and height of the icons in the strip, in pixels.
        """
        self._scale = max(size / ICON_SIZE, _SMALLEST_SCALE)
        self.setFixedSize(size, size)
        self.update()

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
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        middle = QRectF(self.rect()).center()
        if self._news:
            center = middle + _DOT_OFFSET * self._scale
            radius = _DOT_RADIUS * self._scale
            gap = radius + _DOT_GAP * self._scale
            around_dot = QPainterPath()
            around_dot.addRect(QRectF(self.rect()))
            around_dot.addEllipse(center, gap, gap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(current_colors().text)
            painter.drawEllipse(center, radius, radius)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setClipPath(around_dot)
        for bar in self._bars(middle):
            painter.fillRect(bar, current_colors().text)
        painter.end()

    def _bars(self, middle: QPointF) -> list[QRectF]:
        """Return the bars of the menu sign, equally thick and equally far apart."""
        ratio = self.devicePixelRatioF()
        length = _BAR_LENGTH * self._scale
        thickness = round(_BAR_THICKNESS * max(1, self._scale) * ratio) / ratio
        distance = round(_BAR_DISTANCE * self._scale * ratio) / ratio
        return [
            QRectF(
                middle.x() - length / 2,
                middle.y() + position * distance - thickness / 2,
                length,
                thickness,
            )
            for position in (-1, 0, 1)
        ]
