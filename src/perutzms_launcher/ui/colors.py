"""Colors that the launcher draws with, for the light and the dark mode of Windows."""

from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication

LINE_STYLE = "background-color: rgba(128, 128, 128, 70);"
"""Style of a dividing line, for widgets and for `<hr>` in rich text.

A half-transparent grey, which fits both modes."""


@dataclass(frozen=True)
class Colors:
    """The colors of one mode.

    Attributes:
        text: Signs next to a text that is not dimmed.
        neutral: Badges that only inform, such as an available update, and the line
            around the icon of a tool that is being changed.
        on_neutral: Signs on `neutral`.
        warning: Badges for something that the user should check.
        on_warning: Signs on `warning`.
        warning_sign: Signs without a badge for something that the user should check.
        error: Badges and signs for something that is broken.
        on_error: Signs on `error`.
        error_text: Text that says what is wrong.
        starting: The line around the icon of a tool that starts.
    """

    text: QColor
    neutral: QColor
    on_neutral: QColor
    warning: QColor
    on_warning: QColor
    warning_sign: QColor
    error: QColor
    on_error: QColor
    error_text: QColor
    starting: QColor


LIGHT = Colors(
    text=QColor("#1a1a1a"),
    neutral=QColor("#5a5f63"),
    on_neutral=QColor("#f3f3f3"),
    warning=QColor("#f2b33d"),
    on_warning=QColor("#2b1d00"),
    warning_sign=QColor("#a86a00"),
    error=QColor("#d8393d"),
    on_error=QColor("#ffffff"),
    error_text=QColor("#c42b1c"),
    starting=QColor("#2f9e5b"),
)
DARK = replace(
    LIGHT,
    text=QColor("#f5f5f5"),
    neutral=QColor("#b4b8bb"),
    on_neutral=QColor("#202020"),
    warning_sign=QColor("#f2b33d"),
    error_text=QColor("#ff99a4"),
    starting=QColor("#5fd38d"),
)


def current_colors() -> Colors:
    """Return the colors of the mode that Windows uses now.

    Returns:
        `DARK` in the dark mode, otherwise `LIGHT`.
    """
    scheme = QGuiApplication.styleHints().colorScheme()
    return DARK if scheme is Qt.ColorScheme.Dark else LIGHT
