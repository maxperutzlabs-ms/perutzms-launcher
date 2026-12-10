"""The strip: a frameless window at the left screen edge, an icon per application."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QContextMenuEvent, QGuiApplication, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QLayout,
    QMenu,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from perutzms_launcher import strip
from perutzms_launcher.reconcile import PackageState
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


class StripWindow(QWidget):
    """A strip of application icons at the left edge of the primary screen.

    It is as long as its icons need and centred vertically. Below the icons are
    notices for a `uv` problem and for problems with the definition files, and a
    menu button. Right-clicking the strip opens the same menu.
    """

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(TITLE)
        self._state: StripState | None = None
        self.application_buttons: list[QToolButton] = []
        self._refreshing = False

        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        self._application_layout = QVBoxLayout()
        self._application_layout.setSpacing(4)
        layout.addLayout(self._application_layout)

        self.uv_notice = self._notice_button(
            QStyle.StandardPixmap.SP_MessageBoxCritical,
            "The launcher cannot check which tools are installed. Click for details.",
        )
        self.uv_notice.clicked.connect(self._show_uv_problem)
        layout.addWidget(self.uv_notice)
        self.problems_notice = self._notice_button(
            QStyle.StandardPixmap.SP_MessageBoxWarning,
            "Some definition files have problems. Click for details.",
        )
        self.problems_notice.clicked.connect(self._show_problems)
        layout.addWidget(self.problems_notice)

        self.menu = QMenu(self)
        self.refresh_action = self.menu.addAction("Refresh")
        self.refresh_action.triggered.connect(self.refresh)
        self.menu.addAction("Quit").triggered.connect(QApplication.quit)
        menu_button = QToolButton(self)
        menu_button.setText("☰")
        menu_button.setToolTip("Menu")
        menu_button.setAutoRaise(True)
        menu_button.setFixedWidth(ICON_SIZE)
        menu_button.setMenu(self.menu)
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        layout.addWidget(menu_button, alignment=Qt.AlignmentFlag.AlignHCenter)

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
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.left(), area.top() + (area.height() - self.height()) // 2)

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
        button.setFixedWidth(ICON_SIZE)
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
