"""The header of a menu: whose menu it is, and its version or state."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QFont, QIcon, QPalette, QShowEvent
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget, QWidgetAction

from perutzms_launcher.ui.colors import current_colors

_PICTURE_SIZE = 32


class MenuHeader(QWidgetAction):
    """The first entry of a menu, which cannot be chosen.

    Its text is the title and the detail, for screen readers.

    Args:
        parent: Owner of the entry.
        title: Name of the launcher or of the application.
        icon: Picture before the text.
        detail: Second line, such as the installed version. It is hidden while it
            is empty. Defaults to `''`.
    """

    def __init__(
        self,
        parent: QObject,
        title: str,
        icon: QIcon,
        detail: str = "",
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._widget = _HeaderWidget(title, icon)
        self.setDefaultWidget(self._widget)
        self.setEnabled(False)
        self.set_detail(detail)

    def set_icon(self, icon: QIcon) -> None:
        """Change the picture before the text.

        Args:
            icon: The new picture.
        """
        self._widget.set_icon(icon)

    def set_detail(self, detail: str) -> None:
        """Change the second line.

        Args:
            detail: The new text, or `''` to hide the line.
        """
        self._widget.set_detail(detail)
        self.setText(f"{self._title}, {detail}" if detail else self._title)


class _HeaderWidget(QWidget):
    def __init__(self, title: str, icon: QIcon) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(10, 8, 16, 8)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(0)
        layout.setColumnStretch(1, 1)
        self._picture = QLabel()
        self.set_icon(icon)
        layout.addWidget(self._picture, 0, 0, 2, 1)
        self._title = _plain_label(title)
        font = self._title.font()
        font.setWeight(QFont.Weight.DemiBold)
        self._title.setFont(font)
        layout.addWidget(self._title, 0, 1)
        self._detail = _plain_label("")
        layout.addWidget(self._detail, 1, 1)

    def set_icon(self, icon: QIcon) -> None:
        self._picture.setPixmap(icon.pixmap(_PICTURE_SIZE, _PICTURE_SIZE))

    def set_detail(self, detail: str) -> None:
        self._detail.setText(detail)
        self._detail.setVisible(bool(detail))

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        # The disabled menu entry disables its widget, which greys the picture.
        self.setEnabled(True)
        colors = current_colors()
        for label, color in (
            (self._title, colors.text),
            (self._detail, colors.neutral),
        ):
            palette = label.palette()
            palette.setColor(QPalette.ColorRole.WindowText, color)
            label.setPalette(palette)
        super().showEvent(event)


def _plain_label(text: str) -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    return label
