"""Colors that the launcher draws with, for the light and the dark mode of Windows."""

from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication


@dataclass(frozen=True)
class Colors:
    """The colors of one mode.

    Attributes:
        neutral: Badges that only inform, such as an available update, and the line
            around the icon of a tool that is being changed.
        on_neutral: Signs on `neutral`.
        warning: Badges for something that the user should check.
        on_warning: Signs on `warning`.
        error: Badges for something that is broken.
        on_error: Signs on `error`.
        starting: The line around the icon of a tool that starts.
    """

    neutral: QColor
    on_neutral: QColor
    warning: QColor
    on_warning: QColor
    error: QColor
    on_error: QColor
    starting: QColor


LIGHT = Colors(
    neutral=QColor("#5a5f63"),
    on_neutral=QColor("#f3f3f3"),
    warning=QColor("#f2b33d"),
    on_warning=QColor("#2b1d00"),
    error=QColor("#d8393d"),
    on_error=QColor("#ffffff"),
    starting=QColor("#2f9e5b"),
)
DARK = replace(
    LIGHT,
    neutral=QColor("#b4b8bb"),
    on_neutral=QColor("#202020"),
    starting=QColor("#5fd38d"),
)


def current_colors() -> Colors:
    """Return the colors of the mode that Windows uses now.

    Returns:
        `DARK` in the dark mode, otherwise `LIGHT`.
    """
    scheme = QGuiApplication.styleHints().colorScheme()
    return DARK if scheme is Qt.ColorScheme.Dark else LIGHT
