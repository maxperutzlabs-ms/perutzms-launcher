"""The strip: an icon per application, at a screen edge or in a normal window."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

from PySide6.QtCore import QSize, Qt, Slot
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QContextMenuEvent,
    QGuiApplication,
    QResizeEvent,
    QScreen,
)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QLayout,
    QMenu,
    QStyle,
    QToolButton,
    QWidget,
)

from perutzms_launcher import strip
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.settings import Placement, Settings, save_settings
from perutzms_launcher.strip import StripApplication, StripState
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
    strip opens the same menu.

    Args:
        settings: The launcher's settings; the placement is taken from them.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__(None)
        self.setWindowTitle(TITLE)
        self._settings = Settings() if settings is None else settings
        self._state: StripState | None = None
        self.application_buttons: list[QToolButton] = []
        self._refreshing = False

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
        return button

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
