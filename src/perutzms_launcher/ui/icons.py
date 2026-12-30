"""Drawn application icons.

Until the launcher ships real icons, every application shows the initials of
its name on a coloured square. A badge in a corner marks every state except
installed, and another badge an available update. The states differ
by more than colour: by the shape of the badge, or by a grey icon.
"""

from __future__ import annotations

import zlib
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap, QPolygonF

from perutzms_launcher.reconcile import PackageState

ICON_SIZE = 48

_HUES = (210, 150, 30, 280, 0, 180, 330, 90)
_BADGE_SIZE = 18
_SCALE = 2
"""Drawn at twice the size, so that icons stay sharp with display scaling."""
_BADGE_COLOR = QColor("#c0392b")
_UPDATE_BADGE_COLOR = QColor("#1f6fb2")


def application_icon(
    name: str, state: PackageState | None, *, update: bool = False
) -> QIcon:
    """Draw the icon of an application.

    Installed applications are in full colour. Not installed ones are grey with
    a triangle in the lower right corner, an installation change has a round
    badge in the upper right corner, a broken installation is grey with the same
    round badge, and an unknown state (None) is grey with a square badge. An
    available update adds an upward arrow in the upper left corner.

    Args:
        name: Name of the application, whose initials are drawn.
        state: Installation state of the application's package, or None if it
            is unknown.
        update: Whether a newer version of the package is available.

    Returns:
        The icon, ICON_SIZE pixels square.
    """
    size = ICON_SIZE * _SCALE
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = _painter(image)
    _draw_initials(painter, name)
    painter.end()
    if state not in (PackageState.INSTALLED, PackageState.INSTALLATION_CHANGE):
        image = _greyed(image)
    painter = _painter(image)
    if state is PackageState.NOT_INSTALLED:
        _draw_triangle_badge(painter)
    elif state in (PackageState.INSTALLATION_CHANGE, PackageState.BROKEN):
        _draw_round_badge(painter)
    elif state is None:
        _draw_square_badge(painter)
    if update:
        _draw_arrow_badge(painter)
    painter.end()
    image.setDevicePixelRatio(_SCALE)
    return QIcon(QPixmap.fromImage(image))


def _painter(image: QImage) -> QPainter:
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(_SCALE, _SCALE)
    return painter


def _initials(name: str) -> str:
    words = name.split()
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return name[:2].upper()


def _draw_initials(painter: QPainter, name: str) -> None:
    hue = _HUES[zlib.crc32(name.encode()) % len(_HUES)]
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor.fromHsv(hue, 170, 190))
    painter.drawRoundedRect(QRectF(2, 2, ICON_SIZE - 4, ICON_SIZE - 4), 8, 8)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(ICON_SIZE // 3)
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(
        QRectF(0, 0, ICON_SIZE, ICON_SIZE),
        Qt.AlignmentFlag.AlignCenter,
        _initials(name),
    )


def _greyed(image: QImage) -> QImage:
    grey = image.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
        QImage.Format.Format_ARGB32
    )
    result = QImage(image.size(), QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setOpacity(0.6)
    painter.drawImage(0, 0, grey)
    painter.setOpacity(1)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.drawImage(0, 0, image)
    painter.end()
    return result


def _draw_triangle_badge(painter: QPainter) -> None:
    painter.setPen(QColor("white"))
    painter.setBrush(_BADGE_COLOR)
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(ICON_SIZE, ICON_SIZE - _BADGE_SIZE),
                QPointF(ICON_SIZE, ICON_SIZE),
                QPointF(ICON_SIZE - _BADGE_SIZE, ICON_SIZE),
            ]
        )
    )


def _draw_arrow_badge(painter: QPainter) -> None:
    painter.setPen(QColor("white"))
    painter.setBrush(_UPDATE_BADGE_COLOR)
    half, shaft = _BADGE_SIZE / 2, _BADGE_SIZE / 5
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(half, 0),
                QPointF(_BADGE_SIZE, half),
                QPointF(half + shaft, half),
                QPointF(half + shaft, _BADGE_SIZE),
                QPointF(half - shaft, _BADGE_SIZE),
                QPointF(half - shaft, half),
                QPointF(0, half),
            ]
        )
    )


def _draw_round_badge(painter: QPainter) -> None:
    rectangle = QRectF(ICON_SIZE - _BADGE_SIZE, 0, _BADGE_SIZE, _BADGE_SIZE)
    _draw_badge(painter, rectangle, "!", painter.drawEllipse)


def _draw_square_badge(painter: QPainter) -> None:
    rectangle = QRectF(ICON_SIZE - _BADGE_SIZE, 0, _BADGE_SIZE, _BADGE_SIZE)
    _draw_badge(painter, rectangle, "?", painter.drawRect)


def _draw_badge(
    painter: QPainter,
    rectangle: QRectF,
    text: str,
    draw_shape: Callable[[QRectF], None],
) -> None:
    painter.setPen(QColor("white"))
    painter.setBrush(_BADGE_COLOR)
    draw_shape(rectangle)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(_BADGE_SIZE - 6)
    painter.setFont(font)
    painter.drawText(rectangle, Qt.AlignmentFlag.AlignCenter, text)
