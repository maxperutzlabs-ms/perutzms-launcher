"""The button of an application in the strip."""

from __future__ import annotations

import math
import time
from enum import Enum, auto

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QContextMenuEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QMenu, QToolButton, QWidget

from perutzms_launcher.system import animations_enabled
from perutzms_launcher.ui.colors import current_colors
from perutzms_launcher.ui.icons import scaled

_LINE_DISTANCE = 1
"""Space between the icon and the centre of the line, in pixels."""
_LINE_RADIUS = 12
_LINE_WIDTH = 3
_TRACK_OPACITY = 0.25
_MOVING_PART = 0.28
_ROUND_TIME = 1.4
"""Time in which the line runs once around the icon, in seconds."""
_FRAME_INTERVAL = 30
"""Time between two pictures of the moving line, in milliseconds."""


class Activity(Enum):
    """What happens to an application while a line runs around its icon."""

    CHANGING = auto()
    """Its package is being installed, updated, reinstalled or uninstalled."""
    STARTING = auto()


class ApplicationButton(QToolButton):
    """A button that shows with a line around its icon that something happens.

    The line is grey during a change and green during a start. Its position
    follows the clock, so it moves on without a jump when the strip replaces the
    button by a new one. If the user has switched off animations in Windows, the
    line is closed and stands still. Its size follows the size of the icon.

    A right-click opens a menu with the actions of the button. The menu closes
    when the button is deleted.

    Args:
        parent: The strip.

    Attributes:
        activity: What happens to the application, or None. Set with
            `show_activity()`.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.activity: Activity | None = None
        self._menu = QMenu(self)
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(_FRAME_INTERVAL)
        self._frame_timer.timeout.connect(self.update)

    def show_activity(self, activity: Activity | None) -> None:
        """Show the line of an activity, or remove it.

        Args:
            activity: What happens to the application, or None if nothing does.
        """
        if activity is self.activity:
            return
        self.activity = activity
        if activity is not None and animations_enabled():
            self._frame_timer.start()
        else:
            self._frame_timer.stop()
        self.update()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        # Not Qt's ActionsContextMenu: it crashes if the button is deleted while
        # its menu is open, which happens when a refresh replaces the buttons.
        self._menu.addActions(self.actions())
        self._menu.popup(event.globalPos())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.activity is None:
            return
        colors = current_colors()
        color = (
            colors.starting if self.activity is Activity.STARTING else colors.neutral
        )
        icon_size = self.iconSize().width()
        size = icon_size + 2 * _LINE_DISTANCE
        radius = scaled(_LINE_RADIUS, icon_size)
        width = scaled(_LINE_WIDTH, icon_size)
        line = QRectF(0, 0, size, size)
        line.moveCenter(QRectF(self.rect()).center())
        pen = QPen(color, width)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._frame_timer.isActive():
            track = QColor(colors.neutral)
            track.setAlphaF(_TRACK_OPACITY)
            painter.setPen(QPen(track, width))
            painter.drawRoundedRect(line, radius, radius)
            _make_moving(pen, 4 * (size - 2 * radius) + 2 * math.pi * radius)
        painter.setPen(pen)
        painter.drawRoundedRect(line, radius, radius)
        painter.end()


def _make_moving(pen: QPen, length: float) -> None:
    """Let the pen draw only the moving part of a closed line of this length."""
    # Dash lengths and offsets are in units of the pen's width.
    length /= pen.widthF()
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setDashPattern([_MOVING_PART * length, (1 - _MOVING_PART) * length])
    pen.setDashOffset(-(time.monotonic() / _ROUND_TIME % 1) * length)
