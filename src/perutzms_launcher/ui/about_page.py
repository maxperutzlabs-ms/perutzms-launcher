"""The settings page about the launcher itself."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from perutzms_launcher import TITLE, __version__
from perutzms_launcher.ui.card import Card, CardRow
from perutzms_launcher.ui.settings_page import SettingsPage


class AboutPage(SettingsPage):
    """The page with the version, the log and the documentation of the launcher.

    Args:
        on_help: Called when the user wants to read the documentation.
        on_report: Called when the user wants to report a problem.
        on_log: Called when the user wants to see the log.
        on_log_folder: Called when the user wants to open the folder of the log.

    Attributes:
        buttons: The buttons, keyed by their text.
    """

    def __init__(
        self,
        *,
        on_help: Callable[[], None],
        on_report: Callable[[], None],
        on_log: Callable[[], None],
        on_log_folder: Callable[[], None],
    ) -> None:
        super().__init__("About")
        self.buttons: dict[str, QPushButton] = {}
        version_card = Card()
        version_card.add_row(
            CardRow(f"{TITLE} {__version__}", "Licence: Apache License 2.0")
        )
        self.add_content(version_card)
        card = Card()
        card.add_row(
            CardRow(
                "Documentation",
                "How to use the launcher, and what to do if something goes wrong",
                self._buttons(("Help & documentation", on_help)),
            )
        )
        card.add_row(
            CardRow(
                "Log",
                "What the launcher did, for example to find the reason of a problem",
                self._buttons(("Show log", on_log), ("Open log folder", on_log_folder)),
            )
        )
        card.add_row(
            CardRow(
                "Problems",
                "How to tell the developers about a problem",
                self._buttons(("Report a problem", on_report)),
            )
        )
        self.add_content(card)

    def _buttons(self, *actions: tuple[str, Callable[[], None]]) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        for text, action in actions:
            button = QPushButton(text.replace("&", "&&"))
            button.clicked.connect(lambda _checked=False, action=action: action())
            layout.addWidget(button)
            self.buttons[text] = button
        return widget
