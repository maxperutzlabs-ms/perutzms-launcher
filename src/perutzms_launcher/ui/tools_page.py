"""The settings page for tools that are not in the list of tools."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PySide6.QtWidgets import QPushButton

from perutzms_launcher.ui.card import Card, CardRow
from perutzms_launcher.ui.labels import ProblemLabel
from perutzms_launcher.ui.settings_page import SettingsPage

_IN_NO_DEFINITION = "Installed with uv, but in no list or definition file"
_DAMAGED = "The installation is damaged."


@dataclass(frozen=True)
class OtherTool:
    """An installed tool that no definition uses.

    Attributes:
        name: Name of the tool.
        version: The installed version or tag, or `''` if the tool is broken.
        broken: Whether the installation is damaged.
        executables: Paths of the tool's programs; empty if the tool is broken.
    """

    name: str
    version: str
    broken: bool
    executables: tuple[Path, ...]


class ToolsPage(SettingsPage):
    """The page for the user's definition files and the other installed tools.

    Args:
        on_open_folder: Called when the user wants to open the folder of the
            definition files.
        on_uninstall: Called with the tool that the user wants to uninstall.

    Attributes:
        folder_button: The button that opens the folder.
        uninstall_buttons: The buttons that uninstall a tool, keyed by its name.
    """

    def __init__(
        self,
        *,
        on_open_folder: Callable[[], None],
        on_uninstall: Callable[[OtherTool], None],
    ) -> None:
        super().__init__("Tools")
        self._on_uninstall = on_uninstall
        self._shown: tuple[Sequence[OtherTool], str] | None = None
        self.uninstall_buttons: dict[str, QPushButton] = {}
        self.folder_button = QPushButton("Open folder")
        self.folder_button.setAccessibleName("Open the folder of your definition files")
        self.folder_button.clicked.connect(lambda: on_open_folder())
        self._folder_row = CardRow(
            "Your own definition files",
            "Tools that you add yourself. They apply on top of the list.",
            self.folder_button,
        )
        self._card = Card()
        self._card.add_row(self._folder_row)
        self.add_content(self._card)

    def show_state(
        self, tools: Sequence[OtherTool], note: str, *, available: bool
    ) -> None:
        """Show the other installed tools.

        Args:
            tools: The tools.
            note: Text shown instead of the tools if there are none, for example why
                they are unknown.
            available: Whether a tool can be uninstalled now.
        """
        if (tools, note) != self._shown:
            self._shown = (tools, note)
            self.uninstall_buttons = {}
            rows = [self._tool_row(tool) for tool in tools]
            self._card.set_rows(
                [self._folder_row, *(rows or [CardRow("Other installed tools", note)])]
            )
        for button in self.uninstall_buttons.values():
            button.setEnabled(available)

    def _tool_row(self, tool: OtherTool) -> CardRow:
        button = QPushButton("Uninstall…")
        button.setAccessibleName(f"Uninstall {tool.name}")
        button.clicked.connect(partial(self._uninstall, tool))
        self.uninstall_buttons[tool.name] = button
        row = CardRow(f"{tool.name} {tool.version}".strip(), _IN_NO_DEFINITION, button)
        if tool.broken:
            row.add_widget(ProblemLabel(_DAMAGED))
        return row

    def _uninstall(self, tool: OtherTool, _checked: bool = False) -> None:
        self._on_uninstall(tool)
