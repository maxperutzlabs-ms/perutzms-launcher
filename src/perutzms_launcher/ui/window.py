"""The strip: an icon per application, at a screen edge or in a normal window."""

from __future__ import annotations

import html
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFont,
    QGuiApplication,
    QIcon,
    QMoveEvent,
    QPainter,
    QPaintEvent,
    QRegion,
    QResizeEvent,
    QScreen,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QDialog,
    QFrame,
    QLayout,
    QMenu,
    QToolButton,
    QWidget,
)

from perutzms_launcher import HELP_URL, REPORT_URL, TITLE, __version__, strip
from perutzms_launcher.changelog import RELEASES_URL, download_new_entries
from perutzms_launcher.configuration import (
    DownloadedConfiguration,
    accept_default_configuration,
    create_user_definitions_directory,
    download_default_configuration,
)
from perutzms_launcher.cooldown import Cooldowns, combine_cooldowns
from perutzms_launcher.definitions import Source
from perutzms_launcher.errors import (
    AutostartError,
    DefaultConfigurationError,
    DefinitionError,
    LauncherError,
    LaunchError,
    SettingsError,
    UvTimeoutError,
)
from perutzms_launcher.installed import InstalledTool
from perutzms_launcher.launch import LaunchedApplication, launch
from perutzms_launcher.logs import log_file
from perutzms_launcher.merge import ChangeKind, ConfigurationChanges
from perutzms_launcher.operations import uninstall
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.self_update import start_update
from perutzms_launcher.settings import (
    DEFAULT_CONFIGURATION_ADDRESS,
    Behaviour,
    IconSize,
    Placement,
    Settings,
    follow_shipped_address,
    load_settings,
    save_settings,
)
from perutzms_launcher.strip import (
    OPERATIONS,
    Action,
    StripApplication,
    StripState,
    UpdateNotice,
    run_operation,
)
from perutzms_launcher.system import (
    autostart_enabled,
    disable_autostart,
    enable_autostart,
)
from perutzms_launcher.tool_icons import download_icons
from perutzms_launcher.ui.about_page import AboutPage
from perutzms_launcher.ui.application_button import Activity, ApplicationButton
from perutzms_launcher.ui.colors import LINE_STYLE, current_colors
from perutzms_launcher.ui.cooldowns import CooldownPage
from perutzms_launcher.ui.details import DetailsDialog
from perutzms_launcher.ui.done_notice import DoneNotice
from perutzms_launcher.ui.icons import (
    ICON_SIZE,
    LARGE_ICON_SIZE,
    SMALL_ICON_SIZE,
    application_icon,
    initials_picture,
    launcher_icon,
    scaled,
    tool_icon,
    tool_picture,
)
from perutzms_launcher.ui.menu_button import MenuButton
from perutzms_launcher.ui.menu_header import MenuHeader
from perutzms_launcher.ui.message_dialog import MessageDialog
from perutzms_launcher.ui.messages import (
    ask,
    ask_about_changes,
    ask_about_document,
    open_url,
    open_web_page,
    report_unexpected_error,
    show_message,
)
from perutzms_launcher.ui.settings_window import (
    GeneralPage,
    GeneralState,
    SettingsWindow,
)
from perutzms_launcher.ui.signs import Sign, sign_icon
from perutzms_launcher.ui.tool_list_page import ToolListPage
from perutzms_launcher.ui.tools_page import OtherTool, ToolsPage
from perutzms_launcher.ui.update_card import UpdateCard
from perutzms_launcher.ui.worker import run_in_background
from perutzms_launcher.updates import CHECK_INTERVAL, UpdateCheck, check_for_updates

_logger = logging.getLogger(__name__)

_STATE_TEXT = {
    PackageState.INSTALLED: "Installed",
    PackageState.NOT_INSTALLED: "Not installed",
    PackageState.INSTALLATION_CHANGE: "Installed, but differently from its definition",
    PackageState.BROKEN: "The installation is damaged",
    None: "Unknown: the launcher could not check which tools are installed",
}

_STARTABLE_TEXT = (
    "Can be started, but its state is unknown: the launcher could not check which "
    "tools are installed"
)

_CLICK_TEXT = {
    Action.LAUNCH: "Click to start",
    Action.INFORMATION: "Click to see its details",
    Action.INSTALL: "Click to install",
    Action.REINSTALL: "Click to repair",
}

_MENU_ENTRY = {
    Action.LAUNCH: ("Start", Sign.START),
    Action.INFORMATION: ("Details", Sign.DETAILS),
    Action.DOCUMENTATION: ("Documentation", Sign.DOCUMENTATION),
    Action.INSTALL: ("Install…", Sign.INSTALL),
    Action.UPDATE: ("Update…", Sign.UPDATE),
    Action.REINSTALL: ("Reinstall…", Sign.REFRESH),
    Action.UNINSTALL: ("Uninstall…", Sign.UNINSTALL),
}

_HEADER_TEXT = {
    PackageState.NOT_INSTALLED: "Not installed",
    PackageState.BROKEN: "Damaged",
    None: "State unknown",
}

_ACTION_TEXT = {
    Action.INSTALL: "Install",
    Action.UPDATE: "Update",
    Action.REINSTALL: "Reinstall",
    Action.UNINSTALL: "Uninstall",
}
_REPAIR_TEXT = "Repair"

_PARTICIPLE = {
    Action.INSTALL: "installed",
    Action.UPDATE: "updated",
    Action.REINSTALL: "reinstalled",
    Action.UNINSTALL: "uninstalled",
}

_NOTHING_INSTALLED = (
    "Accepting installs and removes nothing. New tools appear in the strip, ready to "
    "install."
)
_REMOVED_TOOLS = (
    "An installed tool that is neither in the list nor in your own definition files "
    'moves to the page "Tools" of the settings.'
)

_FIRST_START_DETAILS = (
    "Other windows can cover the strip. To bring it back, click the launcher in the "
    "taskbar or start the launcher again.\n\n"
    "In the settings, you can move the strip, keep it above other windows, and let "
    "the launcher start when you sign in to Windows. You find them at any time in the "
    '☰ menu at the end of the strip, together with "Help & documentation".'
)

_CHECKING_TOOLS = "Available as soon as the launcher has checked your tools."
_TOOLS_UNKNOWN = "Unknown, because the launcher cannot check which tools are installed."
_NO_OTHER_TOOLS = (
    "None. A tool appears here if uv has installed it, but it is in no list or "
    "definition file."
)

_NOT_NOW = "Not now"
"""Text of the button that cancels if a notice stays that asks again."""

_SEE_RELEASES = f"See the [releases page on GitHub]({RELEASES_URL}) for what is new."

_DONE_DISPLAY_TIME = 5000
"""How long the notice of a finished operation is shown, in milliseconds."""

_RETRY_DELAY = 60_000
"""Delay before the one automatic refresh after `uv` timed out, in milliseconds."""

_START_DISPLAY_TIME = 1000
"""Shortest time for which a tool is shown as starting, in milliseconds."""

_WATCH_INTERVAL = 2000
"""Time between two checks of recently launched applications, in milliseconds."""

_REFIT_DELAY = 50
"""Delay in milliseconds before refitting the normal window after a screen change."""

_FLYOUT_GAP = 4
"""Space between the strip and a small window beside it, in pixels."""

_AUTO_HIDE_EDGE_WIDTH = 4
"""Thickness of the visible edge line when auto-hide is collapsed, in pixels."""

_AUTO_HIDE_DELAY = 400
"""Delay in milliseconds before collapsing the strip after the mouse leaves it."""

_AUTO_HIDE_START_DELAY = 3000
"""How long the strip stays visible at startup before collapsing, in milliseconds."""

_AUTO_HIDE_DARK = QColor(43, 43, 43)
_AUTO_HIDE_LIGHT = QColor(240, 240, 240)

_TITLE_BAR_HEIGHT = 40
"""Height in pixels kept free for a title bar, which Qt knows only later."""

_ICON_PIXELS = {
    IconSize.SMALL: SMALL_ICON_SIZE,
    IconSize.MEDIUM: ICON_SIZE,
    IconSize.LARGE: LARGE_ICON_SIZE,
}

_SEPARATOR_LENGTH = 40

_MENU_SIGN_SIZE = 16
_NOTICE_SIGN_SIZE = 22
_SMALLEST_NOTICE_SIGN_SIZE = 16
_NOTICE_FONT_SIZE = 11
"""Height of the words in pixels, also with small icons."""

_NO_MENU_INDICATOR = "QToolButton::menu-indicator { image: none; }"


@dataclass(frozen=True)
class _Operation:
    """The running install, update, reinstall or uninstall.

    Attributes:
        names: Names shown to the user: of the applications, or of an other tool.
        action: The operation.
        packages: IDs of the configured packages it changes; none for an other
            tool.
        previous_version: Installed display version before a single-package
            update, or None.
        repairs: If True, this is the reinstall of a damaged tool.
    """

    names: tuple[str, ...]
    action: Action
    packages: frozenset[str] = frozenset()
    previous_version: str | None = None
    repairs: bool = False

    @property
    def name(self) -> str:
        """The names, joined, such as "A, B and C"."""
        return _join(self.names)

    @property
    def subject(self) -> str:
        """The names with the verb, such as "A is" or "A and B are"."""
        return f"{self.name} {'are' if len(self.names) > 1 else 'is'}"

    @property
    def participle(self) -> str:
        """What happens to the tools, such as "installed"."""
        return "repaired" if self.repairs else _PARTICIPLE[self.action]


class StripWindow(QWidget):
    """A strip of application icons, placed as the settings say.

    At the left or right screen edge the strip is vertical and centred
    vertically, at the bottom edge horizontal and centred horizontally, without
    a title bar. It starts on the configured screen (or the primary screen if
    none is set or it is not connected), stays on the screen it is on and moves
    back into place when that screen changes. When a disconnected configured
    screen is connected again, the strip returns to it. As a normal window it is
    horizontal and has a title bar, and opens centred on the chosen screen. The
    strip is as long as its icons need. After the icons and a dividing line are
    named notices for a `uv` problem, for problems with the definition files and for
    a new default configuration that waits for the user's confirmation, and a menu
    button. A notice that is unavailable is dimmed but keeps its place.
    Right-clicking the strip opens the same menu; right-clicking an icon opens the
    actions of its application.

    "Settings…" in the menu opens the settings window. The strip owns the settings,
    and the window follows changes from outside, such as a screen that is
    disconnected. The window does not keep an auto-hidden strip open. Its page "Tools"
    also lists the installed tools that no definition uses, and the broken ones, to
    uninstall them.

    One install, update, reinstall or uninstall runs at a time, and not while a
    refresh runs. Meanwhile the other operations and refresh are unavailable;
    launching the other packages stays available. A line runs around the icon of
    an application that is changing or starting: clicking the icon does nothing,
    and its menu offers no operations.

    The launcher checks for newer versions of itself and of the configured
    packages after the first refresh, after each refresh from the menu and every
    `CHECK_INTERVAL` seconds. A check keeps the strip busy like a refresh, since
    `uv` locks its tool folder meanwhile, and waits while the strip is busy. An
    application whose package has an update gets a badge; the launcher's own
    update shows a dot on the menu button and, until the user chooses "Later" for
    that version, a card beside the strip. The card is hidden while the question
    about the update or the message of the first start is open, while an operation
    runs, and while the strip is collapsed. It keeps an auto-hidden strip open only
    while the mouse is on it. Where a check fails, the result of the previous one
    stays. The top of the menu says when updates were last checked, and
    "Update all tools" updates every package with an update, one after another, as one
    operation. A new default configuration applies after a refresh: the strip
    refreshes after it accepted one that needs no confirmation, and after the
    user accepted one.

    The line around the icon of a launched application ends when its window appears,
    see `launch()`. A second click soon after the start is ignored, because it is
    probably an accident; "Start" in the menu starts the application again.

    A launched application that stops with an error shows a message. The strip
    checks for this every `_WATCH_INTERVAL` milliseconds while an application is
    watched, see `LaunchedApplication.is_watched`.

    If a refresh cannot read the installed tools, the applications whose programs
    are known can still be started. After a timeout of `uv`, for example because
    another `uv` keeps its tool folder locked, the strip refreshes once more
    after `_RETRY_DELAY`. The check for updates needs the same folder, so it
    waits for a refresh without a timeout.

    The page "Tool list" of the settings downloads the default configuration, the
    list of tools, from an address that the user enters, and the strip shows its
    changes against the one in use. Only accepting them changes the address and the
    file. The download keeps the strip busy like a check. When the launcher
    ships a new address, `check_shipped_address()` asks whether to switch to it
    from an address of the user's own.

    The page "Release cooldown" changes the release cooldowns, also while the strip
    is busy. When the cooldowns have changed since the last check, by the
    user or with an accepted list of tools, the launcher forgets the updates that
    depend on them and checks again.

    Args:
        settings: The launcher's settings; the placement, screen, behaviour
            and icon size are taken from them.

    Attributes:
        launched: The launched applications that may still run. Finished ones
            are dropped at the next launch, or at the next check for failures.
        settings_window: The settings window, hidden until it is opened.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__(None)
        self.setWindowTitle(TITLE)
        self._settings = Settings() if settings is None else settings
        self._settings_problem_shown = False
        self._state: StripState | None = None
        self.application_buttons: list[ApplicationButton] = []
        self.launched: list[LaunchedApplication] = []
        self._refreshing = False
        self._retrying = False
        self._starting: dict[tuple[str, str], float] = {}
        self._operation: _Operation | None = None
        self._pending_update_notice: _Operation | None = None
        self._quit_confirmed = False
        self._closing = False
        self._checking = False
        self._downloading = False
        self._check_due = True
        self._icons_due = False
        self._downloading_icons = False
        self._asking_for_address = False
        self._dialogs_before_card = 0
        self._known: UpdateCheck | None = None
        self._checked_cooldowns: Cooldowns | None = None
        self._checked_at: datetime | None = None
        self._watched_screen: QScreen | None = None
        self._screens: list[QScreen] = []
        self._placing = False
        self._collapsed = False
        self._hovered: set[QWidget] = set()
        self._auto_hide_pending_start = False
        self._handlers: dict[Action, Callable[[StripApplication], None]] = {
            Action.LAUNCH: self._launch,
            Action.INFORMATION: self._show_information,
            Action.DOCUMENTATION: self._open_documentation,
        }
        for operation in OPERATIONS:
            self._handlers[operation] = partial(
                self._confirm_operation, action=operation
            )

        self._layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self._layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(4)
        self._application_layout = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self._application_layout.setSpacing(4)
        self._layout.addLayout(self._application_layout)

        self._separator = QFrame(self)
        self._separator.setStyleSheet(LINE_STYLE)
        self._separator.setVisible(False)
        self._layout.addWidget(self._separator, alignment=Qt.AlignmentFlag.AlignCenter)

        self.uv_notice = self._notice_button(
            "Problem",
            "Installed tools unknown",
            "The launcher cannot check which tools are installed. Click for details.",
        )
        self.uv_notice.clicked.connect(self._show_uv_problem)
        self._layout.addWidget(self.uv_notice, alignment=Qt.AlignmentFlag.AlignCenter)
        self.problems_notice = self._notice_button(
            "Problem",
            "Problems with definition files",
            "Some definition files have problems. Click for details.",
        )
        self.problems_notice.clicked.connect(self._show_problems)
        self._layout.addWidget(
            self.problems_notice, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.configuration_notice = self._notice_button(
            "New list",
            "List of tools changed",
            "The list of tools has changed. Click to see the changes.",
        )
        self.configuration_notice.clicked.connect(self._confirm_configuration)
        self._layout.addWidget(
            self.configuration_notice, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._show_check_status)
        self.menu_header = MenuHeader(
            self.menu, f"{TITLE} {__version__}", launcher_icon()
        )
        self.menu.addAction(self.menu_header)
        self.update_launcher_action = self.menu.addAction("Update launcher…")
        self.update_launcher_action.setFont(_emphasized(self.menu.font()))
        self.update_launcher_action.setVisible(False)
        self.update_launcher_action.triggered.connect(self._confirm_self_update)
        self.update_all_action = self.menu.addAction("Update all tools…")
        self.update_all_action.triggered.connect(self._confirm_update_all)
        self.refresh_action = self.menu.addAction("Refresh")
        self.refresh_action.triggered.connect(self._refresh_and_check)
        self.menu.addSeparator()
        self.settings_action = self.menu.addAction("Settings…")
        self.settings_action.triggered.connect(self._open_settings)
        self.help_action = self.menu.addAction("Help && documentation")
        self.help_action.triggered.connect(lambda: self._open_page(HELP_URL))
        self.log_action = self.menu.addAction("Show log")
        self.log_action.triggered.connect(lambda: self._open_file(log_file()))
        self.menu.addSeparator()
        self.quit_action = self.menu.addAction("Quit")
        self.quit_action.triggered.connect(QApplication.quit)
        self.menu_button = MenuButton(self, self.menu)
        self.menu_button.setStyleSheet(_NO_MENU_INDICATOR)
        self._layout.addWidget(self.menu_button, alignment=Qt.AlignmentFlag.AlignCenter)

        self.settings_window = SettingsWindow(
            self,
            general=GeneralPage(
                on_placement=self.choose_placement,
                on_screen=lambda index: self.choose_screen(self._screens[index]),
                on_behaviour=self.choose_behaviour,
                on_icon_size=self.choose_icon_size,
                on_autostart=self._set_autostart,
            ),
            tools=ToolsPage(
                on_open_folder=self._open_definitions_folder,
                on_uninstall=self._confirm_other_tool_uninstall,
            ),
            tool_list=ToolListPage(on_check=self._download_configuration),
            cooldowns=CooldownPage(on_change=self._change_cooldowns),
            about=AboutPage(
                on_help=lambda: self._open_page(HELP_URL),
                on_report=lambda: self._open_page(REPORT_URL),
                on_log=lambda: self._open_file(log_file()),
                on_log_folder=lambda: self._open_file(log_file().parent),
            ),
        )
        self.update_card = UpdateCard(
            self,
            on_show_changes=self._confirm_self_update,
            on_later=self._postpone_known_update,
            on_hover=lambda inside: self._pointer_moved(self.update_card, inside),
        )
        self.done_notice = DoneNotice(self)
        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)
        self._done_timer.setInterval(_DONE_DISPLAY_TIME)
        self._done_timer.timeout.connect(self._hide_done_notice)
        self._check_timer = QTimer(self)
        self._check_timer.setInterval(CHECK_INTERVAL * 1000)
        self._check_timer.timeout.connect(self._check_for_update)
        self._check_timer.start()
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.setInterval(_RETRY_DELAY)
        self._retry_timer.timeout.connect(self._retry_refresh)
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(_WATCH_INTERVAL)
        self._watch_timer.timeout.connect(self._check_launched)
        self._place_timer = QTimer(self)
        self._place_timer.setSingleShot(True)
        self._place_timer.timeout.connect(self._keep_in_place)
        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(_REFIT_DELAY)
        self._refit_timer.timeout.connect(self._refit_window)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._try_collapse)

        self._apply_icon_size()
        self._apply_placement(screen=self._configured_screen())
        application = cast(QGuiApplication, QGuiApplication.instance())
        application.screenAdded.connect(self._screen_added)
        application.screenRemoved.connect(self._screen_removed)
        application.styleHints().colorSchemeChanged.connect(self._update_availability)
        application.styleHints().colorSchemeChanged.connect(self._draw_signs)

    def choose_placement(self, placement: Placement) -> None:
        """Show the strip at another place, and save it in the settings.

        Args:
            placement: Where to show the strip.
        """
        if placement == self._settings.placement:
            return
        self._settings = replace(self._settings, placement=placement)
        visible = self.isVisible()
        self._apply_placement(show=visible)
        self._save_settings()

    def choose_behaviour(self, behaviour: Behaviour) -> None:
        """Change how the strip behaves relative to other windows, and save it.

        Args:
            behaviour: Window behaviour for edge placements.
        """
        if behaviour == self._settings.behaviour:
            return
        self._settings = replace(self._settings, behaviour=behaviour)
        visible = self.isVisible()
        self._apply_placement(show=visible)
        self._save_settings()

    def choose_icon_size(self, icon_size: IconSize) -> None:
        """Change how large the icons in the strip are, and save it.

        Args:
            icon_size: The size.
        """
        if icon_size == self._settings.icon_size:
            return
        self._settings = replace(self._settings, icon_size=icon_size)
        self._apply_icon_size()
        self._update_settings_window()
        self._save_settings()

    def choose_screen(self, screen: QScreen) -> None:
        """Show the strip on another screen, and save it in the settings.

        Args:
            screen: Screen to show the strip on.
        """
        screen_id = _screen_id(screen)
        changed = bool(screen_id) and screen_id != self._settings.screen
        if changed:
            self._settings = replace(self._settings, screen=screen_id)
        self._move_to_screen(screen)
        self._update_settings_window()
        if changed:
            self._save_settings()

    def check_shipped_address(self) -> None:
        """Follow a new shipped address of the default configuration.

        The address in the settings changes without a question unless the user
        chose it. Otherwise the launcher asks whether to switch, and holds the
        checks for updates until the user has answered; cancelling keeps the
        address. Only the address changes, not the default configuration in
        use. Call it before the first refresh.
        """
        followed = follow_shipped_address(self._settings)
        if followed.settings != self._settings:
            self._settings = followed.settings
            self._save_settings()
        if not followed.ask_user:
            return
        self._asking_for_address = True
        ask(
            self,
            TITLE,
            "Switch to the new address of the facility's list of tools?",
            details=(
                "This version of the launcher downloads the list from a new address:\n"
                f"{DEFAULT_CONFIGURATION_ADDRESS}\n\n"
                "You chose another address:\n"
                f"{self._settings.default_configuration_address}"
            ),
            note=(
                "Cancel keeps your address. You can change it later in the settings, "
                'on the page "Tool list".'
            ),
            accept_text="Switch",
            on_accept=partial(self._answer_address_question, switch=True),
            on_cancel=partial(self._answer_address_question, switch=False),
        )

    def explain_first_start(self) -> None:
        """Show where the strip is, how to get it back and what the settings offer.

        Saves the settings, so that `is_first_start()` is False at the next start.
        """
        dialog = show_message(
            self,
            TITLE,
            "Your tools are at the left edge of the screen",
            _FIRST_START_DETAILS,
            None,
            action=("Open settings", self._open_settings),
        )
        self._hide_card_during(dialog)
        self._save_settings()

    def refresh(self) -> None:
        """Read the configuration and the installed tools again, off the UI thread.

        Does nothing while a refresh or an operation runs.
        """
        if self._busy():
            return
        self._retry_timer.stop()
        self._refreshing = True
        self._update_availability()
        run_in_background(self, strip.refresh, self._show_state, self._refresh_failed)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._operation is None or self._quit_confirmed:
            # The launcher quits when its last window closes.
            self._closing = True
            self.settings_window.close()
            self._update_card()
            super().closeEvent(event)
            return
        event.ignore()
        ask(
            self,
            TITLE,
            "Quit the launcher?",
            details=(
                f"{self._operation.subject} still being "
                f"{self._operation.participle}. This goes on in the background after "
                "you quit, but the launcher cannot tell you whether it worked. Wait a "
                "few minutes before you start the launcher again."
            ),
            accept_text="Quit",
            on_accept=self._quit,
        )

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self.menu.exec(event.globalPos())

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if (handle := self.windowHandle()) is not None:
            handle.screenChanged.connect(
                self._screen_changed, Qt.ConnectionType.UniqueConnection
            )
        if self._auto_hide_pending_start and self._auto_hides():
            self._auto_hide_pending_start = False
            self._hide_timer.start(_AUTO_HIDE_START_DELAY)
        self._update_card()

    def moveEvent(self, event: QMoveEvent) -> None:  # noqa: N802
        super().moveEvent(event)
        self._place_card()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._keep_in_place()
        if self._collapsed:
            self._update_auto_hide_mask()
        self._place_card()

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        super().enterEvent(event)
        self._pointer_moved(self, True)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._pointer_moved(self, False)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._update_card()
        if event.type() != QEvent.Type.ActivationChange or not self._auto_hides():
            return
        if self.isActiveWindow():
            # Only expand when collapsed, so activation at startup or when a
            # dialog closes does not cancel a running hide timer.
            if self._collapsed:
                self._expand_strip()
        elif not self._hovered:
            self._schedule_hide()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        if not self._collapsed or not self._auto_hides():
            return
        rect = self._auto_hide_edge_rect()
        painter = QPainter(self)
        if self._settings.placement == Placement.BOTTOM:
            half = rect.height() // 2
            painter.fillRect(rect.x(), rect.y(), rect.width(), half, _AUTO_HIDE_LIGHT)
            painter.fillRect(
                rect.x(),
                rect.y() + half,
                rect.width(),
                rect.height() - half,
                _AUTO_HIDE_DARK,
            )
        else:
            left_colour, right_colour = (
                (_AUTO_HIDE_DARK, _AUTO_HIDE_LIGHT)
                if self._settings.placement == Placement.LEFT
                else (_AUTO_HIDE_LIGHT, _AUTO_HIDE_DARK)
            )
            half = rect.width() // 2
            painter.fillRect(rect.x(), rect.y(), half, rect.height(), left_colour)
            painter.fillRect(
                rect.x() + half,
                rect.y(),
                rect.width() - half,
                rect.height(),
                right_colour,
            )
        painter.end()

    def _apply_placement(
        self, *, show: bool = False, screen: QScreen | None = None
    ) -> None:
        placement = self._settings.placement
        behaviour = self._settings.behaviour
        self._place_timer.stop()
        self._refit_timer.stop()
        self._hide_timer.stop()
        self._hovered.clear()
        self._auto_hide_pending_start = self._auto_hides()
        self._set_collapsed(False)
        if screen is None:
            screen = self._current_screen()
        self._placing = True
        self._update_card()
        try:
            handle = self.windowHandle()
            if handle is not None:
                # On Windows, Qt keeps the frame of an existing native window when the
                # flags change, so a window that was frameless gets no title bar.
                handle.destroy()
            if placement == Placement.WINDOW:
                flags = Qt.WindowType.Window
            else:
                flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                if behaviour in (Behaviour.ON_TOP, Behaviour.AUTO_HIDE):
                    flags |= Qt.WindowType.WindowStaysOnTopHint
            self.setWindowFlags(flags)
            direction = (
                QBoxLayout.Direction.TopToBottom
                if placement in (Placement.LEFT, Placement.RIGHT)
                else QBoxLayout.Direction.LeftToRight
            )
            self._layout.setDirection(direction)
            self._application_layout.setDirection(direction)
            self._resize_separator()
            self.adjustSize()
            if screen is not None:
                self._place_on(screen, force=True)
            if show:
                self.show()
        finally:
            self._placing = False
        self._update_card()
        self._watch_screen(screen)
        self._update_settings_window()
        if self.settings_window.isVisible():
            self.settings_window.bring_to_front()

    def _apply_icon_size(self) -> None:
        """Give everything in the strip the size from the settings.

        What would be illegible with small icons, such as the words of the notices,
        stays larger.
        The strip then changes its own size, and stays at its place.
        """
        size = _ICON_PIXELS[self._settings.icon_size]
        for button in self.application_buttons:
            button.setIconSize(QSize(size, size))
        sign_size = self._notice_sign_size()
        for notice in (self.uv_notice, self.problems_notice, self.configuration_notice):
            notice.setIconSize(QSize(sign_size, sign_size))
            font = notice.font()
            font.setPixelSize(
                scaled(_NOTICE_FONT_SIZE, size, minimum=_NOTICE_FONT_SIZE)
            )
            notice.setFont(font)
        self.menu_button.set_icon_size(size)
        self._resize_separator()
        self._draw_signs()
        self._update_availability()

    def _notice_sign_size(self) -> int:
        return scaled(
            _NOTICE_SIGN_SIZE,
            _ICON_PIXELS[self._settings.icon_size],
            minimum=_SMALLEST_NOTICE_SIGN_SIZE,
        )

    def _resize_separator(self) -> None:
        length = scaled(_SEPARATOR_LENGTH, _ICON_PIXELS[self._settings.icon_size])
        vertical = self._layout.direction() == QBoxLayout.Direction.TopToBottom
        self._separator.setFixedSize(*((length, 1) if vertical else (1, length)))

    def _auto_hides(self) -> bool:
        return (
            self._settings.placement != Placement.WINDOW
            and self._settings.behaviour == Behaviour.AUTO_HIDE
        )

    def _auto_hide_edge_rect(self) -> QRect:
        edge = _AUTO_HIDE_EDGE_WIDTH
        if self._settings.placement == Placement.BOTTOM:
            height = min(edge, self.height())
            return QRect(0, self.height() - height, self.width(), height)
        width = min(edge, self.width())
        if self._settings.placement == Placement.RIGHT:
            return QRect(self.width() - width, 0, width, self.height())
        return QRect(0, 0, width, self.height())

    def _update_auto_hide_mask(self) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        self.setMask(QRegion(self._auto_hide_edge_rect()))
        self.update()

    def _set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        if collapsed:
            self._update_auto_hide_mask()
        else:
            self.clearMask()
            self.update()
        self._update_card()

    def _pointer_moved(self, widget: QWidget, inside: bool) -> None:
        """Expand or collapse an auto-hidden strip with the mouse.

        The card counts as a part of the strip, because the mouse has to leave the
        strip to click the buttons of the card. Both are tracked, because the mouse
        can enter the one before it leaves the other.
        """
        if inside:
            self._hovered.add(widget)
        else:
            self._hovered.discard(widget)
        if not self._auto_hides():
            return
        if inside:
            self._expand_strip()
        elif not self._hovered:
            self._schedule_hide()

    def _expand_strip(self) -> None:
        self._hide_timer.stop()
        if self._collapsed:
            self._set_collapsed(False)

    def _schedule_hide(self) -> None:
        if self._auto_hides() and not self._collapsed:
            self._hide_timer.start(_AUTO_HIDE_DELAY)

    def _has_open_popup_or_dialog(self) -> bool:
        if QApplication.activePopupWidget() is not None:
            return True
        if any(menu.isVisible() for menu in self.findChildren(QMenu)):
            return True
        return any(dialog.isVisible() for dialog in self.findChildren(QDialog))

    @Slot()
    def _try_collapse(self) -> None:
        if not self._auto_hides() or self._hovered:
            return
        if self._has_open_popup_or_dialog():
            self._hide_timer.start(_AUTO_HIDE_DELAY)
            return
        self._set_collapsed(True)

    def _current_screen(self) -> QScreen | None:
        return self.screen() or QGuiApplication.primaryScreen()

    def _configured_screen(self) -> QScreen | None:
        if self._settings.screen is not None:
            if (found := _find_screen(self._settings.screen)) is not None:
                return found
        return QGuiApplication.primaryScreen()

    def _move_to_screen(self, screen: QScreen) -> None:
        self._place_timer.stop()
        self._refit_timer.stop()
        self._watch_screen(screen)
        self._placing = True
        try:
            self._place_on(screen, force=True)
        finally:
            self._placing = False

    def _open_settings(self) -> None:
        self._update_settings_window()
        self._update_tool_settings()
        if not self.settings_window.isVisible():
            self.settings_window.tool_list.reset()
        self.settings_window.open_on(self._current_screen())

    def _update_settings_window(self, *, exclude: QScreen | None = None) -> None:
        self._screens = [
            screen for screen in QGuiApplication.screens() if screen is not exclude
        ]
        current = self._watched_screen or self._current_screen()
        self.settings_window.general.show_state(
            GeneralState(
                placement=self._settings.placement,
                behaviour=self._settings.behaviour,
                screens=tuple(
                    _screen_label(screen, index)
                    for index, screen in enumerate(self._screens)
                ),
                screen=next(
                    (
                        index
                        for index, screen in enumerate(self._screens)
                        if screen is current
                    ),
                    -1,
                ),
                icon_size=self._settings.icon_size,
                autostart=autostart_enabled(),
                autostart_problem=_CHECKING_TOOLS
                if self._state is None
                else self._state.autostart_problem,
            )
        )

    def _update_tool_settings(self) -> None:
        """Show the current state on the pages about the tools and their list."""
        pages, state, busy = self.settings_window, self._state, self._busy()
        note = _NO_OTHER_TOOLS
        if state is None:
            note = _CHECKING_TOOLS
        elif state.uv_problem is not None:
            note = _TOOLS_UNKNOWN
        pages.tools.show_state(
            () if state is None else _other_tools(state), note, available=not busy
        )
        pages.tool_list.show_state(
            self._settings.default_configuration_address_in_use,
            available=not busy,
            downloading=self._downloading,
        )
        pages.cooldowns.show_state(
            self._settings.cooldown,
            {} if state is None else state.cooldowns,
            self._settings.package_cooldowns,
        )
        pages.cooldowns.setEnabled(state is not None)

    def _message_parent(self) -> QWidget:
        """Return the window that a message about a setting belongs to."""
        return self.settings_window if self.settings_window.isVisible() else self

    def _watch_screen(self, screen: QScreen | None) -> None:
        if screen is self._watched_screen:
            return
        self._unwatch_screen()
        if screen is None:
            return
        self._watched_screen = screen
        screen.availableGeometryChanged.connect(
            self._keep_in_place, Qt.ConnectionType.UniqueConnection
        )

    def _unwatch_screen(self) -> None:
        if self._watched_screen is None:
            return
        try:
            self._watched_screen.availableGeometryChanged.disconnect(
                self._keep_in_place
            )
        except RuntimeError:
            pass
        self._watched_screen = None

    @Slot(QScreen)
    def _screen_changed(self, screen: QScreen | None) -> None:
        if screen is None:
            return
        self._watch_screen(screen)
        if self._settings.placement == Placement.WINDOW:
            self._refit_timer.start()
        else:
            self._place_timer.start(0)
        self._update_settings_window()

    @Slot(QScreen)
    def _screen_added(self, screen: QScreen) -> None:
        if (
            self._settings.screen is not None
            and _screen_id(screen) == self._settings.screen
        ):
            self._move_to_screen(screen)
        self._update_settings_window()

    @Slot(QScreen)
    def _screen_removed(self, screen: QScreen) -> None:
        if screen is not self._watched_screen and screen is not self.screen():
            self._update_settings_window(exclude=screen)
            return
        self._unwatch_screen()
        self._place_timer.stop()
        self._refit_timer.stop()
        fallback = self.screen()
        if fallback is None or fallback is screen:
            primary = QGuiApplication.primaryScreen()
            fallback = (
                primary
                if primary is not None and primary is not screen
                else next(
                    (
                        other
                        for other in QGuiApplication.screens()
                        if other is not screen
                    ),
                    None,
                )
            )
        if fallback is not None:
            self._watch_screen(fallback)
            if self._settings.placement == Placement.WINDOW:
                self._refit_timer.start()
            else:
                self._placing = True
                try:
                    self._place_on(fallback)
                finally:
                    self._placing = False
                self._place_timer.start(0)
        self._update_settings_window(exclude=screen)

    @Slot()
    def _refit_window(self) -> None:
        if self._settings.placement != Placement.WINDOW:
            return
        self._application_layout.invalidate()
        self._layout.invalidate()
        self._layout.activate()
        self.resize(self.sizeHint())

    @Slot()
    def _keep_in_place(self) -> None:
        if self._placing:
            return
        if (screen := self._current_screen()) is not None:
            self._place_on(screen)

    def _place_on(self, screen: QScreen, *, force: bool = False) -> None:
        area = screen.availableGeometry()
        match self._settings.placement:
            case Placement.LEFT:
                left = area.left()
                top = area.top() + (area.height() - self.height()) // 2
            case Placement.RIGHT:
                left = area.left() + area.width() - self.width()
                top = area.top() + (area.height() - self.height()) // 2
            case Placement.BOTTOM:
                left = area.left() + (area.width() - self.width()) // 2
                top = area.top() + area.height() - self.height()
            case Placement.WINDOW:
                if force:
                    self.move(self._window_position(area))
                return
        if not force and self.x() == left and self.y() == top:
            return
        # Not move(): after a change from the window with a title bar, Qt still
        # adds the old title bar's size to a moved frameless window.
        self.setGeometry(left, top, self.width(), self.height())

    def _window_position(self, area: QRect) -> QPoint:
        """Return the centre of the screen, or a place below an open settings window."""
        position = area.center() - self.rect().center()
        settings = self.settings_window.frameGeometry()
        if self.settings_window.isVisible() and settings.intersects(
            QRect(position, self.size())
        ):
            lowest = area.bottom() - self.height() - _TITLE_BAR_HEIGHT
            position.setY(min(settings.bottom() + 1, lowest))
        return position

    def _quit(self) -> None:
        self._quit_confirmed = True
        QApplication.quit()

    def _save_settings(self) -> None:
        try:
            save_settings(self._settings)
        except SettingsError as error:
            if self._settings_problem_shown:
                return
            self._settings_problem_shown = True
            show_message(
                self._message_parent(),
                TITLE,
                "Your settings could not be saved",
                f"{error} Your changes apply only until the launcher closes.",
            )

    def _busy(self) -> bool:
        return (
            self._refreshing
            or self._checking
            or self._downloading
            or self._operation is not None
        )

    def _refresh_and_check(self) -> None:
        self._check_due = True
        self.refresh()

    def _check_for_update(self) -> None:
        self._check_due = True
        if self._uv_timed_out():
            self._retry_refresh()
        else:
            self._start_due_check()

    def _retry_refresh(self) -> None:
        if self._busy():
            self._retry_timer.start()
            return
        self._retrying = True
        self.refresh()

    def _uv_timed_out(self) -> bool:
        return self._state is not None and isinstance(
            self._state.uv_problem, UvTimeoutError
        )

    def _start_due_check(self) -> None:
        if (
            not self._check_due
            or self._closing
            or self._asking_for_address
            or self._uv_timed_out()
            or self._busy()
        ):
            return
        self._check_due = False
        self._checking = True
        self._update_availability()
        packages = () if self._state is None else self._state.packages
        self._checked_cooldowns = self._cooldowns()
        run_in_background(
            self,
            partial(
                check_for_updates,
                packages,
                self._settings.default_configuration_address_in_use,
                self._checked_cooldowns,
            ),
            self._show_updates,
            self._update_check_failed,
        )

    def _cooldowns(self) -> Cooldowns:
        return combine_cooldowns(
            self._settings.cooldown,
            {} if self._state is None else self._state.cooldowns,
            self._settings.package_cooldowns,
        )

    def _change_cooldowns(self, general: int | None, packages: dict[str, int]) -> None:
        settings = replace(self._settings, cooldown=general, package_cooldowns=packages)
        if settings == self._settings:
            return
        self._settings = settings
        self._save_settings()
        self._forget_outdated_check()
        self._show_known_updates()
        # Later, because quitting closes the settings window before the strip, and a
        # check that has started would delay the exit.
        QTimer.singleShot(0, self, self._start_due_check)

    def _forget_outdated_check(self) -> None:
        if self._checked_cooldowns in (None, self._cooldowns()):
            return
        self._check_due = True
        if self._known is not None:
            self._known = strip.without_cooldown_updates(self._known)

    def _show_updates(self, check: UpdateCheck) -> None:
        check, configuration_applied = self._apply_configuration(check)
        self._known = strip.known_updates(self._known, check)
        self._checked_at = datetime.now()
        self._forget_outdated_check()
        self._checking = False
        self._icons_due = True
        self._show_known_updates()
        if configuration_applied:
            self.refresh()
        else:
            self._download_due_icons()
            self._start_due_check()

    def _download_due_icons(self) -> None:
        if (
            not self._icons_due
            or self._closing
            or self._downloading_icons
            or self._state is None
        ):
            return
        self._icons_due = False
        self._downloading_icons = True
        run_in_background(
            self,
            partial(
                download_icons,
                [application.application for application in self._state.applications],
            ),
            self._icons_downloaded,
            self._icon_download_failed,
            finish_on_quit=False,
        )

    def _icons_downloaded(self, changed: bool) -> None:
        if changed:
            self._update_availability()
            for dialog in self.findChildren(MessageDialog):
                dialog.draw_picture()
        self._icon_download_finished()

    def _icon_download_failed(self, error: Exception) -> None:
        _logger.error("Icons not downloaded", exc_info=error)
        self._icon_download_finished()

    def _icon_download_finished(self) -> None:
        self._downloading_icons = False
        self._download_due_icons()

    def _show_known_updates(self) -> None:
        update = self._launcher_update()
        if update is not None:
            self.update_launcher_action.setText(
                f"Update launcher…\t{update.upgrade_version}"
            )
        self.menu_button.set_news(
            ""
            if update is None
            else f"version {update.upgrade_version} of the launcher is available"
        )
        self.update_launcher_action.setVisible(update is not None)
        self.configuration_notice.setVisible(
            self._known is not None and self._known.configuration is not None
        )
        if self._state is not None:
            self._show_applications(self._state)
        self._update_availability()

    def _apply_configuration(self, check: UpdateCheck) -> tuple[UpdateCheck, bool]:
        download = check.configuration
        if download is None or download.changes.needs_confirmation:
            return check, False
        check = replace(check, configuration=None)
        try:
            self._settings = accept_default_configuration(download, self._settings)
        except DefaultConfigurationError:
            return replace(check, configuration_failed=True), False
        return check, True

    def _update_check_failed(self, error: Exception) -> None:
        self._checking = False
        self._update_availability()
        report_unexpected_error(self, error)

    def _show_check_status(self) -> None:
        if self._known is None or self._checked_at is None:
            return
        self.menu_header.set_detail(
            strip.check_status(self._known, self._checked_at, datetime.now())
        )

    def _launcher_update(self) -> InstalledTool | None:
        return None if self._known is None else self._known.launcher

    def _confirm_self_update(self) -> None:
        update = self._launcher_update()
        if update is None or self._busy():
            return
        changes = ask_about_document(
            self,
            TITLE,
            f"Update the launcher to {update.upgrade_version}?",
            subtitle=f"You have {update.version}",
            document="Loading what is new…",
            document_name="Changelog",
            details=(
                "The launcher closes and comes back by itself within a few minutes. "
                "Please do not start it in that time. Your open tools keep running."
            ),
            accept_text="Update now",
            cancel_text=_NOT_NOW,
            on_accept=self._start_self_update,
            on_cancel=partial(self._postpone_update, update),
            open_link=partial(open_web_page, self),
        )

        self._hide_card_during(cast(QDialog, changes.window()))

        def show_entries(entries: str) -> None:
            changes.setMarkdown(
                entries or f"The changelog does not list the changes. {_SEE_RELEASES}"
            )

        def show_failure(error: Exception) -> None:
            changes.setMarkdown(f"The changes could not be loaded. {_SEE_RELEASES}")
            if not isinstance(error, LauncherError):
                report_unexpected_error(self, error)

        # The update helper waits only a limited time for the launcher to exit.
        run_in_background(
            changes,
            partial(download_new_entries, update.version, str(update.upgrade_version)),
            show_entries,
            show_failure,
            finish_on_quit=False,
        )

    def _start_self_update(self) -> None:
        # A check for updates may have started while the confirmation was open.
        if self._refuse_while_busy(TITLE):
            return
        update = self._launcher_update()
        if update is None:
            return
        try:
            start_update(update)
        except LaunchError as error:
            show_message(self, TITLE, "The launcher was not updated", str(error))
            return
        QApplication.quit()

    def _postpone_known_update(self) -> None:
        if (update := self._launcher_update()) is not None:
            self._postpone_update(update)

    def _postpone_update(self, update: InstalledTool) -> None:
        if update.upgrade_version != self._settings.postponed_update:
            self._settings = replace(
                self._settings, postponed_update=update.upgrade_version
            )
            self._save_settings()
        self._update_card()

    def _hide_card_during(self, dialog: QDialog) -> None:
        def show_again() -> None:
            self._dialogs_before_card -= 1
            self._update_card()

        self._dialogs_before_card += 1
        dialog.finished.connect(show_again)
        self._update_card()

    def _update_card(self) -> None:
        """Show or hide the card, depending on the update and on the strip."""
        update = self._launcher_update()
        notice = strip.update_notice(self._known, self._settings.postponed_update)
        if (
            update is None
            or notice is not UpdateNotice.CARD
            or self._operation is not None
            or self._dialogs_before_card
            or self.done_notice.isVisible()
            or self._collapsed
            or self._placing
            or self._closing
            or not self.isVisible()
            or self.isMinimized()
        ):
            self.update_card.hide()
            return
        self.update_card.set_versions(update.version, str(update.upgrade_version))
        self.update_card.changes_button.setEnabled(not self._busy())
        self.update_card.setWindowFlag(
            Qt.WindowType.WindowStaysOnTopHint,
            bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint),
        )
        self._place_beside(self.update_card, at_end=True)
        self.update_card.show()

    def _place_card(self) -> None:
        if self.update_card.isVisible():
            self._place_beside(self.update_card, at_end=True)

    def _confirm_configuration(self) -> None:
        download = None if self._known is None else self._known.configuration
        if download is None or self._busy():
            return
        facility = download.address == DEFAULT_CONFIGURATION_ADDRESS
        ask_about_changes(
            self,
            TITLE,
            "The facility changed its list of tools"
            if facility
            else "The list of tools has changed",
            details="" if facility else f"The list is at {download.address}.",
            changes=download.changes.tools,
            note=_changes_note(download.changes),
            accept_text="Accept changes",
            cancel_text=_NOT_NOW,
            on_accept=partial(self._accept_configuration, download),
        )

    def _accept_configuration(self, download: DownloadedConfiguration) -> None:
        # A check for updates may have started while the confirmation was open.
        if self._refuse_while_busy(TITLE):
            return
        try:
            self._settings = accept_default_configuration(download, self._settings)
        except DefaultConfigurationError as error:
            # The address may be saved although the list could not be stored.
            if load_settings().default_configuration_address == download.address:
                self._settings = self._settings.with_default_configuration_address(
                    download.address
                )
            self._update_tool_settings()
            self.settings_window.tool_list.reset()
            show_message(
                self._message_parent(),
                TITLE,
                "The list of tools was not changed",
                str(error),
            )
            return
        known = None if self._known is None else self._known.configuration
        if self._known is not None and known is not None:
            # A check while the dialog was open found another file: check again,
            # so that its changes are described against the file just accepted.
            # A file waiting from another address is dropped without a check.
            self._check_due = (
                known.address == download.address and known.content != download.content
            )
            self._known = replace(self._known, configuration=None)
        self.configuration_notice.setVisible(False)
        self._icons_due = True
        self.refresh()

    def _answer_address_question(self, *, switch: bool) -> None:
        if switch:
            self._settings = self._settings.with_default_configuration_address(
                DEFAULT_CONFIGURATION_ADDRESS
            )
            self._save_settings()
            self._update_tool_settings()
        self._asking_for_address = False
        self._start_due_check()

    def _download_configuration(self, address: str) -> None:
        # A check for updates may have started while the question was open.
        if self._refuse_while_busy(TITLE):
            return
        self._downloading = True
        self._update_availability()
        run_in_background(
            self,
            partial(download_default_configuration, address),
            self._confirm_downloaded_configuration,
            self._configuration_download_failed,
        )

    def _confirm_downloaded_configuration(
        self, download: DownloadedConfiguration
    ) -> None:
        self._download_finished()
        facility = download.address == DEFAULT_CONFIGURATION_ADDRESS
        new_list = "it" if facility else f"the list at {download.address}"
        same = "" if download.changes.tools else " It has the same tools as now."
        ask_about_changes(
            self._message_parent(),
            TITLE,
            "Use the facility's list of tools?"
            if facility
            else "Use this list of tools?",
            details=(
                f"The launcher then uses {new_list} "
                "instead of the current list, and keeps it up to date."
            )
            + same,
            changes=download.changes.tools,
            note=_changes_note(download.changes),
            accept_text="Accept",
            on_accept=partial(self._accept_configuration, download),
            on_cancel=self.settings_window.tool_list.reset,
        )

    def _configuration_download_failed(self, error: Exception) -> None:
        self._download_finished()
        if not isinstance(error, DefaultConfigurationError):
            report_unexpected_error(self, error)
            return
        page = self.settings_window.tool_list
        page.show_problem(str(error))
        if not page.isVisible():
            show_message(
                self._message_parent(),
                TITLE,
                "The list of tools was not changed",
                str(error),
            )

    def _download_finished(self) -> None:
        self._downloading = False
        self._update_availability()
        self._start_due_check()

    def _show_state(self, state: StripState) -> None:
        state = strip.with_known_programs(self._state, state)
        self._state = state
        self._forget_outdated_check()
        self._show_known_updates()
        self.uv_notice.setVisible(state.uv_problem is not None)
        self.problems_notice.setVisible(bool(state.problems))
        self._update_settings_window()
        if self._pending_update_notice is not None:
            operation, self._pending_update_notice = self._pending_update_notice, None
            self._show_update_done_notice(operation, state)
        if self._uv_timed_out() and not self._retrying:
            self._retry_timer.start()
        self._refresh_finished()

    def _show_applications(self, state: StripState) -> None:
        if self._known is not None:
            state = strip.with_updates(state, self._known.updates)
        self._state = state
        for button in self.application_buttons:
            button.deleteLater()
        self.application_buttons = [
            self._application_button(application) for application in state.applications
        ]
        for button in self.application_buttons:
            self._application_layout.addWidget(
                button, alignment=Qt.AlignmentFlag.AlignCenter
            )
        self._separator.setVisible(bool(self.application_buttons))
        self._draw_signs()

    def _set_autostart(self, enable: bool) -> None:
        executable = None if self._state is None else self._state.autostart_executable
        if executable is not None:
            try:
                if enable:
                    enable_autostart(executable)
                else:
                    disable_autostart()
            except AutostartError as error:
                show_message(
                    self._message_parent(),
                    TITLE,
                    "The start at sign-in was not changed",
                    str(error),
                )
        self._update_settings_window()

    def _refresh_failed(self, error: Exception) -> None:
        if self._pending_update_notice is not None:
            operation, self._pending_update_notice = self._pending_update_notice, None
            self._show_done_notice(f"{operation.subject} up to date")
        self._refresh_finished()
        report_unexpected_error(self, error)

    def _refresh_finished(self) -> None:
        self._refreshing = False
        self._retrying = False
        self._update_availability()
        self._download_due_icons()
        self._start_due_check()

    def _update_availability(self) -> None:
        busy = self._busy()
        self.refresh_action.setEnabled(not busy)
        self._update_card()
        self.update_launcher_action.setEnabled(not busy)
        self.configuration_notice.setEnabled(not busy)
        self._update_tool_settings()
        updatable = () if self._state is None else strip.updatable(self._state)
        self.update_all_action.setText(
            f"Update all tools…\t{len(updatable)}" if updatable else "Update all tools…"
        )
        self.update_all_action.setEnabled(not busy and bool(updatable))
        if self._state is None:
            return
        for application, button in zip(
            self._state.applications, self.application_buttons, strict=True
        ):
            activity = self._activity(application)
            button.setIcon(
                _icon(application, activity, _ICON_PIXELS[self._settings.icon_size])
            )
            button.show_activity(activity)
            button.setToolTip(_tooltip(application, self._activity_text(activity)))
            for menu_action in button.actions():
                if isinstance(menu_action, MenuHeader):
                    menu_action.set_icon(tool_icon(application.application))
                action = menu_action.data()
                if action in OPERATIONS:
                    menu_action.setEnabled(not busy and activity is None)
                elif action == Action.LAUNCH:
                    menu_action.setEnabled(activity is None)
        for dialog in self.findChildren(DetailsDialog):
            self._update_details(dialog)

    def _activity(self, application: StripApplication) -> Activity | None:
        if (
            self._operation is not None
            and application.package.id in self._operation.packages
        ):
            return Activity.CHANGING
        return Activity.STARTING if _key(application) in self._starting else None

    def _activity_text(self, activity: Activity | None) -> str | None:
        if activity is Activity.CHANGING and self._operation is not None:
            return f"Being {self._operation.participle}, please wait"
        return "Starting…" if activity is Activity.STARTING else None

    def _application_button(self, application: StripApplication) -> ApplicationButton:
        button = ApplicationButton(self)
        name = application.application.name
        button.setAccessibleName(name)
        size = _ICON_PIXELS[self._settings.icon_size]
        button.setIconSize(QSize(size, size))
        button.setAutoRaise(True)
        button.setStyleSheet(_NO_MENU_INDICATOR)
        button.clicked.connect(partial(self._click, application))
        self._add_menu_entries(button, application)
        return button

    def _add_menu_entries(
        self, button: ApplicationButton, application: StripApplication
    ) -> None:
        button.addAction(
            MenuHeader(
                button,
                application.application.name,
                tool_icon(application.application),
                _header_text(application),
            )
        )
        group = None
        for action in application.actions:
            if group is not None and group != _menu_group(application, action):
                separator = QAction(button)
                separator.setSeparator(True)
                button.addAction(separator)
            group = _menu_group(application, action)
            menu_action = QAction(_menu_text(application, action), button)
            menu_action.setData(action)
            if group == 0 and (
                action is not Action.UPDATE or application.update is not None
            ):
                menu_action.setFont(_emphasized(button.font()))
            menu_action.triggered.connect(partial(self._handlers[action], application))
            button.addAction(menu_action)

    def _click(self, application: StripApplication) -> None:
        if self._activity(application) is not None:
            return
        if application.click is Action.LAUNCH and any(
            launched.has_just_started
            for launched in self.launched
            if launched.application == application.application
        ):
            return
        self._handlers[application.click](application)

    def _launch(self, application: StripApplication) -> None:
        key = _key(application)
        self._starting[key] = time.monotonic()
        self._update_availability()
        run_in_background(
            self,
            partial(
                launch,
                application.application,
                application.package.distribution,
                application.executables,
            ),
            partial(self._launched, key),
            partial(self._launch_failed, application, key),
        )

    def _launched(self, key: tuple[str, str], launched: LaunchedApplication) -> None:
        shown = round((time.monotonic() - self._starting[key]) * 1000)
        QTimer.singleShot(
            max(0, _START_DISPLAY_TIME - shown),
            self,
            partial(self._launch_finished, key),
        )
        self.launched.append(launched)
        self._check_launched()

    def _check_launched(self) -> None:
        running: list[LaunchedApplication] = []
        finished: list[LaunchedApplication] = []
        for launched in self.launched:
            still_runs = launched.process.poll() is None
            (running if still_runs else finished).append(launched)
        self.launched = running
        if not any(launched.is_watched for launched in running):
            self._watch_timer.stop()
        elif not self._watch_timer.isActive():
            self._watch_timer.start()
        for launched in finished:
            if (error := launched.find_failure()) is not None:
                self._show_launch_error(launched.application.name, error)

    def _launch_failed(
        self, application: StripApplication, key: tuple[str, str], error: Exception
    ) -> None:
        self._launch_finished(key)
        if not isinstance(error, LaunchError):
            report_unexpected_error(self, error)
            return
        self._show_launch_error(application.application.name, error)

    def _show_launch_error(self, name: str, error: LaunchError) -> None:
        action = (
            ("Show output", lambda: self._open_file(output_path))
            if (output_path := error.output_path) is not None
            else None
        )
        show_message(self, name, f"Problem with {name}", str(error), action=action)

    def _launch_finished(self, key: tuple[str, str]) -> None:
        del self._starting[key]
        self._update_availability()

    def _confirm_operation(self, application: StripApplication, action: Action) -> None:
        name = application.application.name
        if self._refuse_while_busy(name):
            return
        question, details, note = _confirmation(application, action)
        ask(
            self,
            name,
            question,
            details=details,
            note=note,
            picture=partial(tool_icon, application.application),
            accept_text=_action_text(application, action),
            on_accept=partial(
                self._start_operation,
                _Operation(
                    (name,),
                    action,
                    frozenset({application.package.id}),
                    application.installed.display_version
                    if action is Action.UPDATE and application.installed is not None
                    else None,
                    repairs=_repairs(application, action),
                ),
                partial(run_operation, application, action, self._cooldowns()),
            ),
            default_cancel=action is Action.UNINSTALL,
        )

    def _confirm_other_tool_uninstall(self, tool: OtherTool) -> None:
        name = tool.name
        unknown = "it is in no list or definition file of the launcher"
        details = (
            f"Its installation is damaged, and {unknown}, so the launcher cannot "
            "repair it."
            if tool.broken
            else f"It was installed with uv, but {unknown}, so the launcher cannot "
            "install it again."
        )
        ask(
            self._message_parent(),
            name,
            f"Uninstall {name}?",
            details=details,
            picture=lambda: application_icon(initials_picture(name), None),
            accept_text=_ACTION_TEXT[Action.UNINSTALL],
            on_accept=partial(
                self._start_operation,
                _Operation((name,), Action.UNINSTALL),
                partial(uninstall, name, executables=tool.executables),
            ),
            default_cancel=True,
        )

    def _confirm_update_all(self) -> None:
        applications = () if self._state is None else strip.updatable(self._state)
        if not applications or self._refuse_while_busy(TITLE):
            return
        note, picture = "", None
        if len(applications) == 1:
            question, details, note = _confirmation(applications[0], Action.UPDATE)
            picture = partial(tool_icon, applications[0].application)
        else:
            updates = "\n".join(
                f"{application.application.name} to {application.update.version}"
                for application in applications
                if application.update is not None
            )
            question = f"Update {len(applications)} tools?"
            details = (
                f"{updates}\n\nThe launcher updates them one after another. This may "
                "take a few minutes."
            )
        ask(
            self,
            TITLE,
            question,
            details=details,
            note=note,
            picture=picture,
            accept_text=_ACTION_TEXT[Action.UPDATE]
            if len(applications) == 1
            else "Update all",
            on_accept=partial(
                self._start_operation,
                _Operation(
                    tuple(application.application.name for application in applications),
                    Action.UPDATE,
                    frozenset(application.package.id for application in applications),
                    None
                    if len(applications) != 1 or applications[0].installed is None
                    else applications[0].installed.display_version,
                ),
                partial(strip.update_packages, applications, self._cooldowns()),
                self._updates_finished,
            ),
        )

    def _refuse_while_busy(self, title: str) -> bool:
        if not self._busy():
            return False
        show_message(
            self._message_parent(),
            title,
            "The launcher is busy",
            "It is installing, updating or uninstalling a tool, or it is checking "
            "which tools are installed or whether there are updates. Try again when "
            "it has finished.",
            None,
        )
        return True

    def _start_operation(
        self,
        operation: _Operation,
        work: Callable[[], Any],
        finished: Callable[[_Operation, Any], None] | None = None,
    ) -> None:
        # A check for updates may have started while the confirmation was open.
        if self._refuse_while_busy(operation.names[0]):
            return
        self._operation = operation
        self._update_availability()
        run_in_background(
            self,
            work,
            partial(finished, operation)
            if finished is not None
            else lambda _result: self._operation_succeeded(operation),
            partial(self._operation_failed, operation),
        )

    def _operation_succeeded(self, operation: _Operation) -> None:
        self._operation = None
        if operation.action is Action.UPDATE and len(operation.packages) == 1:
            self._pending_update_notice = operation
        elif operation.action is Action.UPDATE:
            self._show_done_notice(f"{operation.name} were updated")
        else:
            self._show_done_notice(f"{operation.subject} {operation.participle}")
        self.refresh()

    def _show_update_done_notice(
        self, operation: _Operation, state: StripState
    ) -> None:
        (package_id,) = operation.packages
        installed = next(
            (
                application.installed
                for application in state.applications
                if application.package.id == package_id
            ),
            None,
        )
        if (
            installed is not None
            and installed.display_version != operation.previous_version
        ):
            self._show_done_notice(
                f"{operation.name} is now version {installed.display_version}"
            )
        else:
            self._show_done_notice(f"{operation.subject} up to date")

    def _updates_finished(
        self,
        operation: _Operation,
        failures: tuple[tuple[StripApplication, LauncherError], ...],
    ) -> None:
        if not failures:
            self._operation_succeeded(operation)
            return
        self._operation = None
        names = _join([application.application.name for application, _ in failures])
        show_message(
            self,
            TITLE,
            f"{names} could not be updated",
            "The other tools were updated."
            if len(failures) < len(operation.names)
            else "",
            items=[
                f"{application.application.name}: {error}"
                if len(failures) > 1
                else str(error)
                for application, error in failures
            ],
            action=("Show log", lambda: self._open_file(log_file())),
        )
        self.refresh()

    def _show_done_notice(self, text: str) -> None:
        self.done_notice.set_text(text)
        self._place_beside(self.done_notice)
        self.done_notice.show()
        self._done_timer.start()
        self._update_card()

    def _hide_done_notice(self) -> None:
        self.done_notice.hide()
        self._update_card()

    def _place_beside(self, widget: QWidget, *, at_end: bool = False) -> None:
        """Move a small window beside the visible part of the strip.

        Args:
            widget: The window.
            at_end: If True, aligns it with the end of the strip, where the menu
                button is. Otherwise, centers it. Defaults to False.
        """
        frame = self.frameGeometry()
        if self._collapsed:
            frame = self._auto_hide_edge_rect().translated(self.pos())
        width, height = widget.width(), widget.height()
        left = frame.center().x() - width // 2
        top = frame.center().y() - height // 2
        if at_end:
            left = frame.right() + 1 - width
            top = frame.bottom() + 1 - height
        match self._settings.placement:
            case Placement.LEFT:
                left = frame.right() + 1 + _FLYOUT_GAP
            case Placement.RIGHT:
                left = frame.left() - _FLYOUT_GAP - width
            case Placement.BOTTOM | Placement.WINDOW:
                top = frame.top() - _FLYOUT_GAP - height
        if (screen := self._current_screen()) is not None:
            area = screen.availableGeometry()
            if top < area.top() and self._settings.placement == Placement.WINDOW:
                top = frame.bottom() + 1 + _FLYOUT_GAP
            left = max(area.left(), min(left, area.right() + 1 - width))
            top = max(area.top(), min(top, area.bottom() + 1 - height))
        widget.move(left, top)

    def _operation_failed(self, operation: _Operation, error: Exception) -> None:
        self._operation = None
        if isinstance(error, LauncherError):
            show_message(
                self,
                operation.name,
                f"{operation.name} could not be {operation.participle}",
                str(error),
                action=("Show log", lambda: self._open_file(log_file())),
            )
        else:
            report_unexpected_error(self, error)
        self.refresh()

    def _show_information(self, application: StripApplication) -> None:
        dialog = DetailsDialog(
            self,
            application,
            on_operation=self._confirm_operation,
            on_documentation=self._open_documentation,
        )
        self._update_details(dialog)
        dialog.open_centred()

    def _update_details(self, dialog: DetailsDialog) -> None:
        key = _key(dialog.application)
        applications = () if self._state is None else self._state.applications
        current = next((app for app in applications if _key(app) == key), None)
        application = current or dialog.application
        operation = application.suggested_operation
        dialog.show_state(
            application,
            ""
            if operation is None
            else _menu_text(application, operation).removesuffix("…"),
            available=current is not None
            and not self._busy()
            and self._activity(current) is None,
        )

    def _open_documentation(self, application: StripApplication) -> None:
        if application.application.documentation is not None:
            open_web_page(self, QUrl(application.application.documentation))

    def _open_definitions_folder(self) -> None:
        try:
            path = create_user_definitions_directory()
        except DefinitionError as error:
            show_message(
                self._message_parent(),
                TITLE,
                "The folder could not be opened",
                str(error),
            )
            return
        self._open_file(path)

    def _open_file(self, path: Path) -> None:
        open_url(
            self._message_parent(),
            QUrl.fromLocalFile(str(path)),
            advice="Open it in Explorer.",
        )

    def _open_page(self, address: str) -> None:
        open_web_page(self._message_parent(), QUrl(address))

    def _notice_button(self, text: str, name: str, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        font = button.font()
        font.setWeight(QFont.Weight.DemiBold)
        button.setFont(font)
        button.setAutoRaise(True)
        button.setAccessibleName(name)
        button.setToolTip(tooltip)
        button.setVisible(False)
        return button

    def _draw_signs(self) -> None:
        colors = current_colors()
        notice_size = self._notice_sign_size()
        for button, sign, color in (
            (self.uv_notice, Sign.PROBLEM, colors.error),
            (self.problems_notice, Sign.WARNING, colors.warning_sign),
            (self.configuration_notice, Sign.NEW_LIST, colors.text),
        ):
            button.setIcon(sign_icon(sign, color, notice_size))
        for action, sign in (
            (self.update_launcher_action, Sign.UPDATE),
            (self.update_all_action, Sign.UPDATE),
            (self.refresh_action, Sign.REFRESH),
            (self.settings_action, Sign.SETTINGS),
            (self.help_action, Sign.HELP),
            (self.log_action, Sign.LOG),
            (self.quit_action, Sign.QUIT),
        ):
            action.setIcon(sign_icon(sign, colors.neutral, _MENU_SIGN_SIZE))
        for button in self.application_buttons:
            for action in button.actions():
                if action.data() in _MENU_ENTRY:
                    _, sign = _MENU_ENTRY[action.data()]
                    action.setIcon(sign_icon(sign, colors.neutral, _MENU_SIGN_SIZE))

    def _show_uv_problem(self) -> None:
        if self._state is not None and self._state.uv_problem is not None:
            show_message(
                self,
                TITLE,
                "The installed tools are unknown",
                str(self._state.uv_problem),
                Sign.PROBLEM,
            )

    def _show_problems(self) -> None:
        if self._state is not None and self._state.problems:
            show_message(
                self,
                TITLE,
                "Some definition files have problems",
                "",
                items=[str(problem) for problem in self._state.problems],
            )


def _other_tools(state: StripState) -> list[OtherTool]:
    return [
        OtherTool(tool.name, tool.display_version, False, tool.programs)
        for tool in state.unreferenced
    ] + [OtherTool(name, "", True, ()) for name in state.broken]


def _changes_note(changes: ConfigurationChanges) -> str:
    if not changes.tools:
        return ""
    if any(change.kind is ChangeKind.REMOVED for change in changes.tools):
        return f"{_NOTHING_INSTALLED} {_REMOVED_TOOLS}"
    return _NOTHING_INSTALLED


def _join(names: Sequence[str]) -> str:
    *first, last = names
    return f"{', '.join(first)} and {last}" if first else last


def _key(application: StripApplication) -> tuple[str, str]:
    return application.package.id, application.application.id


def _icon(application: StripApplication, activity: Activity | None, size: int) -> QIcon:
    picture = tool_picture(application.application, size)
    if activity is not None:
        return application_icon(
            picture, None, pale=activity is Activity.CHANGING, size=size
        )
    return application_icon(
        picture,
        application.badge,
        pale=application.state is None and application.click is not Action.LAUNCH,
        size=size,
    )


def _emphasized(font: QFont) -> QFont:
    emphasized = QFont(font)
    emphasized.setWeight(QFont.Weight.DemiBold)
    return emphasized


def _menu_text(application: StripApplication, action: Action) -> str:
    if action is Action.UPDATE and application.update is not None:
        return f"Update to {application.update.version}…"
    if _repairs(application, action):
        return f"{_REPAIR_TEXT}…"
    text, _ = _MENU_ENTRY[action]
    return text


def _menu_group(application: StripApplication, action: Action) -> int:
    if action in (Action.DOCUMENTATION, Action.INFORMATION):
        return 1
    return 0 if action in (application.click, Action.UPDATE) else 2


def _header_text(application: StripApplication) -> str:
    if application.installed is None:
        return _HEADER_TEXT[application.state]
    text = f"{application.installed.display_version} installed"
    if application.state is PackageState.INSTALLATION_CHANGE:
        return f"{text}, not as defined"
    return text


def _state_text(application: StripApplication) -> str:
    if application.state is None and application.click is Action.LAUNCH:
        return _STARTABLE_TEXT
    return _STATE_TEXT[application.state]


def _tooltip(application: StripApplication, activity: str | None) -> str:
    definition = application.application
    head = f"<b>{html.escape(definition.name)}</b>"
    if definition.description:
        head += f"<br>{html.escape(definition.description)}"
    state = [activity] if activity is not None else _state_and_click(application)
    lines = "<br>".join(html.escape(line) for line in state)
    return f'{head}<hr style="{LINE_STYLE}">{lines}'


def _state_and_click(application: StripApplication) -> list[str]:
    click = _CLICK_TEXT[application.click]
    if application.installed is None:
        return [_state_text(application), click]
    version = application.installed.display_version
    if application.update is not None:
        return [
            f"Version {application.update.version} is available, you have {version}",
            f"{click}, right-click to update",
        ]
    if application.state is PackageState.INSTALLATION_CHANGE:
        return [_state_text(application), f"{click}, right-click to reinstall"]
    return [f"Version {version} is installed", click]


def _repairs(application: StripApplication, action: Action) -> bool:
    return action is Action.REINSTALL and application.state is PackageState.BROKEN


def _action_text(application: StripApplication, action: Action) -> str:
    return _REPAIR_TEXT if _repairs(application, action) else _ACTION_TEXT[action]


def _confirmation(
    application: StripApplication, action: Action
) -> tuple[str, str, str]:
    """Return the question, what happens on accepting, and a less important note."""
    name = application.application.name
    changed = application.state is PackageState.INSTALLATION_CHANGE
    wait = "This may take a few minutes."
    different = "It is installed differently from its definition."
    note = ""
    match action:
        case Action.INSTALL:
            details = f"The launcher downloads it and everything it needs. {wait}"
        case Action.UPDATE if application.update is not None:
            details = wait
            if application.installed is not None:
                details = f"You have {application.installed.display_version}. {wait}"
        case Action.UPDATE if application.package.follows_tags and changed:
            details = (
                f"{different} The launcher installs it again as defined, at the newest "
                f"release that the definition allows. {wait}"
            )
        case Action.UPDATE if application.package.follows_tags:
            details = (
                "The launcher installs the newest release that its definition allows, "
                f"if you do not have it yet. {wait}"
            )
        case Action.UPDATE:
            details = (
                "The launcher installs the newest version that its installation "
                f"allows, if you do not have it yet. {wait}"
            )
            if changed:
                note = f'{different} To apply the definition, use "Reinstall" instead.'
        case Action.REINSTALL if _repairs(application, action):
            details = (
                "Its installation is damaged. The launcher installs it again, which "
                "may take a few minutes."
            )
        case Action.REINSTALL if changed:
            details = f"{different} The launcher installs it again as defined. {wait}"
        case Action.REINSTALL:
            details = (
                "The launcher installs it again, at the newest version that its "
                f"definition allows. This can repair it. {wait}"
            )
        case _:
            names = [app.name for app in application.package.applications.values()]
            details = "You can install it again at any time."
            if len(names) > 1:
                details = (
                    f"This uninstalls {_join(names)}, which belong together. You can "
                    "install them again at any time."
                )
    if action is Action.REINSTALL and application.package.source is Source.PYPI:
        note = (
            "You may get a slightly older version, because very new releases are left "
            "out."
        )
    if action is Action.UPDATE and application.update is not None:
        return f"Update {name} to {application.update.version}?", details, note
    return f"{_action_text(application, action)} {name}?", details, note


def _screen_id(screen: QScreen) -> str:
    serial = screen.serialNumber().strip()
    if serial:
        model = screen.model().strip()
        return f"{model}:{serial}" if model else serial
    return screen.name().strip()


def _find_screen(screen_id: str) -> QScreen | None:
    for screen in QGuiApplication.screens():
        if _screen_id(screen) == screen_id:
            return screen
    return None


def _screen_label(screen: QScreen, index: int) -> str:
    name = screen.name().strip()
    if name.startswith("\\\\.\\"):
        suffix = name.removeprefix("\\\\.\\DISPLAY")
        label = f"Screen {suffix}" if suffix.isdigit() else f"Screen {index + 1}"
    elif name:
        label = name
    else:
        label = f"Screen {index + 1}"
    if screen is QGuiApplication.primaryScreen():
        return f"{label} (primary)"
    return label
