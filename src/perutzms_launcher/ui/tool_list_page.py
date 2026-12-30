"""The settings page that chooses the list of tools."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QWidget,
)

from perutzms_launcher.settings import DEFAULT_CONFIGURATION_ADDRESS
from perutzms_launcher.ui.card import Card, CardRow
from perutzms_launcher.ui.labels import MutedLabel, ProblemLabel
from perutzms_launcher.ui.messages import address_actions
from perutzms_launcher.ui.settings_page import SettingsPage

_INDENT = 22
"""Space before the texts below a radio button, which start where its text starts."""

_ADDRESS_HELP = (
    "The address of a public file that starts with https://. For a file on GitHub, "
    'use the address of its "Raw" view.'
)
_NOTHING_CHANGES_YET = "You see the differences before anything changes."
_DOWNLOADING = "Downloading the list…"


class ToolListPage(SettingsPage):
    """The page that chooses between the facility's list of tools and another one.

    The page shows the list in use until the user chooses another one. A choice
    changes nothing by itself: it only calls `on_check`, and the caller asks the user
    to accept the list. Call `reset()` if the user does not accept it.

    Args:
        on_check: Called with the address of the list that the user wants to use,
            without spaces around it.

    Attributes:
        facility_button: The choice of the facility's list.
        other_button: The choice of another list.
        address_field: The field for the address of another list.
        problem_label: The text that says why the list cannot be used.
        check_button: The button that downloads the chosen list.
    """

    def __init__(self, *, on_check: Callable[[str], None]) -> None:
        super().__init__("Tool list")
        self._on_check = on_check
        self._address_in_use: str | None = None
        self._available = False

        self.facility_button = QRadioButton("Facility list")
        self.facility_button.clicked.connect(self._choose_facility)
        self.other_button = QRadioButton("Another list, for example from your group")
        self.other_button.clicked.connect(self._choose_other)
        group = QButtonGroup(self)
        for choice in (self.facility_button, self.other_button):
            group.addButton(choice)

        self.address_field = QLineEdit()
        self.address_field.setAccessibleName("Address of the list")
        self.address_field.setPlaceholderText("https://")
        self.address_field.textChanged.connect(self._address_changed)
        self.address_field.returnPressed.connect(self._check)
        self._address_help = MutedLabel(_ADDRESS_HELP)
        self.problem_label = ProblemLabel("")
        self._problem_actions = QWidget()
        self._problem_buttons = QHBoxLayout(self._problem_actions)
        self._problem_buttons.setContentsMargins(0, 0, 0, 0)
        self._problem_buttons.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.check_button = QPushButton("Check list…")
        self.check_button.clicked.connect(self._check)

        facility_row = CardRow("")
        facility_row.add_widget(self.facility_button)
        facility_row.add_widget(
            MutedLabel("The tools of the Max Perutz Labs mass spectrometry facility"),
            indent=_INDENT,
        )
        other_row = CardRow("")
        other_row.add_widget(self.other_button)
        other_row.add_widget(self.address_field, indent=_INDENT)
        other_row.add_widget(self._address_help, indent=_INDENT)
        self._problem_row = CardRow("")
        self._problem_row.add_widget(self.problem_label)
        self._problem_row.add_widget(self._problem_actions)
        self._check_row = CardRow("", side=self.check_button)
        card = Card()
        for row in (facility_row, other_row, self._problem_row, self._check_row):
            card.add_row(row)
        self.add_content(card)
        self.reset()

    def show_state(self, address: str, *, available: bool, downloading: bool) -> None:
        """Show the list in use, unless the user has just chosen another one.

        Args:
            address: The address of the list in use.
            available: Whether a list can be downloaded now.
            downloading: Whether a chosen list is being downloaded.
        """
        self._available = available
        self._check_row.set_text(
            "", _DOWNLOADING if downloading else _NOTHING_CHANGES_YET
        )
        if address != self._address_in_use:
            self._address_in_use = address
            self.reset()
        self._update()

    def reset(self) -> None:
        """Show the list in use, and forget what the user has chosen or entered."""
        facility = self._address_in_use in (None, DEFAULT_CONFIGURATION_ADDRESS)
        (self.facility_button if facility else self.other_button).setChecked(True)
        self.address_field.setText("" if facility else self._address_in_use or "")
        self.show_problem("")

    def show_problem(self, problem: str) -> None:
        """Say why the chosen list cannot be used.

        Args:
            problem: The message, which gets a button for an address in it, or `''` to
                hide it.
        """
        self.problem_label.setText(problem)
        self._problem_row.setVisible(bool(problem))
        for button in self._problem_actions.findChildren(QPushButton):
            self._problem_buttons.removeWidget(button)
            button.hide()
            button.deleteLater()
        actions = address_actions(self, problem)
        for text, action in actions:
            button = QPushButton(text)
            button.clicked.connect(action)
            self._problem_buttons.addWidget(button)
        self._problem_actions.setVisible(bool(actions))
        self._update()

    def _choose_facility(self) -> None:
        self.show_problem("")
        if self._chosen_address() != self._address_in_use:
            self._check()

    def _choose_other(self) -> None:
        self.show_problem("")
        self.address_field.setFocus()

    def _address_changed(self) -> None:
        self.show_problem("")

    def _check(self) -> None:
        if self.check_button.isEnabled():
            self.show_problem("")
            self._on_check(self._chosen_address())

    def _chosen_address(self) -> str:
        if self.facility_button.isChecked():
            return DEFAULT_CONFIGURATION_ADDRESS
        return self.address_field.text().strip()

    def _update(self) -> None:
        other = self.other_button.isChecked()
        self.address_field.setVisible(other)
        self._address_help.setVisible(other)
        address = self._chosen_address()
        self._check_row.setVisible(other or address != self._address_in_use)
        self.check_button.setEnabled(self._available and bool(address))
