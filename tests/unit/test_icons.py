"""Unit tests for the drawn application icons."""

from __future__ import annotations

import os
from itertools import combinations

import pytest
from perutzms_launcher.strip import Badge

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from perutzms_launcher.ui import icons as icons_module
from perutzms_launcher.ui.colors import DARK, LIGHT, Colors
from perutzms_launcher.ui.icons import ICON_SIZE, LARGE_ICON_SIZE, application_icon, scaled
from PySide6 import QtGui, QtWidgets

NAVY = "#003a5d"


@pytest.fixture(scope="module", autouse=True)
def qt_application():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def tool_picture(background: str) -> QtGui.QImage:
    picture = QtGui.QImage(256, 256, QtGui.QImage.Format.Format_ARGB32)
    picture.fill(QtGui.QColor(background))
    painter = QtGui.QPainter(picture)
    painter.fillRect(80, 0, 96, 256, QtGui.QColor("#20a39e"))
    painter.end()
    return picture


def image(icon: QtGui.QIcon, mode: QtGui.QIcon.Mode = QtGui.QIcon.Mode.Normal, size: int = ICON_SIZE) -> QtGui.QImage:
    return icon.pixmap(size, size, mode).toImage().convertToFormat(QtGui.QImage.Format.Format_ARGB32)


def without_color(icon: QtGui.QIcon, strip_color: str) -> QtGui.QImage:
    shown = QtGui.QImage(ICON_SIZE, ICON_SIZE, QtGui.QImage.Format.Format_ARGB32)
    shown.fill(QtGui.QColor(strip_color))
    painter = QtGui.QPainter(shown)
    painter.drawImage(0, 0, image(icon))
    painter.end()
    return shown.convertToFormat(QtGui.QImage.Format.Format_Grayscale8)


class TestApplicationIcon:
    @pytest.mark.parametrize(("colors", "strip_color"), [(LIGHT, "#f3f3f3"), (DARK, "#202020")])
    @pytest.mark.parametrize("background", ["white", NAVY, "transparent"])
    def test_states_differ_without_color(
        self, monkeypatch: pytest.MonkeyPatch, background: str, colors: Colors, strip_color: str
    ) -> None:
        monkeypatch.setattr(icons_module, "current_colors", lambda: colors)
        picture = tool_picture(background)
        icons = [application_icon(picture, badge) for badge in (None, *Badge)]
        icons.append(application_icon(picture, Badge.UNKNOWN, pale=True))

        images = [without_color(icon, strip_color) for icon in icons]

        assert all(a != b for a, b in combinations(images, 2))

    @pytest.mark.parametrize("size", [ICON_SIZE, LARGE_ICON_SIZE])
    @pytest.mark.parametrize("badge", list(Badge))
    def test_gap_between_picture_and_badge_is_transparent(self, badge: Badge, size: int) -> None:
        result = image(application_icon(tool_picture("white"), badge, size=size), size=size)

        def alpha(x: int, y: int) -> int:
            return result.pixelColor(scaled(x, size), scaled(y, size)).alpha()

        assert alpha(30, 30) < 10
        assert alpha(24, 24) > 0
        assert alpha(38, 29) > 200

    @pytest.mark.parametrize(("background", "outlined"), [("white", True), (NAVY, True), ("transparent", False)])
    def test_only_a_picture_that_fills_its_square_gets_an_outline(self, background: str, outlined: bool) -> None:
        result = image(application_icon(tool_picture(background), None))

        assert (result.pixelColor(2, 24) != result.pixelColor(6, 24)) is outlined

    def test_disabled_button_shows_the_same_icon(self) -> None:
        icon = application_icon(tool_picture(NAVY), Badge.UPDATE)

        assert image(icon, QtGui.QIcon.Mode.Disabled) == image(icon)
