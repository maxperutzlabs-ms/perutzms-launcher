"""Labels for texts that may come from definition files."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QLabel

from perutzms_launcher.ui.colors import Colors, current_colors

_HEADING_SCALE = 1.45


class TextLabel(QLabel):
    """A label that shows its text as plain text and wraps it.

    Args:
        text: The text.
    """

    def __init__(self, text: str) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)
        self.setWordWrap(True)


class HeadingLabel(TextLabel):
    """A `TextLabel` with large, bold text, for the heading of a dialog or a page.

    Args:
        text: The text.
    """

    def __init__(self, text: str) -> None:
        super().__init__(text)
        font = self.font()
        font.setPointSizeF(font.pointSizeF() * _HEADING_SCALE)
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)


class MutedLabel(TextLabel):
    """A `TextLabel` in grey, for something less important.

    Args:
        text: The text.
    """

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self._apply_color()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply_color)

    def _color(self, colors: Colors) -> QColor:
        return colors.neutral

    def _apply_color(self) -> None:
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.WindowText, self._color(current_colors()))
        self.setPalette(palette)


class WarningLabel(MutedLabel):
    """A label like `MutedLabel`, in the color of something that the user should check.

    Args:
        text: The text.
    """

    def _color(self, colors: Colors) -> QColor:
        return colors.warning_sign


class ProblemLabel(MutedLabel):
    """A label like `MutedLabel`, in the color of something that is wrong.

    Args:
        text: The text.
    """

    def _color(self, colors: Colors) -> QColor:
        return colors.error_text
