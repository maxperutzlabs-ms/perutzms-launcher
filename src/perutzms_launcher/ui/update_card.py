"""The card beside the strip that announces a newer version of the launcher."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QEnterEvent, QFont, QHideEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from perutzms_launcher.ui.flyout import Flyout
from perutzms_launcher.ui.icons import launcher_icon
from perutzms_launcher.ui.labels import MutedLabel, TextLabel
from perutzms_launcher.ui.main_button import MainButton

_WIDTH = 250
_PICTURE_SIZE = 32


class UpdateCard(Flyout):
    """A small window that stays until the user answers, without taking the focus.

    It lies above the strip but, unlike a tooltip, not above the windows that cover
    the strip. The keyboard cannot reach it; the menu of the strip offers the update,
    too.

    Args:
        parent: The strip, which the card belongs to.
        on_show_changes: Called when the user wants to see what is new.
        on_later: Called when the user does not want to update now.
        on_hover: Called with True when the mouse enters the card, and with False
            when it leaves it or the card is hidden under it.
    """

    def __init__(
        self,
        parent: QWidget,
        *,
        on_show_changes: Callable[[], None],
        on_later: Callable[[], None],
        on_hover: Callable[[bool], None],
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._on_hover = on_hover
        self._hovered = False
        self._title = TextLabel("")
        font = self._title.font()
        font.setWeight(QFont.Weight.DemiBold)
        self._title.setFont(font)
        self._detail = MutedLabel("")
        self.changes_button = MainButton("See what is new")
        self.changes_button.clicked.connect(on_show_changes)
        self.later_button = QPushButton("Later")
        self.later_button.clicked.connect(on_later)
        picture = QLabel()
        picture.setPixmap(launcher_icon().pixmap(_PICTURE_SIZE, _PICTURE_SIZE))
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self._title)
        texts.addWidget(self._detail)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(picture)
        header.addLayout(texts, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.changes_button)
        buttons.addWidget(self.later_button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        layout.addLayout(header)
        layout.addLayout(buttons)
        self.setFixedWidth(_WIDTH)

    def text(self) -> str:
        """Return the texts above the buttons."""
        return f"{self._title.text()}\n{self._detail.text()}"

    def set_versions(self, installed: str, available: str) -> None:
        """Change the versions and fit the size of the card to the texts.

        Args:
            installed: The version that runs.
            available: The newer version.
        """
        self._title.setText(f"Launcher {available} is ready")
        self._detail.setText(f"You have {installed}")
        self.adjustSize()

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        super().enterEvent(event)
        self._set_hovered(True)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._set_hovered(False)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        self._set_hovered(False)

    def _set_hovered(self, hovered: bool) -> None:
        if hovered != self._hovered:
            self._hovered = hovered
            self._on_hover(hovered)
