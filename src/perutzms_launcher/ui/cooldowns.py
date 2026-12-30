"""The settings page for the release cooldown."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial

from PySide6.QtGui import QHideEvent, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher.cooldown import (
    DEFAULT_COOLDOWN,
    MAXIMUM_COOLDOWN,
    choose_package_cooldown,
    list_package_cooldowns,
)
from perutzms_launcher.definitions import is_valid_name
from perutzms_launcher.ui.card import Card, CardRow
from perutzms_launcher.ui.labels import (
    MutedLabel,
    ProblemLabel,
    TextLabel,
    WarningLabel,
)
from perutzms_launcher.ui.settings_page import SettingsPage

_NEW_PACKAGE_DAYS = 1

_EXPLANATION = (
    "New releases can be faulty or malicious. Most of these are noticed within days, "
    "so the launcher waits before it installs a release."
)
_EXCEPTIONS = "Packages with their own waiting time, also when another tool needs them."
_NO_PROTECTION = "No protection: a release is installed as soon as it is out."


class CooldownPage(SettingsPage):
    """The page for the general cooldown and the cooldowns of single packages.

    The changes count when the user leaves the page or closes the window, so that the
    launcher checks for updates only once. A valid package name in the field for a new
    package then counts as added. An invalid one stays in the field and is not used.

    Args:
        on_change: Called with the general cooldown in days, or None for "not set",
            and the user's cooldowns of packages in days, keyed by canonical package
            name. Called when the user leaves the page after a change.

    Attributes:
        general_row: The row for the general cooldown.
        uv_box: The check box that leaves the general cooldown to `uv`.
        package_rows: The rows for the packages, keyed by canonical package name.
        name_field: The field for the name of a new package.
        new_days: The field for the days of a new package.
        add_button: The button that adds the new package.
        problem_label: The text that says why the name is invalid.
    """

    def __init__(
        self, *, on_change: Callable[[int | None, dict[str, int]], None]
    ) -> None:
        super().__init__("Release cooldown")
        self._on_change = on_change
        self._listed: Mapping[str, int] = {}
        self._chosen: dict[str, int] = {}
        self._known: tuple[int | None, dict[str, int]] = (DEFAULT_COOLDOWN, {})

        self.general_row = CooldownRow(
            "Install releases that are at least",
            "General cooldown in days",
            after=" old",
        )
        self.general_row.days.setValue(DEFAULT_COOLDOWN)
        self.general_row.days.valueChanged.connect(self._show_general)
        self.general_row.button.clicked.connect(self._reset_general)
        self.uv_box = QCheckBox()
        self.uv_box.setAccessibleName("Use the settings of uv instead")
        self.uv_box.toggled.connect(self._show_general)
        general_card = Card()
        general_card.add_row(self.general_row)
        general_card.add_row(
            CardRow(
                "Use the settings of uv instead",
                "For users with their own uv.toml",
                self.uv_box,
            )
        )

        self.package_rows: dict[str, CooldownRow] = {}
        self.name_field = QLineEdit()
        self.name_field.setPlaceholderText("Package name on PyPI")
        self.name_field.setAccessibleName("Name of a new package")
        self.name_field.textChanged.connect(self._check_name)
        self.name_field.returnPressed.connect(self._add)
        self.new_days = _DaysBox("Cooldown of the new package in days")
        self.new_days.setValue(_NEW_PACKAGE_DAYS)
        self._new_unit = QLabel(_unit(_NEW_PACKAGE_DAYS))
        self.new_days.valueChanged.connect(
            lambda days: self._new_unit.setText(_unit(days))
        )
        self.add_button = QPushButton("Add")
        self.add_button.clicked.connect(self._add)
        self.problem_label = ProblemLabel("")
        fields = QWidget()
        layout = QHBoxLayout(fields)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.name_field, 1)
        layout.addWidget(self.new_days)
        layout.addWidget(self._new_unit)
        layout.addWidget(self.add_button)
        self._new_row = CardRow("")
        self._new_row.add_widget(fields)
        self._new_row.add_widget(self.problem_label)
        self._packages = Card()

        heading = TextLabel("Exceptions")
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        exceptions = QWidget()
        texts = QVBoxLayout(exceptions)
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(2)
        texts.addWidget(heading)
        texts.addWidget(MutedLabel(_EXCEPTIONS))
        self.add_content(MutedLabel(_EXPLANATION))
        self.add_content(general_card)
        self.add_content(exceptions)
        self.add_content(self._packages)
        self._show_general()
        self._show_packages()
        self._check_name()

    def show_state(
        self, general: int | None, listed: Mapping[str, int], chosen: Mapping[str, int]
    ) -> None:
        """Show the cooldowns in use, but keep changes that do not count yet.

        Args:
            general: The general cooldown in days, or None if it is not set.
            listed: The cooldowns in days from the list of tools, keyed by package
                name.
            chosen: The cooldowns in days from the user's settings, keyed by
                canonical package name.
        """
        known = (general, dict(chosen))
        if known == self._known and listed == self._listed:
            return
        self._listed = dict(listed)
        if known != self._known:
            self._known = known
            self._chosen = dict(chosen)
            self.uv_box.setChecked(general is None)
            self.general_row.days.setValue(
                DEFAULT_COOLDOWN if general is None else general
            )
        self._show_packages()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        # Minimizing the window is a spontaneous event.
        if not event.spontaneous():
            self._apply()

    def _apply(self) -> None:
        self._add()
        general = None if self.uv_box.isChecked() else self.general_row.days.value()
        cooldowns = (general, dict(self._chosen))
        if cooldowns != self._known:
            self._known = cooldowns
            self._on_change(general, dict(self._chosen))

    def _show_general(self) -> None:
        limited = not self.uv_box.isChecked()
        days = self.general_row.days.value()
        self.general_row.show_cooldown(
            days, DEFAULT_COOLDOWN, changed=limited and days != DEFAULT_COOLDOWN
        )
        self.general_row.warning.setVisible(limited and days == 0)
        self.general_row.setEnabled(limited)

    def _reset_general(self) -> None:
        self.general_row.days.setValue(DEFAULT_COOLDOWN)
        self.general_row.days.setFocus()

    def _show_packages(self) -> None:
        self.package_rows = {}
        for package in list_package_cooldowns(self._listed, self._chosen):
            row = CooldownRow(package.name, f"Cooldown of {package.name} in days")
            row.show_cooldown(package.days, package.default, changed=package.chosen)
            row.days.valueChanged.connect(partial(self._change, package.name))
            row.button.clicked.connect(
                partial(self._reset, package.name, package.default)
            )
            self.package_rows[package.name] = row
        self._packages.set_rows([*self.package_rows.values(), self._new_row])

    def _change(self, name: str, days: int) -> None:
        self._chosen = choose_package_cooldown(self._listed, self._chosen, name, days)
        [package] = [
            package
            for package in list_package_cooldowns(self._listed, self._chosen)
            if package.name == name
        ]
        self.package_rows[name].show_cooldown(
            package.days, package.default, changed=package.chosen
        )

    def _reset(self, name: str, default: int | None, _checked: bool = False) -> None:
        if default is None:
            del self._chosen[name]
            self._show_packages()
            self.name_field.setFocus()
            return
        self._change(name, default)
        self.package_rows[name].days.setFocus()

    def _add(self) -> None:
        name = self.name_field.text().strip()
        if not is_valid_name(name):
            return
        self._chosen = choose_package_cooldown(
            self._listed, self._chosen, name, self.new_days.value()
        )
        self.name_field.clear()
        self.new_days.setValue(_NEW_PACKAGE_DAYS)
        self._show_packages()

    def _check_name(self) -> None:
        name = self.name_field.text().strip()
        valid = is_valid_name(name)
        self.add_button.setEnabled(valid)
        self.problem_label.setVisible(bool(name) and not valid)
        self.problem_label.setText(
            ""
            if valid or not name
            else f"{name!r} is not a package name, so it is not added. Enter only the "
            "name, without a version: letters, digits, '-', '_' and '.', with a letter "
            "or digit at the start and the end."
        )


class CooldownRow(CardRow):
    """A row with a number of days, and a button that brings the default back.

    Args:
        title: The text of the row.
        name: Name of the field for screen readers.
        after: Text after the unit. Defaults to `''`.

    Attributes:
        days: The field for the days.
        button: The button that resets or removes the cooldown.
        warning: The warning that is shown at 0 days.
    """

    def __init__(self, title: str, name: str, after: str = "") -> None:
        side = QWidget()
        super().__init__(title, side=side)
        self._row_title = title
        self._after = after
        self.days = _DaysBox(name)
        self.button = QPushButton()
        self._unit = QLabel()
        layout = QHBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        layout.addWidget(self.days)
        layout.addWidget(self._unit)
        self.warning = WarningLabel(_NO_PROTECTION)
        self.add_widget(self.warning)

    def show_cooldown(self, days: int, default: int | None, *, changed: bool) -> None:
        """Show a cooldown and where it comes from.

        Args:
            days: The cooldown in days.
            default: The default in days, or None if there is none.
            changed: Whether the user has set the cooldown.
        """
        self.days.setValue(days)
        self._unit.setText(f"{_unit(days)}{self._after}")
        self.button.setText("Remove" if default is None else f"Reset to {default}")
        self.button.setAccessibleName(f"{self.button.text()}: {self._row_title}")
        self.button.setVisible(changed)
        origin = "Added by you" if default is None else "Changed by you"
        self.set_text(self._row_title, origin if changed else "")
        self.warning.setVisible(days == 0)


class _DaysBox(QSpinBox):
    """A field for a number of days that the mouse wheel does not change."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setRange(0, MAXIMUM_COOLDOWN)
        self.setAccessibleName(name)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        event.ignore()


def _unit(days: int) -> str:
    return "day" if days == 1 else "days"
