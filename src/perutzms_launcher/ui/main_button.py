"""The button for the main action of a dialog."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QStyle, QStyleOptionButton


class MainButton(QPushButton):
    """A button that is filled with the accent color chosen in Windows.

    Qt's Windows style gives a default button only an outline, but fills a button that
    is switched on. So this button is drawn like one, without being checkable. It stays
    filled while another button has the focus.

    Args:
        text: Text of the button, which names the action.
    """

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setDefault(True)

    def initStyleOption(self, option: QStyleOptionButton) -> None:  # noqa: N802
        super().initStyleOption(option)
        option.state |= QStyle.StateFlag.State_On
