"""Unit tests for the button of an application."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from perutzms_launcher.ui import application_button as button_module
from perutzms_launcher.ui.application_button import Activity, ApplicationButton
from perutzms_launcher.ui.colors import current_colors
from PySide6 import QtCore, QtWidgets


@pytest.fixture(scope="module", autouse=True)
def qt_application():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def sides_with_line(button: ApplicationButton) -> int:
    image = button.grab().toImage()
    color = current_colors().starting
    return sum(image.pixelColor(x, y) == color for x, y in ((30, 5), (30, 54), (5, 30), (54, 30)))


class TestApplicationButton:
    @pytest.mark.parametrize("animated", [True, False])
    def test_line_moves_only_if_animations_are_enabled(self, monkeypatch: pytest.MonkeyPatch, animated: bool) -> None:
        monkeypatch.setattr(button_module, "animations_enabled", lambda: animated)
        button = ApplicationButton()
        button.setFixedSize(QtCore.QSize(60, 60))

        button.show_activity(Activity.STARTING)

        assert button._frame_timer.isActive() is animated
        assert sides_with_line(button) in ((1, 2) if animated else (4,))

        button.show_activity(None)

        assert not button._frame_timer.isActive()
        assert sides_with_line(button) == 0
