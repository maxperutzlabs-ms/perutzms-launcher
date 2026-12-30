"""The strip: an icon per application, at a screen edge or in a normal window."""

from __future__ import annotations

import html
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFont,
    QGuiApplication,
    QIcon,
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
    QLabel,
    QLayout,
    QMenu,
    QMessageBox,
    QToolButton,
    QToolTip,
    QWidget,
)

from perutzms_launcher import HELP_URL, TITLE, __version__, strip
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
from perutzms_launcher.operations import uninstall
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.self_update import start_update
from perutzms_launcher.settings import (
    DEFAULT_CONFIGURATION_ADDRESS,
    Behaviour,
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
    run_operation,
)
from perutzms_launcher.system import (
    autostart_enabled,
    disable_autostart,
    enable_autostart,
)
from perutzms_launcher.ui.application_button import Activity, ApplicationButton
from perutzms_launcher.ui.colors import current_colors
from perutzms_launcher.ui.cooldowns import ask_for_cooldowns
from perutzms_launcher.ui.icons import ICON_SIZE, application_icon, initials_picture
from perutzms_launcher.ui.menu_header import MenuHeader
from perutzms_launcher.ui.messages import (
    ask,
    ask_about_document,
    ask_about_list,
    ask_for_text,
    open_url,
    open_web_page,
    report_unexpected_error,
    show_message,
)
from perutzms_launcher.ui.signs import Sign, sign_icon
from perutzms_launcher.ui.worker import run_in_background
from perutzms_launcher.updates import CHECK_INTERVAL, UpdateCheck, check_for_updates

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

_PARTICIPLE = {
    Action.INSTALL: "installed",
    Action.UPDATE: "updated",
    Action.REINSTALL: "reinstalled",
    Action.UNINSTALL: "uninstalled",
}

_NOTHING_INSTALLED = (
    "Accepting does not install, update or remove any tool: a new tool is shown "
    "as not installed, and an installed tool that is no longer in the list or "
    'in your own definition files appears under "Other installed tools" in the '
    "menu."
)

_FIRST_START_DETAILS = (
    "Other windows can cover the strip. To bring it back, click the launcher in the "
    "taskbar or start the launcher again.\n\n"
    "The ☰ menu at the end of the strip has more, for example:\n"
    '- "Window behaviour" can keep the strip above other windows.\n'
    '- "Start at sign-in" starts the launcher when you sign in to Windows.\n'
    '- "Help & documentation" explains how to use the launcher.'
)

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

_AUTO_HIDE_EDGE_WIDTH = 4
"""Thickness of the visible edge line when auto-hide is collapsed, in pixels."""

_AUTO_HIDE_DELAY = 400
"""Delay in milliseconds before collapsing the strip after the mouse leaves it."""

_AUTO_HIDE_START_DELAY = 3000
"""How long the strip stays visible at startup before collapsing, in milliseconds."""

_AUTO_HIDE_DARK = QColor(43, 43, 43)
_AUTO_HIDE_LIGHT = QColor(240, 240, 240)

_PLACEMENT_TEXT = {
    Placement.LEFT: "Left screen edge",
    Placement.RIGHT: "Right screen edge",
    Placement.BOTTOM: "Bottom screen edge",
    Placement.WINDOW: "Window",
}

_BEHAVIOUR_TEXT = {
    Behaviour.NORMAL: "Normal",
    Behaviour.ON_TOP: "Always on top",
    Behaviour.AUTO_HIDE: "Auto-hide",
}

_SEPARATOR_LENGTH = 40
_SEPARATOR_STYLE = "background: rgba(128, 128, 128, 70);"
"""A half-transparent grey, which fits the light and the dark mode."""

_MENU_SIGN_SIZE = 16
_NOTICE_SIGN_SIZE = 22
_NOTICE_FONT_SIZE = 11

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
    """

    names: tuple[str, ...]
    action: Action
    packages: frozenset[str] = frozenset()
    previous_version: str | None = None

    @property
    def name(self) -> str:
        """The names, joined, such as "A, B and C"."""
        return _join(self.names)

    @property
    def subject(self) -> str:
        """The names with the verb, such as "A is" or "A and B are"."""
        return f"{self.name} {'are' if len(self.names) > 1 else 'is'}"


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
    named notices for a `uv` problem, for problems with the definition files, for
    a newer version of the launcher and for a new default configuration that waits
    for the user's confirmation, and a menu button. A notice that is unavailable is
    dimmed but keeps its place. Right-clicking the strip opens the same
    menu; right-clicking an icon opens the actions of its application. The menu
    also lists the installed tools that no definition uses, and the broken ones,
    to uninstall them, and turns starting the launcher at sign-in on and off,
    where the last refresh says that this is possible.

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
    update shows a notice. Where a check fails, the result of the previous one
    stays. The top of the menu says when updates were last checked, and
    "Update all tools" updates every package with an update, one after another, as one
    operation. A new default configuration applies after a refresh: the strip
    refreshes after it accepted one that needs no confirmation, and after the
    user accepted one.

    A launched application that stops with an error shows a message. The strip
    checks for this every `_WATCH_INTERVAL` milliseconds while an application is
    watched, see `LaunchedApplication.is_watched`.

    If a refresh cannot read the installed tools, the applications whose programs
    are known can still be started. After a timeout of `uv`, for example because
    another `uv` keeps its tool folder locked, the strip refreshes once more
    after `_RETRY_DELAY`. The check for updates needs the same folder, so it
    waits for a refresh without a timeout.

    "Tool list source…" in the menu downloads the default configuration, the
    list of tools, from an address that the user enters and shows its changes
    against the one in use. Only accepting them changes the address and the
    file. The download keeps the strip busy like a check. When the launcher
    ships a new address, `check_shipped_address()` asks whether to switch to it
    from an address of the user's own.

    "Release cooldown…" in the menu changes the release cooldowns, also while the
    strip is busy. When the cooldowns have changed since the last check, by the
    user or with an accepted list of tools, the launcher forgets the updates that
    depend on them and checks again.

    Args:
        settings: The launcher's settings; the placement, screen and behaviour
            are taken from them.

    Attributes:
        launched: The launched applications that may still run. Finished ones
            are dropped at the next launch, or at the next check for failures.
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
        self._checking = False
        self._downloading = False
        self._check_due = True
        self._asking_for_address = False
        self._known: UpdateCheck | None = None
        self._checked_cooldowns: Cooldowns | None = None
        self._checked_at: datetime | None = None
        self._watched_screen: QScreen | None = None
        self._placing = False
        self._collapsed = False
        self._pointer_inside = False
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
        self._separator.setStyleSheet(_SEPARATOR_STYLE)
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
        self.update_notice = self._notice_button("Update", "Update the launcher", "")
        self.update_notice.clicked.connect(self._confirm_self_update)
        self._layout.addWidget(
            self.update_notice, alignment=Qt.AlignmentFlag.AlignCenter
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
        self.menu.aboutToShow.connect(self._prepare_menu)
        self.menu_header = MenuHeader(self.menu, f"{TITLE} {__version__}")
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
        self.other_tools_menu = self.menu.addMenu("Other installed tools")
        self.other_tools_menu.setToolTipsVisible(True)
        placement_menu = self.menu.addMenu("Show at")
        placement_group = QActionGroup(self)
        self.placement_actions: dict[Placement, QAction] = {}
        for placement, text in _PLACEMENT_TEXT.items():
            action = placement_menu.addAction(text)
            action.setCheckable(True)
            action.setActionGroup(placement_group)
            action.triggered.connect(
                lambda _checked=False, placement=placement: self.choose_placement(
                    placement
                )
            )
            self.placement_actions[placement] = action
        self._screen_separator = placement_menu.addSeparator()
        self.screen_menu = placement_menu.addMenu("Screen")
        self._screen_group = QActionGroup(self)
        self.screen_actions: list[QAction] = []
        self.behaviour_menu = self.menu.addMenu("Window behaviour")
        behaviour_group = QActionGroup(self)
        self.behaviour_actions: dict[Behaviour, QAction] = {}
        for behaviour, text in _BEHAVIOUR_TEXT.items():
            action = self.behaviour_menu.addAction(text)
            action.setCheckable(True)
            action.setActionGroup(behaviour_group)
            action.triggered.connect(
                lambda _checked=False, behaviour=behaviour: self.choose_behaviour(
                    behaviour
                )
            )
            self.behaviour_actions[behaviour] = action
        self.autostart_action = self.menu.addAction("Start at sign-in")
        self.autostart_action.setCheckable(True)
        self.autostart_action.setEnabled(False)
        self.autostart_action.setChecked(autostart_enabled())
        self.autostart_action.triggered.connect(self._set_autostart)
        self.configuration_action = self.menu.addAction("Tool list source…")
        self.configuration_action.triggered.connect(lambda: self._ask_for_address())
        self.cooldown_action = self.menu.addAction("Release cooldown…")
        self.cooldown_action.setEnabled(False)
        self.cooldown_action.triggered.connect(self._ask_for_cooldowns)
        self.menu.addSeparator()
        self.help_action = self.menu.addAction("Help && documentation")
        self.help_action.triggered.connect(lambda: open_web_page(self, QUrl(HELP_URL)))
        self.log_action = self.menu.addAction("Show log")
        self.log_action.triggered.connect(lambda: self._open_file(log_file()))
        self.menu.addAction("Open log folder").triggered.connect(
            lambda: self._open_file(log_file().parent)
        )
        self.menu.addAction("Open definitions folder").triggered.connect(
            self._open_definitions_folder
        )
        self.menu.addSeparator()
        self.quit_action = self.menu.addAction("Quit")
        self.quit_action.triggered.connect(QApplication.quit)
        self._menu_button = QToolButton(self)
        self._menu_button.setText("☰")
        self._menu_button.setAccessibleName("Menu")
        self._menu_button.setToolTip("Menu")
        self._menu_button.setAutoRaise(True)
        self._menu_button.setFixedSize(ICON_SIZE, ICON_SIZE)
        self._menu_button.setMenu(self.menu)
        self._menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu_button.setStyleSheet(_NO_MENU_INDICATOR)
        self._layout.addWidget(
            self._menu_button, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.done_notice = QLabel(self, Qt.WindowType.ToolTip)
        self.done_notice.setPalette(QToolTip.palette())
        self.done_notice.setAutoFillBackground(True)
        self.done_notice.setFrameStyle(QFrame.Shape.Box | QFrame.Shadow.Plain)
        self.done_notice.setMargin(4)
        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)
        self._done_timer.setInterval(_DONE_DISPLAY_TIME)
        self._done_timer.timeout.connect(self.done_notice.hide)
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

        self._apply_placement(screen=self._configured_screen())
        self._update_screen_menu()
        application = cast(QGuiApplication, QGuiApplication.instance())
        application.screenAdded.connect(self._screen_added)
        application.screenRemoved.connect(self._screen_removed)
        application.styleHints().colorSchemeChanged.connect(self._update_availability)
        application.styleHints().colorSchemeChanged.connect(self._draw_signs)
        self._draw_signs()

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
        self._update_screen_menu()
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
            "Switch to the launcher's new address of the facility's list of tools?",
            details=(
                "This version of the launcher downloads the facility's list of tools "
                "from a new address:\n"
                f"{DEFAULT_CONFIGURATION_ADDRESS}\n\n"
                "The launcher uses an address that you chose:\n"
                f"{self._settings.default_configuration_address}\n\n"
                "Switch to use the new address, or cancel to keep yours. You can "
                'change the address later with "Tool list source…" in the menu.'
            ),
            accept_text="Switch",
            on_accept=partial(self._answer_address_question, switch=True),
            on_cancel=partial(self._answer_address_question, switch=False),
        )

    def explain_first_start(self) -> None:
        """Show where the strip is, how to get it back and what its menu offers.

        Saves the settings, so that `is_first_start()` is False at the next start.
        """
        show_message(
            self,
            TITLE,
            "Your tools are in the strip at the left edge of the screen.",
            QMessageBox.Icon.Information,
            details=_FIRST_START_DETAILS,
        )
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
            super().closeEvent(event)
            return
        event.ignore()
        ask(
            self,
            TITLE,
            "Quit the launcher?",
            details=(
                f"{self._operation.subject} still being "
                f"{_PARTICIPLE[self._operation.action]}. If you quit now, the launcher "
                "closes, but the work goes on in the background until it has finished. "
                "The launcher cannot tell you then whether it worked. Wait a few "
                "minutes before you start the launcher again."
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

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._keep_in_place()
        if self._collapsed:
            self._update_auto_hide_mask()

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        super().enterEvent(event)
        self._pointer_inside = True
        if self._auto_hides():
            self._expand_strip()

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._pointer_inside = False
        if self._auto_hides():
            self._schedule_hide()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() != QEvent.Type.ActivationChange or not self._auto_hides():
            return
        if self.isActiveWindow():
            # Only expand when collapsed, so activation at startup or when a
            # dialog closes does not cancel a running hide timer.
            if self._collapsed:
                self._expand_strip()
        elif not self._pointer_inside:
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
        self.placement_actions[placement].setChecked(True)
        self.behaviour_actions[behaviour].setChecked(True)
        edge = placement != Placement.WINDOW
        for action in self.behaviour_actions.values():
            action.setEnabled(edge)
        self._place_timer.stop()
        self._refit_timer.stop()
        self._hide_timer.stop()
        self._pointer_inside = False
        self._auto_hide_pending_start = self._auto_hides()
        self._set_collapsed(False)
        if screen is None:
            screen = self._current_screen()
        self._placing = True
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
            self._separator.setFixedSize(
                QSize(_SEPARATOR_LENGTH, 1)
                if direction == QBoxLayout.Direction.TopToBottom
                else QSize(1, _SEPARATOR_LENGTH)
            )
            self.adjustSize()
            if screen is not None:
                self._place_on(screen, force=True)
            if show:
                self.show()
        finally:
            self._placing = False
        self._watch_screen(screen)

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
        if not self._auto_hides() or self._pointer_inside:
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

    def _prepare_menu(self) -> None:
        self._show_check_status()
        self._update_screen_menu()

    def _update_screen_menu(self, *, exclude: QScreen | None = None) -> None:
        screens = [
            screen for screen in QGuiApplication.screens() if screen is not exclude
        ]
        several = len(screens) > 1
        self._screen_separator.setVisible(several)
        self.screen_menu.menuAction().setVisible(several)
        for action in self.screen_actions:
            self._screen_group.removeAction(action)
        self.screen_menu.clear()
        self.screen_actions = []
        if not several:
            return
        current = self._watched_screen or self._current_screen()
        for index, screen in enumerate(screens):
            action = self.screen_menu.addAction(_screen_label(screen, index))
            action.setCheckable(True)
            action.setActionGroup(self._screen_group)
            action.setChecked(screen is current)
            action.triggered.connect(
                lambda _checked=False, screen=screen: self.choose_screen(screen)
            )
            self.screen_actions.append(action)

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

    @Slot(QScreen)
    def _screen_added(self, screen: QScreen) -> None:
        if (
            self._settings.screen is not None
            and _screen_id(screen) == self._settings.screen
        ):
            self._move_to_screen(screen)
        self._update_screen_menu()

    @Slot(QScreen)
    def _screen_removed(self, screen: QScreen) -> None:
        if screen is not self._watched_screen and screen is not self.screen():
            self._update_screen_menu(exclude=screen)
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
        self._update_screen_menu(exclude=screen)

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
                    self.move(area.center() - self.rect().center())
                return
        if not force and self.x() == left and self.y() == top:
            return
        # Not move(): after a change from the window with a title bar, Qt still
        # adds the old title bar's size to a moved frameless window.
        self.setGeometry(left, top, self.width(), self.height())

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
                self,
                TITLE,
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

    def _ask_for_cooldowns(self) -> None:
        if self._state is None:
            return
        ask_for_cooldowns(
            self,
            TITLE,
            self._settings.cooldown,
            self._state.cooldowns,
            self._settings.package_cooldowns,
            self._change_cooldowns,
        )

    def _change_cooldowns(self, general: int | None, packages: dict[str, int]) -> None:
        settings = replace(self._settings, cooldown=general, package_cooldowns=packages)
        if settings == self._settings:
            return
        self._settings = settings
        self._save_settings()
        self._forget_outdated_check()
        self._show_known_updates()
        self._start_due_check()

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
        self._show_known_updates()
        if configuration_applied:
            self.refresh()
        else:
            self._start_due_check()

    def _show_known_updates(self) -> None:
        update = self._launcher_update()
        if update is not None:
            self.update_notice.setToolTip(
                f"Version {update.upgrade_version} of the launcher is available. "
                "Click to update."
            )
            self.update_launcher_action.setText(
                f"Update launcher…\t{update.upgrade_version}"
            )
        self.update_notice.setVisible(update is not None)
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
            f"Update the launcher to version {update.upgrade_version}?",
            details=(
                "The launcher closes, updates itself and starts again. This may take a "
                "few minutes, and you see nothing of it meanwhile. Do not start the "
                "launcher yourself in that time. Applications that you started from "
                "the launcher keep running."
            ),
            heading="Changelog: the changes that this update brings",
            document="Loading what is new…",
            accept_text="Update",
            on_accept=self._start_self_update,
            open_link=partial(open_web_page, self),
        )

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
            show_message(self, TITLE, str(error))
            return
        QApplication.quit()

    def _confirm_configuration(self) -> None:
        download = None if self._known is None else self._known.configuration
        if download is None or self._busy():
            return
        ask_about_list(
            self,
            TITLE,
            "Accept the changed list of tools?",
            details=(
                f"The list of tools at {download.address} has changed. The changes "
                "listed below need your confirmation. They apply, together with any "
                "other changes of the list, only when you accept them; until then, "
                f"the launcher keeps the list of tools in use. {_NOTHING_INSTALLED}"
            ),
            items=download.changes.descriptions,
            accept_text="Accept",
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
            show_message(self, TITLE, str(error))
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
        self.refresh()

    def _ask_for_address(
        self, address: str | None = None, problem: str | None = None
    ) -> None:
        ask_for_text(
            self,
            TITLE,
            "Which list of tools should the launcher use?",
            details=(
                "The launcher shows the tools of a list that it downloads from this "
                "address and keeps up to date. By default, this is the facility's "
                "list. To use another list, for example one that "
                "your group maintains, enter the address of its file. The address "
                "must start with https://, and anyone must be able to download the "
                "file without signing in. For a file on GitHub, use the address of "
                'its "Raw" view. "Facility address" fills in the address of the '
                "facility's list.\n\n"
                "The launcher shows how the list differs from the one in use, and "
                "changes nothing until you accept. Your own definition files apply "
                "on top of either list."
            ),
            text=self._settings.default_configuration_address_in_use
            if address is None
            else address,
            default=DEFAULT_CONFIGURATION_ADDRESS,
            default_text="Facility address",
            accept_text="Download",
            on_accept=self._download_configuration,
            problem=problem,
        )

    def _answer_address_question(self, *, switch: bool) -> None:
        if switch:
            self._settings = self._settings.with_default_configuration_address(
                DEFAULT_CONFIGURATION_ADDRESS
            )
            self._save_settings()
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
            partial(self._configuration_download_failed, address),
        )

    def _confirm_downloaded_configuration(
        self, download: DownloadedConfiguration
    ) -> None:
        self._download_finished()
        if download.changes.descriptions:
            details = (
                f"If you accept, the strip shows the tools of the list at "
                f"{download.address}, with the changes listed below, instead of "
                "the list in use. From then on, the launcher keeps the list up to "
                "date from this address, until you choose another one. "
                f"{_NOTHING_INSTALLED}"
            )
        else:
            details = (
                f"The list at {download.address} has the same tools as the list "
                "in use. If you accept, the launcher keeps the list up to date "
                "from this address, until you choose another one."
            )
        ask_about_list(
            self,
            TITLE,
            "Use this list of tools?",
            details=details,
            items=download.changes.descriptions or ("No changes to the tools.",),
            accept_text="Accept",
            on_accept=partial(self._accept_configuration, download),
        )

    def _configuration_download_failed(self, address: str, error: Exception) -> None:
        self._download_finished()
        if isinstance(error, DefaultConfigurationError):
            self._ask_for_address(address, str(error))
        else:
            report_unexpected_error(self, error)

    def _download_finished(self) -> None:
        self._downloading = False
        self._update_availability()
        self._start_due_check()

    def _show_state(self, state: StripState) -> None:
        state = strip.with_known_programs(self._state, state)
        self._state = state
        self._forget_outdated_check()
        self._show_known_updates()
        self._show_other_tools(state)
        self.uv_notice.setVisible(state.uv_problem is not None)
        self.problems_notice.setVisible(bool(state.problems))
        self.autostart_action.setEnabled(state.autostart_executable is not None)
        self.autostart_action.setChecked(autostart_enabled())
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
            self._application_layout.addWidget(button)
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
                show_message(self, TITLE, str(error))
        self.autostart_action.setChecked(autostart_enabled())

    def _show_other_tools(self, state: StripState) -> None:
        self.other_tools_menu.clear()
        for tool in state.unreferenced:
            self._add_other_tool(
                tool.name,
                f"Uninstall {tool.name} {tool.display_version}…",
                broken=False,
                executables=tool.programs,
            )
        for name in state.broken:
            self._add_other_tool(
                name, f"Uninstall {name} (broken)…", broken=True, executables=()
            )
        count = len(state.unreferenced) + len(state.broken)
        self.other_tools_menu.setTitle(
            "Other installed tools"
            if state.uv_problem is not None
            else f"Other installed tools ({count})"
        )

    def _add_other_tool(
        self, name: str, text: str, *, broken: bool, executables: tuple[Path, ...]
    ) -> None:
        action = self.other_tools_menu.addAction(text)
        action.setToolTip(
            f"The installation of {name} is broken."
            if broken
            else f"No definition uses {name}."
        )
        action.triggered.connect(
            lambda: self._confirm_other_tool_uninstall(
                name, broken=broken, executables=executables
            )
        )

    def _refresh_failed(self, error: Exception) -> None:
        if self._pending_update_notice is not None:
            operation, self._pending_update_notice = self._pending_update_notice, None
            self._show_done_notice(f"{operation.subject} up to date.")
        self._refresh_finished()
        report_unexpected_error(self, error)

    def _refresh_finished(self) -> None:
        self._refreshing = False
        self._retrying = False
        self._update_availability()
        self._start_due_check()

    def _update_availability(self) -> None:
        busy = self._busy()
        self.refresh_action.setEnabled(not busy)
        self.other_tools_menu.menuAction().setEnabled(
            not busy and not self.other_tools_menu.isEmpty()
        )
        self.update_notice.setEnabled(not busy)
        self.update_launcher_action.setEnabled(not busy)
        self.configuration_notice.setEnabled(not busy)
        self.configuration_action.setEnabled(not busy)
        self.cooldown_action.setEnabled(self._state is not None)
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
            button.setIcon(_icon(application, activity))
            button.show_activity(activity)
            button.setToolTip(_tooltip(application, self._activity_text(activity)))
            for menu_action in button.actions():
                action = menu_action.data()
                if action in OPERATIONS:
                    menu_action.setEnabled(not busy and activity is None)
                elif action == Action.LAUNCH:
                    menu_action.setEnabled(activity is None)

    def _activity(self, application: StripApplication) -> Activity | None:
        if (
            self._operation is not None
            and application.package.id in self._operation.packages
        ):
            return Activity.CHANGING
        return Activity.STARTING if _key(application) in self._starting else None

    def _activity_text(self, activity: Activity | None) -> str | None:
        if activity is Activity.CHANGING and self._operation is not None:
            return f"Being {_PARTICIPLE[self._operation.action]}, please wait"
        return "Starting…" if activity is Activity.STARTING else None

    def _application_button(self, application: StripApplication) -> ApplicationButton:
        button = ApplicationButton(self)
        name = application.application.name
        button.setAccessibleName(name)
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setAutoRaise(True)
        button.setStyleSheet(_NO_MENU_INDICATOR)
        button.clicked.connect(partial(self._click, application))
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self._add_menu_entries(button, application)
        return button

    def _add_menu_entries(
        self, button: ApplicationButton, application: StripApplication
    ) -> None:
        button.addAction(
            MenuHeader(
                button,
                application.application.name,
                _header_text(application),
                application_icon(initials_picture(application.application.name), None),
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
        if self._activity(application) is None:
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
        show_message(self, name, str(error), action=action)

    def _launch_finished(self, key: tuple[str, str]) -> None:
        del self._starting[key]
        self._update_availability()

    def _confirm_operation(self, application: StripApplication, action: Action) -> None:
        name = application.application.name
        if self._refuse_while_busy(name):
            return
        question, details = _confirmation(application, action)
        ask(
            self,
            name,
            question,
            details=details,
            accept_text=_ACTION_TEXT[action],
            on_accept=partial(
                self._start_operation,
                _Operation(
                    (name,),
                    action,
                    frozenset({application.package.id}),
                    application.installed.display_version
                    if action is Action.UPDATE and application.installed is not None
                    else None,
                ),
                partial(run_operation, application, action, self._cooldowns()),
            ),
            default_cancel=action is Action.UNINSTALL,
        )

    def _confirm_other_tool_uninstall(
        self, name: str, *, broken: bool, executables: tuple[Path, ...]
    ) -> None:
        details = (
            f"The installation of {name} is broken, so it cannot be used, and no "
            "definition of the launcher uses it. Uninstall it to remove it from this "
            "computer."
            if broken
            else f"{name} is installed on this computer, but no definition of the "
            "launcher uses it. It may have been installed by hand or for a "
            "definition that was removed. If you do not need it, uninstalling "
            "removes it from this computer."
        )
        ask(
            self,
            name,
            f"Uninstall {name}?",
            details=details,
            accept_text=_ACTION_TEXT[Action.UNINSTALL],
            on_accept=partial(
                self._start_operation,
                _Operation((name,), Action.UNINSTALL),
                partial(uninstall, name, executables=executables),
            ),
            default_cancel=True,
        )

    def _confirm_update_all(self) -> None:
        applications = () if self._state is None else strip.updatable(self._state)
        if not applications or self._refuse_while_busy(TITLE):
            return
        if len(applications) == 1:
            question, details = _confirmation(applications[0], Action.UPDATE)
        else:
            updates = "\n".join(
                f"{application.application.name} to {application.update.version}"
                for application in applications
                if application.update is not None
            )
            question = f"Update {len(applications)} tools?"
            details = (
                "The launcher updates these tools, one after another:"
                f"\n\n{updates}\n\nThis may take a few minutes."
            )
        ask(
            self,
            TITLE,
            question,
            details=details,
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
            self,
            title,
            "The launcher is busy with another installation, update or "
            "uninstall, or is checking which tools are installed or whether "
            "updates are available. Try again when it has finished.",
            QMessageBox.Icon.Information,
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
            self._show_done_notice(f"{operation.name} were updated.")
        else:
            self._show_done_notice(
                f"{operation.subject} {_PARTICIPLE[operation.action]}."
            )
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
                f"{operation.name} was updated to {installed.display_version}."
            )
        else:
            self._show_done_notice(f"{operation.subject} up to date.")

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
        text = f"{names} could not be updated."
        if len(failures) < len(operation.names):
            text += " The other tools were updated."
        show_message(
            self,
            TITLE,
            text,
            details="\n\n".join(str(error) for _, error in failures),
            action=("Show log", lambda: self._open_file(log_file())),
        )
        self.refresh()

    def _show_done_notice(self, text: str) -> None:
        self.done_notice.setText(text)
        self.done_notice.adjustSize()
        frame = self.frameGeometry()
        if self._settings.placement == Placement.LEFT:
            left = (
                frame.left() + _AUTO_HIDE_EDGE_WIDTH + 4
                if self._collapsed
                else frame.right() + 4
            )
            self.done_notice.move(
                left, frame.center().y() - self.done_notice.height() // 2
            )
        elif self._settings.placement == Placement.RIGHT:
            right = (
                frame.left() + frame.width() - _AUTO_HIDE_EDGE_WIDTH - 4
                if self._collapsed
                else frame.left() - 4
            )
            self.done_notice.move(
                right - self.done_notice.width(),
                frame.center().y() - self.done_notice.height() // 2,
            )
        else:
            top = (
                frame.top()
                + frame.height()
                - _AUTO_HIDE_EDGE_WIDTH
                - self.done_notice.height()
                - 4
                if self._collapsed
                else frame.top() - self.done_notice.height() - 4
            )
            self.done_notice.move(
                frame.center().x() - self.done_notice.width() // 2,
                top,
            )
        self.done_notice.show()
        self._done_timer.start()

    def _operation_failed(self, operation: _Operation, error: Exception) -> None:
        self._operation = None
        if isinstance(error, LauncherError):
            show_message(
                self,
                operation.name,
                operation.name,
                details=str(error),
                action=("Show log", lambda: self._open_file(log_file())),
            )
        else:
            report_unexpected_error(self, error)
        self.refresh()

    def _show_information(self, application: StripApplication) -> None:
        show_message(
            self,
            application.application.name,
            _information_text(application),
            QMessageBox.Icon.Information,
            rich_text=True,
        )

    def _open_documentation(self, application: StripApplication) -> None:
        if application.application.documentation is not None:
            open_web_page(self, QUrl(application.application.documentation))

    def _open_definitions_folder(self) -> None:
        try:
            path = create_user_definitions_directory()
        except DefinitionError as error:
            show_message(self, "Could not open", str(error))
            return
        self._open_file(path)

    def _open_file(self, path: Path) -> None:
        open_url(self, QUrl.fromLocalFile(str(path)), advice="Open it in Explorer.")

    def _notice_button(self, text: str, name: str, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setIconSize(QSize(_NOTICE_SIGN_SIZE, _NOTICE_SIGN_SIZE))
        font = button.font()
        font.setPixelSize(_NOTICE_FONT_SIZE)
        font.setWeight(QFont.Weight.DemiBold)
        button.setFont(font)
        button.setAutoRaise(True)
        button.setAccessibleName(name)
        button.setToolTip(tooltip)
        button.setVisible(False)
        return button

    def _draw_signs(self) -> None:
        colors = current_colors()
        for button, sign, color in (
            (self.uv_notice, Sign.PROBLEM, colors.error),
            (self.problems_notice, Sign.WARNING, colors.warning_sign),
            (self.update_notice, Sign.UPDATE, colors.text),
            (self.configuration_notice, Sign.NEW_LIST, colors.text),
        ):
            button.setIcon(sign_icon(sign, color, _NOTICE_SIGN_SIZE))
        for action, sign in (
            (self.update_launcher_action, Sign.UPDATE),
            (self.update_all_action, Sign.UPDATE),
            (self.refresh_action, Sign.REFRESH),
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
            show_message(self, "Installed tools unknown", str(self._state.uv_problem))

    def _show_problems(self) -> None:
        if self._state is not None and self._state.problems:
            problems = "\n\n".join(str(problem) for problem in self._state.problems)
            show_message(
                self,
                "Problems with definition files",
                f"Some definition files have problems:\n\n{problems}",
            )


def _join(names: Sequence[str]) -> str:
    *first, last = names
    return f"{', '.join(first)} and {last}" if first else last


def _key(application: StripApplication) -> tuple[str, str]:
    return application.package.id, application.application.id


def _icon(application: StripApplication, activity: Activity | None) -> QIcon:
    picture = initials_picture(application.application.name)
    if activity is not None:
        return application_icon(picture, None, pale=activity is Activity.CHANGING)
    return application_icon(
        picture,
        application.badge,
        pale=application.state is None and application.click is not Action.LAUNCH,
    )


def _emphasized(font: QFont) -> QFont:
    emphasized = QFont(font)
    emphasized.setWeight(QFont.Weight.DemiBold)
    return emphasized


def _menu_text(application: StripApplication, action: Action) -> str:
    if action is Action.UPDATE and application.update is not None:
        return f"Update to {application.update.version}…"
    if action is Action.REINSTALL and application.state is PackageState.BROKEN:
        return "Repair…"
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
    return f"{head}<hr>{'<br>'.join(html.escape(line) for line in state)}"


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


def _confirmation(application: StripApplication, action: Action) -> tuple[str, str]:
    name = application.application.name
    wait = "This may take a few minutes."
    match action:
        case Action.INSTALL:
            details = f"The launcher downloads {name} and everything it needs. {wait}"
        case Action.UPDATE if application.update is not None:
            details = (
                f"The launcher updates {name} to {application.update.version}. {wait}"
            )
        case Action.UPDATE if application.package.follows_tags:
            if application.state is PackageState.INSTALLATION_CHANGE:
                details = (
                    f"{name} is installed differently from its definition. The "
                    "launcher installs it again as the definition says, at the "
                    f"newest release that the definition allows. {wait}"
                )
            else:
                details = (
                    f"The launcher downloads the newest release of {name} that its "
                    f"definition allows, if it is newer than the installed one. {wait}"
                )
        case Action.UPDATE:
            details = (
                f"The launcher downloads the newest version of {name} that its "
                f"installation allows, if there is one. {wait}"
            )
            if application.state is PackageState.INSTALLATION_CHANGE:
                details += (
                    f" {name} is installed differently from its definition: to "
                    "apply the definition, use Reinstall instead."
                )
        case Action.REINSTALL if application.state is PackageState.BROKEN:
            details = (
                f"The installation of {name} is damaged, so {name} cannot be used. "
                "To repair it, the launcher installs it again as its definition "
                f"says. {wait}"
            )
        case Action.REINSTALL if application.state is PackageState.INSTALLATION_CHANGE:
            details = (
                f"{name} is installed differently from its definition. A reinstall "
                f"installs it again as the definition says. {wait}"
            )
        case Action.REINSTALL:
            details = (
                f"The launcher installs {name} again as its definition says, for "
                "example to repair it. This also installs the newest version that "
                f"the definition allows. {wait}"
            )
        case _:
            names = [app.name for app in application.package.applications.values()]
            if len(names) == 1:
                details = (
                    f"This removes {name} from this computer. You can install it "
                    "again later."
                )
            else:
                details = (
                    "This removes these applications from this computer: "
                    f"{', '.join(names)}. You can install them again later."
                )
    if action is Action.REINSTALL and application.package.source is Source.PYPI:
        details += (
            " The launcher's release cooldown applies: it leaves out releases that "
            "are too new, so this can bring back an older version."
        )
    if action is Action.UPDATE and application.update is not None:
        return f"Update {name} to {application.update.version}?", details
    return f"{_ACTION_TEXT[action]} {name}?", details


def _information_text(application: StripApplication) -> str:
    definition = application.application
    package = application.package
    rows = [("State", _state_text(application))]
    if application.installed is not None:
        rows.append(("Installed version", application.installed.display_version))
    if application.update is not None:
        rows.append(("Update available", application.update.version))
    rows += [("Package", package.id), ("Python package", package.distribution)]
    if package.source is Source.PYPI:
        rows.append(("Source", "PyPI"))
    elif package.tag is not None:
        rows.append(("Source", f"{package.url}, tag {package.tag}"))
    else:
        rows.append(("Source", f"{package.url}, newest release tag"))
    if package.tag is None:
        rows.append(("Versions", str(package.version) if package.version else "any"))
    rows.append(("Extras", ", ".join(package.extras) or "none"))
    rows.append(
        (
            "Program",
            definition.entry_point or "none: install-only, nothing to launch",
        )
    )
    cells = "".join(
        f"<tr><td>{html.escape(label)}:</td><td>{html.escape(value)}</td></tr>"
        for label, value in rows
    )
    lines = [f"<b>{html.escape(definition.name)}</b>"]
    if definition.description:
        lines.append(html.escape(definition.description))
    text = f"<p>{'<br>'.join(lines)}</p><table>{cells}</table>"
    if definition.documentation is not None:
        url = html.escape(definition.documentation)
        text += f'<p>Documentation: <a href="{url}">{url}</a></p>'
    return text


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
