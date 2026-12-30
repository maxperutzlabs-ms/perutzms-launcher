"""The layout that all pages of the settings window share."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from perutzms_launcher.ui.labels import HeadingLabel

_SPACING = 12


class SettingsPage(QWidget):
    """A page of the settings window: a heading with content below it.

    Args:
        title: Name of the page, shown as its heading and in the list of pages.

    Attributes:
        title: Name of the page.
    """

    def __init__(self, title: str) -> None:
        super().__init__()
        self.title = title
        self._content = QVBoxLayout()
        self._content.setSpacing(_SPACING)
        self._content.addWidget(HeadingLabel(title))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._content)
        layout.addStretch(1)

    def add_content(self, widget: QWidget) -> None:
        """Add a widget at the end of the page.

        Args:
            widget: The widget.
        """
        self._content.addWidget(widget)
