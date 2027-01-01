"""Drawn application icons.

An icon is the picture of a tool, with a round badge in the lower right corner
for every state that the user should notice. The states differ by more than
color: by the sign in the badge, or by a pale picture.
"""

from __future__ import annotations

import zlib
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.strip import Badge
from perutzms_launcher.tool_icons import icon_path
from perutzms_launcher.ui.colors import DARK, current_colors
from perutzms_launcher.ui.signs import Sign, lines, sign_path

ICON_SIZE = 48
"""Width and height of a medium icon in pixels, also in the dialogs.

The lengths in this package that grow with the icons are given for this size.
"""
LARGE_ICON_SIZE = 64
SMALL_ICON_SIZE = 28
"""The picture in it is as large as the icons in the taskbar of Windows 11."""

_LAUNCHER_ICON_FILE = Path(__file__).parents[1] / "assets" / "launcher-icon.png"

_SCALE = 2
"""Drawn at twice the size, so that icons stay sharp with display scaling."""
_PICTURE_MARGIN = 2
"""Space around the picture, the same for all sizes."""
_CORNER_RADIUS = 0.2
"""Radius of the corners as a part of the width of the picture."""
_OUTLINE_COLOR = QColor(128, 128, 128, 115)
_GREY_OPACITY = 0.45
_PALE_OPACITY = 0.55

_BADGE_SIZE = 20
_SMALLEST_BADGE_SIZE = 14
_BADGE_GAP = 1 / 8
"""Width of the gap as a part of the diameter of the badge."""
_SIGN_SCALE = 1 / 40
"""The signs are defined on a square of 24 units and drawn on 12 pixels of a badge
of 20 pixels."""
_SIGN_WIDTH = {
    Badge.UPDATE: 3.6,
    Badge.NOT_INSTALLED: 3.2,
    Badge.INSTALLATION_CHANGE: 3.0,
    Badge.BROKEN: 4.4,
    Badge.UNKNOWN: 3.6,
}

_INITIALS_COLORS = (
    "#7A4FB0",
    "#3E7D3A",
    "#5560B8",
    "#A24A86",
    "#8A5A2B",
    "#4A6378",
    "#2C7A6B",
    "#2F6DB5",
)
"""White letters have a contrast of at least 4.5 to 1 on each of them."""
_INITIALS_SIZE = 0.36
"""Height of the font as a part of the width of the picture."""
_SMALLEST_INITIALS_SIZE = 10


def application_icon(
    picture: QImage,
    badge: Badge | None,
    *,
    pale: bool = False,
    size: int = ICON_SIZE,
) -> QIcon:
    """Draw the icon of an application in the colors of the current mode.

    The corners of the picture are rounded. A picture that fills its square gets
    a thin outline, so that it stays visible on a background of its own color.
    The picture of a tool that is not installed or broken is grey. The badge is
    separated from the picture by a transparent gap.

    Args:
        picture: Square picture of the tool. It is scaled to the size of the icon.
        badge: The badge, or None for an icon without one.
        pale: If True, the picture is partly transparent but keeps its colors.
            Has no effect on a picture that is grey. Defaults to False.
        size: Width and height of the icon in pixels. The badge grows with it, but
            stays large enough to be recognized on a small icon. Defaults to
            `ICON_SIZE`.

    Returns:
        The icon. It looks the same on a disabled button.
    """
    picture = _finished_picture(picture, _picture_pixels(size))
    opacity = _PALE_OPACITY if pale else 1.0
    if badge in (Badge.NOT_INSTALLED, Badge.BROKEN):
        picture = _greyed(picture)
        opacity = _GREY_OPACITY
    image = _transparent_image(size * _SCALE)
    painter = _painter(image)
    painter.setOpacity(opacity)
    painter.drawImage(_PICTURE_MARGIN * _SCALE, _PICTURE_MARGIN * _SCALE, picture)
    painter.scale(_SCALE, _SCALE)
    painter.setOpacity(1)
    if badge is not None:
        _draw_badge(painter, badge, size)
    painter.end()
    image.setDevicePixelRatio(_SCALE)
    pixmap = QPixmap.fromImage(image)
    icon = QIcon(pixmap)
    icon.addPixmap(pixmap, QIcon.Mode.Disabled)
    return icon


def tool_icon(application: ApplicationDefinition) -> QIcon:
    """Draw the icon of a tool without its state, for menus and dialogs."""
    return application_icon(tool_picture(application), None)


def launcher_icon() -> QIcon:
    """Draw the launcher's own icon in the same size and shape as those of the tools."""
    return application_icon(QImage(str(_LAUNCHER_ICON_FILE)), None)


def window_icon() -> QIcon:
    """Return the launcher's icon for title bars and the taskbar, without a margin."""
    return QIcon(str(_LAUNCHER_ICON_FILE))


def scaled(length: float, icon_size: int, *, minimum: int = 0) -> int:
    """Return a length that grows with the icons, in whole pixels.

    Args:
        length: The length for medium icons.
        icon_size: Width and height of the icons in pixels.
        minimum: The smallest length, for something that would be illegible with
            small icons. Defaults to 0.

    Returns:
        The length for icons of this size.
    """
    return max(minimum, round(length * icon_size / ICON_SIZE))


def tool_picture(application: ApplicationDefinition, size: int = ICON_SIZE) -> QImage:
    """Load the downloaded picture of a tool for the current mode.

    Args:
        application: The application.
        size: Width and height in pixels of the icon that the picture is for. Only
            the initials are drawn for this size. Defaults to `ICON_SIZE`.

    Returns:
        A square picture. It shows the initials of the application if there is no
        picture for the current mode, or if Qt cannot read it.
    """
    dark = current_colors() is DARK
    address = application.icon_dark if dark else application.icon
    if address is not None:
        picture = QImage(str(icon_path(address)))
        if not picture.isNull():
            return picture
    return initials_picture(application.name, size)


def initials_picture(name: str, size: int = ICON_SIZE) -> QImage:
    """Draw the picture of a tool that has no icon: its initials on a color.

    Args:
        name: Name of the application.
        size: Width and height in pixels of the icon that the picture is for.
            Defaults to `ICON_SIZE`.

    Returns:
        A square picture that fills its square.
    """
    pixels = _picture_pixels(size)
    image = _transparent_image(pixels)
    index = zlib.crc32(name.encode()) % len(_INITIALS_COLORS)
    image.fill(QColor(_INITIALS_COLORS[index]))
    painter = _painter(image)
    font = QFont()
    font.setWeight(QFont.Weight.DemiBold)
    font.setPixelSize(
        max(round(pixels * _INITIALS_SIZE), _SMALLEST_INITIALS_SIZE * _SCALE)
    )
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, _initials(name))
    painter.end()
    return image


def _picture_pixels(icon_size: int) -> int:
    return (icon_size - 2 * _PICTURE_MARGIN) * _SCALE


def _transparent_image(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    return image


def _painter(image: QImage) -> QPainter:
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    return painter


def _initials(name: str) -> str:
    words = name.split()
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return name[:2].upper()


def _finished_picture(picture: QImage, pixels: int) -> QImage:
    resized = picture.scaled(
        pixels,
        pixels,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_ARGB32)
    radius = _CORNER_RADIUS * pixels
    corners = QPainterPath()
    corners.addRoundedRect(QRectF(resized.rect()), radius, radius)
    result = _transparent_image(pixels)
    painter = _painter(result)
    painter.fillPath(corners, QColor("black"))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.drawImage(0, 0, resized)
    if _fills_square(resized):
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setPen(QPen(_OUTLINE_COLOR, _SCALE))
        inset = _SCALE / 2
        painter.drawRoundedRect(
            QRectF(resized.rect()).adjusted(inset, inset, -inset, -inset),
            radius - inset,
            radius - inset,
        )
    painter.end()
    return result


def _fills_square(picture: QImage) -> bool:
    """Check that the picture is opaque along its four edges, except the corners."""
    last = picture.width() - 1
    quarter = picture.width() // 4
    return all(
        picture.pixelColor(x, y).alpha() > 127
        for position in range(quarter, last - quarter + 1)
        for x, y in ((position, 0), (position, last), (0, position), (last, position))
    )


def _greyed(picture: QImage) -> QImage:
    grey = picture.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
        QImage.Format.Format_ARGB32
    )
    grey.setAlphaChannel(picture.convertToFormat(QImage.Format.Format_Alpha8))
    return grey


def _draw_badge(painter: QPainter, badge: Badge, icon_size: int) -> None:
    colors = current_colors()
    match badge:
        case Badge.INSTALLATION_CHANGE:
            background, sign = colors.warning, colors.on_warning
        case Badge.BROKEN:
            background, sign = colors.error, colors.on_error
        case _:
            background, sign = colors.neutral, colors.on_neutral
    diameter = scaled(_BADGE_SIZE, icon_size, minimum=_SMALLEST_BADGE_SIZE)
    corner = icon_size - diameter
    circle = QRectF(corner, corner, diameter, diameter)
    gap = _BADGE_GAP * diameter
    sign_scale = _SIGN_SCALE * diameter
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(background)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    painter.drawEllipse(circle.adjusted(-gap, -gap, gap, gap))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.drawEllipse(circle)
    painter.translate(circle.center())
    painter.scale(sign_scale, sign_scale)
    painter.translate(-12, -12)
    painter.strokePath(
        _sign(badge),
        QPen(
            sign,
            _SIGN_WIDTH[badge],
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        ),
    )
    painter.restore()


def _sign(badge: Badge) -> QPainterPath:
    match badge:
        case Badge.UPDATE:
            return sign_path(Sign.UPDATE)
        case Badge.NOT_INSTALLED:
            return sign_path(Sign.INSTALL)
        case Badge.INSTALLATION_CHANGE:
            return lines([(4, 9), (20, 9)], [(4, 15), (20, 15)], [(16, 4), (8, 20)])
        case Badge.BROKEN:
            return lines([(12, 3), (12, 14)], [(12, 20), (12, 20.5)])
        case Badge.UNKNOWN:
            path = lines([(12, 20), (12, 20.2)])
            path.moveTo(8, 8.5)
            path.arcTo(QRectF(8, 4.5, 8, 8), 180, -243)
            path.cubicTo(12.5, 12.8, 12, 13.4, 12, 15)
            return path
