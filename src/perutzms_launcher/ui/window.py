"""The strip: an icon per application, at a screen edge or in a normal window."""

from __future__ import annotations

import html
import subprocess
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QSize, Qt, QUrl, Slot
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QContextMenuEvent,
    QDesktopServices,
    QGuiApplication,
    QResizeEvent,
    QScreen,
)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QLayout,
    QMenu,
    QMessageBox,
    QStyle,
    QToolButton,
    QWidget,
)

from perutzms_launcher import strip
from perutzms_launcher.definitions import Source
from perutzms_launcher.errors import LaunchError
from perutzms_launcher.launch import launch
from perutzms_launcher.logs import log_file
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.settings import Placement, Settings, save_settings
from perutzms_launcher.strip import Action, StripApplication, StripState
from perutzms_launcher.ui.icons import ICON_SIZE, application_icon
from perutzms_launcher.ui.messages import report_unexpected_error, show_message
from perutzms_launcher.ui.worker import run_in_background

TITLE = "PerutzMS Launcher"

_STATE_TEXT = {
    PackageState.INSTALLED: "Installed",
    PackageState.NOT_INSTALLED: "Not installed",
    PackageState.INSTALLATION_CHANGE: "Installed, but differently from its definition",
    None: "Unknown: the launcher could not check which tools are installed",
}

_ACTION_TEXT = {
    Action.INFORMATION: "Information",
    Action.DOCUMENTATION: "Documentation",
}

_PLACEMENT_TEXT = {
    Placement.LEFT: "Left screen edge",
    Placement.BOTTOM: "Bottom screen edge",
    Placement.WINDOW: "Window",
}


class StripWindow(QWidget):
    """A strip of application icons, placed as the settings say.

    At the left screen edge the strip is vertical and centred vertically, at the
    bottom edge horizontal and centred horizontally, both on the primary screen
    and without a title bar. It moves back into place when the screen changes. As
    a normal window it is horizontal and has a title bar. The strip is as long as
    its icons need. After the icons are notices for a `uv` problem and for
    problems with the definition files, and a menu button. Right-clicking the
    strip opens the same menu; right-clicking an icon opens the actions of its
    application.

    Args:
        settings: The launcher's settings; the placement is taken from them.

    Attributes:
        processes: The launched applications that may still run. Finished ones
            are dropped at the next launch.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__(None)
        self.setWindowTitle(TITLE)
        self._settings = Settings() if settings is None else settings
        self._state: StripState | None = None
        self.application_buttons: list[QToolButton] = []
        self.processes: list[subprocess.Popen[Any]] = []
        self._refreshing = False
        self._starting: set[tuple[str, str]] = set()
        self._handlers: dict[Action, Callable[[StripApplication], None]] = {
            Action.LAUNCH: self._launch,
            Action.INFORMATION: self._show_information,
            Action.DOCUMENTATION: self._open_documentation,
        }

        self._layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self._layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(4)
        self._application_layout = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self._application_layout.setSpacing(4)
        self._layout.addLayout(self._application_layout)

        self.uv_notice = self._notice_button(
            QStyle.StandardPixmap.SP_MessageBoxCritical,
            "The launcher cannot check which tools are installed. Click for details.",
        )
        self.uv_notice.clicked.connect(self._show_uv_problem)
        self._layout.addWidget(self.uv_notice, alignment=Qt.AlignmentFlag.AlignCenter)
        self.problems_notice = self._notice_button(
            QStyle.StandardPixmap.SP_MessageBoxWarning,
            "Some definition files have problems. Click for details.",
        )
        self.problems_notice.clicked.connect(self._show_problems)
        self._layout.addWidget(
            self.problems_notice, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.menu = QMenu(self)
        self.refresh_action = self.menu.addAction("Refresh")
        self.refresh_action.triggered.connect(self.refresh)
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
        self.menu.addSeparator()
        self.menu.addAction("Show log").triggered.connect(
            lambda: self._open_file(log_file())
        )
        self.menu.addAction("Open log folder").triggered.connect(
            lambda: self._open_file(log_file().parent)
        )
        self.menu.addSeparator()
        self.menu.addAction("Quit").triggered.connect(QApplication.quit)
        self._menu_button = QToolButton(self)
        self._menu_button.setText("☰")
        self._menu_button.setToolTip("Menu")
        self._menu_button.setAutoRaise(True)
        self._menu_button.setFixedSize(ICON_SIZE, ICON_SIZE)
        self._menu_button.setMenu(self.menu)
        self._menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu_button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self._layout.addWidget(
            self._menu_button, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self._apply_placement()
        application = cast(QGuiApplication, QGuiApplication.instance())
        application.primaryScreenChanged.connect(self._watch_screen)
        self._watch_screen(QGuiApplication.primaryScreen())

    def choose_placement(self, placement: Placement) -> None:
        """Show the strip at another place, and save it in the settings.

        Args:
            placement: Where to show the strip.
        """
        if placement == self._settings.placement:
            return
        self._settings = replace(self._settings, placement=placement)
        visible = self.isVisible()
        self._apply_placement()
        if visible:
            self.show()
        save_settings(self._settings)

    def refresh(self) -> None:
        """Read the configuration and the installed tools again, off the UI thread.

        Does nothing while a refresh runs.
        """
        if self._refreshing:
            return
        self._refreshing = True
        self.refresh_action.setEnabled(False)
        run_in_background(self, strip.refresh, self._show_state, self._refresh_failed)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self.menu.exec(event.globalPos())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._keep_in_place()

    def _apply_placement(self) -> None:
        placement = self._settings.placement
        self.placement_actions[placement].setChecked(True)
        if placement == Placement.WINDOW:
            self.setWindowFlags(Qt.WindowType.Window)
        else:
            self.setWindowFlags(
                Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
            )
        direction = (
            QBoxLayout.Direction.TopToBottom
            if placement == Placement.LEFT
            else QBoxLayout.Direction.LeftToRight
        )
        self._layout.setDirection(direction)
        self._application_layout.setDirection(direction)
        self.adjustSize()
        if placement == Placement.WINDOW:
            area = QGuiApplication.primaryScreen().availableGeometry()
            self.move(area.center() - self.rect().center())
        else:
            self._keep_in_place()

    def _watch_screen(self, screen: QScreen) -> None:
        screen.availableGeometryChanged.connect(
            self._keep_in_place, Qt.ConnectionType.UniqueConnection
        )
        self._keep_in_place()

    @Slot()
    def _keep_in_place(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        match self._settings.placement:
            case Placement.LEFT:
                left = area.left()
                top = area.top() + (area.height() - self.height()) // 2
            case Placement.BOTTOM:
                left = area.left() + (area.width() - self.width()) // 2
                top = area.top() + area.height() - self.height()
            case Placement.WINDOW:
                return
        # Not move(): after a change from the window with a title bar, Qt still
        # adds the old title bar's size to a moved frameless window.
        self.setGeometry(left, top, self.width(), self.height())

    def _show_state(self, state: StripState) -> None:
        self._refresh_finished()
        self._state = state
        for button in self.application_buttons:
            button.deleteLater()
        self.application_buttons = [
            self._application_button(application) for application in state.applications
        ]
        for button in self.application_buttons:
            self._application_layout.addWidget(button)
        self.uv_notice.setVisible(state.uv_problem is not None)
        self.problems_notice.setVisible(bool(state.problems))

    def _refresh_failed(self, error: Exception) -> None:
        self._refresh_finished()
        report_unexpected_error(self, error)

    def _refresh_finished(self) -> None:
        self._refreshing = False
        self.refresh_action.setEnabled(True)

    def _application_button(self, application: StripApplication) -> QToolButton:
        button = QToolButton(self)
        name = application.application.name
        button.setIcon(application_icon(name, application.state))
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setAutoRaise(True)
        lines = [
            name,
            application.application.description,
            _STATE_TEXT[application.state],
        ]
        button.setToolTip("\n".join(line for line in lines if line))
        button.setEnabled(_key(application) not in self._starting)
        if handler := self._handlers.get(application.click):
            button.clicked.connect(partial(handler, application))
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        for action in application.actions:
            if handler := self._handlers.get(action):
                menu_action = QAction(_ACTION_TEXT[action], button)
                menu_action.triggered.connect(partial(handler, application))
                button.addAction(menu_action)
        return button

    def _launch(self, application: StripApplication) -> None:
        key = _key(application)
        tool = application.installed
        if tool is None:
            return
        self._starting.add(key)
        self._enable_buttons(key, False)
        run_in_background(
            self,
            partial(launch, application.application, tool),
            partial(self._launched, key),
            partial(self._launch_failed, application, key),
        )

    def _launched(self, key: tuple[str, str], process: subprocess.Popen[Any]) -> None:
        self._launch_finished(key)
        self.processes = [
            running for running in [*self.processes, process] if running.poll() is None
        ]

    def _launch_failed(
        self, application: StripApplication, key: tuple[str, str], error: Exception
    ) -> None:
        self._launch_finished(key)
        if not isinstance(error, LaunchError):
            report_unexpected_error(self, error)
            return
        box = show_message(self, application.application.name, str(error))
        if (output_path := error.output_path) is not None:
            box.addButton(
                "Show output", QMessageBox.ButtonRole.ActionRole
            ).clicked.connect(lambda: self._open_file(output_path))

    def _launch_finished(self, key: tuple[str, str]) -> None:
        self._starting.discard(key)
        self._enable_buttons(key, True)

    def _enable_buttons(self, key: tuple[str, str], enabled: bool) -> None:
        if self._state is None:
            return
        for application, button in zip(
            self._state.applications, self.application_buttons, strict=True
        ):
            if _key(application) == key:
                button.setEnabled(enabled)

    def _show_information(self, application: StripApplication) -> None:
        box = show_message(
            self,
            application.application.name,
            _information_text(application),
            QMessageBox.Icon.Information,
        )
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)

    def _open_documentation(self, application: StripApplication) -> None:
        if application.application.documentation is not None:
            self._open(
                QUrl(application.application.documentation),
                "Open it in your web browser.",
            )

    def _open_file(self, path: Path) -> None:
        self._open(QUrl.fromLocalFile(str(path)), "Open it in Explorer.")

    def _open(self, url: QUrl, advice: str) -> None:
        if not QDesktopServices.openUrl(url):
            location = url.toLocalFile() or url.toString()
            show_message(
                self,
                "Could not open",
                f"The launcher could not open {location}. {advice}",
            )

    def _notice_button(
        self, pixmap: QStyle.StandardPixmap, tooltip: str
    ) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(self.style().standardIcon(pixmap))
        button.setIconSize(QSize(ICON_SIZE // 2, ICON_SIZE // 2))
        button.setFixedSize(ICON_SIZE, ICON_SIZE)
        button.setAutoRaise(True)
        button.setToolTip(tooltip)
        button.setVisible(False)
        return button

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


def _key(application: StripApplication) -> tuple[str, str]:
    return application.package.id, application.application.id


def _information_text(application: StripApplication) -> str:
    definition = application.application
    package = application.package
    rows = [("State", _STATE_TEXT[application.state])]
    if application.installed is not None:
        rows.append(("Installed version", application.installed.version))
    rows += [("Package", package.id), ("Python package", package.distribution)]
    if package.source is Source.PYPI:
        rows.append(("Source", "PyPI"))
        rows.append(("Versions", str(package.version) if package.version else "any"))
    else:
        rows.append(("Source", f"{package.url}, tag {package.tag}"))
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
