"""The dialog in which the user sets the release cooldown."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher.cooldown import (
    DEFAULT_COOLDOWN,
    choose_package_cooldown,
    list_package_cooldowns,
)
from perutzms_launcher.definitions import is_valid_name
from perutzms_launcher.ui.messages import open_centred, question_dialog

_DIALOG_SIZE = QSize(600, 620)
_MAXIMUM_DAYS = 9999
_NEW_PACKAGE_DAYS = 1

_DETAILS = (
    "A new release of a package can be faulty or even malicious. Such a release is "
    "often noticed and removed within a few days. With a cooldown, the launcher "
    "installs a release only when it is at least this many days old. This also "
    "applies to the packages that a tool needs.\n\n"
    "0 days switches this protection off: a release is installed as soon as it is "
    "out."
)
_PACKAGES = (
    "These packages have a cooldown of their own, which replaces the general one, "
    "also where another tool needs the package. The defaults come with the launcher "
    "and the list of tools."
)
_NAME_HINT = (
    "To add a package, enter its name on PyPI. To install its new releases sooner, "
    "enter fewer days than the general cooldown."
)


def ask_for_cooldowns(
    parent: QWidget,
    title: str,
    general: int | None,
    listed: Mapping[str, int],
    chosen: Mapping[str, int],
    on_accept: Callable[[int | None, dict[str, int]], None],
) -> None:
    """Let the user change the release cooldowns, without waiting for the answer.

    Args:
        parent: The widget that the dialog belongs to.
        title: Title of the dialog.
        general: The general cooldown in days, or None if it is not set.
        listed: The cooldowns in days from the list of tools, keyed by package
            name.
        chosen: The cooldowns in days from the user's settings, keyed by
            canonical package name.
        on_accept: Called with the general cooldown and the user's cooldowns of
            packages when the user saves. Nothing is called on cancel.
    """
    form = _CooldownForm(general, listed, chosen)
    dialog, buttons = question_dialog(
        parent,
        title,
        ("How old must a release be before the launcher installs it?", _DETAILS),
        form,
        "Save",
    )
    [save] = [
        button
        for button in buttons.buttons()
        if isinstance(button, QPushButton)
        and buttons.buttonRole(button) == QDialogButtonBox.ButtonRole.AcceptRole
    ]
    form.connect_save_button(save)
    dialog.accepted.connect(lambda: on_accept(form.general(), form.chosen()))
    dialog.resize(_DIALOG_SIZE)
    open_centred(dialog, parent)


class _DaysBox(QSpinBox):
    """A field for a number of days that the mouse wheel does not change."""

    def __init__(self, days: int) -> None:
        super().__init__()
        self.setRange(0, max(_MAXIMUM_DAYS, days))
        self.setValue(days)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        event.ignore()


class _CooldownForm(QWidget):
    """The fields for the general cooldown and the table of packages.

    A valid package name in the field for a new package counts as added, so that
    it is not lost when the user saves without clicking "Add".
    """

    def __init__(
        self, general: int | None, listed: Mapping[str, int], chosen: Mapping[str, int]
    ) -> None:
        super().__init__()
        self._listed = listed
        self._chosen = dict(chosen)
        self._save_button: QPushButton | None = None

        self._general = _DaysBox(DEFAULT_COOLDOWN if general is None else general)
        self._not_set = QCheckBox("Set no general cooldown and use uv's own settings")
        self._not_set.toggled.connect(self._general.setDisabled)
        self._not_set.setChecked(general is None)
        general_row = QHBoxLayout()
        general_row.addWidget(QLabel("General cooldown:"))
        general_row.addWidget(self._general)
        general_row.addWidget(QLabel(f"days (default: {DEFAULT_COOLDOWN})"))
        general_row.addStretch()

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Package", "Days", "Default", "Changed by you", ""]
        )
        self._table.verticalHeader().hide()
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        self._name = QLineEdit()
        self._name.setPlaceholderText("Package name")
        self._name.textChanged.connect(self._check_name)
        self._days = _DaysBox(_NEW_PACKAGE_DAYS)
        self._add_button = QPushButton("Add")
        self._add_button.setEnabled(False)
        self._add_button.clicked.connect(self._add)
        add_row = QHBoxLayout()
        add_row.addWidget(self._name, 1)
        add_row.addWidget(self._days)
        add_row.addWidget(QLabel("days"))
        add_row.addWidget(self._add_button)
        self._hint = _text_label(_NAME_HINT)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(general_row)
        layout.addWidget(self._not_set)
        layout.addSpacing(12)
        layout.addWidget(_text_label(_PACKAGES))
        layout.addWidget(self._table, 1)
        layout.addLayout(add_row)
        layout.addWidget(self._hint)
        self._show_packages()

    def connect_save_button(self, button: QPushButton) -> None:
        """Let the form disable the button while the entered name is invalid."""
        self._save_button = button
        button.setDefault(True)

    def general(self) -> int | None:
        """Return the general cooldown in days, or None for "not set"."""
        return None if self._not_set.isChecked() else self._general.value()

    def chosen(self) -> dict[str, int]:
        """Return the user's cooldowns in days, keyed by canonical package name."""
        name = self._name.text().strip()
        if not is_valid_name(name):
            return self._chosen
        return choose_package_cooldown(
            self._listed, self._chosen, name, self._days.value()
        )

    def _check_name(self) -> None:
        name = self._name.text().strip()
        valid = is_valid_name(name)
        self._add_button.setEnabled(valid)
        self._hint.setText(
            _NAME_HINT
            if valid or not name
            else f"{name!r} is not a package name. Enter only the name, without a "
            "version: letters, digits, '-', '_' and '.', with a letter or digit at "
            "the start and the end."
        )
        if self._save_button is not None:
            self._save_button.setEnabled(valid or not name)
            # Enter adds the package first, and saves only when nothing is left to add.
            (self._add_button if name else self._save_button).setDefault(True)

    def _add(self) -> None:
        self._chosen = self.chosen()
        self._name.clear()
        self._days.setValue(_NEW_PACKAGE_DAYS)
        self._show_packages()

    def _remove(self, name: str) -> None:
        del self._chosen[name]
        self._show_packages()

    def _show_packages(self) -> None:
        packages = list_package_cooldowns(self._listed, self._chosen)
        self._table.setRowCount(0)
        self._table.setRowCount(len(packages))
        for row, package in enumerate(packages):
            days = _DaysBox(package.days)
            days.valueChanged.connect(partial(self._change, row, package.name))
            button = QPushButton("Remove" if package.default is None else "Use default")
            button.setAutoDefault(False)
            button.clicked.connect(
                lambda _checked=False, name=package.name: self._remove(name)
            )
            self._table.setItem(row, 0, QTableWidgetItem(package.name))
            self._table.setCellWidget(row, 1, days)
            default = "none" if package.default is None else str(package.default)
            self._table.setItem(row, 2, QTableWidgetItem(default))
            self._table.setCellWidget(row, 4, button)
            self._show_whether_changed(row, package.chosen)

    def _change(self, row: int, name: str, days: int) -> None:
        self._chosen = choose_package_cooldown(self._listed, self._chosen, name, days)
        self._show_whether_changed(row, name in self._chosen)

    def _show_whether_changed(self, row: int, changed: bool) -> None:
        self._table.setItem(row, 3, QTableWidgetItem("yes" if changed else "no"))
        self._table.cellWidget(row, 4).setEnabled(changed)


def _text_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label
