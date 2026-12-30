"""Small signs drawn with lines, for the notices, the menus and the dialogs."""

from __future__ import annotations

from enum import Enum, auto

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_GRID = 24
"""Width and height of the square on which the signs are defined."""
_LINE_WIDTH = 2
_SCALE = 2
"""Drawn at twice the size, so that signs stay sharp with display scaling."""
_DISABLED_OPACITY = 0.45


class Sign(Enum):
    """A drawn sign."""

    DETAILS = auto()
    DOCUMENTATION = auto()
    DONE = auto()
    HELP = auto()
    INSTALL = auto()
    LOG = auto()
    NEW_LIST = auto()
    PROBLEM = auto()
    QUIT = auto()
    REFRESH = auto()
    SETTINGS = auto()
    START = auto()
    UNINSTALL = auto()
    UPDATE = auto()
    WARNING = auto()


def sign_icon(sign: Sign, color: QColor, size: int) -> QIcon:
    """Draw a sign as an icon, which is dimmed on a disabled button.

    Args:
        sign: The sign.
        color: Color of its lines.
        size: Width and height of the icon in pixels.

    Returns:
        The icon, with a transparent background.
    """
    icon = QIcon(_pixmap(sign, color, size, 1.0))
    icon.addPixmap(_pixmap(sign, color, size, _DISABLED_OPACITY), QIcon.Mode.Disabled)
    return icon


def sign_path(sign: Sign) -> QPainterPath:
    """Return the lines of a sign.

    Args:
        sign: The sign.

    Returns:
        The lines, on a square of 24 units.
    """
    match sign:
        case Sign.DETAILS:
            return _circled(lines([(12, 11), (12, 17)], [(12, 7.5), (12, 7.7)]))
        case Sign.DOCUMENTATION:
            path = lines([(4, 18), (4, 5), (10, 5)])
            path.arcTo(QRectF(8, 5, 4, 4), 90, -90)
            path.lineTo(12, 20)
            path.arcTo(QRectF(8, 18, 4, 4), 0, 90)
            path.lineTo(4, 18)
            path.moveTo(20, 18)
            path.lineTo(20, 5)
            path.lineTo(14, 5)
            path.arcTo(QRectF(12, 5, 4, 4), 90, 90)
            path.moveTo(12, 20)
            path.arcTo(QRectF(12, 18, 4, 4), 180, -90)
            path.lineTo(20, 18)
            return path
        case Sign.DONE:
            return lines([(4, 13), (9, 18), (20, 6)])
        case Sign.HELP:
            path = lines([(12, 16.5), (12, 16.7)], [(9.5, 9.5), (9.5, 9.5)])
            path.arcTo(QRectF(9.5, 7, 5, 5), 180, -246)
            path.cubicTo(12.3, 12.2, 12, 12.6, 12, 13.5)
            return _circled(path)
        case Sign.INSTALL:
            return lines(
                [(12, 3), (12, 15)], [(6, 10), (12, 16), (18, 10)], [(5, 21), (19, 21)]
            )
        case Sign.LOG:
            return lines(
                [(6, 3), (15, 3), (19, 7), (19, 21), (6, 21), (6, 3)],
                [(9, 12), (16, 12)],
                [(9, 16), (16, 16)],
            )
        case Sign.NEW_LIST:
            return lines(
                [(4, 6), (14, 6)],
                [(4, 12), (11, 12)],
                [(4, 18), (11, 18)],
                [(18, 11), (18, 19)],
                [(14, 15), (22, 15)],
            )
        case Sign.PROBLEM:
            return _circled(lines([(12, 7), (12, 13)], [(12, 16.5), (12, 16.7)]))
        case Sign.QUIT:
            path = lines([(12, 3), (12, 12)])
            circle = QRectF(4, 4.8, 16, 16)
            path.arcMoveTo(circle, 133)
            path.arcTo(circle, 133, 274)
            return path
        case Sign.REFRESH:
            path = lines([(20, 5), (20, 11), (14, 11)])
            circle = QRectF(4, 3.7, 16, 16)
            path.arcMoveTo(circle, 5)
            path.arcTo(circle, 5, 313)
            return path
        case Sign.SETTINGS:
            path = lines([(4, 7), (13, 7)], [(18, 7), (20, 7)])
            path.addEllipse(QPointF(15.5, 7), 2.5, 2.5)
            path.addPath(lines([(4, 17), (6, 17)], [(11, 17), (20, 17)]))
            path.addEllipse(QPointF(8.5, 17), 2.5, 2.5)
            return path
        case Sign.START:
            return lines([(7, 4), (19, 12), (7, 20), (7, 4)])
        case Sign.UNINSTALL:
            return lines(
                [(4, 7), (20, 7)],
                [(9, 7), (9, 4), (15, 4), (15, 7)],
                [(6, 7), (7, 21), (17, 21), (18, 7)],
            )
        case Sign.UPDATE:
            return lines([(12, 20), (12, 5)], [(5, 12), (12, 5), (19, 12)])
        case Sign.WARNING:
            return lines(
                [(12, 3), (2, 20), (22, 20), (12, 3)],
                [(12, 10), (12, 14)],
                [(12, 17), (12, 17.2)],
            )


def lines(*points: list[tuple[float, float]]) -> QPainterPath:
    """Return a path of straight lines.

    Args:
        points: The points of each line, which the path connects in their order.

    Returns:
        The path.
    """
    path = QPainterPath()
    for first, *others in points:
        path.moveTo(QPointF(*first))
        for point in others:
            path.lineTo(QPointF(*point))
    return path


def _circled(path: QPainterPath) -> QPainterPath:
    path.addEllipse(QPointF(12, 12), 9, 9)
    return path


def _pixmap(sign: Sign, color: QColor, size: int, opacity: float) -> QPixmap:
    pixmap = QPixmap(QSize(size, size) * _SCALE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(opacity)
    painter.scale(size * _SCALE / _GRID, size * _SCALE / _GRID)
    painter.strokePath(
        sign_path(sign),
        QPen(
            color,
            _LINE_WIDTH,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        ),
    )
    painter.end()
    pixmap.setDevicePixelRatio(_SCALE)
    return pixmap
