"""The window with the settings of the launcher."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QScreen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher.settings import Behaviour, IconSize, Placement
from perutzms_launcher.ui.about_page import AboutPage
from perutzms_launcher.ui.card import Card, CardRow
from perutzms_launcher.ui.cooldowns import CooldownPage
from perutzms_launcher.ui.settings_page import SettingsPage
from perutzms_launcher.ui.tool_list_page import ToolListPage
from perutzms_launcher.ui.tools_page import ToolsPage

_WIDTH = 700
_HEIGHT = 580
_MARGIN = 16
_PAGE_LIST_WIDTH = 150
_TITLE_BAR_HEIGHT = 40
"""Height in pixels kept free for the title bar, which Qt knows only later."""

_PLACEMENT_TEXT = {
    Placement.LEFT: "Left",
    Placement.RIGHT: "Right",
    Placement.BOTTOM: "Bottom",
    Placement.WINDOW: "Window",
}

_BEHAVIOUR_TEXT = {
    Behaviour.NORMAL: "Normal",
    Behaviour.ON_TOP: "On top",
    Behaviour.AUTO_HIDE: "Auto-hide",
}

_BEHAVIOUR_EXPLANATION = {
    Behaviour.NORMAL: "Normal: other windows can cover the strip.",
    Behaviour.ON_TOP: "On top: the strip stays above other windows.",
    Behaviour.AUTO_HIDE: (
        "Auto-hide: the strip is a thin line until the mouse touches it."
    ),
}

_ICON_SIZE_TEXT = {
    IconSize.SMALL: "Small",
    IconSize.MEDIUM: "Medium",
    IconSize.LARGE: "Large",
}

_ONLY_AT_AN_EDGE = "Only for the positions Left, Right and Bottom."


@dataclass(frozen=True)
class GeneralState:
    """What the page General shows.

    Attributes:
        placement: Where the strip is shown.
        behaviour: How the strip behaves relative to other windows.
        screens: Names of the connected screens.
        screen: Index in `screens` of the screen that the strip is on, or -1 if it is
            on none of them.
        icon_size: How large the icons in the strip are.
        autostart: Whether the launcher starts at sign-in.
        autostart_problem: Why `autostart` cannot be changed, or `''` if it can.
    """

    placement: Placement
    behaviour: Behaviour
    screens: tuple[str, ...]
    screen: int
    icon_size: IconSize
    autostart: bool
    autostart_problem: str


class SettingsWindow(QWidget):
    """A window with a list of pages on the left and the chosen page beside it.

    It is not modal, and it is no `QDialog`, so that an auto-hidden strip can collapse
    while it is open. Esc closes it. The window is only hidden when it is closed, so
    it can be opened again. A page that is too long for the window scrolls.

    Args:
        parent: The strip, which the window belongs to.
        general: The page General.
        tools: The page Tools.
        tool_list: The page Tool list.
        cooldowns: The page Release cooldown.
        about: The page About.
    """

    def __init__(
        self,
        parent: QWidget,
        *,
        general: GeneralPage,
        tools: ToolsPage,
        tool_list: ToolListPage,
        cooldowns: CooldownPage,
        about: AboutPage,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint,
        )
        self.setWindowTitle("Settings")
        self.general = general
        self.tools = tools
        self.tool_list = tool_list
        self.cooldowns = cooldowns
        self.about = about
        self._pages = QStackedWidget()
        self._page_list = QListWidget()
        self._page_list.setAccessibleName("Pages")
        self._page_list.setFixedWidth(_PAGE_LIST_WIDTH)
        self._page_list.setFrameShape(QListWidget.Shape.NoFrame)
        self._page_list.viewport().setAutoFillBackground(False)
        self._page_list.currentRowChanged.connect(self._pages.setCurrentIndex)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(_MARGIN, 0, 0, 0)
        layout.setSpacing(_MARGIN)
        page_list = QVBoxLayout()
        page_list.setContentsMargins(0, _MARGIN, 0, _MARGIN)
        page_list.addWidget(self._page_list)
        layout.addLayout(page_list)
        layout.addWidget(self._pages, 1)
        for page in (general, tools, tool_list, cooldowns, about):
            self._add_page(page)
        self._page_list.setCurrentRow(0)

    def open_on(self, screen: QScreen | None) -> None:
        """Open the window centred on a screen, or bring it to the front if it is open.

        Args:
            screen: The screen. If None, the window system chooses the position.
        """
        if not self.isVisible():
            height = _HEIGHT
            if screen is not None:
                area = screen.availableGeometry()
                height = min(height, area.height() - _TITLE_BAR_HEIGHT)
            self.resize(_WIDTH, height)
            if screen is not None:
                self.move(screen.availableGeometry().center() - self.rect().center())
            self.show()
        self.bring_to_front()

    def bring_to_front(self) -> None:
        """Show the window above the other windows and give it the keyboard focus."""
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def _add_page(self, page: SettingsPage) -> None:
        area = QScrollArea()
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(page)
        # The pages reach the edges of the window, so that they scroll out at a clear
        # edge. The space around them is a part of the pages.
        page.setContentsMargins(0, _MARGIN, _MARGIN, _MARGIN)
        self._page_list.addItem(page.title)
        self._pages.addWidget(area)


class GeneralPage(SettingsPage):
    """The settings for the strip, and for the start at sign-in.

    Every choice of the user calls a function at once. The page itself does not
    keep the settings: call `show_state()` after every change.

    Args:
        on_placement: Called with the chosen position.
        on_screen: Called with the index of the chosen screen in
            `GeneralState.screens`.
        on_behaviour: Called with the chosen behaviour.
        on_icon_size: Called with the chosen size of the icons.
        on_autostart: Called with True if the launcher should start at sign-in.

    Attributes:
        placement_buttons: The buttons for the position.
        screen_box: The list of screens.
        behaviour_buttons: The buttons for the behaviour.
        icon_size_buttons: The buttons for the size of the icons.
        autostart_box: The check box for the start at sign-in.
    """

    def __init__(
        self,
        *,
        on_placement: Callable[[Placement], None],
        on_screen: Callable[[int], None],
        on_behaviour: Callable[[Behaviour], None],
        on_icon_size: Callable[[IconSize], None],
        on_autostart: Callable[[bool], None],
    ) -> None:
        super().__init__("General")
        placements, self.placement_buttons = _choice(
            "Position", _PLACEMENT_TEXT, on_placement
        )
        behaviours, self.behaviour_buttons = _choice(
            "When other windows are open", _BEHAVIOUR_TEXT, on_behaviour
        )
        for behaviour, button in self.behaviour_buttons.items():
            button.setToolTip(_BEHAVIOUR_EXPLANATION[behaviour])
        icon_sizes, self.icon_size_buttons = _choice(
            "Icon size", _ICON_SIZE_TEXT, on_icon_size
        )
        self._screens: tuple[str, ...] = ()
        self.screen_box = QComboBox()
        self.screen_box.setAccessibleName("Screen")
        self.screen_box.activated.connect(on_screen)
        self.autostart_box = QCheckBox()
        self.autostart_box.setAccessibleName("Start when I sign in to Windows")
        self.autostart_box.clicked.connect(on_autostart)

        self._screen_row = CardRow("Screen", side=self.screen_box)
        self._behaviour_row = CardRow("", side=behaviours)
        self._autostart_row = CardRow("", side=self.autostart_box)
        strip_card = Card()
        strip_card.add_row(CardRow("Position", side=placements))
        strip_card.add_row(self._screen_row)
        strip_card.add_row(self._behaviour_row)
        strip_card.add_row(CardRow("Icon size", side=icon_sizes))
        autostart_card = Card()
        autostart_card.add_row(self._autostart_row)
        self.add_content(strip_card)
        self.add_content(autostart_card)

    def show_state(self, state: GeneralState) -> None:
        """Show the current settings, and what can be changed now.

        Args:
            state: The settings.
        """
        self.placement_buttons[state.placement].setChecked(True)
        self.behaviour_buttons[state.behaviour].setChecked(True)
        self.icon_size_buttons[state.icon_size].setChecked(True)
        at_edge = state.placement is not Placement.WINDOW
        for button in self.behaviour_buttons.values():
            button.setEnabled(at_edge)
        self._behaviour_row.set_text(
            "When other windows are open",
            _BEHAVIOUR_EXPLANATION[state.behaviour] if at_edge else _ONLY_AT_AN_EDGE,
        )
        if state.screens != self._screens:
            # Not at every call, because it closes the list if the user has it open.
            self._screens = state.screens
            self.screen_box.clear()
            self.screen_box.addItems(state.screens)
        self.screen_box.setCurrentIndex(state.screen)
        self._screen_row.setVisible(len(state.screens) > 1)
        self.autostart_box.setChecked(state.autostart)
        self.autostart_box.setEnabled(not state.autostart_problem)
        self._autostart_row.set_text(
            "Start when I sign in to Windows", state.autostart_problem
        )


def _choice[T](
    name: str, texts: Mapping[T, str], on_chosen: Callable[[T], None]
) -> tuple[QWidget, dict[T, QPushButton]]:
    """Return a row of buttons of which one is chosen, and the button of each value."""
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    group = QButtonGroup(widget)
    buttons = {}
    for value, text in texts.items():
        button = QPushButton(text)
        button.setCheckable(True)
        button.setAccessibleName(f"{name}: {text}")
        button.clicked.connect(lambda _checked=False, value=value: on_chosen(value))
        group.addButton(button)
        layout.addWidget(button)
        buttons[value] = button
    return widget, buttons
