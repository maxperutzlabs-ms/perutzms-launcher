"""The window with the details of a tool."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QDialogButtonBox, QPushButton, QWidget

from perutzms_launcher.definitions import Source
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.strip import Action, StripApplication
from perutzms_launcher.ui.card import Card, CardRow
from perutzms_launcher.ui.icons import tool_icon
from perutzms_launcher.ui.message_dialog import MessageDialog

_STATE_WITHOUT_VERSION = {
    PackageState.NOT_INSTALLED: ("Not installed", ""),
    PackageState.BROKEN: ("Damaged", "The launcher can repair it."),
    None: (
        "State unknown",
        "The launcher could not check which tools are installed.",
    ),
}


class DetailsDialog(MessageDialog):
    """A dialog with the version of a tool, its definition and its main actions.

    The window may stay open while the state of the tool changes. Call
    `show_state()` before opening the dialog and after every change.

    Args:
        parent: The widget that the dialog belongs to.
        application: The application.
        on_operation: Called with the application and the operation when the user
            clicks the button beside the version, which closes the dialog.
        on_documentation: Called with the application when the user clicks
            "Documentation". The dialog stays open.
    """

    def __init__(
        self,
        parent: QWidget,
        application: StripApplication,
        *,
        on_operation: Callable[[StripApplication, Action], None],
        on_documentation: Callable[[StripApplication], None],
    ) -> None:
        self.application = application
        definition = application.application
        super().__init__(
            parent,
            definition.name,
            definition.name,
            picture=lambda: tool_icon(self.application.application),
            subtitle=definition.description or "",
        )
        self._on_operation = on_operation
        self._operation_button = QPushButton()
        self._operation_button.clicked.connect(self._start_operation)
        self._state_row = CardRow("", side=self._operation_button)
        card = Card()
        card.add_row(self._state_row)
        self.add_card(card)
        self.add_table(_rows(application))
        if definition.documentation is not None:
            self.add_button(
                "Documentation", QDialogButtonBox.ButtonRole.ResetRole
            ).clicked.connect(lambda: on_documentation(self.application))
        self.add_button(
            "Close",
            QDialogButtonBox.ButtonRole.RejectRole,
            default=True,
            filled=False,
        )

    def show_state(
        self, application: StripApplication, operation_text: str, *, available: bool
    ) -> None:
        """Show the state of the application, and the operation that it suggests.

        Args:
            application: The application with its current state.
            operation_text: Text of the button for the suggested operation, or `''`
                to show no button.
            available: Whether the operation can be started now.
        """
        self.application = application
        self.draw_picture()
        self._state_row.set_text(*_state(application))
        self._operation_button.setText(operation_text)
        self._operation_button.setVisible(bool(operation_text))
        self._operation_button.setEnabled(available)
        self.fit()

    def _start_operation(self) -> None:
        operation = self.application.suggested_operation
        self.accept()
        if operation is not None:
            self._on_operation(self.application, operation)


def _state(application: StripApplication) -> tuple[str, str]:
    if application.installed is None:
        return _STATE_WITHOUT_VERSION[application.state]
    changed = application.state is PackageState.INSTALLATION_CHANGE
    return (
        f"Version {application.installed.display_version} installed",
        "It is installed differently from its definition." if changed else "",
    )


def _rows(application: StripApplication) -> list[tuple[str, str]]:
    package = application.package
    if package.source is Source.PYPI:
        rows = [("Package", f"{package.distribution}, from PyPI")]
    else:
        tag = "newest release tag" if package.tag is None else f"tag {package.tag}"
        rows = [
            ("Package", package.distribution),
            ("Git repository", f"{package.url}, {tag}"),
        ]
    if package.id != package.distribution:
        rows.append(("Package ID", package.id))
    if package.extras:
        rows.append(("Extras", ", ".join(package.extras)))
    if package.tag is None:
        rows.append(
            ("Allowed versions", str(package.version) if package.version else "any")
        )
    rows.append(
        (
            "Program",
            application.application.entry_point
            or "none, it has no window that the launcher can open",
        )
    )
    return rows
